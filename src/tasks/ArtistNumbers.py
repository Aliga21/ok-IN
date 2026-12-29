"""「令万象归位」从初始棋盘读题，只有唯一解才填写。"""
import re

import cv2
import numpy as np

from src.tasks.GameFrame import resize_bgr


# 实机木格数字的笔画密度，每行分为六段，每段 0 至 4。
_DIGITS = np.array([[int(c) for c in grid.replace(" ", "")] for grid in (
    "001400 024400 224400 004400 004400 004400 004400 022322",
    "023420 310241 330142 010340 002410 032011 232223 333343",
    "133320 330142 120141 003430 000043 120034 200043 123320",
    "000320 002310 004130 022140 120141 444444 000140 000232",
    "022223 033331 030000 242331 000043 110034 210043 123320",
    "002321 033011 141000 342341 441033 340024 240033 033330",
)], dtype=np.float32)


def read_number(cell):
    if cell.size == 0:
        return None
    if np.median(cell[:, :, 1]) > 193:
        # 手动填过的数字不覆盖。
        return 0 if (cell[:, :, 1] < 185).mean() < .035 else None
    mask = (cell[:, :, 2] < 169).astype(np.uint8)
    x, y, w, h = cv2.boundingRect(mask)
    if not .10 < mask.mean() < .36 or h < cell.shape[0] * .62:
        return None
    features = cv2.resize(200 * mask[y:y+h, x:x+w], (6, 8), interpolation=cv2.INTER_AREA)
    distances = np.mean(np.abs(_DIGITS - features.ravel() / 50), axis=1)
    best, second = np.argsort(distances)[:2]
    return int(best + 1) if distances[best] < .66 and distances[second] - distances[best] > .10 else None


def _centers(values):
    groups = []
    for v in sorted(values):
        if not groups or v - groups[-1][-1] > 14:
            groups.append([])
        groups[-1].append(v)
    return [int(round(np.median(group))) for group in groups if len(group) >= 2]


def read_grid(frame):
    image = resize_bgr(frame)
    _, green, red = cv2.split(image)
    mask = ((green > 126) & (red > 168)).astype(np.uint8)
    mask[:83] = mask[457:] = 0
    mask[:, :164] = mask[:, 538:] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), dtype=np.uint8))
    boxes = [(x+w/2, y+h/2, (w+h)/2)
             for x, y, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:]
             if 42 < w < 80 and abs(w-h) < 6 and area > w*h*.58]
    xs = _centers(b[0] for b in boxes)
    ys = _centers(b[1] for b in boxes)
    n = len(xs)
    if n != len(ys) or n not in (3, 4, 5, 6) or len(boxes) < n*n - n:
        return None
    size = np.median([b[2] for b in boxes])
    distances = np.r_[np.diff(xs), np.diff(ys)]
    if min(distances) < size*.9 or max(distances) > size*1.25:
        return None
    dx, dy = round(size*.335), round(size*.4)
    board = [[read_number(image[y-dy:y+dy, x-dx:x+dx]) for x in xs] for y in ys]
    if any(d is None or d > n for row in board for d in row):
        return None
    return board, [x/905 for x in xs], [y/509 for y in ys]


def solve_grid(board):
    n = len(board)
    if n not in (3, 4, 5, 6) or any(len(row) != n for row in board):
        return None
    grid = [list(row) for row in board]
    # 三、五阶只约束行列。四六阶木板中的粗线分隔每个宫。
    rows, cols = {4: (2, 2), 6: (2, 3)}.get(n, (1, n))
    available = [set(range(1, n+1)) for _ in range(3*n)]
    blanks, solutions = [], []
    for y, row in enumerate(grid):
        for x, value in enumerate(row):
            groups = (available[y], available[n+x], available[2*n + y//rows * (n//cols) + x//cols])
            if value == 0:
                blanks.append((y, x, groups))
            elif all(value in group for group in groups):
                for group in groups:
                    group.remove(value)
            else:
                return None

    def search():
        if not blanks:
            solutions.append([row[:] for row in grid])
            return
        index = min(range(len(blanks)), key=lambda k: len(set.intersection(*blanks[k][2])))
        y, x, groups = blanks.pop(index)
        for value in set.intersection(*groups):
            for group in groups:
                group.remove(value)
            grid[y][x] = value
            search()
            if len(solutions) > 1:
                return
            for group in groups:
                group.add(value)
        grid[y][x] = 0
        blanks.insert(index, (y, x, groups))

    # 三阶仅有两个已知数也可能有唯一解。至少两种数字缺席时则可互换。
    if not blanks or len({v for row in grid for v in row if v}) < n-1:
        return None
    search()
    return solutions[0] if len(solutions) == 1 else None


def _cell_state(frame, x, y, step):
    h, w = frame.shape[:2]
    x, y, r = round(x*w), round(y*h), round(step*w*.52)
    area = frame[y-r:y+r, x-r:x+r]
    inside = area[r//3:-r//3, r//2:-r//2]
    if not inside.size or np.median(inside[:, :, 2]) < 211:
        return False, False
    selected = (cv2.inRange(area[:, :, :3], (0, 145, 218), (117, 229, 255)) > 0).mean() > .08
    written = (inside[:, :, 1] < 180).mean() > .085
    return selected, written


def _number_button(frame, n, value):
    image = resize_bgr(frame)
    cards = cv2.inRange(image, (125, 194, 216), (255, 255, 255))
    points = [(x+w/2, y+h/2-4) for x, y, w, h, area in cv2.connectedComponentsWithStats(cards)[2][1:]
              if 605 < x < 750 and 112 < y < 420 and 38 < w < 62 and 38 < h < 66 and area > 1300]
    if len(points) != n:
        return None
    points.sort(key=lambda p: (p[0] > 690 if n == 6 else False, p[1]))
    x, y = points[value-1]
    return x/905, y/509


def _fill_cell(task, x, y, step, value, n):
    task.click_relative(x, y, after_sleep=.38)
    for attempt in range(2):
        selected, written = _cell_state(task.frame, x, y, step)
        if not selected or written:
            return False
        point = _number_button(task.frame, n, value)
        if point:
            task.click_relative(*point, after_sleep=.38)
        else:
            task.send_key(str(value), down_time=.13, after_sleep=.38)
        for _ in range(3):
            selected, written = _cell_state(task.frame, x, y, step)
            if written:
                return True
            task.sleep(.16)
        # 慢帧下游戏偶尔不接收数字。只在原格仍选中且确实空白时补一次。
        if not selected:
            return False
    return False


def fill_numbers(task):
    if not task.wait_ocr(.14, .025, .72, .107, match=re.compile('选中空格|填入数字|数字均不重复'), time_out=4):
        return False
    task.sleep(.45)
    detected = read_grid(task.frame)
    if not detected:
        return False
    grid, xs, ys = detected
    solution = solve_grid(grid)
    if not solution:
        return False
    for y, row in enumerate(grid):
        for x, value in enumerate(row):
            if value:
                continue
            if not _fill_cell(task, xs[x], ys[y], xs[1]-xs[0], solution[y][x], len(grid)):
                return False
    return True
