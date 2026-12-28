"""3.0 西西亚游记。领取五天的明信片和已解锁的进度奖励。"""
import re

import cv2
import numpy as np

from src.tasks.ActivityHall import in_hall, leave_hall, open_event
from src.tasks.GameKeys import world_menu_available
from src.tasks.MyBaseTask import MyBaseTask


EVENT = re.compile('西西亚游记')
DAYS = ('悠悠.*整天', '落笔成歌', '昼夜二重奏', '草木中的奇想', '[双又]城间的掠影')
PAGES = re.compile('|'.join(DAYS))
# 每页有四张不同位置的明信片。下方的进度奖励由五天共享。
CARDS = (
    ((288, 168), (733, 171), (267, 324), (676, 324)),
    ((268, 152), (742, 157), (256, 323), (687, 335)),
    ((286, 208), (683, 192), (286, 347), (683, 347)),
)
MILESTONES = {200: 598, 500: 651, 800: 703, 1100: 756, 1400: 810, 1700: 863}
PRIZE = re.compile('恭喜[获狀]得|获得奖励')


def _has_badge(area):
    b, g, r = cv2.split(area.astype(np.int16))
    red = np.uint8((r > 207) & (r-g > 91) & (r-b > 66) & (b > g-4))
    return any(5 <= w <= 12 and 5 <= h <= 12 and 25 <= pixels <= 95
               for _, _, w, h, pixels in cv2.connectedComponentsWithStats(red)[2][1:])


def card_status(frame, day, index):
    image = cv2.resize(frame, (905, 509), interpolation=cv2.INTER_AREA)
    x, y = CARDS[min(day, 2)][index]
    icon = image[y-19:y+15, x-19:x+19]
    if icon.mean() < 161:
        return 'done'
    b, g, r = cv2.split(icon)
    gold = np.count_nonzero((r > 224) & (g > 143) & (g < 223) & (b < 153))
    badge = _has_badge(image[y-14:y+14, x+64:x+172])
    if gold >= 90 and badge:
        return 'ready'
    if gold < 85 and not badge:
        return 'pending'
    return 'unknown'


def prize_ready(frame, points):
    image = cv2.resize(frame, (905, 509), interpolation=cv2.INTER_AREA)
    x = MILESTONES[points]
    b, g, r = cv2.split(image[419:462, x-20:x+21])
    return np.count_nonzero((r > 220) & (g > 140) & (g < 216) & (b < 149)) >= 140


def gained_cards(before, after):
    # 点任意已完成的目标，游戏会一起领取其它可领的明信片。
    if before is None or after is None or not 0 <= before < after <= 2000 or (after-before) % 100:
        return 0
    return (after-before)//100


class TravelTask(MyBaseTask):
    version_group = '3.0 版本任务'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Cicia Travel'
        self.description = '在能控制暖暖的游戏主画面或活动大厅开始，自动领取西西亚游记五天的任务和进度奖励。'

    def _day(self):
        if not in_hall(self):
            return None
        text = ''.join(b.name for b in self.ocr(.18, .116, .56, .23, match=PAGES))
        return next((i for i, pattern in enumerate(DAYS) if re.search(pattern, text)), None)

    def _open(self):
        return open_event(self, '当期奇旅', EVENT, lambda: self._day() is not None)

    def _select_day(self, day):
        current = self._day()
        if current is None:
            return False
        if current != day:
            self.click_relative(185/905, (161+day*52)/509, after_sleep=.84)
        return bool(self.wait_until(lambda: self._day() == day, time_out=3))

    def _score(self):
        values = self.ocr(.54, .88, .61, .95, match=re.compile(r'^(?:0|[1-9]00|1\d00|2000)$'))
        if len(values) == 1:
            return int(values[0].name)
        return None

    def _claim_cards(self, day):
        for i, (x, y) in enumerate(CARDS[min(day, 2)]):
            status = card_status(self.frame, day, i)
            if status == 'unknown':
                self.sleep(.62)
                status = card_status(self.frame, day, i)
            if status != 'ready':
                if status == 'unknown':
                    self.unconfirmed.add(day+1)
                continue
            score = self._score()
            if score is None or self._day() != day or card_status(self.frame, day, i) != 'ready':
                return False
            self.click_relative(x/905, y/509, after_sleep=1.25)
            if not self.wait_until(lambda: self._day() == day and card_status(self.frame, day, i) == 'done'
                                   and gained_cards(score, self._score()), time_out=5, settle_time=.35):
                return False
            updated = self._score()
            if not gained_cards(score, updated):
                return False
            self.collected += gained_cards(score, updated)
            self.info_set('游记积分', str(updated))
        return True

    def _prizes(self):
        score = self._score()
        if score is None:
            return False
        self.info_set('游记积分', str(score))
        for points, x in MILESTONES.items():
            if points > score or not prize_ready(self.frame, points):
                continue
            if self._day() is None or not prize_ready(self.frame, points):
                return False
            self.click_relative(x/905, 442/509, after_sleep=1.1)
            if not self.wait_ocr(.24, .08, .76, .4, match=PRIZE, time_out=5):
                return False
            self.click_relative(.49, .78, after_sleep=1.2)
            if not self.wait_until(lambda: self._day() is not None and not prize_ready(self.frame, points),
                                   time_out=5):
                return False
            self.claimed += 1
        return True

    def _stop(self, reason):
        self.info_set('当前步骤', '未完成')
        self.info_set('提示', reason)
        self.log_warning(reason)

    def run(self):
        self.collected = self.claimed = 0
        self.unconfirmed = set()
        self.info_set('当前步骤', '检查西西亚游记')
        from_world = not in_hall(self) and world_menu_available(self)
        if not self._open():
            self._stop('请在游戏主画面或活动大厅开始，确认西西亚游记已开放。')
            return
        for day in range(5):
            self.info_set('当前步骤', f'查看第 {day+1} 天')
            if not self._select_day(day):
                if self._day() is None:
                    self._stop('没有找到游记页面。')
                    return
                self.unconfirmed.add(day+1)
                continue
            if not self._claim_cards(day):
                self._stop('未能确认明信片已经领取，请查看游记积分。')
                return
        if not self._prizes():
            self._stop('未能确认游记进度奖励。')
            return
        if self.unconfirmed:
            self.info_set('未确认的天数', '、'.join(map(str, sorted(self.unconfirmed))))
            self._stop('部分页面未开放或奖励状态不清楚，已跳过。')
            return
        result = (f'已领 {self.collected} 张明信片、{self.claimed} 档进度奖励'
                  if self.claimed or self.collected else '当前没有可领的游记奖励')
        self.info_set('当前步骤', result)
        self.log_info(result)
        if from_world and self._day() is not None and not leave_hall(self):
            self.log_warning('游记奖励已核对，未确认回到游戏主画面。')
