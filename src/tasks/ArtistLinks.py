"""让灵感相逢。按本局的图案分组，规划只需转向零、一或两次的连线。"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
import re

import cv2
import numpy as np

from src.tasks.GameFrame import resize_bgr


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
    return resize_bgr(crop, (18, 18)).astype(np.float32)


def _present(crop):
    return crop.size and ((crop[:, :, 1] > 160) & (crop[:, :, 2] > 190)).mean() > .40


def read_links(frame):
    h, w = frame.shape[:2]
    if frame.shape[2] == 4:
        frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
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
        distances = [cv2.norm(sample, other, cv2.NORM_L2SQR) for other in representatives]
        if distances and (best := min(distances)) < sample.size * 19**2:
            board.tiles[pos] = distances.index(best)
        else:
            board.tiles[pos] = len(representatives)
            representatives.append(sample)
    if len(representatives) < 2 or any(v % 2 for v in Counter(board.tiles.values()).values()):
        return None
    return board


def _board(tiles, height, width):
    rows, cols = [0] * height, [0] * width

    def toggle(pos):
        y, x = pos
        rows[y] ^= 2 << x
        cols[x] ^= 2 << y

    for pos in tiles:
        toggle(pos)
    return rows, cols, toggle


@lru_cache(maxsize=4096)
def _span(line, x):
    """从 x 可以直达的空位，含起点。最低位留给左边界，右边无牌时可走到外圈。"""
    bit = 2 << x
    left = (line & (bit - 1)).bit_length()
    right = line & -(bit * 2)
    return (right & -right) - (1 << left)


def _via(lines, y, x, v, u):
    """横、竖、横路径的最少转向数。交换行列即为竖、横、竖。3 表示不通。"""
    lanes = _span(lines[y], x) & _span(lines[v], u)
    if not lanes:
        return 3
    for k in range(min(y, v) + 1, max(y, v)):
        lanes &= ~lines[k]
    if lanes & ((2 << x) | (2 << u)):
        return 0 if x == u else 1
    return 2 if lanes else 3


def reachable(start, occupied, height, width):
    rows, cols, _ = _board(occupied, height, width)
    y, x = start
    for v, u in occupied:
        if (v, u) != start:
            turns = min(_via(rows, y, x, v, u), _via(cols, x, y, u, v))
            if turns <= 2:
                yield (v, u), turns


def plan_links(tiles, height, width, limit=900):
    """先规划到清空为止。若某次选择造成死局，退回上一步换一组。"""
    groups = defaultdict(list)
    for pos in sorted(tiles):
        groups[tiles[pos]].append(pos)
    remaining = {kind: len(group) for kind, group in groups.items()}
    if any(n % 2 for n in remaining.values()):
        return None
    pairs = [pair for group in groups.values() for pair in combinations(group, 2)]
    rows, cols, toggle = _board(tiles, height, width)
    seen = set()

    def visit(left):
        if not left:
            return []
        board = tuple(rows)
        if board in seen or len(seen) >= budget:
            return None
        seen.add(board)
        for a, b in pairs:
            y, x = a
            v, u = b
            if not (rows[y] & (2 << x) and rows[v] & (2 << u)):
                continue
            if _via(rows, y, x, v, u) > 2 and _via(cols, x, y, u, v) > 2:
                continue
            kind = tiles[a]
            remaining[kind] -= 2
            toggle(a)
            toggle(b)
            tail = visit(left - 2)
            if tail is not None:
                return [(a, b), *tail]
            toggle(a)
            toggle(b)
            remaining[kind] += 2
            # 只剩一对的图案必然要消除，先消这一对不会挡住其余路径。
            if remaining[kind] == 2 or len(seen) >= budget:
                return None
        return None

    def distance(pair):
        (y, x), (v, u) = pair
        return abs(y - v) + abs(x - u)

    # 先消相邻牌。复杂盘面用同一总预算分别从左上、右下尝试，避免困在一个分支。
    retry = limit // 4
    budgets = (retry, limit - 2 * retry, retry) if retry >= len(tiles) else (limit,)
    for i, budget in enumerate(budgets):
        seen.clear()
        pairs.sort(key=distance if i == 0 else None, reverse=i == 2)
        plan = visit(len(tiles))
        if plan is not None or len(seen) < budget:
            return plan
    return None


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
