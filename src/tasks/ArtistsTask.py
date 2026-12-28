"""3.0 活动「艺术家们，请作答！」各卷共用的入口、选卷和结算。"""
import re

import cv2

from src.tasks.ArtistNumbers import fill_numbers
from src.tasks.ArtistPhotos import restore_photo
from src.tasks.ArtistLinks import match_tiles
from src.tasks.ArtistColors import sort_colors
from src.tasks.ArtistQuiz import answer_quiz
from src.tasks.ActivityHall import HALL, TITLE, close_reward, in_hall, leave_hall, open_event, reward_visible
from src.tasks.GameKeys import world_menu_available
from src.tasks.MyBaseTask import MyBaseTask


NUMBERS = '令万象归位'
QUIZ = '听世界发问'
PHOTO = '替光影还真'
LINKS = '让灵感相逢'
COLORS = '识万色流变'
SOLVERS = {COLORS: sort_colors, PHOTO: restore_photo, NUMBERS: fill_numbers, QUIZ: answer_quiz, LINKS: match_tiles}
ALL = '全部玩法'
PENDING = '只做未完成'
PAPER = 'Art Exam'
VOLUME = 'Art Volume'
CHAPTERS = tuple(f'第{i}卷' for i in '一二三四五六')
EVENT = re.compile(r'艺术家们.{0,3}请作答')
WAIT = (.24, .12, .83, .28)
REPLAY = re.compile(r'^(?:重新|开始|进行|前往|参加|继续|立即)?考核$')
PAPER_TITLES = {paper: re.compile(paper.replace('万', '[万方]')) for paper in SOLVERS}


def chapter_complete(frame, index):
    height, width = frame.shape[:2]
    y = .244 + .0965*index
    icon = frame[round(height*(y-.020)):round(height*(y+.020)),
                 round(width*.076):round(width*.110)]
    if not icon.size:
        return False
    green = cv2.inRange(cv2.cvtColor(icon, cv2.COLOR_BGR2HSV), (30, 65, 45), (85, 255, 240))
    return (green > 0).mean() > .12


class ArtistsTask(MyBaseTask):
    version_group = '3.0 版本任务'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Artists Exam'
        self.description = '在能控制暖暖的游戏主画面点开始，自动进入活动并完成考核。已在活动页也能启动。'
        self.default_config.update({PAPER: ALL, VOLUME: PENDING})
        self.config_type[PAPER] = {
            'type': 'drop_down', 'options': [ALL, *SOLVERS],
            'sub_configs': {ALL: [], **{name: [VOLUME] for name in SOLVERS}},
        }
        self.config_type[VOLUME] = {'type': 'drop_down', 'options': [PENDING, *CHAPTERS]}
        self.config_description[PAPER] = '全部玩法只补未完成的卷。选择一种玩法可以指定卷数。'
        self.config_description[VOLUME] = '指定一卷时，即使已通过也会重做。'

    def run(self):
        name = self.config.get(PAPER, ALL)
        volume = PENDING if name == ALL else self.config.get(VOLUME, PENDING)
        if name not in (ALL, *SOLVERS) or volume not in (PENDING, *CHAPTERS):
            self._stop('请重新选择玩法和卷数。')
            return
        self.info_set('当前步骤', '检查活动')
        from_world = not in_hall(self) and world_menu_available(self)
        papers = list(SOLVERS) if name == ALL else [name]
        passed = skipped = 0
        for number, paper in enumerate(papers):
            if not self._open_paper(paper):
                self._stop(f'未找到「{paper}」。请从游戏世界或活动大厅开始，确认活动已开放。')
                return
            self.sleep(.65)
            for index, title in enumerate(CHAPTERS):
                if volume != PENDING and volume != title:
                    continue
                if not self._picker(paper):
                    self._stop('未能返回选卷页面。')
                    return
                if volume == PENDING and chapter_complete(self.frame, index):
                    skipped += 1
                    continue
                self.info_set('当前步骤', f'{paper} · {title}')
                self.click_relative(.127, .244 + .0965*index, after_sleep=.65)
                if not self.wait_until(lambda: self._selected(paper, index), time_out=2):
                    self._stop('这一卷尚未开放或无法确认，请检查选卷页面。')
                    return
                start = self.ocr(.55, .72, .86, .88, match=REPLAY)
                if len(start) != 1:
                    self._stop('未确认考核按钮，请检查这一卷是否开放。')
                    return
                if volume == PENDING and ('重新' in start[0].name and chapter_complete(self.frame, index)):
                    skipped += 1
                    continue
                self.click_box(start[0], after_sleep=1.25)
                if not self._solve(paper):
                    self._stop(f'{paper} · {title} 未完成，已保留当前画面。')
                    return
                if not self._return_from_result(paper) or not chapter_complete(self.frame, index):
                    self._stop(f'{paper} · {title} 的通过标记还未确认。')
                    return
                passed += 1
                self.info_set('本次通过', f'{passed} 卷')
            if number < len(papers)-1:
                self.send_key('esc', down_time=.1, after_sleep=.9)
                if not self.wait_ocr(*TITLE, match=HALL, time_out=5):
                    self._stop('未能返回活动大厅。')
                    return
        self.info_set('已跳过', f'之前已通过 {skipped} 卷')
        if from_world and self._picker(papers[-1]):
            self.send_key('esc', down_time=.1, after_sleep=1)
            if not leave_hall(self):
                self.log_warning('考核已核对，未确认回到游戏主画面。')
        message = f'已完成 {passed} 卷' if passed else '所选考核已全部通过，无需重做'
        self.info_set('当前步骤', message)
        self.log_info(message)

    def _stop(self, message):
        self.info_set('当前步骤', '未完成')
        self.info_set('提示', message)
        self.log_warning(message)

    def _picker(self, paper):
        title = PAPER_TITLES[paper]
        return bool((self.ocr(*TITLE, match=title) or self.ocr(.18, .54, .52, .66, match=title))
                    and self.ocr(.56, .15, .87, .57, match=re.compile('考核成绩|考核奖励')))

    def _selected(self, paper, index):
        if not self._picker(paper):
            return False
        # 第一卷和第二卷的横笔经常与书页装饰合在一起，使用选中页签交叉核对。
        h, w = self.frame.shape[:2]
        y = .244 + index*.0965
        strip = self.frame[round((y-.032)*h):round((y+.032)*h), round(.086*w):round(.157*w)]
        gold = cv2.inRange(cv2.cvtColor(strip, cv2.COLOR_BGR2HSV), (10, 48, 148), (40, 255, 255))
        return (gold > 0).mean() > .32

    def _open_paper(self, paper):
        if self._picker(paper):
            return True
        if not in_hall(self) and any(self._picker(key) for key in SOLVERS if key != paper):
            self.send_key('esc', down_time=.1, after_sleep=.85)
        if not open_event(self, '流年金颂', EVENT, lambda: self.ocr(*WAIT, match=EVENT)):
            return False
        # 活动一屏只显示三本，滚轮每次只换一本。
        for _ in range(5):
            if not self.ocr(*WAIT, match=EVENT):
                return False
            books = [(b, b.name.strip()) for b in self.ocr(.16, .31, .985, .435)]
            visible = [(b, key) for b, label in books for key, pattern in PAPER_TITLES.items()
                       if pattern.search(label)]
            target = [b for b, key in visible if key == paper]
            if len(target) == 1:
                self.click_box(target[0], after_sleep=1.1)
                return bool(self.wait_until(lambda: self._picker(paper), time_out=5))
            if not visible:
                return False
            forward = list(SOLVERS).index(paper) > min(list(SOLVERS).index(key) for _, key in visible)
            self.scroll_relative(.66, .52, -6 if forward else 6)
            self.sleep(.86)
        return False

    def _solve(self, paper):
        if not SOLVERS[paper](self):
            return False
        if paper == NUMBERS:
            submit = self.wait_ocr(.73, .75, .99, .95, match=['提交考核'], time_out=4)
            if len(submit or []) != 1:
                return False
            self.click_box(submit[0], after_sleep=.9)
        return self._wait_result(lambda: self.ocr(.23, .14, .79, .32, match=PAPER_TITLES[paper]), 10)

    def _wait_result(self, ready, seconds):
        if not self.wait_until(lambda: reward_visible(self) or ready(), time_out=seconds, settle_time=.35):
            return False
        if reward_visible(self) and not close_reward(self):
            return False
        return bool(self.wait_until(ready, time_out=4, settle_time=.36))

    def _return_from_result(self, paper):
        if not self.ocr(.23, .14, .79, .32, match=PAPER_TITLES[paper]):
            return False
        # 按钮由下向上滑入，直接点击最初读到的位置会落在空白处。
        self.sleep(1.35)
        for _ in range(2):
            if not self.ocr(.23, .14, .79, .32, match=PAPER_TITLES[paper]):
                return False
            leave = self.wait_ocr(.12, .78, .65, .94, match=['退出'], time_out=4)
            if len(leave or []) != 1:
                return False
            self.click_box(leave[0], after_sleep=1.05)
            if self._wait_result(lambda: self._picker(paper), 4):
                return True
        return False
