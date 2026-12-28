"""让灵感相逢。按本局的图案分组，规划只需转向零、一或两次的连线。"""
from collections import Counter
from dataclasses import dataclass
import re

import cv2
import numpy as np


@dataclass
class Links:
    xs: list
    ys: list
    size: float
    tiles: dict
    samples: dict

    def crop(self, frame, pos):
        y, x = pos
        height, width = frame.shape[:2]
        cx, cy, radius = round(self.xs[x]*width), round(self.ys[y]*height), round(self.size*width*.43)
        return frame[cy-radius:cy+radius, cx-radius:cx+radius]


def _axis(centers, size):
    groups = []
    for center in sorted(centers):
        if not groups or center > groups[-1][-1] + size*.33:
            groups.append([])
        groups[-1].append(center)
    return [float(np.median(group)) for group in groups]


def _sample(crop):
    return cv2.resize(crop, (18, 18), interpolation=cv2.INTER_AREA).astype(np.float32)


def _present(crop):
    return crop.size and ((crop[:, :, 1] > 160) & (crop[:, :, 2] > 190)).mean() > .40


def read_links(frame):
    h, w = frame.shape[:2]
    mask = cv2.inRange(frame, (141, 180, 198), (255, 255, 255))
    mask[:round(.12*h)] = mask[round(.89*h):] = 0
    mask[:, :round(.115*w)] = mask[:, round(.881*w):] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
    boxes = [(x+dx/2, y+dy/2, (dx+dy)/2) for x, y, dx, dy in map(cv2.boundingRect, contours)
             if w*.030 < dx < w*.085 and abs(dx-dy) < .15*dx]
    if len(boxes) < 12:
        return None
    side = float(np.median([v[2] for v in boxes]))
    xs = _axis([x for x, y, d in boxes if abs(d-side) < .14*side], side)
    ys = _axis([y for x, y, d in boxes if abs(d-side) < .14*side], side)
    if not (3 <= len(ys) <= 9 and 4 <= len(xs) <= 14):
        return None
    gaps = np.r_[np.diff(xs), np.diff(ys)]
    if min(gaps) < side*.98 or max(gaps) > side*1.35:
        return None
    board = Links([x/w for x in xs], [y/h for y in ys], side/w, {}, {})
    for row in range(len(ys)):
        for col in range(len(xs)):
            point = row, col
            crop = board.crop(frame, point)
            if _present(crop):
                board.samples[point] = _sample(crop)
    if len(board.samples) % 2 or len(board.samples) < 12:
        return None
    # 同局内按相似度归组，不保存图标。只接受每组都能配对的盘面。
    representatives = []
    for pos, sample in board.samples.items():
        distances = [np.mean((sample-other)**2) for other in representatives]
        if distances and min(distances) < 19**2:
            board.tiles[pos] = int(np.argmin(distances))
        else:
            board.tiles[pos] = len(representatives)
            representatives.append(sample)
    if len(representatives) < 2 or any(v % 2 for v in Counter(board.tiles.values()).values()):
        return None
    return board


def reachable(start, occupied, height, width):
    """每段沿直线扩展到第一张牌或边界。外围额外的一圈也能走。"""
    row, col = start
    visited = set()
    frontier = [(row, col, True), (row, col, False)]
    for turns in range(3):
        following = []
        for y, x, vertical in frontier:
            if (y, x, vertical) in visited:
                continue
            visited.add((y, x, vertical))
            for sign in (-1, 1):
                yy, xx = y, x
                while True:
                    yy += sign if vertical else 0
                    xx += 0 if vertical else sign
                    if not (-1 <= yy <= height and -1 <= xx <= width):
                        break
                    if (yy, xx) in occupied:
                        if (yy, xx) != start:
                            yield (yy, xx), turns
                        break
                    following.append((yy, xx, not vertical))
        frontier = following


def plan_links(tiles, height, width, limit=900):
    """先规划到清空为止。若某次选择造成死局，退回上一步换一组。"""
    seen = set()

    def visit(left):
        if not left:
            return []
        if left in seen or len(seen) >= limit:
            return None
        seen.add(left)
        for pos in sorted(left):
            for other, _ in reachable(pos, left, height, width):
                if pos >= other or tiles[pos] != tiles[other]:
                    continue
                tail = visit(left.difference((pos, other)))
                if tail is not None:
                    return [(pos, other), *tail]
        return None

    return visit(frozenset(tiles))


def _matches(board, frame, pos):
    crop = board.crop(frame, pos)
    return _present(crop) and np.mean((_sample(crop)-board.samples[pos])**2) < 23**2


def match_tiles(task):
    task.move_relative(.16, .914)
    if not task.wait_ocr(.87, .39, .996, .64, match=re.compile('洗牌'), time_out=8):
        return False
    task.sleep(.48)
    board = task.wait_until(lambda: read_links(task.frame), time_out=4)
    if board is None:
        return False
    plan = plan_links(board.tiles, len(board.ys), len(board.xs))
    if not plan:
        return False
    for i, pair in enumerate(plan):
        # 连消的提示可能暂时盖住牌面，等它离开再点击。
        if not task.wait_until(lambda: all(_matches(board, task.frame, p) for p in pair), time_out=2.4):
            return False
        for row, col in pair:
            x, y = board.xs[col], board.ys[row]
            task.move_relative(x, y)
            task.sleep(.055)
            task.click_relative(x, y, after_sleep=.105)
        if i < len(plan)-1 and not task.wait_until(
                lambda: not any(_present(board.crop(task.frame, p)) for p in pair), time_out=2.1):
            return False
    return True
