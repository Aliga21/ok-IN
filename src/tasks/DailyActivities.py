import re  # 匹配实机标签、计数与结算提示。
from pathlib import Path

import cv2  # 区分摆饰底座与已点赞图标的颜色。
import pydirectinput  # PyDirect 前台绝对移动无法转动锁定的游戏镜头。

from src.tasks.GameKeys import WORLD


TITLE = (0.04, 0.011, 0.32, 0.095)  # 左上角页面标题。
REALMS = ["幻境挑战", "Realm Challenges"]  # 奇想日历的幻境入口及总览。
MONSTER_REALM = re.compile(r"[魔座]物试炼幻境|Realm of the Dark", re.I)  # 兼容标题漏读。
HEART_TRIAL = re.compile(r"无畏心[芒茫]试炼|Fearless Heart Trial", re.I)  # 只处理指定魔物试炼。
TRIAL_REMAINING = re.compile(r"(?:今日剩余奖励次数|rewards? remaining)[：:\s]*(\d+)\s*[/／]\s*(\d+)", re.I)  # 解析当日剩余奖励次数。
TRIAL_SPEND = re.compile(r"消耗\s*(\d+)\s*活跃能量.{0,3}领取奖励\s*(\d+)\s*次|spend\s*(\d+)\s*vital energy.*?(\d+)\s*rewards?", re.I)  # 读取确认框实际消耗和次数。
ENERGY = re.compile(r"^\s*(\d{1,3})\s*[/／]\s*350\s*\+?\s*$")
REWARD = re.compile(r"恭喜[获狀]得|Rewards (?:Obtained|Received)", re.I)  # 兼容实机奖励标题的常见 OCR 偏差。
CALENDAR = ["奇想日历", "Whim Calendar"]  # 用于从子页面返回日历。
PEAR_PAL = ["美鸭梨", "Pear-Pal"]  # 识别游戏 ESC 菜单。
MAP = ["地图", "Map"]  # 左上角地图标题。
STAR_SEA = ["星海", "Sea of Stars"]  # 地图右上地区标签。
STAR_HUB = ["无界枢纽", "Unbound Nexus"]  # 星海南侧传送点。
BELL_WARP = ["繁星之滨", "Starlit Shore"]  # 实测在此落地可直接长按摇铃。
BLESSING_REALM = ['祝福闪光幻境', 'Realm of Eureka']


def energy_amount(labels):
    """只有唯一且在范围内的体力值才能用于兑换。"""
    match = ENERGY.fullmatch(labels[0].name) if labels and len(labels) == 1 else None
    return int(match[1]) if match and int(match[1]) <= 350 else None


class DailyActivities:  # 为现有每日灵感任务提供额外玩法。
    def _complete_blessing_once(self, allow_cleanup=True):
        from src.tasks.BlessingTrial import challenge
        return challenge(self, remaining=False, allow_cleanup=allow_cleanup)

    def _retry_blessing_after_cleanup(self, allowed):
        from src.tasks.BlessingRecovery import clear_overflow_once
        if not allowed or not clear_overflow_once(self):
            self.log_warning('祝福闪光容量仍不足或分解未核验，请手动分解后重试。')
            return False
        for _ in range(3):
            if not (self.ocr(0,0,.35,.13, match=re.compile(r'^祝福闪光')) or self.ocr(.65,0,.98,.15, match=re.compile('祝福闪光'))):
                break
            self.send_key('esc', down_time=.12, after_sleep=.8)
        self.sleep(1)
        if not self.wait_ocr(*TITLE, match=BLESSING_REALM, time_out=3) and not self._recover_daily_calendar():
            self.log_warning('分解后未能返回日历，请手动返回。')
            return False
        result = self._complete_blessing_once(allow_cleanup=False)
        if not result:
            self.log_warning('分解后重试仍未成功，请手动分解或检查奖励领取状态。')
        return result

    def _open_blessing_realm(self):
        return self._open_realm(BLESSING_REALM)

    def _open_realm(self, realm, *, area=(.04, .12, .96, .88), delay=.7):
        if not self._open_calendar():
            return False
        self.click_relative(.59, .205, after_sleep=delay)
        return bool(self.wait_ocr(*TITLE, match=REALMS, time_out=6)
                    and self._find_realm_entry(realm, area=area)
                    and self.wait_ocr(*TITLE, match=realm, time_out=6))

    def _find_realm_entry(self, labels, area=(0.06, 0.16, 0.43, 0.86)):
        """先回到列表顶部，再向下逐屏找；不依赖旧的固定行坐标。"""
        for direction in (5, -3):
            for _ in range(8):
                if not self.ocr(*TITLE, match=REALMS + [MONSTER_REALM, '祝福闪光幻境']):
                    return False
                boxes = self.ocr(*area, match=labels)
                if boxes:
                    self.click_box(boxes[0], after_sleep=0.8)
                    return True
                self.scroll_relative(0.25, 0.48, direction)
                self.sleep(0.6)
        self.log_warning(f'上下滚动后仍未找到副本条目：{labels}')
        return False

    def _activity_click(self, area, labels, timeout=4, delay=0.45):  # 共用带 OCR 校验的前台按钮点击。
        buttons = self.wait_ocr(*area, match=labels, time_out=timeout)  # 边等待动画边验证按钮。
        if not buttons:  # 未确认目标时保持当前界面。
            return False  # 由玩法流程报告具体失败。
        x, y = buttons[0].center()
        if not self.hwnd.is_foreground():
            self.log_warning('活动点击时游戏不在前台。')
            return False
        self.move_relative(x / self.width, y / self.height)
        self.sleep(.08)
        if not self.hwnd.is_foreground():
            return False
        import mouse
        mouse.press('left')
        try:
            self.sleep(.2)
        finally:
            mouse.release('left')
        self.sleep(delay)
        return True  # 点击已发送，页面变化由调用方确认。

    def _daily_heart_trial(self):  # 独立于朝夕心愿进度处理无畏心芒试炼。
        if not self._open_realm(MONSTER_REALM, area=(.06, .16, .43, .86)):
            return False
        if not self.ocr(0.51, 0.185, 0.82, 0.28, match=HEART_TRIAL):  # 只在未选中时点左侧试炼条目。
            if not self._find_realm_entry(HEART_TRIAL):
                return False
        if not self.wait_ocr(0.51, 0.185, 0.82, 0.28, match=HEART_TRIAL, time_out=4):  # 校验右侧关卡名。
            return False  # 保留关卡选择界面。
        remaining = self.wait_until(self._trial_remaining, time_out=4)  # 等待读到当日次数。
        if remaining is None:  # 识别失败与零次分开处理。
            return False  # 不能确定可消耗次数。
        if remaining[0]:  # 剩余为零时无需打开确认框。
            self._exchange_heart_trial(remaining[0])  # 最多换取自然体力可覆盖的剩余次数。
        remaining = self.wait_until(self._trial_remaining, time_out=5)  # 从游戏重新读实际剩余次数。
        if remaining is None:  # 防止未完成弹窗时继续向后导航。
            return False  # 当前结果未核验。
        remaining = remaining[0]  # 提取核验过的剩余数值。
        self.info_set("无畏心芒试炼", f"剩余 {remaining}/3" if remaining else "已领完 3/3")  # 记录实际已领取状态。
        if remaining:  # 剩余多于零时提示原因见日志。
            self.log_warning(f"无畏心芒试炼仍剩 {remaining}/3 次奖励。")  # 体力不足或快捷挑战不可用时保留剩余。
        self.send_key("esc", after_sleep=0.55)  # 试炼列表返回幻境总览。
        if not self.wait_ocr(*TITLE, match=REALMS, time_out=4):  # 确认返回层级。
            return False  # 避免多按一次 Esc。
        self.send_key("esc", after_sleep=0.55)  # 幻境总览返回日历。
        return bool(self.wait_ocr(*TITLE, match=CALENDAR, time_out=4))  # 供后续日常复用。

    def _trial_remaining(self):  # 只在关卡页面读取剩余奖励。
        if not self.ocr(*TITLE, match=MONSTER_REALM):  # 避免把其他页面的分数当成试炼次数。
            return None  # 当前页面暂未准备好。
        if self.ocr(0.43, 0.27, 0.56, 0.35, match=["试炼奖励", "Trial Rewards"] + [REWARD]):  # 确认框和结算会覆盖关卡。
            return None  # 等待流程关闭上层弹窗。
        for area in ((0.70, 0.81, 0.87, 0.873), (0.125, 0.29, 0.37, 0.34)):  # 两处都显示同一关卡的剩余次数。
            for box in self.ocr(*area, match=TRIAL_REMAINING):  # 读取匹配的完整行。
                match = TRIAL_REMAINING.search(box.name)  # 用分组提取剩余值与上限。
                if int(match[2]) == 3 and int(match[1]) <= 3:  # 防止 OCR 误认其他关卡的计数。
                    return int(match[1]),  # 非空元组让 0/3 也能通过 wait_until。
        return None  # 未能确定剩余次数。

    def _exchange_heart_trial(self, remaining):  # 批量领取经界面核验的试炼奖励。
        available = energy_amount(self.ocr(.88, .027, .996, .085, match=ENERGY))
        count = min(remaining, (available or 0) // 20)
        if not count:  # 体力不足或无法核验余额时不点击兑换。
            return  # 保留不足的次数供下次运行。
        if not self._activity_click((0.55, 0.885, 0.70, 0.96), ["快速挑战", "Quick Challenge"]):  # 只走已有通关记录的快速挑战。
            return  # 快速挑战未解锁时保留当前关卡。
        dialog = (0.51, 0.61, 0.66, 0.69)  # 注入按钮的对话框区域。
        inject = ["注入活跃能量", "Infuse Vital Energy"]  # 只识别实际兑换按钮。
        if not self.wait_ocr(*dialog, match=inject, time_out=5):  # 验证换取对话框已打开。
            return  # 未确认兑换框时保持界面。
        if count == remaining and count > 1:  # 有足够能量时可直接选择残余次数最大值。
            self.click_relative(1119 / 1920, 514 / 1080, after_sleep=0.45)  # 点击换取次数的最右侧最大值按钮。
        elif count > 1:  # 只够部分次数时使用加号。
            self.click_relative(1060 / 1920, 514 / 1080, after_sleep=0.45)  # 当日上限为三，此处只需由一次加到两次。
        costs = self.wait_ocr(0.39, 0.554, 0.62, 0.606, match=TRIAL_SPEND, time_out=4)  # 读取总消耗和领取次数。
        matches = TRIAL_SPEND.findall(costs[0].name) if costs and len(costs) == 1 else []
        expected = (20 * count, count)  # 只确认已核验的自然体力开销。
        if len(matches) != 1 or tuple(int(value) for value in matches[0] if value) != expected:
            self._activity_click((0.35, 0.61, 0.49, 0.69), ["取消", "Cancel"], timeout=2)  # 关闭已知的兑换框。
            self.log_warning("无畏心芒试炼兑换框的次数或体力消耗未核验。")  # 回到列表后仍可继续其他每日项目。
            return  # 避免开销不符。
        if self._activity_click(dialog, inject) and self.wait_ocr(0.41, 0.19, 0.61, 0.31, match=REWARD, time_out=6):  # 每次运行只确认一次兑换。
            self.send_key("f", down_time=0.12, after_sleep=0.65)  # 关闭奖励结算。
            if self.ocr(0.41, 0.19, 0.61, 0.31, match=REWARD):  # 如果快捷键没有关闭已知结算。
                self.click_relative(0.50, 0.73, after_sleep=0.65)  # 在弹窗空白处点击。

    def _star_map(self):  # 确保正在查看星海地图。
        if not self.wait_ocr(*TITLE, match=MAP, time_out=5):  # 每日卡片的前往按钮应打开地图。
            if not self.ocr(0.77, 0.06, 0.84, 0.117, match=WORLD):
                return False
            self.send_key('m', down_time=0.12, after_sleep=0.8)
            if not self.wait_ocr(*TITLE, match=MAP, time_out=5):
                return False
        region = (0.80, 0.074, 0.97, 0.127)  # 右上地区下拉框。
        if self.ocr(*region, match=STAR_SEA):  # 已处于星海地图。
            return True  # 保留当前地图位置。
        self.click_relative(0.947, 0.103, after_sleep=0.55)  # 打开已确认的地区下拉框。
        if not self._activity_click((0.69, 0.13, 0.89, 0.65), STAR_SEA):  # 切换到星海区域。
            return False  # 当前地区列表没有星海。
        return bool(self.wait_ocr(*region, match=STAR_SEA, time_out=5))  # 确认地区已切换。

    def _use_star_warp(self, place):  # 使用地图当前选中的星海锚点。
        if not self.wait_ocr(0.085, 0.735, 0.43, 0.802, match=place, time_out=2):  # 先核对弹出的锚点名称。
            if not self._recover_star_anchor(place):
                return False
        if not self._activity_click((0.78, 0.89, 0.92, 0.968), ["传送", "Teleport"]):  # 只使用明确的传送按钮。
            return False  # 锚点可能未激活。
        return bool(self.wait_ocr(0.77, 0.06, 0.84, 0.117, match=WORLD, time_out=28, settle_time=0.6))  # 等角色加载到世界。

    def _recover_star_anchor(self, place):
        # 用 M 重开地图，避免错误的锚点弹窗或地图区域残留。
        if not self.ocr(*TITLE, match=MAP):
            return False
        self.send_key('m', down_time=0.12, after_sleep=0.8)
        if not self.wait_ocr(0.77, 0.06, 0.84, 0.117, match=WORLD, time_out=5):
            return False
        self.send_key('m', down_time=0.12, after_sleep=0.8)
        if not self._star_map():
            return False
        template = cv2.imread(str(Path(__file__).resolve().parents[2] / 'assets/images/star-anchor-reference.png'))
        if template is None:
            return False
        # 小图只能确定锚点外形，点击后仍必须核验地点名称。
        for zoom in range(3):
            if not self.ocr(*TITLE, match=MAP):
                return False
            frame = self.frame
            height, width = frame.shape[:2]
            crop = frame[int(height*.15):int(height*.88), int(width*.08):int(width*.90)]
            candidates = []
            for factor in (0.75, 1.0, 1.25, 1.5):
                sample = cv2.resize(template, None, fx=factor*width/1920, fy=factor*height/1080)
                scores = cv2.matchTemplate(crop, sample, cv2.TM_CCOEFF_NORMED)
                for _ in range(12):
                    _, confidence, _, point = cv2.minMaxLoc(scores)
                    if confidence < 0.84:
                        break
                    x, y = point
                    candidates.append(((x+sample.shape[1]/2)/width+.08, (y+sample.shape[0]/2)/height+.15))
                    scores[max(0,y-25):y+26, max(0,x-25):x+26] = 0
            visited = []
            for point in candidates:
                if any(abs(point[0]-p[0]) < .02 and abs(point[1]-p[1]) < .03 for p in visited):
                    continue
                visited.append(point)
                self.click_relative(*point, after_sleep=0.6)
                if self.wait_ocr(0.06, 0.65, 0.48, 0.85, match=place, time_out=2):
                    return True
                if not self.ocr(*TITLE, match=MAP):
                    return False
            if zoom < 2:
                self.click_relative(0.032, 0.962, after_sleep=0.6)
        self.log_warning(f'星海锚点图标已搜索，未核验目的地：{place}')
        return False

    def _star_bell(self):  # 从实机预选的繁星之滨锚点落地并长按召唤。
        if not self._activity_click((0.76, 0.89, 0.89, 0.97), ["立即前往", "Go", "Go Now"]):  # 从选中的摇铃任务前往。
            return False  # 未找到任务前往按钮。
        if not self._star_map():  # 确认目的地地图。
            return False  # 地图打开失败。
        if not self.ocr(0.085, 0.735, 0.43, 0.802, match=BELL_WARP):  # 跨地图切换可能丢掉自动选中的锚点。
            if not self._activity_click((0.10, 0.16, 0.83, 0.83), BELL_WARP, timeout=2):  # 尝试使用地图上显示的锚点名称。
                if not self._recover_star_anchor(BELL_WARP):
                    return False
        if not self._use_star_warp(BELL_WARP):  # 实机落地即可完成召唤。
            return False  # 避免在地图或其他地点误按摇铃。
        self.send_key("x", down_time=4, after_sleep=0.8)  # 使用实测有效的长按时长。
        return True  # 是否加分由每日详情重新核对。

    def _star_place(self):  # 在无界枢纽旁的沙滩放置一个可收回的摆饰。
        if not self._activity_click((0.76, 0.89, 0.89, 0.97), ["立即前往", "Go", "Go Now"]) or not self._star_map():  # 从摆饰卡片打开对应地图。
            return False  # 避免在大地图摆放道具。
        hub = self.ocr(0.18, 0.21, 0.80, 0.94, match=STAR_HUB)  # 找到实机无界枢纽文字。
        if not hub:  # 尝试缩小一档，扩大可见地图范围。
            self.click_relative(0.032, 0.962, after_sleep=0.6)  # 点击地图缩小键。
            hub = self.ocr(0.18, 0.18, 0.80, 0.94, match=STAR_HUB)  # 重读显示范围。
        if not hub:  # 未找到可核实的目的地。
            return False  # 不盲猜锚点位置。
        self.click_box(hub[0], relative_x=-0.98, relative_y=1.72, after_sleep=0.6)  # 锚点在无界枢纽文字的左下方。
        if not self._use_star_warp(STAR_HUB):  # 只传送到已确认的枢纽。
            return False  # 地图未切换。
        if not self._star_camera(-34, 0, 37):  # 实测从枢纽落点向左转至沙滩方向。
            return False  # 游戏失去焦点时停止操作。
        self.send_key("w", down_time=5.7, after_sleep=1.3)  # 等停下脚步后再开预览。
        return self._place_equipped()

    def _place_equipped(self):
        # 长按只会展开快捷栏，点齿轮再选格子会把已装备的物品撤下。
        # 仅使用当前选中、有摆饰手形标志且不限次数的物品。
        if not self._equipped_decoration():
            self.info_set('星海摆饰', '请先在快捷栏选中可重复使用的摆饰')
            return False
        for _ in range(2):
            self.send_key("z", down_time=.03, after_sleep=1.2)
            if self.wait_until(self._decoration_preview, time_out=3):
                return self._place_decoration()
            if self._decoration_blocked() or not self._equipped_decoration():
                break
        self.info_set('星海摆饰', '未进入放置预览，已跳过')
        return False

    def _equipped_decoration(self):
        if not self.hwnd.is_foreground() or not self.ocr(.60, .06, .88, .13, match=WORLD):
            return False
        return self._decoration_icon(self.frame)

    @staticmethod
    def _decoration_icon(frame):
        # 以 1920×1080 界面为基准，同时检查绿色手形角标、∞ 和下方快捷键。
        h, w = frame.shape[:2]
        if (w, h) == (1920, 1080):
            bar = frame[978:1052, 682:759]
        elif w % 20 == 0 and h % 45 == 0:
            # 参考画面的 (672,960) 到 (768,1056) 恰好落在整数像素上，先裁后缩放。
            crop = frame[h*8//9:h*44//45, w*7//20:w*8//20]
            bar = cv2.resize(crop, (96, 96))[18:92, 10:87]
        else:
            bar = cv2.resize(frame, (1920, 1080))[978:1052, 682:759]
        hand = cv2.cvtColor(bar[2:22, 5:24], cv2.COLOR_BGR2HSV)
        pixels = hand.shape[0] * hand.shape[1]
        if (cv2.countNonZero(cv2.inRange(hand, (30, 30, 50), (87, 255, 255))) < .2 * pixels
                or cv2.countNonZero(cv2.inRange(hand, (0, 0, 186), (179, 65, 255))) < .11 * pixels
                or (bar[53:72, 27:49, :3].min(axis=2) > 180).mean() < .45):
            return False
        # 两个环必须有暗色内孔且交叉处发亮，数字或空格不作为无限次。
        badge = cv2.cvtColor(bar[40:51, 54:72], cv2.COLOR_BGR2GRAY)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                patch = badge[3+dy:9+dy, 3+dx:14+dx]
                middle = patch[2:4, 4:7].mean()
                holes = max(patch[2:4, 2:4].mean(), patch[2:4, 7:9].mean())
                edges = [patch[r, c].mean() for r in (0, -1) for c in (slice(1,4), slice(7,10))]
                if middle > 135 and min(edges) > 105 and min(middle, *edges) > holes + 28:
                    return True
        return False

    def _decoration_preview(self):
        return bool(self.ocr(.87, .10, .995, .18, match=re.compile(r"总负载|Total Load", re.I)))

    def _decoration_blocked(self):
        return bool(self.ocr(0, 0, 1, 1, match=re.compile(
            r'完成设置|编辑快捷|撤下|卸下|收回|回收|替换|已放置|确认使用|是否消耗|'
            r'finish setup|unequip|remove|retrieve|recall|replace|already placed|consume', re.I)))

    def _open_decoration_preview(self):
        # 只使用普通道具栏中明确可放置的物品，不打开齿轮、不提交快捷栏修改。
        if self._decoration_blocked():
            return False
        if self._decoration_preview():
            return True
        tab = ['摆饰', 'Decorations', 'Placeable Items']
        if not self.ocr(.81, .018, .95, .10, match=tab):
            if not self.ocr(.8, .01, .98, .11, match=['道具', '工具', 'Items', 'Tools']):
                return False
            if not self._activity_click((.68, .1, .995, .93), tab, timeout=2):
                return False
            if not self.wait_ocr(.81, .018, .95, .10, match=tab, time_out=3):
                return False
        if self._decoration_blocked():
            return False
        # 不按固定格子猜测是否为已装备的道具。
        choices = self.ocr(.70, .11, .97, .95, match=re.compile(r'^(?:放置|摆放|Place)$', re.I))
        if not choices:
            return False
        self.click_box(choices[0], after_sleep=.65)
        return bool(self.wait_until(self._decoration_preview, time_out=4)) and not self._decoration_blocked()

    def _place_decoration(self):
        # 调整预览视角，不移动或收回已摆放的物品。
        for dx, dy, count in [(0, 0, 0), (0, 25, 12), (-24, 0, 8), (24, 0, 16)]:
            if not self._decoration_preview() or self._decoration_blocked():
                return False
            if not self._star_camera(dx, dy, count):
                return False
            if not self.wait_until(self._green_base, time_out=1.5, settle_time=.35):
                continue
            self.next_frame()
            if not self._decoration_preview() or self._decoration_blocked():
                return False
            if not self._green_base() or not self.hwnd.is_foreground():
                continue
            try:
                self.mouse_down()
                self.sleep(.14)
            finally:
                self.mouse_up()
            # 只尝试一次。负载满、替换、收回等提示一律不确认。
            self.sleep(.5)
            if self._decoration_blocked():
                self.info_set('星海摆饰', '未确认放置，已停止操作')
                return False
            if not self._decoration_preview() and self.wait_ocr(.60, .06, .88, .13, match=WORLD, time_out=4):
                return True
            break
        if self._decoration_preview() and not self._decoration_blocked():
            self.send_key('esc', after_sleep=.6)
        self.info_set('星海摆饰', '没有找到合适的空地，已跳过')
        return False

    def _star_camera(self, dx, dy, repeats):  # 在前台世界中以相对位移转镜头。
        for _ in range(repeats):  # 分帧移动，避免游戏丢失大幅鼠标输入。
            if not self.hwnd.is_foreground():  # 保证输入始终落在游戏前台。
                return False  # 不向其他窗口移动鼠标。
            pydirectinput.moveRel(dx, dy, relative=True, _pause=False)  # 发送游戏可接收的相对位移。
            self.sleep(0.035)  # 允许游戏消费移动事件，并响应任务停止。
        return True  # 镜头输入已发送。

    def _green_base(self):  # 用放置模式中央底座的绿色确认落点有效。
        frame = self.frame  # 取当前有效截图。
        height, width = frame.shape[:2]  # 使用游戏客户区比例裁剪。
        patch = frame[int(height * 0.48):int(height * 0.84), int(width * 0.37):int(width * 0.63)]
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)  # 过滤沙地与蓝色摆件。
        red = cv2.inRange(hsv, (0, 65, 65), (10, 255, 255)) | cv2.inRange(hsv, (170, 65, 65), (179, 255, 255))
        if cv2.countNonZero(red) / red.size >= .008:
            return False
        mask = cv2.inRange(hsv, (36, 22, 65), (99, 255, 255))
        # 沙滩上的有效底座是半透明的浅绿色。要求中央出现连续的底座，避开旁边的海水。
        if cv2.countNonZero(mask) / mask.size < .035:
            return False
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5)))
        for x, y, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:]:
            if (x < mask.shape[1] * .5 < x + w and y + h > mask.shape[0] * .55
                    and w > mask.shape[1] * .15 and area > mask.size * .03):
                return True
        return False

    def _star_like(self):  # 仅在用户开启自动点赞时尝试一个未点赞作品。
        if not self._leave_daily_pages():  # 先退回世界以打开美鸭梨。
            return False  # 未核验导航层级。
        self.send_key("esc", after_sleep=0.65)  # 打开游戏菜单。
        if not self.wait_ocr(*TITLE, match=PEAR_PAL, time_out=4):  # 确认当前是美鸭梨。
            return False  # 避免在其他页面点击。
        gallery = ["星绘图册", "Lookbook"]  # 匹配 Esc 菜单与图册标题。
        if not self._activity_click((0.34, 0.22, 0.44, 0.34), gallery):  # 打开星绘图册。
            return False  # 找不到图册入口。
        if not self.wait_ocr(*TITLE, match=gallery, time_out=5):  # 核验图册已打开。
            return False  # 保留当前界面。
        self.sleep(1.2)
        liked = False  # 默认未发送点赞。
        for x in (0.255, 0.46, 0.67, 0.88):  # 依次查看首页上排作品。
            if not self.wait_until(lambda: self._lookbook_ready(x), time_out=6, settle_time=.35):
                break
            self.click_relative(x, 0.342, after_sleep=1.1)
            if not self.wait_ocr(*TITLE, match=["详情界面", "Details"], time_out=3):  # 详情页才允许查看点赞按钮。
                break  # 版式异常时停止试探。
            if not self._already_liked() and self._like_button_ready():
                self.click_relative(1330 / 1920, 738 / 1080, after_sleep=0.75)  # 点击一次拇指按钮。
                liked = bool(self.wait_until(self._already_liked, time_out=3))  # 核对红色状态已经更新。
                self.info_set('星绘图册', '已点赞一次' if liked else '已尝试一次，请检查任务进度')
                self.send_key("esc", after_sleep=0.55)  # 返回图册。
                break  # 每次运行最多发送一次点赞。
            self.send_key("esc", after_sleep=0.5)  # 已点赞作品不点击。
        if not self.ocr(*TITLE, match=gallery):  # 核对返回的实际页面。
            return False  # 不在未知界面多按 Esc。
        self.send_key("esc", after_sleep=.95)
        if self.wait_ocr(*TITLE, match=PEAR_PAL, time_out=2):
            self.send_key("esc", after_sleep=0.55)  # 返回世界。
        return liked  # 是否加分由每日详情再次核对。

    def _lookbook_ready(self, x):
        if not self.ocr(*TITLE, match=['星绘图册', 'Lookbook']):
            return False
        frame = self.frame
        h, w = frame.shape[:2]
        card = frame[int(h*.28):int(h*.68), int(w*(x-.075)):int(w*(x+.075))]
        return cv2.cvtColor(card, cv2.COLOR_BGR2GRAY).std() > 14

    def _like_button_ready(self):
        h, w = self.frame.shape[:2]
        icon = self.frame[int(h*.664):int(h*.702), int(w*.683):int(w*.703)]
        gold = cv2.inRange(cv2.cvtColor(icon, cv2.COLOR_BGR2HSV), (8, 35, 80), (38, 255, 255))
        return cv2.countNonZero(gold) / gold.size > .08

    def _already_liked(self):  # 识别详情里拇指图标状态。
        frame = self.frame  # 使用当前画面而非旧的截图。
        height, width = frame.shape[:2]  # 将固定按钮坐标换算到实际大小。
        icon = frame[int(height * 0.664):int(height * 0.702), int(width * 0.683):int(width * 0.703)]  # 裁剪按钮图案内部。
        hsv = cv2.cvtColor(icon, cv2.COLOR_BGR2HSV)  # 区分未点赞的金色和已点赞的粉红。
        red = cv2.inRange(hsv, (0, 82, 128), (10, 255, 255)) | cv2.inRange(hsv, (167, 82, 128), (179, 255, 255))  # 红色跨越 HSV 色相起点。
        return cv2.countNonZero(red) / red.size > 0.075  # 过滤按钮边缘的少量红色。
