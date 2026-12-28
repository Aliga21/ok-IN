"""和当地居民切磋一局「炼金」大师牌。"""
import re
from time import monotonic

from src.tasks.AlchemyCards import (
    BREWS, RAW, active, board, choose, confirmation, free_material, inventory, materials, recipes,
)
from src.tasks.GameKeys import world_menu_available
from src.tasks.ActivityHall import close_reward, reward_visible
from src.tasks.MyBaseTask import MyBaseTask


TABLE = re.compile(r'炼金.{0,3}大师牌')
LOCAL = re.compile(r'^(?:F\s*)?和当地居民切磋$')
MENU = (.56, .40, .99, .85)
OUR_TURN = re.compile('我方炼制')
END = re.compile('结束炼制')
ROUND = re.compile(r'第?\s*(\d{1,2})\s*[/／]\s*10\s*回合')
RESULT = re.compile('胜利|失败|平局|落败|惜败|战败')
REFRESH = re.compile(r'刷新秘剂\s*[×xX*]\s*1$')


class AlchemyTask(MyBaseTask):
    version_group = '3.0 版本任务'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = 'Alchemy Cards'
        self.description = '在牌桌旁出现“炼金”大师牌时开始。自动和当地居民切磋一局，结算后离开。'

    def _stop(self, message):
        self.info_set('当前步骤', '未完成')
        self.info_set('提示', message)
        self.log_warning(message)

    def _table(self):
        return self.ocr(.43, .46, .87, .77, match=TABLE)

    def _resident(self):
        return self.ocr(*MENU, match=LOCAL)

    def _round(self):
        texts = self.ocr(0, .012, .223, .105, match=ROUND)
        if texts:
            n = int(ROUND.search(texts[0].name)[1])
            if 1 <= n <= 10:
                return n

    def _entry(self):
        if self._round():
            return True
        choices = self._resident()
        if not choices and self._table() and world_menu_available(self):
            self.send_key('f', down_time=.12, after_sleep=.95)
            choices = self.wait_ocr(*MENU, match=LOCAL, time_out=4)
        if len(choices or []) != 1 or not self.hwnd.is_foreground():
            return False
        self.click_box(choices[0], after_sleep=1.25)
        return bool(self.wait_until(self._round, time_out=28))

    def _ours(self):
        return active(board(self.frame)) and self.ocr(.38, .83, .64, .899, match=OUR_TURN)

    def _outcome(self):
        banner = self.ocr(.355, .19, .645, .36, match=RESULT)
        if len(banner) == 1 and self.ocr(.29, .35, .71, .49, match=re.compile('炼金造诣|累计获得原料')):
            return RESULT.search(banner[0].name)[0]

    def _wait_turn(self, previous):
        # 对方可能还有一次完整的行动机会，不能用一方达到目标来替代结算。
        end = monotonic()+95
        while monotonic() < end and self.hwnd.is_foreground():
            n = self._round()
            if n and n != previous and self._ours():
                return n
            if not n:
                result = self._outcome()
                if result:
                    return result
                if reward_visible(self) and not close_reward(self):
                    return None
            self.sleep(.64)

    def _leave(self):
        # 结算页和奖励有两种先后顺序，均需确认已离开。
        self.sleep(.6)
        leave = self.wait_ocr(.27, .7, .51, .88, match=['离开'], time_out=4)
        if len(leave or []) != 1 or not self.hwnd.is_foreground() or not self._outcome():
            return False
        self.click_box(leave[0], after_sleep=1.52)
        if not self.wait_until(lambda: reward_visible(self) or self._table() or world_menu_available(self),
                               time_out=10, settle_time=.54):
            return False
        if reward_visible(self) and not close_reward(self):
            return False
        return bool(self.wait_until(lambda: self._table() or world_menu_available(self), time_out=8))

    def _act(self, move, before):
        kind, index = move
        x, y = (RAW if kind == 'raw' else BREWS)[index]
        if not self.hwnd.is_foreground() or not self._ours():
            return False
        self.click_relative(x/1430, y/804, after_sleep=.47)
        if not self.wait_until(lambda: confirmation(board(self.frame), move), time_out=2):
            return False
        if not self.hwnd.is_foreground() or not self._ours():
            return False
        self.send_key('space', down_time=.10, after_sleep=1.72 if kind == 'raw' else 2.48)
        return bool(self.wait_until(lambda: inventory(board(self.frame)) not in (None, before)
                                    or not active(board(self.frame)), time_out=5))

    def _replace(self, slot):
        if not self._ours() or not self.hwnd.is_foreground():
            return False
        self.click_relative(.912, .207, after_sleep=.59)
        if not self.wait_ocr(.23, .16, .76, .31, match=re.compile('要刷新的秘剂|刷新.*秘剂牌'), time_out=2):
            return False
        if not self.hwnd.is_foreground() or not self._ours():
            return False
        x, y = BREWS[slot]
        self.click_relative(x/1430, y/804, after_sleep=1.46)
        return not self.ocr(.84, .07, .99, .36, match=re.compile('取消刷新'))

    def _turn(self, n):
        self.info_set('当前步骤', f'第 {n} 回合 · 炼制药剂')
        end = monotonic()+149
        idle = 0
        refreshed = False
        for _ in range(32):
            if not self.hwnd.is_foreground():
                return False
            if not self.wait_until(self._ours, time_out=5):
                return not self._round() or self._round() != n
            image = board(self.frame)
            stock = inventory(image)
            cards = recipes(image)
            if stock is None:
                self.sleep(.38)
                continue
            move = choose(stock, materials(image), cards, free_material(image))
            if not move or monotonic() > end:
                idle += 1
                if idle < 3:
                    self.sleep(.53)
                    continue
                if (not refreshed and cards and sum(stock[1:])+stock[0]//3 >= 2
                        and monotonic()+8 < end and self.ocr(.854, .296, .98, .37, match=REFRESH)):
                    # 每回合一次免费刷新，仅换掉当前无法制作、原料缺口最大的牌。
                    refreshed = True
                    slot = max(cards, key=lambda b: sum(max(0, c-v) for c, v in zip(b.cost, stock[1:]))).slot
                    if not self._replace(slot):
                        return False
                    idle = 0
                    continue
                # 没有可炼制的牌，只点我方回合的“结束炼制”。
                button = self.ocr(.854, .46, .997, .579, match=END)
                if len(button) != 1 or not self._ours() or not self.hwnd.is_foreground():
                    return False
                self.click_box(button[0], after_sleep=.92)
                return True
            idle = 0
            if not self._act(move, stock):
                return False
        return False

    def run(self):
        self.info_set('当前步骤', '寻找大师牌桌')
        if not self.hwnd.is_foreground() or not self._entry():
            self._stop('请走到“炼金”大师牌桌旁，再点开始。')
            return
        previous = 0
        for _ in range(11):
            self.info_set('当前步骤', '等待我方行动或结算')
            current = self._wait_turn(previous)
            if isinstance(current, str):
                self.info_set('本局结果', current)
                if not self._leave():
                    self.info_set('当前步骤', '对局已结束，请检查结算画面')
                    self.log_warning('对局已结束，未确认回到游戏主画面。')
                    return
                self.info_set('当前步骤', '已完成一局，已回到牌桌旁')
                self.log_info(f'已完成一局大师牌，结果为{current}。')
                return
            if not current or not self._turn(current):
                self._stop('没有确认到下一步，请检查牌桌画面。')
                return
            previous = current
        self._stop('未能确认本局结果。')
