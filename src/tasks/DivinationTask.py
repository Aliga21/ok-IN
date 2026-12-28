"""真真占卜。只接手玩家已经打开的一局。"""
import re
from time import monotonic

import cv2

from src.tasks.DivinationCards import center, choose, read_cards
from src.tasks.GameKeys import world_menu_available
from src.tasks.MyBaseTask import MyBaseTask


START = re.compile('轻触水晶球开启占卜')
SEER = re.compile('希比娅')
ACCEPT = re.compile(r'^(?:F\s*)?开始占卜吧[！!]?$')
LEFT = re.compile(r'剩余解读次数\s*[:：]?\s*(\d{1,2})')
CLUE = re.compile('已解锁线索|好运牌出现|解读.*张.*占卜牌')
SKILLS = {'column': (288, '竖排|纵排|所在列|竖列|纵列'), 'row': (440, '横排|所在行'),
          'square': (590, '周围|四周|范围|九宫|周边|附近')}


def available_skills(frame):
    image = cv2.resize(frame, (1430, 804), interpolation=cv2.INTER_AREA)
    return [name for name, (y, _) in SKILLS.items()
            if (image[y-42:y+42, 1120:1202, 2] > 198).mean() > .035]


class DivinationTask(MyBaseTask):
    version_group = '3.0 版本任务'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'True Divination'
        self.description = '走到希比娅旁看到“对话”时开始，也可在水晶球或牌面启动。自动占卜一局，停在结算页。'

    def _stop(self, message):
        self.info_set('当前步骤', '未完成')
        self.info_set('提示', message)
        self.log_warning(message)

    def _left(self):
        text = self.ocr(.39, .045, .632, .128, match=LEFT)
        if len(text) == 1:
            return int(LEFT.search(text[0].name)[1])

    def _ball(self):
        return self.ocr(.33, .71, .67, .86, match=START) and self.ocr(0, 0, .22, .108, match=re.compile('真真占卜'))

    def _talking(self):
        return self.ocr(.24, .71, .769, .926, match=SEER)

    def _entry(self):
        if self._left() is not None:
            return True
        if not self._ball():
            if not self._talking():
                if not (world_menu_available(self) and self.ocr(.115, .119, .844, .488, match=SEER)
                        and len(self.ocr(.31, .354, .746, .71, match=re.compile(r'^(?:F\s*)?对话$'))) == 1
                        and self.hwnd.is_foreground()):
                    return False
                self.send_key('f', down_time=.12, after_sleep=1.5)
            for _ in range(6):
                if not self.wait_until(self._talking, time_out=3) or not self.hwnd.is_foreground():
                    return False
                options = self.ocr(.60, .475, .941, .817)
                enter = [box for box in options if ACCEPT.fullmatch(box.name)]
                if len(enter) == 1:
                    self.click_box(enter[0], after_sleep=1.1)
                    break
                if options or not self.ocr(.813, .9, .99, .99, match=re.compile('跳过')):
                    return False
                self.send_key('f', down_time=.1, after_sleep=1.12)
            # 希比娅会先念完剩余次数等台词，等水晶球出现再继续。
            if not self.wait_until(lambda: self._ball() or self._left() is not None, time_out=42):
                return False
        if self._ball() and self.hwnd.is_foreground():
            self.click_relative(.50, .46, after_sleep=2.4)
        return self.hwnd.is_foreground() and self.wait_until(lambda: self._left() is not None, time_out=8)

    def _state(self, previous):
        limit = monotonic()+14
        while monotonic() < limit and self.hwnd.is_foreground():
            remaining = self._left()
            if remaining == 0 or (remaining is None and self._result()):
                return 0, None, '', []
            if remaining is not None:
                cards = read_cards(self.frame)
                if cards and cards != previous:
                    self.sleep(.38)
                    labels = self.ocr(.077, .392, .261, .542, match=CLUE)
                    if len(labels) == 1 and read_cards(self.frame) == cards and self._left() == remaining:
                        label = labels[0].name
                        crystal = any(c.sign == 'crystal' for c in cards.values())
                        if crystal == ('好运牌出现' in label):
                            return remaining, cards, label, available_skills(self.frame)
            self.sleep(.35)

    def _result(self):
        items = self.ocr(.536, .238, .857, .492)
        text = ''.join(b.name for b in items)
        if '占卜结束' in text and '已解读占卜牌' in text:
            return items

    def _finish(self):
        result = self.wait_until(self._result, time_out=8)
        if not result:
            return self._stop('未确认本局结算，请查看占卜画面。')
        count = next((item.name for item in result if item.name.isdigit()), '')
        if count:
            self.info_set('已解读', f'{count} 张')
        clues = self.ocr(.70, .417, .855, .486)
        if len(clues) == 1 and '好运显现' in ''.join(b.name for b in result):
            self.info_set('好运预言', clues[0].name)
        self.info_set('当前步骤', '已完成一局，停在结算页')
        self.log_info('真真占卜已结算。')

    def _play(self, skill, target, remaining, cards):
        if not self.hwnd.is_foreground() or self._left() != remaining or read_cards(self.frame) != cards:
            return False
        if skill:
            if skill not in available_skills(self.frame):
                return False
            y, pattern = SKILLS[skill]
            self.click_relative(.815, y/804, after_sleep=.35)
            self.move_relative(.69, .079)
            if not self.wait_ocr(.29, .067, .72, .142, match=re.compile('占卜牌.*(?:'+pattern+')'), time_out=3):
                return False
        if not self.hwnd.is_foreground():
            return False
        x, y = center(target)
        self.click_relative(x/1430, y/804, after_sleep=.25)
        self.move_relative(.71, .081)
        self.sleep(1.15)
        return True

    def run(self):
        self.info_set('当前步骤', '查看真真占卜')
        if not self.hwnd.is_foreground():
            return self._stop('请把游戏留在前台。')
        if not self._entry():
            return self._stop('请走到希比娅旁，或先打开真真占卜，再点开始。')
        self.move_relative(.71, .081)
        previous = None
        for _ in range(38):
            state = self._state(previous)
            if not state or not state[0]:
                break
            remaining, cards, label, skills = state
            unlocked = '已解锁' in label
            if unlocked:
                self.info_set('好运预言', '已解锁线索')
            move = choose(cards, skills, unlocked)
            if not move:
                return self._stop('没有找到可以一起解读的牌，已停在牌面。')
            skill, target, _ = move
            self.info_set('当前步骤', f'解读占卜牌，剩余 {remaining} 次')
            if not self._play(skill, target, remaining, cards):
                return self._stop('牌面有变化，已暂停解读。')
            previous = cards
        self._finish()
