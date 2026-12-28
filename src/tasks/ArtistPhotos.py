"""替光影还真。先对齐景物，再根据两幅照片的亮度分布调整曝光和对比度。"""
import re

import cv2
import numpy as np


def compare_photos(frame):
    """同屏左右照片同时受活动页的浮光影响，去掉边框后在同一帧中比较。"""
    image = cv2.resize(frame, (905, 509), interpolation=cv2.INTER_AREA)
    original = image[121:314, 48:442]
    adjusted = image[121:314, 481:875]
    blurred = [cv2.GaussianBlur(part, (7, 7), 2).astype(np.float32) for part in (original, adjusted)]
    if min(float(m.std()) for m in blurred) < 4:
        return None
    normalized = [(part - part.mean())/part.std() for part in blurred]
    geometry = float(np.mean((normalized[0] - normalized[1])**2))
    tonal = [np.percentile(part[::3, ::3], (9, 19, 32, 48, 64, 78, 90)) for part in blurred]
    return geometry, tonal[1] - tonal[0], float(np.mean(np.abs(blurred[1]-blurred[0])))


def slider_rows(frame):
    """各卷可能有一、二、三条滑杆。木纹下方的横线颜色一致，标签决定其用途。"""
    image = cv2.resize(frame, (905, 509), interpolation=cv2.INTER_AREA)
    mask = (image[340:476, 211:624].max(axis=2) < 205).mean(axis=1) > .71
    ys = np.flatnonzero(mask)
    if not len(ys):
        return []
    return [round(group.mean())+340 for group in np.split(ys, np.flatnonzero(np.diff(ys)>1)+1)
            if 2 <= len(group) <= 8]


def _adjust(task, y, value):
    x = float(np.clip(value, 209, 626))/905
    task.move_relative(x, y/509)
    task.sleep(.06)
    task.click_relative(x, y/509, after_sleep=.24)
    if y not in slider_rows(task.frame):
        return None
    return compare_photos(task.frame)


def _geometry(task, y):
    # 归一化后只比较图中物体的位置，明暗差异不会决定畸变滑杆的方向。
    low, high = 209, 626
    results = {}
    for _ in range(10):
        a = round(low + (high-low)*.382)
        b = round(low + (high-low)*.618)
        for value in (a, b):
            if value not in results:
                sample = _adjust(task, y, value)
                if sample is None:
                    return False
                results[value] = sample[0]
        if results[a] < results[b]:
            high = b
        else:
            low = a
    return _adjust(task, y, min(results, key=results.get)) is not None


def _tones(task, rows):
    # 每轮先小幅移动每个滑杆，实测它对暗部、中间调和高光的影响，再联合修正。
    current = np.full(len(rows), 417., dtype=float)
    base = compare_photos(task.frame)
    if base is None:
        return False
    best = base[2], current.copy()
    for step in (54, 33, 18, 13):
        if best[0] < 3.1:
            break
        derivatives = []
        for index, y in enumerate(rows):
            shift = step if current[index] < 417 else -step
            current[index] += shift
            sample = _adjust(task, y, current[index])
            if sample is None:
                return False
            derivatives.append((sample[1] - base[1])/shift)
            base = sample
            if base[2] < best[0]:
                best = base[2], current.copy()
        direction = np.linalg.lstsq(np.array(derivatives).T, -base[1], rcond=.02)[0]
        target = np.clip(current + direction, 209, 626).round()
        for index, y in enumerate(rows):
            current[index] = target[index]
            base = _adjust(task, y, current[index])
            if base is None:
                return False
        if base[2] < best[0]:
            best = base[2], current.copy()
    for y, pos, new in zip(rows, current, best[1]):
        if new != pos and _adjust(task, y, new) is None:
            return False
    return True


def restore_photo(task):
    if not task.wait_ocr(.21, .088, .78, .179, match=re.compile('拖动滑杆|照片恢复'), time_out=4):
        return False
    task.sleep(.4)
    rows = slider_rows(task.frame)
    if not 1 <= len(rows) <= 3:
        return False
    controls = {}
    for y in rows:
        text = ''.join(b.name for b in task.ocr(.025, (y-18)/509, .152, (y+18)/509))
        key = next((word for word in ('曝光', '对比', '畸变') if word in text), None)
        if key is None or key in controls:
            return False
        controls[key] = y
    if '畸变' in controls and not _geometry(task, controls.pop('畸变')):
        return False
    if controls and not _tones(task, list(controls.values())):
        return False
    result = compare_photos(task.frame)
    if result is None or result[0] > .12 or result[2] > 14:
        return False
    buttons = task.ocr(.766, .70, .995, .935, match=['提交考核'])
    if len(buttons) != 1:
        return False
    task.click_box(buttons[0], after_sleep=1)
    return True
