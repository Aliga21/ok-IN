"""识万色流变。找出笔刷标记和色块，按颜色在当前形状中的渐变方向排列。"""
from dataclasses import dataclass
import math
import re

import cv2
import numpy as np

from src.tasks.GameFrame import resize_bgr


@dataclass(frozen=True)
class Paint:
    x: int
    y: int
    hue: int
    rgb: tuple
    fixed: bool


def read_paints(frame):
    image = resize_bgr(frame, (740, 416))
    _, saturation, value = cv2.split(cv2.cvtColor(image, cv2.COLOR_BGR2HSV))
    paint = np.uint8((saturation > 43) | (value < 150))
    paint[:88] = paint[371:] = 0
    paint[:, :139] = paint[:, 633:] = 0
    paint = cv2.morphologyEx(paint, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    colors = []
    for x, y, w, h, area in cv2.connectedComponentsWithStats(paint)[2][1:]:
        if not (22 < w < 52 and 22 < h < 52 and area > 435):
            continue
        cx, cy = int(x+w//2), int(y+h//2)
        center = image[cy-9:cy+9, cx-9:cx+9]
        bgr = np.median(center, axis=(0, 1)).astype(np.uint8)
        hue = cv2.cvtColor(bgr.reshape(1, 1, 3), cv2.COLOR_BGR2HSV)[0, 0, 0]
        check = (np.linalg.norm(center.astype(float) - bgr, axis=2) > 23).sum() > 12
        colors.append(Paint(cx, cy, int(hue), tuple(map(int, bgr[::-1])), bool(check)))
    return sorted(colors, key=lambda t: t.x)


def _circle(paints, center=None):
    if center is None:
        center = (np.mean([t.x for t in paints]), np.mean([t.y for t in paints]))
    cx, cy = center
    return sorted(paints, key=lambda t: math.atan2(t.y-cy, t.x-cx))


def _order(paints):
    if len(paints) == 8 and max(t.y for t in paints)-min(t.y for t in paints) < 7:
        return sorted(paints, key=lambda t: t.x)
    if len(paints) == 20:
        # 两行首尾接续。双环则从内侧断口沿各自外缘依次走过。
        if max(t.y for t in paints)-min(t.y for t in paints) < 100:
            rows = sorted(paints, key=lambda t: t.y)
            return sorted(rows[:10], key=lambda t: t.x) + sorted(rows[10:], key=lambda t: -t.x)
        tiles = sorted(paints, key=lambda t: t.x)
        left, right = tiles[:10], tiles[10:]
        cx, cy = np.mean([t.x for t in left]), np.mean([t.y for t in left])
        first = sorted(left, key=lambda t: math.atan2(t.y-cy, t.x-cx) % math.tau)
        return first + list(reversed(_circle(right)))
    if len(paints) in (15, 24):
        return _circle(paints)
    return []


def _cross(paints):
    # 两条斜线共用中间的一块红色。一条按明度，另一条跨过色相零点。
    cx, cy = np.median([t.x for t in paints]), np.median([t.y for t in paints])
    descending = sorted([t for t in paints if (t.x-cx)*(t.y-cy) >= 0], key=lambda t: t.x)
    ascending = sorted([t for t in paints if (t.x-cx)*(t.y-cy) <= 0], key=lambda t: t.x)
    reds = sorted([t for t in paints if abs(t.rgb[1]-t.rgb[2]) < 9 and t.rgb[0] > t.rgb[1]
                   or t.rgb[0] > 242 and t.rgb[1] > 199], key=lambda t: sum(t.rgb))
    if len(descending) != 9 or len(ascending) != 9 or len(reds) != 9:
        return {}
    spectrum = [t for t in paints if t not in reds] + [reds[4]]
    spectrum.sort(key=lambda t: (t.hue-93) % 180)
    if spectrum[4] != reds[4]:
        return {}
    return {**dict(zip(descending, reds)), **dict(zip(ascending, spectrum))}


def _shade(paint):
    hue = paint.hue
    # 深玫红接在粉红与红之间，两块青色则从暗到亮。打勾前后色相会偏一格。
    if 167 <= hue <= 175 and paint.rgb[0] < 195:
        hue = 176
    elif 89 <= hue <= 92:
        hue = 91
    elif hue == 179:
        hue = 0
    return hue, sum(paint.rgb)


def color_targets(paints):
    if sum(t.fixed for t in paints) < 3:
        return {}
    if len(paints) == 17:
        result = _cross(paints)
        if any(t.fixed and t != result.get(t) for t in paints):
            return {}
        return result
    order = _order(paints)
    if not order:
        return {}
    # 同色相的深浅色靠明度区分，环起点由已打勾的颜色决定。
    gradient = sorted(paints, key=_shade)
    # 一个已确定的色块就能锁定每个方向的起点，只需核对其余标记。
    fixed = [(i, t) for i, t in enumerate(order) if t.fixed]
    anchor, paint = fixed[0]
    match = {}
    for line in (gradient, gradient[::-1]):
        shift = (line.index(paint) - anchor) % len(line)
        if all(t == line[(i + shift) % len(line)] for i, t in fixed):
            if match:
                return {}
            match = dict(zip(order, line[shift:] + line[:shift]))
    return match


def _swap(task, a, b):
    # 游戏也支持依次点击两个色块，后台操作时不会丢失拖动。
    task.click_relative(a.x/740, a.y/416, after_sleep=.20)
    task.click_relative(b.x/740, b.y/416, after_sleep=.09)
    task.move_relative(.85, .835)
    task.sleep(.55)


def sort_colors(task):
    if not task.wait_ocr(.26, .14, .88, .29, match=re.compile('拖动彩块|排列顺序|和谐的渐变'), time_out=5):
        return False
    task.move_relative(.85, .835)
    task.sleep(.46)
    previous = 0
    count = 0

    def settled():
        paints = read_paints(task.frame)
        if (count and len(paints) != count) or sum(t.fixed for t in paints) <= previous:
            return None
        return color_targets(paints)

    for _ in range(24):
        target = task.wait_until(settled, time_out=3)
        if not target:
            return False
        count, previous = len(target), sum(t.fixed for t in target)
        swaps = [(a, b) for a, b in target.items() if a != b]
        if not swaps:
            return True
        a, b = min(swaps, key=lambda pair: target[pair[1]] != pair[0])
        if a.fixed or b.fixed:
            return False
        _swap(task, a, b)
        if len(swaps) == 2:
            return True
    return False
