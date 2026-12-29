"""逐件核验，按可见材料栏分批提交。游戏没有二次确认。"""
import time

import cv2 as cv
import numpy as np

from src.tasks.FlashTask import ClickBlocked, FocusLost, Item, LABELS, PARTS, Pause, T, Unclear, require

MAX_BATCH = 5
T["split_particle"] = T["split_reward"][:103]


def allowed(item):
    return (item.level == 10 and item.stars == 5 and item.locked is False
            and item.name and item.part in PARTS and item.color in (*LABELS, "白色"))


def unlocked(s, pos):
    x, y = pos
    # 锁标和链条都应为空。图案遮住锁位时也不处理。
    return (s.score("lock", x+106, y+103) < .72
            and np.count_nonzero(s.gray[y+101:y+132, x+104:x+132] > 210) < 25)


def icon_match(before, pos, region, size):
    x, y = pos
    # 列表半透明，悬停时背景会变亮。对照图案细节。
    def details(image):
        return image.astype(np.float32) - cv.GaussianBlur(image, (17, 17), 4)
    if region.ndim == 3:
        # 材料栏为浅色底。按亮度或色差核对轮廓，两个条件必须在同一位置成立。
        icon = before.image[y+23:y+108, x+12:x+128]
        for channel in (lambda a: cv.cvtColor(a, cv.COLOR_BGR2GRAY), lambda a: a.max(2),
                        lambda a: np.ptp(a, axis=2)):
            field, ref = channel(region), cv.resize(channel(icon), size)
            shape = cv.matchTemplate(field, ref, cv.TM_CCOEFF_NORMED)
            edges = cv.matchTemplate(details(field), details(ref), cv.TM_CCOEFF_NORMED)
            if np.any(((shape > .9) & (edges > .84)) | ((shape > .93) & (edges > .8))):
                return True
        return False
    icon = before.gray[y+23:y+108, x+12:x+128]
    return cv.matchTemplate(details(region), details(cv.resize(icon, size)), cv.TM_CCOEFF_NORMED).max() > .84


def order(s):
    require(s.split_count() == 0, "分解页已有选择，请先清空")
    require(s.score("sortlevel", 147, 976) > .86, "请按等级排序")
    up = s.score("split_up", 402, 978) > .85
    down = s.score("descending", 405, 975) > .85
    require(up != down, "未确认分解页排序", Unclear)
    return down


def reward(s):
    require(s.score("split_reward", 895, 471) > .9 and s.score("split_amount", 973, 580) > .9
            and s.score("split_continue", 1690, 1023) > .87,
            "未看到300粒子奖励，请核对分解结果", Unclear)
    return True


class Dismantle:
    def __init__(self, task):
        self.task = task

    def enabled(self):
        t = self.task
        require(not t.inspect and t.config.get("Auto Dismantle") is True, "未开启自动分解")
        require(t.book.data["待核验"] is None, "有操作待核验，停止分解")

    def detail(self, s, before, pos):
        x, y = pos
        require(s.page() == "split" and unlocked(s, pos)
                and s.score("ten", x+7, y+116) > .75 and s.score("stars", x+58, y+2) > .73
                and icon_match(before, pos, s.gray[y+12:y+119, x+3:x+136], (121, 89)),
                "悬停后物品或锁标不符", Unclear)
        _, score, _, (u, v) = cv.minMaxLoc(cv.matchTemplate(s.gray, T["badge"], cv.TM_CCOEFF_NORMED))
        require(score > .82 and abs(u-x-183) < 7 and abs(v-y-123) < 7
                and s.score("tipstars", u+4, v-48) > .8 and s.score("tip_ten", u+361, v+2) > .87,
                "未确认本件五星10级详情", Unclear)
        # 部位与名称分开读，避免中间的间隔号影响判断。
        text = self.task.text
        cols = np.where(s.image[v-124:v-68, u-8:u+435, 1] < 184)[1]
        require(cols.size and 150 <= cols.max() < 425, "名称或部位不完整", Unclear)
        end = u-8+int(cols.max())
        name = text(s, (u-8, v-124, end-86, v-68), "[一-鿿]{2,12}")
        part = text(s, (end-72, v-124, end+16, v-68), "[头手脚腳]部").replace("腳", "脚")
        text(s, (u+350, v-5, u+445, v+39), "等级[.。]?10")
        try:
            color = text(s, (u+380, v-58, u+440, v-14), "[一-鿿]色")
        except Unclear:
            color = text(s, (u+378, v-60, u+442, v-12), "[一-鿿]色")
        if color != "彩色":
            swatch = s.image[v-44:v-28, u+361:u+377].astype(np.float32)
            require(np.ptp(swatch-swatch.mean(2, keepdims=True), axis=(0, 1)).max() < 32,
                    "可能为彩色，未选择", Unclear)
        return Item(name, part, 10, color, False)

    def particles(self, s):
        return int(self.task.text(s, (1740, 22, 1857, 76), "[0-9]{1,7}"))

    def slot(self, s, before, pos, index):
        x, y = pos
        left = 1250 + index*123
        b, g, r = cv.split(s.image[y+61:y+87, x+57:x+84])
        gold = (r > 215) & (g > 150) & (cv.subtract(r, b) > 55)
        require(s.score("split_ten", left+7, 894) > .86 and s.score("split_check", x+57, y+61, 4) > .78
                and gold.sum() > 150 and np.count_nonzero((b > 228) & (g > 228) & (r > 228)) > 35
                and s.gray[y+116:y+139, x+7:x+80].mean() < .8*before.gray[y+116:y+139, x+7:x+80].mean()
                and icon_match(before, pos, s.image[801:896, left:left+122], (95, 70)),
                f"第{index+1}件勾选、图案或等级不符，未提交分解", Unclear)

    def selected(self, s, before, positions):
        n = len(positions)
        require(1 <= n <= MAX_BATCH and len(set(positions)) == n, "分解数量或位置异常")
        require(s.page() == "split" and s.score("split_button", 1690, 971) > .9,
                "分解页面不符", Unclear)
        self.task.text(s, (1236, 684, 1480, 732), f"消耗材料[(（]{n}/100[)）]")
        self.task.text(s, (1510, 457, 1612, 510), str(300*n))
        for i, pos in enumerate(positions):
            self.slot(s, before, pos, i)
        return self.particles(s)

    def batch(self, before, candidates):
        t = self.task
        self.enabled()
        require(order(before), "请先清空材料，按等级倒序排列")
        balance = self.particles(before)
        positions, labels = [], []

        def verify(s):
            require(self.selected(s, before, positions) == balance, "分解前余额变化")
            return True

        for pos in candidates:
            self.enabled()
            require(pos not in positions and pos in before.cards(True, True, at=pos) and unlocked(before, pos),
                    "未确认未锁定的五星10级闪光")
            current = t.screen()
            require(pos in current.cards(True, True, at=pos) and unlocked(current, pos), "分解列表变化")
            if positions:
                verify(current)
            else:
                require(order(current), "分解列表变化")
            x, y = pos
            t.hover(x+70, y+68)
            read = lambda s: self.detail(s, before, pos)
            item = t.stable(read)
            label = f"{item.key} {item.color} 10级"
            if not allowed(item):
                t.log_info(label+" 已保护")
                t.hover(1210, 580)
                continue
            self.enabled()
            require(read(t.screen()) == item, "分解前物品变化")
            t.tap(x+70, y+68, .3)
            positions.append(pos)
            labels.append(label)
            t.hover(1210, 580)
            t.final_read(verify)
            if len(positions) == MAX_BATCH:
                break
        if not positions:
            return 0
        n = len(positions)
        t.stable(verify)
        self.enabled()
        verify(t.screen())
        label = "、".join(labels)
        started = time.monotonic()
        t.book.pending(f"{label} 分解待核验，原有{balance}粒子，预计增加{n*300}")
        try:
            if time.monotonic() - started > .25:
                t.stable(verify)
            require(not t.inspect and t.config.get("Auto Dismantle") is True, "已关闭自动分解")
        except (Pause, FocusLost):
            t.book.pending(None)
            raise
        t.log_info(f"提交分解 {n} 件，{label}")
        try:
            t.tap(1736, 990, 1.2)
        except ClickBlocked:
            # 只有明确尚未按下时才可撤销标记。输入期间中断仍需人工核对。
            t.book.pending(None)
            raise
        self.collect(balance, n)
        t.book.pending(None)
        t.log_info(f"{n} 件分解完成，粒子 {balance} → {balance+n*300}")
        return n

    def collect(self, balance, n):
        t = self.task
        def receipt(s):
            if n == 1:
                return reward(s)
            require(s.score("split_particle", 895, 471) > .92 and s.score("split_continue", 1690, 1023) > .87,
                    "未确认闪光粒子奖励", Unclear)
            crop = cv.resize(s.image[573:608, 948:1026], None, fx=3, fy=3)
            boxes = t.ocr(frame=crop, log=False)
            require(len(boxes)==1 and boxes[0].confidence >= .93 and boxes[0].name.strip()==str(n*300),
                    "分解奖励数量不符", Unclear)
            return True
        t.stable(receipt, frames=16)

        def returned(s):
            if s.score("split_particle", 895, 471) > .92:
                receipt(s)
                return False
            require(s.split_count() == 0 and self.particles(s) == balance+n*300,
                    "分解后未确认清空和到账，未再次提交", Unclear)
            return True

        # 奖励动画刚出现时可能还不接受 F。只在确认仍是同一奖励时重发 F。
        for attempt in range(3):
            t.sleep(.6)
            if t.stable(returned):
                return
            if attempt:
                t.log_info("仍在粒子奖励页，再按一次 F 返回")
            t.check()
            t.send_key("f", down_time=.12, after_sleep=1)
            t.hover(1210, 580)
        require(t.stable(returned), "奖励页未退出，请检查游戏")

    def run(self, *, from_split=False):
        t = self.task
        self.enabled()
        try:
            if not from_split:
                require(t.stable(t.list_ready), "未确认祝福闪光列表")
                t.tap(1345, 950, 1)
            t.hover(1210, 580)
            if not t.stable(order):
                t.tap(414, 996)
                t.hover(1210, 580)
            require(t.stable(order) and t.edge(t.screen(), False, True), "请将分解列表移到等级最高处")
            total = 0
            while True:
                self.enabled()
                s = t.screen()
                require(order(s), "分解页排序变化")
                cards = s.cards(True, True)
                candidates = [p for p in cards if unlocked(s, p)]
                if len(cards) != len(candidates):
                    t.log_info("10级卡片已上锁或锁标不清，已跳过")
                count = self.batch(s, candidates) if candidates else 0
                if count:
                    total += count
                    t.info_set("已分解", f"{total} 件")
                    continue  # 列表会重排，丢弃所有旧位置
                if s.cards(split=True) or t.edge(s, True, True):
                    break
                top = t.thumb(s, True)[1]
                t.turn_page(True, True)
                require(t.thumb(t.screen(), True)[1] > top, "分解列表未移动")
            if not from_split:
                require(order(t.screen()), "未确认分解页已清空")
                t.return_to_list()
            t.log_info(f"自动分解结束，共分解 {total} 件，获得 {total*300} 个闪光粒子")
            return total
        except FocusLost as exc:
            raise Pause("分解时窗口被切走或遮挡，请先核对选择和到账情况") from exc
