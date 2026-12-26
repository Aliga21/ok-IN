"""祝福闪光。只有本轮核验过的同名同部位副本才允许处理。"""
import json
import re
import time
from pathlib import Path
from dataclasses import dataclass

import cv2 as cv
import numpy as np
import win32gui
from src.tasks.MyBaseTask import MyBaseTask

PARTS = ("头部", "手部", "脚部")
# 仅供缺色清单显示，不能作为强化、齐全或分解的判据。
LABELS = ("红色", "黄色", "绿色", "蓝色", "紫色", "粉色")
SLOTS = tuple(f"第{i}格" for i in range(1,5))


def translate(message):
    """把任务文案交给界面语言；中文界面返回原文。"""
    from ok import og
    app = getattr(og, "app", None)
    return app.tr(message) if app is not None else message


class Pause(Exception):
    def __str__(self):
        # 异常消息会进入界面日志，按当前界面语言输出。
        return translate(super().__str__())


class Unclear(Pause):
    """允许等待新画面再读。不能用于重放输入。"""


class ListChanged(Pause):
    """仅在仍处于同部位的列表页时，允许丢弃旧位置重新扫描。"""


class InsufficientMaterials(Pause):
    pass


class FocusLost(Exception):
    """先退出当前动作（尤其是拖动），再在安全位置等待。"""

    def __init__(self, point=None):
        self.point = point


class ClickBlocked(FocusLost):
    """仅由输入交给框架前的窗口检查抛出，鼠标尚未按下。"""


def require(ok, message, error=Pause):
    if not ok:
        raise error(message)


@dataclass(frozen=True)
class Item:
    name: str
    part: str
    level: int
    color: str
    locked: bool
    stars: int = 5

    @property
    def key(self):
        return self.name + "·" + self.part

    def eligible(self):
        require(self.part in PARTS and re.fullmatch("[一-鿿]{2,12}", self.name)
                and self.level == 0 and self.stars == 5 and self.locked is False
                and self.color != "彩色" and (self.color == "未识别" or re.fullmatch("[一-鿿]{1,4}色",self.color)), "非普通色未锁定五星零级，已保护")


def plan(item, colors):
    item.eligible()
    require(len(colors) == 5 and list(colors)[-1] == "彩色"
            and all(type(v) is bool for v in colors.values())
            and all(k in (*LABELS,"白色") or k == SLOTS[i]
                    for i,k in enumerate(list(colors)[:4])), "五格勾选记录不完整")
    if not all(list(colors.values())[:4]):
        return "强化"
    return "分解" if colors["彩色"] else "只缺彩色"


def protect(before, color):
    require(color in before and type(before[color]) is bool, "结果颜色与强化前五格不符，请手动核验")
    return color == "彩色" or not before[color]


class Ledger:
    def __init__(self, folder):
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "闪光记录.json"
        self.data = json.loads(self.path.read_text(encoding="utf8")) if self.path.exists() else {
            "记录": {}, "待核验": None}
        require(isinstance(self.data,dict) and set(self.data)=={"记录","待核验"}
                and isinstance(self.data["记录"],dict), "记录结构异常")
        self.rows = self.data["记录"]
        for key, colors in self.rows.items():
            require(isinstance(colors,dict) and len(colors)==5,"历史五色不完整")
            name, part = key.split("·")
            plan(Item(name, part, 0, "未识别", False), colors)

    def save(self):
        tmp = self.path.with_suffix(".tmp")
        payload = json.dumps(self.data, ensure_ascii=False, indent=2)
        # Windows 上临时文件和目标文件都可能短时被占用。只重试落盘。
        for attempt in range(6):
            try:
                tmp.write_text(payload, encoding="utf8")
                tmp.replace(self.path)
                return
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(.1 * (attempt+1))

    def update(self, item, colors, *, completed=None):
        action = plan(item, colors)
        old = self.rows.get(item.key)
        if completed is not None:
            require(completed == self.data["待核验"] and completed.startswith(item.key+" "),
                    "待核验目标已变化，停止保存")
        if old is not None:
            if completed is None and list(old.items()) == list(colors.items()):
                return action
            require(all(not had or now for had,now in zip(old.values(),colors.values())),
                    item.key + " 与历史勾选记录冲突")
        self.rows[item.key] = colors.copy()
        # 新色与解除待核验标记一次提交，包含重复色没有新增勾选的情况。
        if completed is not None:
            self.data["待核验"] = None
        try:
            self.save()
        except OSError:
            if old is None:
                del self.rows[item.key]
            else:
                self.rows[item.key] = old
            if completed is not None:
                self.data["待核验"] = completed
            raise
        return action

    def pending(self, text):
        require(not text or not self.data["待核验"], "上次操作尚未核验")
        previous = self.data["待核验"]
        self.data["待核验"] = text
        try:
            self.save()
        except OSError:
            self.data["待核验"] = previous
            raise

    def report(self):
        lines = ["已核验过的闪光（包含历史记录，未扫描不代表已齐）"]
        for key, colors in sorted(self.rows.items()):
            missing = "、".join(k for k, v in colors.items() if not v)
            lines.append(key + (" 缺" + missing if missing else " 五色已齐，不再强化"))
        if self.data["待核验"]:
            lines.append("待核验 " + self.data["待核验"])
        text = "\n".join(lines)
        self.path.with_name("缺色清单.txt").write_text(text, encoding="utf8")
        return text


with np.load(Path(__file__).resolve().parents[2] / "assets/flash.npz") as archive:
    T = dict(archive)
with np.load(Path(__file__).resolve().parents[2] / "assets/flash_split.npz") as archive:
    T.update(archive)
for variant in ("selected_stars", "selected_top", "selected_zero", "rainbow_max", "rainbow_label", "rainbow_done"):
    T[variant] = cv.imread(str(Path(__file__).resolve().parents[2] /
                               f"assets/flash_{variant}.png"), cv.IMREAD_GRAYSCALE)
T["selected_first_star"] = T["selected_stars"][:, :16]
T["target10"] = T["ready"][:,170:232]
RESULT_BADGES = [(color,cv.imread(str(Path(__file__).resolve().parents[2] /
                                      f"assets/flash_{name}_result.png")))
                 for color,name in (("彩色","rainbow"),("黄色","yellow"),("黄色","new_yellow"))]


class Screen:
    def __init__(self, frame):
        require(frame is not None, "没有游戏画面", Unclear)
        h, w = frame.shape[:2]
        require(abs(w/h - 16/9) < .025 and h >= 720, "请使用至少 720p 的 16:9 游戏窗口")
        self.frame = frame
        self.image = cv.resize(frame[:, :, :3], (1917, 1080))
        self.gray = cv.cvtColor(self.image, cv.COLOR_BGR2GRAY)

    def score(self, key, x, y, margin=8):
        t = T[key]
        h, w = t.shape
        crop = self.gray[y-margin:y+h+margin, x-margin:x+w+margin]
        return float(cv.matchTemplate(crop, t, cv.TM_CCOEFF_NORMED).max())

    def page(self):
        found = [k for k, x, y in (("list",1410,54), ("upgrade",112,31), ("split",111,30))
                 if self.score(k,x,y) > .8]
        # 标题叠在动态背景上。用五星横幅和零级空槽或完整的升级预览交叉核对。
        if (not found and self.score("upgrade",112,31) > .74
                and self.score("five",1722,97) > .90
                and self.gray[86:150,1245:1690].mean() > 120):
            if not self.loaded_stone() and not self.rainbow_max():
                self.empty_preview()
            return "upgrade"
        require(len(found) == 1, "请检查页面或弹窗", Unclear)
        return found[0]

    def rainbow_max(self):
        return (self.score("rainbow_max",1420,185) > .9
                and self.score("rainbow_label",1498,275) > .9
                and self.score("rainbow_done",1662,965) > .85)

    def locked(self):
        a, b = self.score("opened",310,990), self.score("closed",311,991)
        blue, green, red = np.median(self.image[992:1034,309:320],axis=(0,1))
        gold = red > 185 and green > 145 and red-blue > 35
        require(max(a,b) > .88 and abs(a-b) > .05 and gold == (b > a), "圆锁状态不明确", Unclear)
        return b > a

    def colors(self):
        require(self.gray[86:150,1245:1690].mean()>120 and self.gray[600:650,1450:1640].mean()>156,
                "预览变暗或窗口被遮挡", Unclear)
        require(self.page() == "upgrade" and self.score("preview",175,986) > .78
                and self.score("five",1722,97) > .76, "五星满级预览不明确", Unclear)
        checks = []
        for i in range(5):
            # 金色选中框会改变勾选徽章周围的背景。
            score = max(self.score(key,81,650+69*i) for key in ("tick","tick_gold"))
            # 衣摆和特效会穿过徽章边缘，复核内部的勾形，不能仅靠背景判齐。
            if .60 <= score <= .82:
                y = 650 + 69*i
                core = cv.matchTemplate(self.gray[y-2:y+28,79:109],
                                        T["tick"][4:-4,4:-4],cv.TM_CCOEFF_NORMED).max()
                if core > .90:
                    checks.append(True)
                    continue
            require(score > .82 or score < .6, translate("第{slot}格勾选状态不明确（{score}）").format(
                slot=i+1, score=f"{score:.2f}"), Unclear)
            checks.append(score > .82)

        # 第五格始终是彩色。普通颜色只作显示，识别不准也不影响勾选。
        labels = [self.ordinary_label(i) for i in range(4)]
        return {(label if label and labels.count(label)==1 else SLOTS[i]):checks[i]
                for i,label in enumerate(labels)} | {"彩色":checks[4]}

    def ordinary_label(self, index):
        y = 649 + 69*index
        patch = cv.cvtColor(self.image[y-9:y+10,67:86],cv.COLOR_BGR2HSV)
        hue,sat,val = np.median(patch.reshape(-1,3),axis=0)
        if sat < 12 and val > 215:
            return "白色"
        if sat <= 30 or val <= 150:
            return None
        distances = [min(abs(hue-x),180-abs(hue-x)) for x in (1,15,62,96,128,171)]
        if min(distances)<9 and sorted(distances)[1]-min(distances)>3:
            return LABELS[int(np.argmin(distances))]
        return None

    def cards(self, split=False, ten=False):
        # 用等级字样定位整张卡，允许列表停在任意滚动位置。
        origin, end = (30,1180) if split else (1390,1885)
        scores = cv.matchTemplate(self.gray[100:942,origin:end], T["ten" if ten else "zero"], 5)
        cutoff = .79 if ten or split else .68
        ys, xs = np.where((scores > cutoff) & (scores == cv.dilate(scores, np.ones((9,9),np.uint8))))
        result = []
        for x,y in zip(xs.tolist(),ys.tolist()):
            confidence = scores[y,x]
            x,y = origin+x-7, 100+y-116
            if y < 98 or y+151 > 942 or x < origin or x+140 > end:
                continue
            if confidence <= .79:
                # 高亮的卡片图案可能穿过等级字样。去掉暗背景后同时复核整行与数字 0。
                if not self.selected((x,y)):
                    continue
                label = cv.subtract(self.gray[y+116:y+139,x+7:x+66],225)
                zero = cv.subtract(T["zero"],225)
                if (cv.matchTemplate(label,zero,5).item() < .82
                        or cv.matchTemplate(label[:,46:],zero[:,46:],5).item() < .84):
                    bright = cv.subtract(T["selected_zero"],225)
                    if (cv.matchTemplate(label,bright,5).item() < .88
                            or cv.matchTemplate(label[:,46:],bright[:,46:],5).item() < .9):
                        continue
            b,g,r = np.median(self.image[y+141:y+145,x+10:x+128],axis=(0,1))
            if r-b < 32 or r-g < 40:
                continue
            if self.score("stars",x+58,y+2,5) < .68:
                if split or not self.selected((x,y)):
                    continue
                # 图案可能遮住星排中间。四星卡缺最左一星，须单独核实。
                stars = self.score("selected_stars",x+58,y+2,5)
                if y < 180 and self.score("selected_first_star",x+58,y+2,5) > .76:
                    stars = max(stars,self.score("selected_top",x+58,y+2,5))
                if stars <= .82 and not (stars > .74 and self.score("selected_first_star",x+58,y+2,5) > .86):
                    continue
            if not ten and self.score("lock",x+106,y+103) > .73:
                continue
            result.append((x,y))
        return result

    def selected(self, pos):
        x,y = pos
        b,g,r = np.median(self.image[y+28:y+99,x+5:x+15],axis=(0,1))
        return bool(r > 186 and g > 145 and r-b > 25)

    def empty_preview(self):
        require(self.score("empty",1250,690) > .9 and self.score("base",1424,185) > .86
                and self.score("plus",1290,838) > .8, "请先清空升级材料并确认零级", Unclear)

    def reaches_ten(self):
        # 整行相似不能证明目标等级。独立核对左侧 0、右侧绿色 10。
        digits = self.image[187:235,1594:1656].astype(np.int16)
        green = digits[:,:,1] - digits[:,:,2] > 20
        return (self.score("base",1424,185) > .86 and self.score("target10",1594,186) > .90
                and green[:,:28].sum() > 60 and green[:,28:].sum() > 100)

    def loaded_stone(self):
        return (self.reaches_ten() and self.score("one",1251,693) > .93 and self.score("ready",1424,186) > .85
                and self.score("stone",1258,803) > .87 and self.score("cost",1364,980) > .84)

    def materials(self, ready):
        if ready:
            require(self.score("five",1722,97)>.76, "未确认升级目标", Unclear)
            # 一键放入后可能短暂显示旧的空槽，绝不再点放入。
            if self.score("empty",1250,690)>.9 and self.score("plus",1290,838)>.8:
                raise Unclear("仍是空材料槽，未确认升到 10 级")
            require(self.reaches_ten(), "一键放入后无法确认升到 10 级，已停止，未提交强化", InsufficientMaterials)
        require(self.page() == "upgrade" and self.score("four",1276,745) > .85
                and self.score("four_digit",1279,748) > max(.85,self.score("three_digit",1279,748)+.1)
                and (ready or self.score("fill",1643,745) > .76) and self.score("go",1691,966) > .78,
                "没有确认四星及以下素材或升级按钮", Unclear)
        if ready:
            require(self.loaded_stone(), "未确认四星粒子和 0 → 10", Unclear)
        else:
            self.empty_preview()

    def material_filter(self):
        require(self.page() == "upgrade", "未确认升级页面")
        self.empty_preview()
        three = self.score("three_digit",1279,748)
        four = self.score("four_digit",1279,748)
        if four > max(.85,three+.1):
            self.materials(False)
            return 4
        require(three > max(.85,four+.1) and self.score("fill",1643,745) > .76,
                "未确认素材筛选，请手动选择4星及以下素材", Unclear)
        return 3

    def split_count(self):
        require(self.page() == "split", "不是分解页")
        if self.score("count0",1365,693) > .9 and self.score("none",1550,467) > .88:
            return 0
        if (self.score("count",1373,693) > .9 and self.score("thirty",1544,466) > .87
                and self.score("slot",1258,893) > .8):
            return 1
        raise Pause("分解选择数量或产出不明")

    def result_badge(self):
        matches = {color for color,template in RESULT_BADGES
                   if cv.matchTemplate(self.image[576:624,1091:1198],template,
                                       cv.TM_CCOEFF_NORMED).max() > .93}
        return matches.pop() if len(matches)==1 else None

    def result(self):
        return all(self.score(k,x,y) > .8 for k,x,y in (
            ("result",721,580), ("up10",831,376), ("next",1696,1026)))

    def tooltip(self):
        scores = cv.matchTemplate(self.gray, T["badge"], 5)
        _, score, _, (x,y) = cv.minMaxLoc(scores)
        require(score > .79 and 150 < y < 915 and 15 < x < 1480
                and self.score("tipstars",x+4,y-48) > .75
                and self.score("tipzero",x+363,y+1) > .83, "未确认五星零级详情")
        return (x,y)


class FlashTask(MyBaseTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Manage Eurekas"
        self._window = None
        self._checkpoint = None
        self.targets = set()
        self.round_done = None
        self._icons = {}
        self.coin_reserve = 0
        self.description = "检查缺色，强化并锁定新颜色，可选自动分解未锁定的五星10级普通色闪光。"
        self.default_config.update({"Inspect Only": True, "Upgrade Limit": 1, "Collect Rainbow": False,
                                    "Auto Dismantle": False, "Single Selection": False})
        from src.tasks.TaskPresentation import apply_task_presentation
        apply_task_presentation(self)

    def check(self, point=None):
        require(self.enabled and not self.paused and not self.executor.paused
                and not self.executor.exit_event.is_set(), "任务已停止")
        hwnd = self.hwnd and self.hwnd.hwnd
        require(hwnd and win32gui.IsWindow(hwnd), "游戏窗口已关闭")
        if self._window is None:
            self._window = hwnd
        require(self._window == hwnd, "游戏窗口已更换，请重新开始")
        if win32gui.GetForegroundWindow() != hwnd or win32gui.IsIconic(hwnd):
            raise FocusLost(point)
        if point is not None:
            _, _, width, height = win32gui.GetClientRect(hwnd)
            x, y = point
            pos = win32gui.ClientToScreen(hwnd, (int(width*x), int(height*y)))
            if win32gui.WindowFromPoint(pos) != hwnd:
                raise FocusLost(point)

    def wait_visible(self, point):
        self.info_set("祝福闪光", self.tr("等待游戏回到前台"))
        self.log_info(self.tr("游戏被切走或遮挡，已暂停操作。请在两分钟内切回游戏，任务会自动继续。"))
        deadline = time.monotonic() + 120
        consecutive = 0
        while time.monotonic() < deadline:
            self.sleep(.15)
            try:
                self.check(point)
            except FocusLost:
                consecutive = 0
                continue
            consecutive += 1
            if consecutive == 3:
                self.info_set("祝福闪光", self.tr("仅检查") if self.inspect else self.tr("处理中"))
                self.log_info(self.tr("游戏已回到前台，正在重新核对画面"))
                return
        raise Pause("等待游戏回到前台超时，已保留已检查的记录")

    def foreground_step(self, part=None, review=False):
        # 恢复时丢弃旧的点击目标。仅允许从入口、列表或空材料零级预览恢复。
        self._checkpoint = None
        interrupted = False
        rescans = 0
        point = None
        while True:
            try:
                if interrupted:
                    self.wait_visible(point)
                    if part:
                        def location(s):
                            if s.page() == "upgrade":
                                s.empty_preview()
                                return "预览"
                            return self.list_ready(s)
                        page = self.stable(location)
                        require(page, "切回后未确认闪光列表")
                        if page == "预览":
                            require(self.return_to_list() == part, "返回后部位不符")
                if part is None:
                    return self.enter()
                return self.scan(part, review=review)
            except ListChanged as exc:
                if not part or review or self.book.data["待核验"] or rescans >= 2:
                    raise
                # 只允许从同部位列表重新定位。材料、结果、分解等页面不能重跑扫描。
                rescans += 1
                self.log_info(self.tr("{part} {reason}，重新检查列表（{rescans}/2）").format(
                    part=self.tr(part), reason=exc, rescans=rescans))
                self.sleep(.4)
                require(self.stable(self.list_ready)==part, "未确认原部位列表，停止重新扫描")
                self._checkpoint = None
            except FocusLost as lost:
                require(not self.book.data["待核验"], "操作结果待核验，请检查游戏和记录，未重复点击")
                require(not review, "分解核验中断，请检查是否已选择物品")
                interrupted = True
                point = lost.point

    def screen(self):
        self.check()
        frame = self.executor.next_frame(time_out=2)
        self.check()
        return Screen(frame)

    def stable(self, read, key=None, *, frames=8, resume_focus=False):
        """只重读，不重放点击。两次读数冲突、条件不符或手动停止立即退出。"""
        previous = None
        consecutive = False
        waited = False
        delayed = False
        for i in range(frames):
            try:
                current = read(self.screen())
                value = key(current) if key else current
                if consecutive:
                    require(previous == value, "画面变化，未执行操作")
                    self.check()
                    if delayed:
                        self.log_info(self.tr("画面已稳定，继续处理"))
                    return current
                previous, consecutive = value, True
            except FocusLost as lost:
                if not resume_focus or waited:
                    raise
                self.wait_visible(lost.point)
                waited, consecutive = True, False
            except Unclear:
                if i >= frames-2:
                    raise
                if i < 2:
                    self.log_debug(f"等待画面稳定（{i+1}/{frames}）")
                elif not delayed or i % 5 == 0:
                    delayed = True
                    self.log_info(self.tr("正在重新核对画面（{frame}/{frames}），不会重复点击").format(frame=i+1, frames=frames))
                consecutive = False
            self.sleep(.13 if consecutive else .25)
        raise Pause("画面未稳定，未重复操作")

    def final_read(self, read, key=None):
        """操作前若最后一帧没读清，丢弃旧结果，重新取得连续两帧。"""
        try:
            return read(self.screen())
        except Unclear as exc:
            self.log_info(self.tr("{reason}，重新核验后再操作").format(reason=exc))
            return self.stable(read, key)

    def check_click(self, point):
        try:
            self.check(point)
        except FocusLost as lost:
            raise ClickBlocked(lost.point) from lost

    def tap(self, x, y, delay=.7):
        self.check_click((x/1917, y/1080))
        if self.inspect:
            require((x,y) not in {(1696,761),(1736,990),(336,1014),(1345,950)}, "检查模式禁止修改")
        self.click_relative(x/1917, y/1080, after_sleep=delay)

    def click(self, x=-1, y=-1, *args, **kwargs):
        # 框架将美鸭梨入口和相对位置都换成窗口内的实际点击点后再检查。
        if isinstance(x, (float, int)) and x >= 1 and y >= 1:
            self.check_click((x/self.width, y/self.height))
        return super().click(x, y, *args, **kwargs)

    def hover(self, x=1000, y=570):
        self.check((x/1917, y/1080))
        self.move_relative(x/1917, y/1080)
        self.sleep(.4)

    def text(self, s, rect, pattern):
        x,y,r,b = rect
        crop = s.image[y:b,x:r]
        crops = [crop]
        if rect == (1368,60,1745,119):
            # 结果后标题为粉底白字，增强对比度后仍须通过原有置信度和名称、部位核验。
            gray = cv.cvtColor(crop, cv.COLOR_BGR2GRAY)
            for channel,span in ((crop[:,:,1],135),(gray,105),(gray,95)):
                dark = np.clip((255-channel).astype(np.float32)*(255/span),0,255).astype(np.uint8)
                crops.append(cv.cvtColor(dark,cv.COLOR_GRAY2BGR))
        title = pattern.endswith("(头部|手部|脚部)")
        if title:
            scales = (2,3,4) if rect == (1368,60,1745,119) else (2,)
            tuple_images = tuple(crops)
            crops = (cv.resize(image,None,fx=scale,fy=scale,interpolation=cv.INTER_CUBIC)
                     for scale in scales for image in tuple_images)
        for image in crops:
            boxes = self.ocr(frame=image,log=False)
            text = "".join(re.sub(r"\s+", "", box.name) for box in sorted(boxes,key=lambda box:box.x))
            if title:
                text = re.sub("腳部$", "脚部", text)
            if boxes and all(box.confidence >= .9 for box in boxes) and re.fullmatch(pattern,text):
                return text
        raise Unclear(self.tr("无法可靠核实文字：{text}").format(text=text[:30]))

    def part(self, s):
        require(s.page() == "list", "未返回闪光列表", Unclear)
        parts = [part for part,key in zip(PARTS, ("head","hands","feet"))
                 if s.score(key,1544,51) > .84]
        require(len(parts)==1, "无法确认当前部位", Unclear)
        return parts[0]

    def list_ready(self, s):
        if s.score("list",1410,54) <= .8 or s.score("depot",1312,917) <= .78:
            return None
        try:
            return self.part(s)
        except Pause:
            return None

    def pear_menu(self, s):
        return any(b.name.strip() == "美鸭梨" and b.confidence >= .9
                   for b in self.ocr(0,0,.2,.12,frame=s.frame))

    def start_page(self, s):
        if self.list_ready(s):
            return "祝福闪光"
        if (s.score("list",1410,54) > .8 or s.score("upgrade",112,31) > .8
                or s.score("split",111,30) > .8 or s.score("advance",109,32) > .8):
            return None
        if self.pear_menu(s):
            return "美鸭梨"
        names = {box.name for box in self.ocr(.6,.02,.99,.18,frame=s.frame) if box.confidence >= .85}
        if len(names & {"商城","共鸣","奇迹之旅","活动大厅","无限之心","设计图","换装"}) >= 2:
            return "大世界"
        return None

    def enter(self):
        page = self.stable(self.start_page)
        require(page, "当前页面无法开始整理，请先返回大世界")
        self.log_info(self.tr("从{page}开始整理祝福闪光").format(page=self.tr(page)))
        if page == "祝福闪光":
            return
        if page == "大世界":
            self.check()
            self.send_key("esc", down_time=.08, after_sleep=1.2)
        s = self.screen()
        require(self.pear_menu(s), "未确认美鸭梨，请先返回大世界")
        boxes = [b for b in self.ocr(.01,.12,.99,.98,frame=s.frame)
                 if b.name == "祝福闪光" and b.confidence >= .92]
        require(len(boxes)==1, "美鸭梨中未找到唯一的祝福闪光入口，请先返回大世界")
        self.check()
        self.click_box(boxes[0], relative_y=-1.5, after_sleep=1.5)
        # 切换动画结束后再开始扫描。等待期间只看画面，不重复点击。
        previous = None
        for _ in range(16):
            part = self.list_ready(self.screen())
            if part and part == previous:
                return
            previous = part
            self.sleep(.25)
        raise Pause("未确认祝福闪光列表，请先返回大世界")

    def balance(self, s):
        return int(self.text(s,(1745,19,1904,78),r"[0-9]+"))

    def check_funds(self, coins):
        needed = 72000 + self.coin_reserve
        require(coins >= needed, self.tr("金币不足，当前 {coins}，还差 {needed}，已停止强化").format(
            coins=f"{coins:,}", needed=f"{needed-coins:,}"))

    def preview(self, s, part, ready=False):
        if ready:
            s.materials(True)
        else:
            s.empty_preview()
        colors = s.colors()
        if s.score("moon",1245,92)>.92 and s.gray[97:137,1340:1650].max()<245:
            name = "咏月"
        else:
            name = self.text(s,(1240,87,1690,148),"[一-鿿]{2,12}")
        if ready:
            self.text(s,(1240,682,1415,736), r"升级材料[（(]1[）)]")
            self.check_funds(self.balance(s))
            return name, colors
        try:
            color = self.text(s,(1538,272,1607,321),"[一-鿿]{1,4}色")
        except Unclear:
            # 只读分类可继续，实际操作前必须确认副本身份。
            if not all(list(colors.values())[:4]) or (
                    not self.inspect and not colors["彩色"] and self.wants_upgrade("只缺彩色")):
                raise
            color = "未识别"
        return Item(name,part,0,color,False), colors

    @staticmethod
    def preview_key(result):
        identity, colors = result
        return identity, tuple(colors.items())

    def return_to_list(self):
        self.tap(66,51,.95)
        self.hover()
        return self.stable(self.part)

    def select(self, part, pos):
        x,y = pos
        def card(s):
            require(self.part(s) == part, "部位已变化")
            require(pos in s.cards(), "列表已变化", ListChanged)
            return s.selected(pos)
        if not self.stable(card):
            self.tap(x+70,y+65)
            self.hover()
        def selected(s):
            require(card(s) and not s.locked() and s.score("start",116,991) > .82,
                    "未确认选中未锁定的零级物品")
            return s
        source = self.stable(selected, key=lambda s: s.selected(pos))
        self.source_icon = source.gray[y+27:y+98,x+16:x+124].copy()
        self.tap(160,1015)
        def preview_open(s):
            require(s.page()=="upgrade", "没有进入升级页面", Unclear)
            s.empty_preview()
            if s.score("preview",175,986) >= .78:
                return True
            self.text(s,(110,975,351,1043),"预览满级颜色|预览满级")
            return False
        if not self.stable(preview_open):
            self.tap(77,1005)
        return self.stable(lambda s:self.preview(s,part), self.preview_key)

    def four_option(self, s):
        require(s.page()=="upgrade", "素材选项所在页面不明")
        # 只接受筛选框附近展开的明确选项，不根据下拉顺序猜位置。
        x,y = 1230,420
        boxes = self.ocr(frame=s.image[y:943,x:1590],log=False)
        def center(b):
            return int(x+b.x+b.width/2), int(y+b.y+b.height/2)
        matches = [center(b) for b in boxes if b.confidence >= .95
                   and re.fullmatch("4星及以下素材",re.sub(r"\s+", "", b.name))]
        require(len(matches)==1 and abs(matches[0][1]-763)>32,
                "未找到唯一的4星及以下素材选项，请手动选择", Unclear)
        return matches[0]

    def prepare_materials(self, item, colors):
        level = self.stable(lambda s:s.material_filter())
        require(level in (3,4), "素材筛选不明确")
        if level == 3:
            self.tap(1547,763)
            pos = self.stable(self.four_option)
            self.tap(*pos)
            self.hover()
        # 选择筛选条件后重新读空材料状态，绝不在分解页一键放入。
        current = self.stable(lambda s:self.preview(s,item.part), self.preview_key)
        require(self.preview_key(current)==self.preview_key((item,colors)), "预览已变化")
        self.final_read(lambda s:s.materials(False))

    def wants_upgrade(self, action):
        return action == "强化" or (action == "只缺彩色" and self.config.get("Collect Rainbow") is True)

    def known_targets(self):
        return {key for key,row in self.book.rows.items()
                if not all(list(row.values())[:4]) or (not row["彩色"] and self.wants_upgrade("只缺彩色"))}

    def upgrade(self, item, colors):
        require(item.color != "未识别" and not self.inspect and self.wants_upgrade(plan(item,colors)) and self.remaining>0, "不允许强化")
        require(item.key in self.targets and self.book.rows.get(item.key)==colors
                and not self.book.data["待核验"], "未确认本轮已知缺色目标")
        require(not any(k in SLOTS for k in colors), "普通颜色名称不明确，未强化")
        # 先核对余额，避免不足时还切换筛选、放入材料。提交前仍需复核。
        coins = self.stable(self.balance)
        self.check_funds(coins)
        self.prepare_materials(item, colors)
        self.log_info(self.tr("{item} 已确认仅放入四星及以下素材").format(item=item.key))
        self.tap(1696,761)
        try:
            self.hover()
        except FocusLost as lost:
            self.wait_visible(lost.point)
        try:
            loaded = self.stable(lambda s:self.preview(s,item.part,True), self.preview_key, resume_focus=True)
        except Unclear as exc:
            raise InsufficientMaterials(self.tr("放入后未能核实材料和 10 级预览，未提交强化。{reason}").format(reason=exc)) from exc
        require(self.preview_key(loaded)==self.preview_key((item.name,colors)),
                "放入后目标或勾选变化")
        icon = None
        def final_preview(s):
            nonlocal icon
            current = self.preview(s,item.part,True)
            icon = s.image[166:316,1252:1392].copy()
            return current
        final = self.final_read(final_preview, self.preview_key)
        require(self.preview_key(final)==self.preview_key(loaded), "升级目标或素材已变化")
        self.submit_upgrade(item,loaded,coins,icon)
        self.remaining -= 1
        self.finish_upgrade(item,colors)

    def submit_upgrade(self,item,loaded,coins,icon):
        def verify(s):
            current = self.preview(s,item.part,True)
            require(self.preview_key(current)==self.preview_key(loaded)
                    and self.balance(s)==coins and cv.absdiff(icon,s.image[166:316,1252:1392]).mean()<6,
                    "等待期间目标、材料或余额发生变化，未提交")
            return self.preview_key(current)

        started = time.monotonic()
        self.book.pending(item.key+" 升级或锁定结果待核验")
        for attempt in range(3):
            if attempt or time.monotonic()-started > .25:
                try:
                    if attempt:
                        self.wait_visible(point)
                    self.stable(verify)
                except (Pause, FocusLost):
                    self.book.pending(None)  # 此处确定尚未派发输入
                    raise
            try:
                self.tap(1736,990,2)
                return
            except ClickBlocked as blocked:
                # 只处理明确发生在点击前的遮挡。已进入输入层时即使失焦也不重发。
                point = blocked.point
                self.log_info(self.tr("{item} 升级按钮被遮挡，尚未点击").format(item=item.key))
        self.book.pending(None)
        raise Pause("升级按钮持续被遮挡，未提交")

    def result_color(self):
        def read(s):
            require(s.result(), "未看到升级结果，请核验等级和材料", Unclear)
            color = s.result_badge()
            return color or self.text(s,(1136,578,1205,628),"[一-鿿]色")
        return self.stable(read,frames=24,resume_focus=True)

    def finish_upgrade(self, item, colors):
        require(not self.inspect and item.key in self.targets
                and self.book.data["待核验"] == item.key+" 升级或锁定结果待核验"
                and self.book.rows.get(item.key)==colors and self.wants_upgrade(plan(item,colors)),
                "待核验目标与强化前记录不符")
        color = self.result_color()
        self.book.data["待核验"] = item.key + " 已显示" + color + "，结果待核验"
        self.book.save()
        require(color in colors,"结果颜色与强化前五格不符，请手动核验")
        self.log_info(self.tr("{item} 获得{color}，核对同色数量").format(item=item.key, color=self.tr(color)))
        self.tap(515,560,1)
        self.return_after_upgrade(item, colors, color)

    def owned_count(self, s):
        # 左侧是当前十级颜色，右侧为进阶预览。只读取左卡下方的持有数。
        require(s.score("ten",1452,514) > .78, "未确认当前颜色为10级", Unclear)
        crop = cv.resize(s.image[552:587,1484:1549],None,fx=5,fy=5,interpolation=cv.INTER_CUBIC)
        boxes = self.ocr(frame=crop,log=False)
        require(len(boxes)==1 and boxes[0].confidence >= .93
                and re.fullmatch(r"[1-9][0-9]{0,2}",boxes[0].name.strip()),
                "同色数量未读清，未操作锁", Unclear)
        return int(boxes[0].name.strip())

    def return_after_upgrade(self, item, colors, color):
        require(not self.inspect and item.key in self.targets
                and self.book.data["待核验"] == item.key+" 已显示"+color+"，结果待核验"
                and self.book.rows.get(item.key)==colors and self.wants_upgrade(plan(item,colors)),
                "结果与待核验记录不符")
        def advance(s):
            # 随机得到彩色后游戏停在升级满级页，没有同色数量。
            if color == "彩色":
                require(not s.result() and s.rainbow_max(), "未确认彩色满级页", Unclear)
                require(self.text(s,(1240,87,1690,148),"[一-鿿]{2,12}")==item.name
                        and s.colors()=={**colors,"彩色":True}, "彩色满级页与目标不符")
                return None
            require(s.score("advance",109,32) > .8 and not s.result(), "未确认结果后的进阶页面", Unclear)
            title = self.text(s,(1368,60,1745,119),r"[一-鿿]{2,12}[·・.]?(头部|手部|脚部)")
            require(re.sub("[·・.]","",title)==item.name+item.part
                    and self.text(s,(1508,351,1582,396),"[一-鿿]色")==color, "结果身份不符")
            return self.owned_count(s)
        count = self.stable(advance, resume_focus=True)
        if count is not None and count > 1:
            lock = False
            self.log_info(self.tr("{item} {color}已有 {count} 件，重复普通色，直接返回，不切换锁").format(
                item=item.key, color=self.tr(color), count=count))
        else:
            lock = protect(colors,color)
            self.log_info(self.tr("{item} {color}，{result}").format(
                item=item.key, color=self.tr(color),
                result=self.tr("保留并核实锁定") if lock else self.tr("此前已拥有，不切换锁")))
        # 只返回，绝不按进阶。期间不改变列表选中项。
        require(self.return_to_list()==item.part, "返回后部位不符")
        if lock:
            self.retain(item, color == "彩色")
        action = self.book.update(item,{**colors,color:True},
                                  completed=item.key+" 已显示"+color+"，结果待核验")
        if not self.wants_upgrade(action):
            self.targets.discard(item.key)
            self.log_info(self.tr("{item} 只缺彩色，跳过进阶").format(item=item.key) if action=="只缺彩色"
                      else self.tr("{item} 五色已齐").format(item=item.key))
        self.log_info(self.tr("{item} 强化完成，剩余可强化 {remaining} 件").format(
            item=item.key, remaining=self.remaining))

    def retain(self, item, rainbow=False):
        seen_closed = False
        def state(s):
            nonlocal seen_closed
            button = s.score("start",116,991) if rainbow else s.score("maxed",83,993)
            require(self.part(s)==item.part, "锁定前部位改变")
            require(button>.84, "未确认返回后的满级选中状态", Unclear)
            locked = s.locked()
            require(locked or not seen_closed, "已看到闭锁，锁定状态有冲突，禁止切换锁")
            seen_closed |= locked
            selected = [(x,y) for x,y in s.cards(ten=True) if s.selected((x,y))]
            require(len(selected)<=1 and not any(s.selected(p) for p in s.cards()),
                    "满级选中项不明确")
            for x,y in selected:
                require((s.score("lock",x+106,y+103)>.8)==locked, "两个锁标不一致")
            return locked
        if not self.stable(state):
            require(not self.inspect, "检查模式禁止锁定")
            # 最后一帧若已经闭锁只核验，锁按钮是切换开关，绝不补点。
            if not self.final_read(state):
                self.tap(336,1014)
                try:
                    self.hover()
                except FocusLost as lost:
                    self.wait_visible(lost.point)
            def closed(s):
                require(state(s), "尚未确认闭锁，禁止重复点击", Unclear)
            self.stable(closed,frames=12,resume_focus=True)
        self.log_info(self.tr("{item} 已确认闭锁").format(item=item.key))

    def detail(self, s):
        require(s.split_count()==0, "分解页已有选择")
        x,y = s.tooltip()
        title = self.text(s,(x-8,y-124,x+435,y-68),r"[一-鿿]{2,12}[·・.]?(头部|手部|脚部)")
        color = self.text(s,(x+380,y-58,x+440,y-14),"[一-鿿]色")
        return title[:-2].rstrip("·・."),title[-2:],color

    def single(self, item, colors):
        require(item.color != "未识别" and not self.inspect and self.config.get("Single Selection") is True
                and plan(item,colors)=="分解" and tuple(self.book.rows.get(item.key,{}).values()) == (True,)*5,
                "未获准单选")
        # 只接受刚从同一未锁定副本预览返回的目标，不能用历史清单启动分解。
        def origin(s):
            require(self.part(s)==item.part and not s.locked() and s.score("start",116,991)>.8
                    and s.score("depot",1312,917)>.78, "分解前未确认零级未锁定选中项")
            pos = [p for p in s.cards() if s.selected(p)]
            require(len(pos)==1, "未确认唯一副本")
            x,y = pos[0]
            require(cv.matchTemplate(s.gray[y+20:y+106,x+9:x+131],self.source_icon,5).max()>.88,
                    "返回列表后选中对象变化")
            return pos[0]
        self.stable(origin)
        self.tap(1345,950)
        self.hover(1210,580)
        for _ in range(60):
            s = self.screen()
            require(s.split_count()==0, "请清空分解选择")
            for x,y in s.cards(split=True):
                self.hover(x+72,y+68)
                identity = self.stable(self.detail)
                if identity == (item.name,item.part,item.color):
                    self.hover(1210,580)
                    def verify(s):
                        require(s.split_count()==0 and (x,y) in s.cards(split=True)
                                and s.score("lock",x+106,y+103)<.73, "卡片变化或有锁")
                    self.stable(verify)
                    baseline = self.screen()
                    verify(baseline)
                    self.hover(x+72,y+68)
                    require(self.stable(self.detail)==identity, "分解前详情变化")
                    self.tap(x+72,y+68)
                    self.hover(1210,580)
                    def receipt(after):
                        require(after.split_count()==1, "单选回执不明确")
                        old = baseline.gray[y+22:y+132,x+6:x+134]
                        new = after.gray[y+22:y+132,x+6:x+134]
                        require(new.mean() < old.mean()*.87, "目标卡片未变暗，请检查单选")
                    self.stable(receipt)
                    raise Pause(self.tr("{item} 已单选，预计获得30，最终分解未提交，请核对").format(item=item.key))
                self.hover(1210,580)
            if self.edge(s,True,True):
                break
            self.turn_page(True, True)
        raise Pause(self.tr("{item} 未确认可单选副本").format(item=item.key))


    def turn_page(self, down, split=False):
        self.check((.34 if split else .85, .53))
        # 使用框架的原始滚轮方法，避免覆盖其他任务的滚动逻辑。
        super().scroll(int(self.width*(.34 if split else .85)),int(self.height*.53),-1 if down else 1)
        self.hover(1210,580)

    @staticmethod
    def thumb(s, split=False):
        x = 1196 if split else 1895
        strip = s.image[100:953,x-8:x+9]
        mask = ((strip.min(2)>185) & (strip[:,:,0]<246)).astype(np.uint8)
        bars = [row for row in cv.connectedComponentsWithStats(mask)[2][1:]
                if row[3]>32 and 2<=row[2]<=7]
        require(len(bars)==1,"无法核对列表滚动位置", Pause if split else ListChanged)
        left,top,w,h,_ = map(int,bars[0])
        return x-8+left+w/2,100+top,h

    @classmethod
    def edge(cls,s,down,split=False):
        _,top,height = cls.thumb(s,split)
        return top+height>=943 if down else top<=114

    def drag_thumb(self, s, bottom):
        import mouse
        x,top,height = self.thumb(s)
        start = top + height/2
        # 滑块高度对应一屏，向上保留约一行重叠，避免漏掉边缘的半张卡。
        end = 951 if bottom else max(104+height/2, start-height*.52)
        self.check((x/1917,start/1080))
        self.move_relative(x/1917,start/1080)
        time.sleep(.1)
        self.check((x/1917,start/1080))
        try:
            mouse.press("left")
            # 长距离拖动时，首步接近半个滑块会丢失抓取。先按稳，再小步连续拖动。
            for _ in range(4):
                self.check((x/1917,start/1080))
                time.sleep(.02)
            steps = max(16, int(abs(end-start)/min(12, height/6))+1)
            for i in range(1,steps+1):
                point = x/1917,(start+(end-start)*i/steps)/1080
                self.check(point)
                self.move_relative(*point)
                time.sleep(.02)
            # 让游戏收到最后一次移动后再松手；失焦仍立即释放。
            for _ in range(6):
                self.check(point)
                time.sleep(.02)
        finally:
            mouse.release("left")
        self.hover(1210,580)

    @staticmethod
    def overlapping_cards(before, after):
        # 上翻后，至少同一排两张卡在原列、同一位移处重新出现。
        seen = set()
        positions = after.cards()
        for x,y in before.cards():
            icon = before.gray[y+27:y+98,x+16:x+124]
            for col,row in positions:
                if x!=col or not 0 < row-y < 600 or icon.std()<5:
                    continue
                crop = after.gray[row+24:row+101,col+13:col+127]
                if cv.matchTemplate(crop,icon,5).max() > .97:
                    if (y,row) in seen:
                        return True
                    seen.add((y,row))
        return False

    def reposition(self, s, part, bottom):
        _,old,h = self.thumb(s)
        for attempt in range(3 if bottom else 1):
            if attempt:
                self.log_info(self.tr("{part}：尚未到底，补拖第{attempt}次").format(part=self.tr(part), attempt=attempt))
            self.drag_thumb(s,bottom)
            after = self.screen()
            require(self.part(after)==part,"拖动后部位已变化")
            _,top,height = self.thumb(after)
            if abs(h-height)>4:
                # 拖动后的渐隐效果可能暂时遮住滑块末端。只重读，不再拖动。
                self.sleep(.35)
                after = self.screen()
                require(self.part(after)==part, "等待滚动结束时部位已变化")
                _,top,height = self.thumb(after)
            if bottom and abs(h-height)>4 and self.edge(after,True):
                # 强化后列表会重排。起点尚未检查卡片，可以从稳定的新底部开始。
                self.sleep(.3)
                fresh = self.screen()
                require(self.part(fresh)==part and self.edge(fresh,True)
                        and self.thumb(fresh)==self.thumb(after) and fresh.cards()==after.cards(),
                        "重排后列表尚未稳定", ListChanged)
                return fresh
            if (bottom and 908 <= top+height <= 916 and 4 < h-height <= 40
                    and top >= old and top+h <= 955):
                # 接近底部时，列表渐变会截短滑块。此时只能补拖，不能当作已到底。
                self.log_debug(f"{part} 滑块下沿被遮住，重新定位到底部")
                s,old = after,top
                continue
            require(abs(h-height)<=4 or (not bottom and 908 <= top+height <= 916
                    and 4 < h-height <= 40 and self.overlapping_cards(s,after)),
                    "滚动时列表数量发生变化", ListChanged)
            self.log_debug(f"{part} 滑块位置 {old} → {top}")
            if not bottom:
                require(0 < old-top <= .81*h,"列表未移动或翻页过多", ListChanged)
                return after
            if self.edge(after,True):
                return after
            require(top >= old, "列表向反方向移动，已停止")
            s, old = after, top
        raise Pause("补拖两次仍未确认到底，请检查滚动条")

    @staticmethod
    def past_zero(s):
        # 仅在已确认等级降序时提前结束。不能根据一屏没有五星推断没有零级。
        if s.score("sortlevel",1610,1005)<.8 or s.score("descending",1837,1004)<.8:
            return False
        for key in ("ten","level5"):
            scores = cv.matchTemplate(s.gray[221:900,1390:1885], T[key], 5)
            rows,cols = np.where(scores>.89)
            for y,x in zip(rows,cols):
                if s.score("zero",1390+int(x),221+int(y),4)<.80:
                    return True
        return False

    def resume_index(self, s):
        if self._checkpoint is None:
            return 0
        old, count = self._checkpoint
        cards = s.cards()
        if cards != old.cards() or self.thumb(s) != self.thumb(old):
            return 0
        for x,y in cards:
            # 选中高亮及背景会变化，只核对图案。未确认同一屏则从底部重新检查。
            icon = old.gray[y+27:y+98,x+16:x+124]
            current = s.gray[y+27:y+98,x+16:x+124]
            if icon.std() < 5 or cv.matchTemplate(current,icon,5).item() < .94:
                return 0
        return count

    def scan(self, part, review=False):
        current = self.stable(self.part)
        if current != part:
            self.tap(1342,163+PARTS.index(part)*107)
        self.hover()
        s = self.screen()
        require(self.part(s)==part,"部位切换未确认")
        skip = self.resume_index(s)
        if skip:
            self.log_info(self.tr("{part}：当前页已检查 {checked} 件，继续检查").format(part=self.tr(part), checked=skip))
        else:
            self._checkpoint = None
            self.log_info(self.tr("{part}：从列表底部检查五星零级闪光").format(part=self.tr(part)))
        if not skip and not self.edge(s,True):
            s = self.reposition(s,part,True)
        for _ in range(60):
            cards = s.cards()
            self.log_debug(f"{part} 当前可见五星零级候选 {len(cards)} 件")
            for index, pos in enumerate(reversed(cards)):
                if index < skip:
                    continue
                icon = None
                if self.round_done is not None and not review:
                    # 图案只用来跳过本轮已检查的卡，不能用作消耗材料的依据。
                    x,y = pos
                    icon = s.gray[y+27:y+98,x+16:x+124]
                    if icon.std() > 5 and any(
                            key.endswith("·"+part) and (key in self.round_done or key not in self.targets)
                            and cv.matchTemplate(s.gray[y+24:y+101,x+13:x+127],old,5).max() > .95
                            for key,old in self._icons.items()):
                        continue
                item, colors = self.select(part,pos)
                if icon is not None:
                    self._icons[item.key] = icon.copy()
                if not self.inspect and item.key in self.targets:
                    require(tuple(self.book.rows[item.key]) == tuple(colors),
                            self.tr("{item} 当前颜色与上次记录不符，请先仅检查").format(item=item.key))
                action = self.book.update(item,colors)
                if not self.wants_upgrade(action):
                    self.targets.discard(item.key)
                if action == "分解":
                    self.log_info(self.tr("{item} 五色已齐，不再强化").format(item=item.key))
                    if review:
                        require(self.return_to_list()==part, "返回后部位不符")
                        self.single(item,colors)
                        return False
                    if not self.inspect and self.config.get("Single Selection") is True:
                        self.review_parts.add(part)
                else:
                    self.log_info(self.tr("{item} 缺少{colors}").format(
                        item=item.key,
                        colors=self.tr("、").join(self.tr(k) for k, v in colors.items() if not v)))
                    if (not review and not self.inspect and self.wants_upgrade(action) and item.key in self.targets
                            and (self.round_done is None or item.key not in self.round_done)):
                        self.upgrade(item,colors)
                        if self.round_done is not None:
                            self.round_done.add(item.key)
                        return True
                    if not self.inspect and self.wants_upgrade(action) and item.key not in self.targets:
                        self.log_info(self.tr("{item} 本轮首次发现，已记录，暂不强化").format(item=item.key))
                require(self.return_to_list()==part, "返回后部位不符")
                s = self.screen()
                require(self.part(s)==part, "返回后部位不符")
                require(s.cards()==cards, "返回后排序变化", ListChanged)
                if self.inspect:
                    self._checkpoint = s, index + 1
            skip = 0
            if self.edge(s,False) or self.past_zero(s):
                self.log_info(self.tr("{part}：零级区域检查结束").format(part=self.tr(part)))
                return False
            s = self.reposition(s,part,False)
        raise Pause("未确认零级区域边界，已停止")

    def upgrade_rounds(self, already_tried=()):
        # 每个名称、部位一轮最多强化一件。每次返回都重新找卡，不能沿用旧位置。
        tried = set(already_tried) & self.targets
        if tried == self.targets:
            tried.clear()
        try:
            while self.targets and self.remaining:
                self.round_done = tried
                tried = set()
                before = self.remaining
                for part in PARTS:
                    while any(k.endswith("·"+part) for k in self.targets - self.round_done):
                        if not self.foreground_step(part):
                            break
                        if not self.remaining:
                            self.info_set("祝福闪光", self.tr("已达到本次强化上限"))
                            return
                if self.remaining == before:
                    if self.round_done:
                        continue
                    self.info_set("祝福闪光", self.tr("没有找到可继续强化的零级副本") if self.targets else self.tr("已达到本次收集目标"))
                    return
                self.log_info(self.tr("本轮强化 {done} 件，剩余缺色目标 {left} 项").format(
                    done=before-self.remaining, left=len(self.targets)))
            self.info_set("祝福闪光", self.tr("已达到本次收集目标"))
        finally:
            self.round_done = None
            self._icons = {}

    def run(self):
        self.book = None
        self._window = self._checkpoint = None
        try:
            self.inspect = self.config.get("Inspect Only") is not False
            self.remaining = int(self.config.get("Upgrade Limit",1))
            require(1 <= self.remaining <= 100, "单次强化上限应在1至100之间")
            self.book = Ledger(Path("configs") / "flash")
            require(self.book.data["待核验"] is None, "上次操作待核验，请先检查记录与游戏")
            self.targets = self.known_targets()
            auto = not self.inspect and self.config.get("Auto Dismantle") is True
            if not self.inspect and not auto and not self.targets:
                self.info_set("祝福闪光", self.tr("没有符合设置的已知缺色闪光，请先仅检查"))
                return
            self.info_set("祝福闪光", self.tr("仅检查") if self.inspect else self.tr("处理中"))
            self.sleep(2)
            self.review_parts = set()
            if auto:
                from src.tasks.FlashDismantle import Dismantle
                cleanup = Dismantle(self)
                if self.stable(lambda s: s.score("split",111,30) > .8, resume_focus=True):
                    count = cleanup.run(from_split=True)
                    self.info_set("祝福闪光", self.tr("已分解 {count} 件，未强化").format(count=count))
                    return
            self.foreground_step()
            if auto:
                count = cleanup.run()
                if not self.targets:
                    self.info_set("祝福闪光", self.tr("已分解 {count} 件，没有待强化目标").format(count=count))
                    return
            if not self.inspect:
                before = self.remaining
                self.upgrade_rounds()
                if auto and self.remaining < before:
                    count += cleanup.run()
                    self.info_set("已分解", self.tr("{count} 件").format(count=count))
                return
            for part in PARTS:
                while self.foreground_step(part):
                    if not self.remaining:
                        self.info_set("祝福闪光", self.tr("已达到本次强化上限"))
                        return
            self.info_set("祝福闪光", self.tr("检查结束"))
            self.log_info(self.tr("祝福闪光：头部、手部、脚部检查完成（仅检查）"))
        except InsufficientMaterials as exc:
            self.info_set("祝福闪光", self.tr("材料无法确认升到10级，已停止"))
            self.log_warning(str(exc))
        except (Pause, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
            self.info_set("祝福闪光", self.tr("未完成"))
            self.log_warning(self.tr("已停止，未继续操作：{reason}").format(reason=exc))
        finally:
            self._checkpoint = None
            if self.book is not None:
                self.log_info(self.book.report())
