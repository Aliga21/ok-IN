import re
from contextlib import contextmanager

import cv2

from src.tasks.MyBaseTask import MyBaseTask

TITLE = (0.04, 0.011, 0.32, 0.095)
CALENDAR = ["奇想日历", "Whim Calendar"]
FRACTION = re.compile(r"(?<![\d.+−-])(\d+)\s*[/／]\s*(\d+)(?![\d.])")
CROWN = ["奇迹之冠", "Mira Crown"]
CROWN_SELECT = ["奇迹之冠搭配赛", "Mira Crown Styling Contest"]
CROWN_MATCH = re.compile(r"[第弟]\s*(\d+)\s*[场場]|(?:Stage|Round)\s*(\d+)", re.I)
CROWN_AWARD = ["赛事嘉奖", "Competition Rewards"]
START = re.compile(r"开始挑战|继续挑战|Start Challenge|Continue Challenge", re.I)
RECOMMEND = ["推荐搭配", "Recommended Styling", "Recommended Outfit", "Auto Style"]
NEXT = ["下一步", "Next"]
CONFIRM_OUTFIT = ["确认搭配", "Confirm Outfit", "Confirm Styling"]
WORLD = re.compile(r"奇想日历|Whim Calendar", re.I)
EXIT_INSTANCE = re.compile(r"BACKSPACE|退格", re.I)
TALK = ["对话", "Talk"]
MIRROR = ["无限之镜", "Mirror of Infinity"]
CATEGORY = re.compile(r".+(?:搭配赛|巅峰赛|Styling Contest|Pinnacle Contest)", re.I)
CATEGORY_AREA = (0.06, 0.115, 0.60, 0.20)


class MiraCrownTask(MyBaseTask):
    """逐赛区检查，已获得星数或本次已结算的场次不再挑战。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Mira Crown"
        self.description = '完成尚未挑战的搭配关卡，领取赛事奖励。'

    def run(self):
        if not self._open_crown_calendar():
            self.log_warning("无法确认奇想日历，奇迹之冠任务已停止。")
            return
        scores = self._show_calendar_scores()
        if all(score and score[0] == score[1] for score in scores.values()):
            self.info_set("奇迹之冠", "日历两项均已满星")
            return
        if not self._enter_crown():
            self.log_warning("未能进入奇迹之冠分类总览。")
            return
        count = 0
        completed = True
        for title in self._categories():
            if title is None:
                self.log_warning("分类标题未识别或切换次数过多，尚未完成全部分类检查。")
                return
            count += 1
            completed = self._inspect_category(title) and completed
            if self._category_title() != title:
                self.log_warning("未能返回赛区，剩余分类尚未检查。")
                return
        if count < 2:
            completed = False
            self.log_warning("未核验分类切换，请检查前台输入。")
        result = "全部场次已挑战" if completed else "仍有未挑战或未核验项目"
        self.info_set("奇迹之冠", f"已检查 {count} 个分类，{result}")
        if self._open_crown_calendar():
            self._show_calendar_scores()

    def _categories(self):
        """双向查找有边界的分类，循环页签绕回起点后无需再反向走一遍。"""
        visited = set()
        for direction in ("q", "e"):
            traversed = set()
            first = None
            for _ in range(40):
                title = self._category_title()
                if not title:
                    yield None
                    return
                if title in traversed:
                    if title == first and len(traversed) > 1:
                        return
                    break
                first = first or title
                traversed.add(title)
                if title not in visited:
                    visited.add(title)
                    yield title
                if not self._switch_category(direction, title):
                    break
            else:
                yield None
                return

    def _show_calendar_scores(self):
        scores = self._calendar_scores()
        for name, score in scores.items():
            self.info_set(name, f"{score[0]}/{score[1]}" if score else "未识别")
        return scores

    @staticmethod
    def _parse_score(text):
        matches = FRACTION.findall(text)
        if len(matches) == 1:
            current, total = map(int, matches[0])
            if 0 <= current <= total and total > 0:
                return current, total
        return None

    def _calendar_scores(self):
        boxes = self.ocr(0.65, 0.27, 0.97, 0.68)
        values = [(box, value) for box in boxes if (value := self._parse_score(box.name))]
        result = {}
        for name, pattern in (("搭配赛", r"搭配赛|Styling Contest"), ("巅峰赛", r"巅峰赛|Pinnacle Contest")):
            labels = [box for box in boxes if re.search(pattern, box.name, re.I)]
            # 标题可能和分数合在一起，冲突时不按满星处理。
            scores = {value for box, value in values for label in labels
                      if box.x >= label.x and abs(box.center()[1] - label.center()[1]) < self.height * .018}
            result[name] = scores.pop() if len(scores) == 1 else None
        return result

    def _open_crown_calendar(self):
        if self.ocr(0.48, 0.25, 0.72, 0.62, match=RECOMMEND):
            if not self._crown_outfit() or not self._finish_crown_round():
                return False
        self._dismiss_crown_results()
        if self.ocr(0.22, 0.71, 0.47, 0.79, match=MIRROR):
            options = self._crown_dialogue()
            leave = next((box for box in options if box.name in ("离开赛场", "Leave")), None)
            if not leave:  # 没有退出选项时保留对话。
                return False
            self._crown_click_box(leave, after_sleep=1)
            self.wait_ocr(0.77, 0.06, 0.84, 0.117, match=WORLD, time_out=25)  # 等待世界加载。
        if self.ocr(0.004, 0.20, 0.10, 0.27, match=EXIT_INSTANCE):
            if not self._exit_crown_instance():
                return False
        for _ in range(4):
            titles = self.ocr(*TITLE)
            if self.find_boxes(titles, match=CALENDAR):
                return True
            if self.find_boxes(titles, match=CROWN):
                self.send_key("esc", down_time=0.12, after_sleep=0.7)
                continue
            if self._in_crown_world():
                self.send_key("l", down_time=0.12, after_sleep=0.6)
                if self.wait_ocr(*TITLE, match=CALENDAR, time_out=5):
                    return True
                continue  # 有限重试被加载过程吞掉的快捷键。
            return False
        return bool(self.ocr(*TITLE, match=CALENDAR))

    def _enter_crown(self):
        if not self._activity_click((0.65, 0.27, 0.97, 0.68), re.compile(r"搭配赛|Styling Contest", re.I)):
            return False
        if not self.wait_ocr(*TITLE, match=CROWN, time_out=6):
            return False
        if not self._category_title():
            if not self.wait_ocr(0.15, 0.54, 0.40, 0.67, match=CROWN_SELECT, time_out=4):
                return False
            self.sleep(1.5)
            self._crown_click_relative(0.258, 0.42, after_sleep=1.2)  # 入场动画结束后点击搭配赛图卡。
        return bool(self.wait_until(self._category_title, time_out=6))

    def _category_title(self):  # 从副标题识别赛区，不读取顶部图标名称。
        boxes = self.ocr(*CATEGORY_AREA, match=CATEGORY)
        return re.sub(r"\s+", "", boxes[0].name) if len(boxes) == 1 else None

    def _switch_category(self, key, old):
        for _ in range(2):
            self.send_key(key, down_time=0.12, after_sleep=0.65)
            changed = self.wait_until(lambda: (title if (title := self._category_title()) != old else None), time_out=2)
            if changed:
                self.sleep(1.2)
                return changed
        return None

    def _category_score(self):
        if not self.ocr(0.025, 0.80, 0.16, 0.853, match=CROWN_AWARD):
            return None
        values = [self._parse_score(box.name) for box in self.ocr(0.035, 0.845, 0.15, 0.89, match=FRACTION)]
        values = [value for value in values if value]
        return values[0] if len(values) == 1 else None

    def _require_foreground(self):
        if not self.hwnd.is_foreground():
            raise RuntimeError("游戏已失去前台焦点")

    @contextmanager
    def _hold_mouse(self, x, y, hover=0):
        self._require_foreground()
        self.move_relative(x, y)
        if hover:
            self.sleep(hover)
        self._require_foreground()
        try:
            self.mouse_down()
            yield
        finally:
            self.mouse_up()

    def _drag_stages(self, direction):
        start, end = (0.28, 0.78) if direction == "left" else (0.78, 0.28)
        with self._hold_mouse(start, 0.64):
            for step in range(1, 21):
                self._require_foreground()
                self.move_relative(start + (end - start) * step / 20, 0.64)
                self.sleep(0.025)
        self.sleep(0.7)

    def _visible_stages(self):
        stages = self.ocr(0.15, 0.21, 0.96, 0.57, match=CROWN_MATCH)
        return sorted(stages, key=self._crown_stage_number)

    def _inspect_category(self, title):
        checked_stages = set()
        locked = set()
        for direction in ("left", "right"):
            fingerprints = set()
            for _ in range(120):
                if self._category_title() != title:
                    return False
                score = self.wait_until(self._category_score, time_out=4)
                if not score:
                    self.info_set(title, "赛事嘉奖未识别")
                    return False
                self.info_set(title, f"{score[0]}/{score[1]}")
                if score[0] == score[1]:
                    return True
                self.sleep(0.8)
                stages = self._visible_stages()
                if not stages:
                    self.log_warning(f"{title}：未识别关卡，未完成检查。")
                    return False
                # “第1场”“第 1 場”“Round 1”都指同一关。只记录场次，不保存上次的位置。
                visible = [(self._crown_stage_number(box), box) for box in stages]
                checked_stages.update(number for number, box in visible
                                      if number not in checked_stages and self._crown_stage_was_challenged(box))
                if score[1] % 3 == 0 and all(n in checked_stages for n in range(1, score[1] // 3 + 1)):
                    self.info_set(title, f"{score[0]}/{score[1]}，全部场次已挑战")
                    return True

                candidate = next(((number, box) for number, box in visible
                                  if number not in locked and number not in checked_stages), None)
                if candidate:
                    number, target = candidate
                    locked.add(number)
                    self._crown_click_relative(target.center()[0] / self.width,
                                               min(target.y / self.height + 0.235, 0.75), after_sleep=0.7)
                    self.move_relative(0.50, 0.15)  # 详情展开后鼠标可能落在首通奖励上，移开以关闭遮住挑战按钮的物品说明。
                    self.sleep(0.4)
                    if self._activity_click((0.60, 0.75, 0.98, 0.98), START, timeout=4):
                        if not self._play_crown_rounds():
                            self.info_set(title, "挑战或退出未核验")
                            return False
                        if not self._restore_category(title):
                            return False
                        checked_stages.add(number)
                        after = self.wait_until(self._category_score, time_out=4)
                        if after and after[0] > score[0]:
                            locked.clear()
                        else:
                            self.log_info(f"{title} {target.name}：已挑战，未新增星数，继续下一关。")
                        fingerprints.clear()
                        continue
                    self.log_info("关卡入口未出现开始按钮：" + " | ".join(box.name for box in self.ocr(0.45, 0.15, 0.98, 0.98)))
                    if self._category_title() != title:
                        self.send_key("esc", down_time=0.12, after_sleep=0.6)
                        if self._category_title() != title:
                            return False
                    continue
                fingerprint = tuple((number, round(box.x / self.width * 50)) for number, box in visible)
                if fingerprint in fingerprints:
                    break
                fingerprints.add(fingerprint)
                self._drag_stages(direction)
        self.log_warning(f"{title}：仍有未挑战或未核验关卡。")
        return False

    @staticmethod
    def _crown_stage_number(stage):
        match = CROWN_MATCH.search(stage.name)
        return int(match[1] or match[2])

    def _restore_category(self, target):
        title = self._category_title()
        if title == target:
            return True
        if not title and (not self._open_crown_calendar() or not self._enter_crown()):
            return False
        return target in self._categories()

    def _crown_click_relative(self, x, y, down_time=0.12, after_sleep=0):
        with self._hold_mouse(x, y, hover=.08):
            self.sleep(down_time)
        self.sleep(after_sleep or 0.1)

    def _crown_click_box(self, box, down_time=0.12, after_sleep=0.5):
        x, y = box.center()
        self._crown_click_relative(x / self.width, y / self.height, down_time, after_sleep)

    def _activity_click(self, area, labels, timeout=4, delay=0.45):
        buttons = self.wait_ocr(*area, match=labels, time_out=timeout)
        if not buttons:
            return False
        self._crown_click_box(buttons[0], down_time=0.12, after_sleep=delay)
        return True

    def _crown_stage_was_challenged(self, stage):
        return self._crown_stage_star_count(stage) >= 1

    def _crown_stage_star_count(self, stage):
        frame = self.frame
        height, width = frame.shape[:2]
        x, y = stage.center()
        radius = round(width * 0.026)
        patch = frame[y + round(height * 0.017):y + round(height * 0.044), max(0, x - radius):x + radius]
        mask = cv2.inRange(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV), (12, 43, 178), (46, 255, 255))
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        minimum = max(7, width * height / 52000)
        return sum(component[cv2.CC_STAT_AREA] >= minimum for component in stats[1:])

    def _play_crown_rounds(self):
        if not self.wait_ocr(0.004, 0.20, 0.10, 0.27, match=EXIT_INSTANCE, time_out=30):  # 等待搭配赛场加载。
            return False
        for _ in range(3):
            if self.ocr(0.48, 0.20, 0.75, 0.61, match=TALK):
                break
            self.send_key("w", down_time=0.8, after_sleep=0.45)
        if not self.wait_ocr(0.48, 0.20, 0.75, 0.61, match=TALK, time_out=3):
            return False
        self.send_key("f", down_time=0.12, after_sleep=0.65)
        advance = next((box for box in self._crown_dialogue() if START.search(box.name)), None)
        if not advance:
            return False
        self._crown_click_box(advance, down_time=0.12, after_sleep=0.65)
        return self._crown_outfit() and self._finish_crown_round()

    def _finish_crown_round(self):
        leave_attempts = 0  # 限制同一退出选项的重试次数。
        for _ in range(60):  # 给结算动画和加载留出有界等待。
            if self._category_title():
                return True
            if self._in_crown_world():  # 世界 HUD 也出现在副本内，需要排除退出副本提示。
                self.sleep(1.5)
                return True
            if self._crown_settlement_visible():
                self.send_key("f", down_time=0.12, after_sleep=1.2)
                continue
            options = self.ocr(0.63, 0.44, 0.90, 0.82, match=["离开赛场", "Leave"])
            if options and leave_attempts < 2:  # 有明确退出选项时优先使用。
                self._crown_click_box(options[0], after_sleep=2)
                leave_attempts += 1
                continue  # 等待加载或后续确认。
            if self.ocr(0.22, 0.71, 0.47, 0.81, match=MIRROR) and not self.ocr(0.63, 0.44, 0.90, 0.82, match=START):
                self.send_key("f", down_time=0.12, after_sleep=0.7)
                continue  # 重新等待退出选项。
            if self.ocr(0.004, 0.20, 0.10, 0.27, match=EXIT_INSTANCE):
                return self._exit_crown_instance()
            self.sleep(0.5)  # 加载或短暂动画期间不盲按键。
        self.log_warning("结算恢复超时，未识别到可操作的奖励、离开选项或世界界面。")
        return False

    def _crown_dialogue(self):
        choices = (0.64, 0.48, 0.85, 0.73)
        labels = [START, "离开赛场", "Leave"]
        for _ in range(5):
            options = self.wait_ocr(*choices, match=labels, time_out=1.4)
            if options:
                return options
            if not self.ocr(0.22, 0.71, 0.47, 0.79, match=MIRROR):
                break
            self.send_key("f", down_time=0.12, after_sleep=0.55)
        return []

    def _crown_outfit(self):
        for label in (NEXT, CONFIRM_OUTFIT):
            if label == NEXT and self.ocr(0.025, 0.86, 0.20, 0.95, match=CONFIRM_OUTFIT):
                continue
            if not self._activity_click((0.48, 0.25, 0.72, 0.62), RECOMMEND, timeout=10, delay=1.1):
                return False
            if not self._activity_click((0.025, 0.86, 0.20, 0.95), label, timeout=5, delay=0.65):
                return False
        self._activity_click((0.86, 0.01, 0.995, 0.12), ["跳过全部", "Skip All"], timeout=9, delay=0.95)
        if self.wait_until(self._crown_result_visible, time_out=25):
            self._dismiss_crown_results()
            return True
        return bool(self.ocr(0.22, 0.71, 0.47, 0.79, match=MIRROR))

    def _crown_result_visible(self):
        return bool(self.ocr(0.70, 0.10, 0.90, 0.23, match=re.compile(r"总分|Total Score", re.I))
                    and self.ocr(0.78, 0.92, 0.995, 0.985, match=re.compile(r"空白.*继续|blank.*continue", re.I)))

    def _crown_settlement_visible(self):
        reward = self.ocr(0.40, 0.20, 0.61, 0.32, match=["恭喜获得", "Rewards Obtained", "Rewards Received"])
        return bool(reward or self._crown_result_visible())

    def _dismiss_crown_results(self):
        for _ in range(3):
            if self.ocr(0.38, 0.13, 0.63, 0.23, match=["评分详情", "Score Details"]):
                self._activity_click((0.40, 0.73, 0.60, 0.84), ["退出", "Exit"], delay=0.8)
                continue
            if not self._crown_settlement_visible():
                break
            self.send_key("f", down_time=0.12, after_sleep=2)

    def _exit_crown_instance(self):
        self.send_key("backspace", down_time=0.12, after_sleep=0.8)
        if self.ocr(0.25, 0.25, 0.75, 0.75, match=re.compile(r"退出|离开|Leave|Exit", re.I)):
            self._activity_click((0.25, 0.40, 0.78, 0.85), ["确认", "确定", "Confirm"], timeout=3, delay=0.8)
        return bool(self.wait_until(self._in_crown_world, time_out=25, settle_time=1))

    def _in_crown_world(self):
        return bool(self.ocr(0.77, 0.06, 0.84, 0.117, match=WORLD) and not self.ocr(0.004, 0.20, 0.10, 0.27, match=EXIT_INSTANCE))
