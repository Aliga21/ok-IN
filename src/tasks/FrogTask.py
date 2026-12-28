"""按当前大师蛙范本规划一次完整的叠压路线。"""
import re

import cv2
import numpy as np

from src.tasks.GameKeys import world_menu_available
from src.tasks.ActivityHall import close_reward, reward_visible
from src.tasks.MyBaseTask import MyBaseTask


STEPS = (('w', -1, 0), ('a', 0, -1), ('s', 1, 0), ('d', 0, 1))
WIN = re.compile('挑战成功|挑战完成|挑战达成|挑战通过|恭喜通关|挑战胜利')


def frog_path(target, start, limit=60000):
    """起点计一次，走过每个格子的次数恰好等于范本。只在完整路线存在时行动。"""
    size = len(target)
    if not 1 <= size <= 6 or any(len(row) != size for row in target):
        return None
    remaining = {(y, x): value for y, row in enumerate(target) for x, value in enumerate(row) if value}
    if start not in remaining or any(n not in (1, 2, 3) for n in remaining.values()):
        return None
    edges = {p: [(key, (p[0]+dy, p[1]+dx)) for key, dy, dx in STEPS
                 if (p[0]+dy, p[1]+dx) in remaining] for p in remaining}
    # 每一步都在黑白两色间交替，缺格或多读一格时尽早退出。
    parity = sum((1 if (sum(p)-sum(start)) % 2 == 0 else -1)*n for p, n in remaining.items())
    if parity not in (0, 1):
        return None
    dead = set()
    remaining[start] -= 1

    def visit(p, count):
        if not count:
            return []
        state = (p, bytes(remaining.values()))
        if state in dead or len(dead) >= limit:
            return None
        dead.add(state)
        seen = set()
        todo = [p]
        while todo:
            for _, other in edges[todo.pop()]:
                if remaining[other] and other not in seen:
                    seen.add(other)
                    todo.append(other)
        if sum(remaining[q] for q in seen) != count:
            return None
        for key, other in edges[p]:
            if not remaining[other]:
                continue
            remaining[other] -= 1
            tail = visit(other, count-1)
            remaining[other] += 1
            if tail is not None:
                return [(key, other), *tail]
        return None

    return visit(start, sum(remaining.values()))


def _board(frame):
    return cv2.resize(frame, (905, 509), interpolation=cv2.INTER_AREA)


def tiles(image):
    goal = []
    for y in range(6):
        row = []
        for x in range(6):
            cx, cy = 224+x*18, 100+y*18
            b, g, r = np.median(image[cy-5:cy+5, cx-5:cx+5], axis=(0, 1))
            if b > 120 and r > 150 and abs(r-g) < 44:
                value = 0
            elif r-b > 75 and r > 153 and g > 109:
                value = 1
            elif g-r > 17 and g > 84:
                value = 2
            elif g-r > 18 and g < 84 and b < 60:
                value = 3
            else:
                return None
            row.append(value)
        goal.append(row)
    return goal


def center(row, col):
    return round(409-1.85*row + col*(55+row*.93)), (134, 179, 225, 272, 322, 373)[row]


def initial_piece(image):
    pieces = []
    for y in range(6):
        for x in range(6):
            cx, cy = center(y, x)
            b, g, r = cv2.split(image[cy-25:cy+11, cx-20:cx+20].astype(np.int16))
            dark = ((r < 135) & (g < 135) & (r-g < 17)).mean()
            if dark >= .23:
                pieces.append((y, x))
            # 已经留下印痕的棋局不可再按新局规划。
            elif ((r-b > 70) & (g-b > 42) & (b < 119)).mean() > .24:
                return None
    return pieces[0] if len(pieces) == 1 else None


def piece_at(frame, position, marker):
    image = _board(frame)
    cx, cy = center(*position)
    area = image[cy-52:cy+10, cx-27:cx+28]
    return cv2.matchTemplate(area, marker, cv2.TM_CCOEFF_NORMED).max() > .60


class FrogTask(MyBaseTask):
    version_group = '3.0 版本任务'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Frog Press'
        self.description = '走到蛙蛙桌旁出现“进行游戏”时开始，也可在刚开局、还没移动时开始。自动完成一局。'

    def _ready(self):
        return self.ocr(.175, .074, .42, .159, match=re.compile('大师蛙范本')) and self.ocr(
            .66, .78, .997, .996, match=re.compile('上下移动|左右移动'))

    def _stop(self, message):
        self.info_set('当前步骤', '未完成')
        self.info_set('提示', message)
        self.log_warning(message)

    def run(self):
        self.info_set('当前步骤', '查看大师蛙范本')
        if not self._ready() and world_menu_available(self):
            actions = self.ocr(.49, .30, .82, .73, match=re.compile(r'^(?:F\s*)?进行游戏$'))
            if len(actions) == 1:
                self.send_key('f', down_time=.12, after_sleep=1.5)
        if not self.wait_until(self._ready, time_out=8):
            self._stop('请在蛙蛙桌旁或刚开始的棋盘上启动。')
            return
        self.sleep(.64)
        image = _board(self.frame)
        start = initial_piece(image)
        target = tiles(image)
        path = frog_path(target, start) if start and target else None
        if not path:
            self._stop('未能确认完整路线，请在新开的一局开始。')
            return
        cx, cy = center(*start)
        marker = image[cy-26:cy-4, cx-14:cx+14].copy()
        current = start
        self.info_set('当前步骤', f'按范本移动，共 {len(path)} 步')
        for index, (key, position) in enumerate(path):
            if not self.hwnd.is_foreground() or not piece_at(self.frame, current, marker):
                self._stop('没有确认小蛙位置或游戏不在前台，已停止移动。')
                return
            self.send_key(key, down_time=.08, after_sleep=.4)
            if index < len(path)-1 and not self.wait_until(
                    lambda: piece_at(self.frame, position, marker), time_out=2):
                self._stop(f'第 {index+1} 步没有走到预期的格子。')
                return
            current = position
        if not self.wait_ocr(.12, .11, .88, .88, match=WIN, time_out=9):
            self._stop('已走完路线，未确认挑战成功。')
            return
        self.info_set('当前步骤', '挑战成功')
        self.log_info('蛙蛙，压压！已通过。')
        if self.wait_until(lambda: reward_visible(self), time_out=6) and not close_reward(self):
            self.log_warning('挑战成功，未能确认奖励已关闭。')
