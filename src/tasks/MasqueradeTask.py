"""3.0 旅间收集。只领取盗心奇幻夜已经完成的目标和信函奖励。"""
import re

import cv2
import numpy as np

from src.tasks.ActivityHall import close_reward, in_hall, leave_hall, reward_visible
from src.tasks.GameKeys import world_menu_available
from src.tasks.MyBaseTask import MyBaseTask


TITLE = re.compile('旅间收集')
EVENT = re.compile('盗心奇幻夜')
DAYS = {1: 658, 2: 720, 3: 782, 5: 845}
ROWS = (177, 230, 283, 336)
PRIZES = {300: 678, 500: 732, 700: 787, 900: 843}
PROGRESS = re.compile(r'^(\d+)\s*[/／]\s*(\d+)$')


def completed(lines):
    matches = [PROGRESS.fullmatch(text) for text in lines]
    values = [(int(m[1]), int(m[2])) for m in matches if m]
    return len(values) == 1 and values[0][0] > 0 and values[0][0] == values[0][1]


def _channels(frame):
    return cv2.split(cv2.resize(frame, (905, 509), interpolation=cv2.INTER_AREA).astype(np.int16))


def selected_day(frame):
    b, g, r = _channels(frame)
    mask = (r > 189) & (g > 149) & (b < 169) & (r > b + 43)
    active = [d for d, x in DAYS.items() if mask[104:138, x-17:x+17].sum() > 520]
    return active[0] if len(active) == 1 else None


def gift_row(frame):
    b, g, r = _channels(frame)
    pink = (r-g > 48) & (r > 188) & (g < 158) & (b < 161)
    gold = (r > 95) & (g > 62) & (r > b+39)
    for y in ROWS:
        if pink[y-15:y+15, 831:861].sum() > 26 and gold[y-11:y+11, 717:823].sum() > 1250:
            return y


def prize_state(frame, x):
    b, g, r = (channel[417:443, x-13:x+13] for channel in _channels(frame))
    white = (r > 207) & (g > 182) & (b > 159)
    bronze = (r > 95) & (g > 62) & (r > b+39)
    if 22 <= white.sum() <= 72 and bronze.sum() > 300:
        return 'done'
    if white.sum() > 75 or ((r > 203) & (r > g+55)).sum() > 30:
        return 'gift'


class MasqueradeTask(MyBaseTask):
    version_group = '3.0 版本任务'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Masquerade Rewards'
        self.description = '在游戏主画面或活动大厅开始。自动领取盗心奇幻夜已完成的任务和影月信函奖励。'

    def _stop(self, message):
        self.info_set('当前步骤', '未完成')
        self.info_set('提示', message)
        self.log_warning(message)

    def _collection(self):
        return self.ocr(0, 0, .246, .127, match=TITLE)

    def _day(self):
        if self._collection() and self.ocr(.638, .075, .984, .229, match=EVENT):
            return selected_day(self.frame)

    def _open(self, from_world):
        if from_world:
            self.send_key('k', down_time=.12, after_sleep=.97)
            if not self.wait_until(lambda: in_hall(self), time_out=7):
                return False
        if in_hall(self):
            section = self.ocr(.23, 0, .70, .117, match=re.compile('致西西亚'))
            if len(section) != 1 or not self.hwnd.is_foreground():
                return False
            self.click_box(section[0], after_sleep=1.25)
            entry = self.wait_ocr(.73, .54, .916, .752, match=TITLE, time_out=4)
            if len(entry or []) != 1 or not self.hwnd.is_foreground():
                return False
            self.click_relative(.824, .564, after_sleep=1.35)
        if self._collection() and not self._day() and self.hwnd.is_foreground():
            self.click_relative(.041, .208, after_sleep=1)
        return bool(self.wait_until(self._day, time_out=4))

    def _score(self):
        values = self.ocr(.624, .86, .711, .937, match=re.compile(r'^(?:0|[1-9]00|1[0-6]00)$'))
        if len(values) == 1:
            return int(values[0].name)

    def _claim_day(self, day, x):
        if self._day() != day:
            if not self._day() or not self.hwnd.is_foreground():
                return False
            self.click_relative(x/905, 121/509, after_sleep=.76)
        if not self.wait_until(lambda: self._day() == day, time_out=3):
            return False
        # 领奖后任务会重排到列表末尾，每次都重新寻找礼物。
        for _ in range(4):
            row = gift_row(self.frame)
            if not row:
                return True
            score = self._score()
            text = self.ocr(.638, (row-25)/509, .961, (row+30)/509)
            if (score is None or not completed(b.name for b in text) or self._day() != day
                    or gift_row(self.frame) != row or not self.hwnd.is_foreground()):
                return False
            self.click_relative(846/905, row/509, after_sleep=1.12)
            if reward_visible(self) and not close_reward(self):
                return False
            after = self.wait_until(lambda: self._increased(score), time_out=5, settle_time=.3)
            if not after or self._day() != day:
                return False
            self.info_set('影月信函', f'{after} 封')
        return gift_row(self.frame) is None

    def _increased(self, score):
        value = self._score()
        if value is not None and value > score:
            return value

    def _claim_prizes(self, score):
        for points, x in PRIZES.items():
            if score < points or prize_state(self.frame, x) == 'done':
                continue
            if not self._day() or prize_state(self.frame, x) != 'gift' or not self.hwnd.is_foreground():
                return False
            self.click_relative(x/905, 430/509, after_sleep=1.12)
            if not self.wait_until(lambda: reward_visible(self), time_out=5) or not close_reward(self):
                return False
            if not self.wait_until(lambda: self._day() and prize_state(self.frame, x) == 'done', time_out=5):
                return False
            self.info_set('已领取进度奖励', f'{points} 封')
        return True

    def run(self):
        self.info_set('当前步骤', '打开盗心奇幻夜')
        from_world = not self._collection() and not in_hall(self) and world_menu_available(self)
        if not self.hwnd.is_foreground() or not self._open(from_world):
            return self._stop('请在能控制暖暖的游戏主画面或活动大厅开始，确认盗心奇幻夜已开放。')
        for day, x in DAYS.items():
            self.info_set('当前步骤', f'检查第 {day} 天')
            if not self._claim_day(day, x):
                return self._stop(f'未能确认第 {day} 天的领奖情况，已停止。')
        score = self._score()
        if score is None or not self._claim_prizes(score):
            return self._stop('未能确认影月信函奖励，请查看活动进度。')
        self.info_set('影月信函', f'{score} 封')
        self.info_set('当前步骤', '已完成领奖检查')
        self.log_info(f'盗心奇幻夜领奖检查完成，当前有 {score} 封影月信函。')
        if from_world and self._day() and self.hwnd.is_foreground():
            self.send_key('esc', down_time=.1, after_sleep=1.1)
            if not self.wait_until(lambda: in_hall(self), time_out=4) or not leave_hall(self):
                self.log_warning('领奖已核对，未确认回到游戏主画面。')
