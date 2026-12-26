import re  # 匹配赛事名称与星数。

import cv2  # 检查关卡金色星标。

from src.tasks.MyBaseTask import MyBaseTask  # 独立的一次性任务。

TITLE = (0.04, 0.011, 0.32, 0.095)  # 页面标题。
CALENDAR = ["奇想日历", "Whim Calendar"]  # 日历标题。
FRACTION = re.compile(r"(\d+)\s*[/／]\s*(\d+)")  # 识别星星进度。
CROWN = ["奇迹之冠", "Mira Crown"]  # 赛事入口和子页面标题。
CROWN_SELECT = ["奇迹之冠搭配赛", "Mira Crown Styling Contest"]  # 赛事大厅左侧入口。
CROWN_MATCH = re.compile(r"[第弟]\s*(\d+)\s*[场場]|(?:Stage|Round)\s*(\d+)", re.I)  # 读取场次标题。
CROWN_AWARD = ["赛事嘉奖", "Competition Rewards"]  # 读取赛事总星数的区域标记。
START = re.compile(r"开始挑战|继续挑战|Start Challenge|Continue Challenge", re.I)  # 对话中可以进入搭配的选项。
RECOMMEND = ["推荐搭配", "Recommended Styling", "Recommended Outfit", "Auto Style"]  # 服装与祝福闪光都有该按钮。
NEXT = ["下一步", "Next"]  # 服装页进入祝福闪光页。
CONFIRM_OUTFIT = ["确认搭配", "Confirm Outfit", "Confirm Styling"]  # 确认参赛搭配。
WORLD = re.compile(r"奇想日历|Whim Calendar", re.I)  # 世界画面右上角的快捷入口。
EXIT_INSTANCE = re.compile(r"BACKSPACE|退格", re.I)  # 确认赛事副本已载入。
TALK = ["对话", "Talk"]  # 无限之镜的交互提示。
MIRROR = ["无限之镜", "Mirror of Infinity"]  # 只在赛场镜子对话中翻页。



CATEGORY = re.compile(r".+(?:搭配赛|巅峰赛|Styling Contest|Pinnacle Contest)", re.I)  # 从赛区标题发现分类，不固定数量。
CATEGORY_AREA = (0.06, 0.115, 0.60, 0.20)  # 可容纳较长的赛区名称。


class MiraCrownTask(MyBaseTask):  # 奇迹之冠与每日任务独立运行。
    def __init__(self, *args, **kwargs):  # 初始化独立任务卡片。
        super().__init__(*args, **kwargs)  # 保留框架生命周期。
        self.name = "Mira Crown"  # 提供独立入口。
        self.description = '完成尚未挑战的搭配关卡，领取赛事奖励。'  # 描述新的检查顺序。

    def run(self):  # 先查日历，再逐分类检查赛事嘉奖。
        if not self._open_crown_calendar():  # 支持从世界、日历或赛区启动。
            self.log_warning(self.tr("无法确认奇想日历，奇迹之冠任务已停止。"))  # 保留当前界面。
            return  # 不继续猜测入口。
        scores = self._calendar_scores()  # 分别读取搭配赛和巅峰赛。
        for name, score in scores.items():  # 显示两个独立进度。
            self.info_set(name, f"{score[0]}/{score[1]}" if score else self.tr("未识别"))  # 不将未知值视为满星。
        if all(score and score[0] == score[1] for score in scores.values()):  # 两种赛事均明确满星才提前结束。
            self.info_set("奇迹之冠", self.tr("日历两项均已满星"))  # 报告已核验状态。
            return  # 无需重复挑战。
        if not self._enter_crown():  # 从日历进入大厅，再进入搭配赛总览。
            self.log_warning(self.tr("未能进入奇迹之冠分类总览。"))  # 明确失败位置。
            return  # 停止导航。
        visited = set()  # 以完整赛区标题标识分类。
        completed = True  # 聚合每个分类的真实结果。
        for direction in ("q", "e"):  # 兼容循环切换和到边界停止的两种页签行为。
            traversed = set()  # 每个方向单独判断循环结束。
            for _ in range(40):  # 仅设异常保护上限，不写死四个分类。
                title = self._category_title()  # 读取实际选中的分类。
                if not title:  # 动画或 OCR 异常不能算作检查完成。
                    self.log_warning(self.tr("分类标题未识别，尚未完成全部分类检查。"))  # 保留可见页面。
                    return  # 停止误操作。
                if title in traversed:  # 已经绕回本方向处理过的分类。
                    break  # 此方向遍历结束。
                traversed.add(title)  # 记录当前方向的位置。
                if title not in visited:  # 两个方向不重复挑战同一分类。
                    visited.add(title)  # 保留已尝试分类。
                    completed = self._inspect_category(title) and completed  # 未满星时只打缺星关卡。
                    if self._category_title() != title:  # 失败后只有返回同一总览才允许继续。
                        self.log_warning(self.tr("未能返回赛区，剩余分类尚未检查。"))  # 不在副本中切换页签。
                        return  # 停止当前运行。
                if not self._switch_category(direction, title):  # 边界或输入无效时转向另一个方向。
                    break  # 不重复点击同一分类。
            else:  # 命中保护上限时不声称已遍历完。
                completed = False  # 标记仍有未核验分类。
        if len(visited) < 2:  # 当前游戏有多个分类，只看到一个说明切换未核验。
            completed = False  # 防止将输入失效误报为全部完成。
            self.log_warning(self.tr("未核验分类切换，请检查前台输入。"))  # 提示实际异常。
        self.info_set("奇迹之冠", self.tr("已检查 {count} 个分类；{result}").format(
            count=len(visited),
            result=self.tr("全部场次已挑战") if completed else self.tr("仍有未挑战或未核验项目")))  # 汇总实际结果。
        if self._open_crown_calendar():  # 结束时重新核对日历总进度。
            for name, score in self._calendar_scores().items():  # 用结算后的数值更新显示。
                self.info_set(name, f"{score[0]}/{score[1]}" if score else self.tr("未识别"))  # 记录真实星数。

    @staticmethod  # 星数解析可在无设备环境测试。
    def _parse_score(text):  # 只接受有效的当前值和正上限。
        match = FRACTION.search(text)  # 允许文字或图标包围分数。
        if match:  # 找到完整分数时才继续。
            current, total = map(int, match.groups())  # 提取数值。
            if 0 <= current <= total and total > 0:  # 排除 OCR 异常和未开放的零上限。
                return current, total  # 返回可核验的星数。
        return None  # 未识别不等于满星。

    def _calendar_scores(self):  # 按行标题关联分数，避免混淆两个赛事。
        boxes = self.ocr(0.65, 0.27, 0.97, 0.68)  # 限定奇迹之冠所在卡片。
        result = {}  # 保留两个赛事的独立识别状态。
        for name, pattern in (("搭配赛", r"搭配赛|Styling Contest"), ("巅峰赛", r"巅峰赛|Pinnacle Contest")):  # 两类总进度都检查。
            labels = [box for box in boxes if re.search(pattern, box.name, re.I)]  # 寻找实际行标题。
            values = []  # 只收集同一行有效分数。
            for label in labels:  # 兼容标题和分数被 OCR 合并的情况。
                for box in boxes:  # 同一行右侧才可能是对应计数。
                    if abs(box.center()[1] - label.center()[1]) < self.height * 0.018 and box.x >= label.x:  # 排除相邻赛事行。
                        value = self._parse_score(box.name)  # 核对数值有效性。
                        if value and value not in values:  # 排除重复识别。
                            values.append(value)  # 保存候选。
            result[name] = values[0] if len(values) == 1 else None  # 冲突或缺失时保留未知。
        return result  # 交给主流程决定是否需要进入。

    def _open_crown_calendar(self):  # 只关闭已确认的奇迹之冠菜单。
        if self.ocr(0.48, 0.25, 0.72, 0.62, match=RECOMMEND):  # 支持从中断的搭配页恢复。
            if not self._crown_outfit() or not self._finish_crown_round():  # 完成本场搭配和结算后再导航。
                return False  # 未核验本场结果时停止。
        self._dismiss_crown_results()  # 支持从成绩页及首次通关奖励恢复。
        if self.ocr(0.22, 0.71, 0.47, 0.79, match=MIRROR):  # 奖励关闭后可能仍处于镜子对话。
            options = self._crown_dialogue()  # 等待离开赛场选项。
            leave = next((box for box in options if box.name in ("离开赛场", "Leave")), None)  # 只退出本场。
            if not leave:  # 没有退出选项时保留对话。
                return False  # 不盲目选择继续挑战。
            self._crown_click_box(leave, after_sleep=1)  # 退出已完成赛场。
            self.wait_ocr(0.77, 0.06, 0.84, 0.117, match=WORLD, time_out=25)  # 等待世界加载。
        if self.ocr(0.004, 0.20, 0.10, 0.27, match=EXIT_INSTANCE):  # 尚在赛场时先退出副本。
            if not self._exit_crown_instance():  # 使用明确的退出快捷键和确认提示。
                return False  # 当前状态不可恢复时停止。
        for _ in range(4):  # 允许从关卡详情、总览和大厅返回。
            if self.ocr(*TITLE, match=CALENDAR):  # 日历已打开。
                return True  # 不再按快捷键。
            if self.ocr(*TITLE, match=CROWN):  # 当前是已知赛事菜单。
                self.send_key("esc", down_time=0.12, after_sleep=0.7)  # 退出一层。
                continue  # 重新核验页面。
            if self._in_crown_world():  # 排除同样带日历图标的赛场副本。
                self.send_key("l", down_time=0.12, after_sleep=0.6)  # 打开日历。
                if self.wait_ocr(*TITLE, match=CALENDAR, time_out=5):  # 刚出副本时 HUD 可能先于可交互状态出现。
                    return True  # 核验日历已经打开。
                continue  # 有限重试被加载过程吞掉的快捷键。
            return False  # 不从未知剧情或副本盲目导航。
        return bool(self.ocr(*TITLE, match=CALENDAR))  # 最后一次返回也需确认。

    def _enter_crown(self):  # 通过已观察到的日历入口和赛事大厅进入分类。
        if not self._activity_click((0.65, 0.27, 0.97, 0.68), re.compile(r"搭配赛|Styling Contest", re.I)):  # 点击对应日历行。
            return False  # 缺少入口时停止。
        if not self.wait_ocr(*TITLE, match=CROWN, time_out=6):  # 核验赛事大厅。
            return False  # 没有进入目标页面。
        if not self._category_title():  # 从大厅进入赛区。
            if not self.wait_ocr(0.15, 0.54, 0.40, 0.67, match=CROWN_SELECT, time_out=4):  # 先确认大厅搭配赛标签。
                return False  # 不在其他奇迹之冠页面点击。
            self.sleep(1.5)  # 大厅文字先于入场动画出现，等待入口真正可点击。
            self._crown_click_relative(0.258, 0.42, after_sleep=1.2)  # 入场动画结束后点击搭配赛图卡。
        return bool(self.wait_until(self._category_title, time_out=6))  # 等待赛区标题出现。

    def _category_title(self):  # 从副标题识别赛区，不读取顶部图标名称。
        boxes = self.ocr(*CATEGORY_AREA, match=CATEGORY)  # 仅识别带赛别的完整标题。
        return re.sub(r"\s+", "", boxes[0].name) if len(boxes) == 1 else None  # 规范空格用于去重。

    def _switch_category(self, key, old):  # 使用顶部明确显示的 Q/E 快捷键。
        for _ in range(2):  # 允许一次输入未被接收时重试。
            self.send_key(key, down_time=0.12, after_sleep=0.65)  # 前台切换一个分类。
            changed = self.wait_until(lambda: (title if (title := self._category_title()) != old else None), time_out=2)  # 以标题变化确认输入效果。
            if changed:  # 已到新分类。
                self.sleep(1.2)  # 等待赛区门的位置动画结束。
                return changed  # 返回实际标题。
        return None  # 边界或未确认输入，交给遍历逻辑处理。

    def _category_score(self):  # 只读取左下角赛事嘉奖下的星数。
        if not self.ocr(0.025, 0.80, 0.16, 0.853, match=CROWN_AWARD):  # 防止其他页面数字被误认为赛事进度。
            return None  # 当前总览未准备好。
        values = [self._parse_score(box.name) for box in self.ocr(0.035, 0.845, 0.15, 0.89, match=FRACTION)]  # 使用当前实机计数区域。
        values = [value for value in values if value]  # 过滤非法分数。
        return values[0] if len(values) == 1 else None  # 只接受唯一进度。

    def _drag_stages(self, direction):  # 使用框架前台鼠标实现横向拖动。
        start, end = (0.28, 0.78) if direction == "left" else (0.78, 0.28)  # 内容向右拖以查看左边关卡。
        self.move_relative(start, 0.64)  # 定位在赛事关卡画布。
        self.mouse_down()  # 按住左键开始拖动。
        try:  # 中途停止也要释放鼠标。
            for step in range(1, 21):  # 分帧发送位移，避开框架 PyDirect.swipe 的除零缺陷。
                if not self.hwnd.is_foreground():  # 防止失焦后向其他应用拖动。
                    raise RuntimeError(self.tr("游戏已失去前台焦点"))  # 终止当前操作。
                self.move_relative(start + (end - start) * step / 20, 0.64)  # 平滑横移到目标位置。
                self.sleep(0.025)  # 响应停止并让游戏处理输入。
        finally:  # 任务中断也执行清理。
            self.mouse_up()  # 确保不遗留鼠标按下状态。
        self.sleep(0.7)  # 等待惯性滚动和动画停止。

    def _visible_stages(self):  # 全宽读取关卡，包含画面右侧的待解锁场次。
        return sorted(self.ocr(0.15, 0.21, 0.96, 0.57, match=CROWN_MATCH), key=lambda box: int(CROWN_MATCH.search(box.name)[1] or CROWN_MATCH.search(box.name)[2]))  # 按数字而非屏幕深度排序。

    def _inspect_category(self, title):  # 左右扫描当前赛区并补足未满星关卡。
        attempted = set()  # 每个场次每次运行最多尝试一次，避免推荐分数不足时循环。
        checked_stages = set()  # 记录已有通关星数或本次已挑战的场次。
        locked = set()  # 当前尚不能进入的关卡在获得新星数后重新检查。
        for direction in ("left", "right"):  # 从当前视角向两端覆盖全部关卡。
            fingerprints = set()  # 用场次及位置判断翻页是否到头。
            for _ in range(120):  # 给新增关卡留出空间，同时限制异常运行。
                if self._category_title() != title:  # 所有动作之前校验当前分类。
                    return False  # 页面不符时停止。
                score = self.wait_until(self._category_score, time_out=4)  # 核验赛事嘉奖真实星数。
                if not score:  # 识别不到不能声称完成。
                    self.info_set(title, self.tr("赛事嘉奖未识别"))  # 留下明确状态。
                    return False  # 不猜测是否满星。
                self.info_set(title, f"{score[0]}/{score[1]}")  # 每次挑战后更新实际星数。
                if score[0] == score[1]:  # 满星分类无需翻页和重复挑战。
                    return True  # 当前分类已完成。
                self.sleep(0.8)  # 分类及关卡入场动画结束后再测量门的位置。
                stages = self._visible_stages()  # 读取当前画布。
                if not stages:  # 空画面不是翻页终点。
                    self.log_warning(self.tr("{title}：未识别关卡，未完成检查。").format(title=title))  # 报告识别失败。
                    return False  # 保留界面。
                for stage in stages:  # 记录实际看到的已挑战关卡。
                    if self._crown_stage_was_challenged(stage):  # 一颗星也满足本次推进策略。
                        checked_stages.add(self._crown_stage_number(stage))  # 按关卡序号去重。
                target = next((box for box in stages if box.name not in attempted | locked and not self._crown_stage_was_challenged(box)), None)  # 已有任意星数的关卡不重复挑战。
                if target:  # 优先挑战当前可见缺星场次。
                    locked.add(target.name)  # 当前画面不能进入时不反复点击。
                    self._crown_click_relative(target.center()[0] / self.width, min(target.y / self.height + 0.235, 0.75), down_time=0.12, after_sleep=0.7)  # 点击标题对应的门。
                    self.move_relative(0.50, 0.15)  # 详情展开后鼠标可能落在首通奖励上，移开以关闭遮住挑战按钮的物品说明。
                    self.sleep(0.4)  # 等悬浮说明消失后再读取按钮。
                    if self._activity_click((0.60, 0.75, 0.98, 0.98), START, timeout=4):  # 仅对已解锁场次开始挑战。
                        attempted.add(target.name)  # 已实际挑战的场次不重复尝试。
                        if not self._play_crown_rounds(re.compile(re.escape(title)), 1):  # 每次仅打一场，之后重新核对星数。
                            self.info_set(title, self.tr("挑战或退出未核验"))  # 不将提交搭配等同于通关。
                            return False  # 不在副本中盲目继续。
                        if not self._restore_category(title):  # 退出可能返回世界，重新打开原分类。
                            return False  # 未恢复时停止。
                        checked_stages.add(self._crown_stage_number(target))  # 已挑战并完成结算，不因缺星重打。
                        after = self.wait_until(self._category_score, time_out=4)  # 取得挑战后的实际进度。
                        if after and after[0] > score[0]:  # 获得新星可能解锁后续关卡。
                            locked.clear()  # 重新允许尝试之前锁定的门。
                        else:  # 推荐搭配未提高星数时记录实际结果。
                            self.log_info(self.tr("{title} {stage}：已挑战，未新增星数，继续下一关。").format(title=title, stage=target.name))  # 按用户要求不追求满星。
                        fingerprints.clear()  # 返回总览可能重置横向滚动位置。
                        continue  # 重新核对分数和当前可见场次。
                    self.log_info(self.tr("关卡入口未出现开始按钮：{buttons}").format(buttons=" | ".join(box.name for box in self.ocr(0.45, 0.15, 0.98, 0.98))))  # 保留实际页面文案诊断版式差异。
                    if self._category_title() != title:  # 没有开始按钮的详情页需要关闭。
                        self.send_key("esc", down_time=0.12, after_sleep=0.6)  # 返回已知的关卡总览。
                        if self._category_title() != title:  # 再次核验返回结果。
                            return False  # 保留未知页面。
                    continue  # 继续检查同屏其他场次。
                fingerprint = tuple((box.name, round(box.x / self.width * 50)) for box in stages)  # 位置变化用于确认横向移动。
                if fingerprint in fingerprints:  # 当前方向已经没有新的画布内容。
                    break  # 换另一个方向检查。
                fingerprints.add(fingerprint)  # 保存已看到的位置。
                self._drag_stages(direction)  # 前台横向滑动一次。
        if set(range(1, score[1] // 3 + 1)).issubset(checked_stages):  # 已遍历到本赛区全部场次。
            self.info_set(title, self.tr("{current}/{total}，全部场次已挑战").format(current=score[0], total=score[1]))  # 将挑战完成与满星明确区分。
            return True  # 不要求为剩余特殊条件重复挑战。
        self.log_warning(self.tr("{title}：仍有未挑战或未核验关卡。").format(title=title))  # 保留真实未完成状态。
        return False  # 不把已扫描误报为满星。

    @staticmethod  # 提取统一的关卡序号用于遍历去重。
    def _crown_stage_number(stage):  # 兼容中英文场次文本。
        match = CROWN_MATCH.search(stage.name)  # 读取现有匹配的数字。
        return int(match[1] or match[2])  # 取实际命中的语言分组。

    def _restore_category(self, target):  # 战斗退出后的恢复仅用于同一分类。
        if self._category_title() == target:  # 已经直接回到原赛区。
            return True  # 不重复导航。
        if not self._category_title() and (not self._open_crown_calendar() or not self._enter_crown()):  # 世界退出需要重新进入。
            return False  # 当前状态无法恢复。
        for key in ("q", "e"):  # 兼容有边界的分类条。
            seen = set()  # 防止循环页签无限切换。
            for _ in range(40):  # 不依赖分类数量。
                title = self._category_title()  # 读取当前真实分类。
                if title == target:  # 找回原分类。
                    return True  # 可以重新检查赛事嘉奖。
                if not title or title in seen:  # 未识别或已经绕回。
                    break  # 换方向或返回失败。
                seen.add(title)  # 记录当前位置。
                if not self._switch_category(key, title):  # 到边界时换方向。
                    break  # 不盲目连续发送键盘输入。
        return False  # 原分类尚未恢复。

    def _crown_click_relative(self, x, y, down_time=0.12, after_sleep=0):  # 使用实际跨帧按下，避免框架忽略 down_time。
        if not self.hwnd.is_foreground():  # 仅操作游戏前台。
            raise RuntimeError(self.tr("游戏已失去前台焦点"))  # 不把输入发往其他窗口。
        self.move_relative(x, y)  # 将客户区相对坐标换算为鼠标位置。
        self.sleep(0.08)  # 等待鼠标悬停状态更新。
        self.mouse_down()  # 使用框架 PyDirect 的独立按下操作。
        try:  # 中断也释放鼠标。
            self.sleep(down_time)  # 使游戏至少有数帧接收点击。
        finally:  # 清理按键状态。
            self.mouse_up()  # 发出独立松开事件。
        self.sleep(after_sleep or 0.1)  # 使下一次识别读取新画面。

    def _crown_click_box(self, box, down_time=0.12, after_sleep=0.5):  # OCR 按钮也使用相同的前台点击方式。
        x, y = box.center()  # 使用识别框中心。
        self._crown_click_relative(x / self.width, y / self.height, down_time, after_sleep)  # 共用跨帧点击。

    def _activity_click(self, area, labels, timeout=4, delay=0.45):  # 共用带 OCR 校验的前台按钮点击。
        buttons = self.wait_ocr(*area, match=labels, time_out=timeout)  # 边等待动画边验证按钮。
        if not buttons:  # 未确认目标时保持当前界面。
            return False  # 由玩法流程报告具体失败。
        self._crown_click_box(buttons[0], down_time=0.12, after_sleep=delay)  # 点击已识别的按钮。
        return True  # 点击已发送，页面变化由调用方确认。

    def _crown_stage_is_perfect(self, stage):  # 检测总览每道门下方三颗金星。
        return self._crown_stage_star_count(stage) >= 3  # 满星用于信息展示。

    def _crown_stage_was_challenged(self, stage):  # 按用户要求，有通关星数就继续下一关。
        return self._crown_stage_star_count(stage) >= 1  # 不为特殊穿搭条件重复挑战。

    def _crown_stage_star_count(self, stage):  # 检测总览门上方实际亮起的星数。
        height, width = self.frame.shape[:2]  # 使用当前客户区换算星星标记大小。
        x, y = stage.center()  # 取场次标题中心。
        patch = self.frame[y + round(height * 0.017):y + round(height * 0.044), max(0, x - round(width * 0.026)):x + round(width * 0.026)]  # 裁剪标题下的星标条。
        mask = cv2.inRange(cv2.cvtColor(patch, cv2.COLOR_BGR2HSV), (12, 43, 178), (46, 255, 255))  # 排除未获得的暗色星星。
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask)  # 计算可辨别的独立星形区域。
        minimum = max(7, width * height / 52000)  # 缩放后保留大于最小面积的星形。
        return sum(component[cv2.CC_STAT_AREA] >= minimum for component in stats[1:])  # 返回金星数量供不同进度判断使用。

    def _play_crown_rounds(self, title, limit):  # 在实机无限之镜对话中处理连续场次。
        if not self.wait_ocr(0.004, 0.20, 0.10, 0.27, match=EXIT_INSTANCE, time_out=30):  # 等待搭配赛场加载。
            return False  # 未确认在搭配赛副本内。
        for _ in range(3):  # 从入口向无限之镜走近。
            if self.ocr(0.48, 0.20, 0.75, 0.61, match=TALK):  # 停在可以对话的距离。
                break  # 避免穿过交互点。
            self.send_key("w", down_time=0.8, after_sleep=0.45)  # 使用已验证的前进方向。
        if not self.wait_ocr(0.48, 0.20, 0.75, 0.61, match=TALK, time_out=3):  # 交互前再次核对提示。
            return False  # 无法定位无限之镜。
        self.send_key("f", down_time=0.12, after_sleep=0.65)  # 打开镜子对话。
        for _ in range(limit):  # 地区场次上限防止对话回到旧关时无限重复。
            options = self._crown_dialogue()  # 读取开始、继续或离开赛场选项。
            if not options:  # 已完成最后一场时可能直接退出。
                break  # 下面检查退出后的实际页面。
            advance = next((box for box in options if START.search(box.name)), None)  # 只开始新场次或继续。
            if not advance:  # 没有下一场时由退出逻辑处理。
                break  # 避免反复点击重新挑战。
            self._crown_click_box(advance, down_time=0.12, after_sleep=0.65)  # 进入本场搭配。
            if not self._crown_outfit():  # 服装和祝福闪光分别选推荐再确认。
                break  # 按钮不明确时保留失败状态。
        return self._finish_crown_round()  # 持续识别成绩、奖励、对话及加载，不把单帧空白当作退出失败。

    def _finish_crown_round(self):  # 处理结算状态变化直到回到世界或赛区。
        leave_attempts = 0  # 限制同一退出选项的重试次数。
        for _ in range(60):  # 给结算动画和加载留出有界等待。
            if self._category_title():  # 已经直接回到赛区。
                return True  # 上层会核对具体赛区和星数。
            if self._in_crown_world():  # 世界 HUD 也出现在副本内，需要排除退出副本提示。
                self.sleep(1.5)  # 等待快捷键恢复可用。
                return True  # 之后重新打开日历。
            reward = self.ocr(0.40, 0.20, 0.61, 0.32, match=["恭喜获得", "Rewards Obtained", "Rewards Received"])  # 处理晚于成绩页面出现的奖励。
            if reward or self._crown_result_visible():  # 只有确认结算页才继续。
                self.send_key("f", down_time=0.12, after_sleep=1.2)  # 关闭当前结算层。
                continue  # 再次识别实际页面。
            options = self.ocr(0.63, 0.44, 0.90, 0.82, match=["离开赛场", "Leave"])  # 结算选项数不同会改变离开按钮的高度。
            if options and leave_attempts < 2:  # 有明确退出选项时优先使用。
                self._crown_click_box(options[0], after_sleep=2)  # 退出当前场次。
                leave_attempts += 1  # 防止持续重复点击。
                continue  # 等待加载或后续确认。
            if self.ocr(0.22, 0.71, 0.47, 0.81, match=MIRROR) and not self.ocr(0.63, 0.44, 0.90, 0.82, match=START):  # 无选项的镜子对白可以翻页。
                self.send_key("f", down_time=0.12, after_sleep=0.7)  # 推进已确认的结算对白。
                continue  # 重新等待退出选项。
            if self.ocr(0.004, 0.20, 0.10, 0.27, match=EXIT_INSTANCE):  # 直接回到赛场时使用退出快捷键。
                return self._exit_crown_instance()  # 该方法核验返回世界。
            self.sleep(0.5)  # 加载或短暂动画期间不盲按键。
        self.log_warning(self.tr("结算恢复超时，未识别到可操作的奖励、离开选项或世界界面。"))  # 给出实际失败范围。
        return False  # 保留画面供诊断。

    def _crown_dialogue(self):  # 仅在无限之镜的对话提示出现时翻页。
        choices = (0.64, 0.48, 0.85, 0.73)  # 选项出现在角色左上对话区。
        labels = [START, "离开赛场", "Leave"]  # 不包含重新挑战。
        for _ in range(5):  # 兼容起始、通关和跳过后的不同对话长度。
            options = self.wait_ocr(*choices, match=labels, time_out=1.4)  # 进入选项后不再翻页。
            if options:  # 确认对话选项出现。
                return options  # 由调用方按选项推进。
            if not self.ocr(0.22, 0.71, 0.47, 0.79, match=MIRROR):  # 只在能看见无限之镜名字时翻页。
                break  # 避免其他场景误按 F。
            self.send_key("f", down_time=0.12, after_sleep=0.55)  # 继续当前镜子对话。
        return []  # 未出现下一场入口。

    def _crown_outfit(self):  # 使用游戏内推荐通过服装和祝福闪光两页。
        for area, label in (((0.48, 0.25, 0.72, 0.62), NEXT), ((0.48, 0.25, 0.72, 0.62), CONFIRM_OUTFIT)):  # 关卡目标文字换行会使推荐按钮下移。
            if label == NEXT and self.ocr(0.025, 0.86, 0.20, 0.95, match=CONFIRM_OUTFIT):  # 若已在祝福闪光页，不重复执行服装步骤。
                continue  # 从当前搭配阶段恢复。
            if not self._activity_click(area, RECOMMEND, timeout=10, delay=1.1):  # 等待该页自己的推荐搭配。
                return False  # 不提交当前未核验的搭配。
            if not self._activity_click((0.025, 0.86, 0.20, 0.95), label, timeout=5, delay=0.65):  # 点击左下角下一步或确认搭配。
                return False  # 避免点击默认搭配选框。
        self._activity_click((0.86, 0.01, 0.995, 0.12), ["跳过全部", "Skip All"], timeout=9, delay=0.95)  # 可跳过时缩短评分动画。
        if self.wait_until(self._crown_result_visible, time_out=25):  # 等待带继续提示的成绩页面。
            self._dismiss_crown_results()  # 首次通关还有一层奖励页，也需要关闭。
            return True  # 对话和星数由后续步骤核验。
        return bool(self.ocr(0.22, 0.71, 0.47, 0.79, match=MIRROR))  # 兼容直接进入镜子结算对话的场次。

    def _crown_result_visible(self):  # 通过总分及继续提示确认成绩页面。
        return bool(self.ocr(0.70, 0.10, 0.90, 0.23, match=re.compile(r"总分|Total Score", re.I)) and self.ocr(0.78, 0.92, 0.995, 0.985, match=re.compile(r"空白.*继续|blank.*continue", re.I)))  # 限定到实机结果页，避免关闭其他弹窗。

    def _dismiss_crown_results(self):  # 依次处理成绩和首次通关奖励。
        for _ in range(3):  # 最多处理成绩、奖励及后续提示。
            if self.ocr(0.38, 0.13, 0.63, 0.23, match=["评分详情", "Score Details"]):  # 失败结算可能先显示评分明细弹窗。
                self._activity_click((0.40, 0.73, 0.60, 0.84), ["退出", "Exit"], delay=0.8)  # 先关闭明细，避免继续键在弹窗内无效。
                continue  # 重新识别成绩页。
            reward = self.ocr(0.40, 0.20, 0.61, 0.32, match=["恭喜获得", "Rewards Obtained", "Rewards Received"])  # 首次通关奖励标题。
            if not self._crown_result_visible() and not reward:  # 只关闭明确识别的结算页。
                break  # 世界或对话不继续按 F。
            self.send_key("f", down_time=0.12, after_sleep=2)  # 按实机继续提示关闭一层并等待结算对话载入。

    def _exit_crown_instance(self):  # 从已确认的赛场退回世界。
        self.send_key("backspace", down_time=0.12, after_sleep=0.8)  # 使用赛场左侧的退出快捷键。
        if self.ocr(0.25, 0.25, 0.75, 0.75, match=re.compile(r"退出|离开|Leave|Exit", re.I)):  # 确认出现退出副本的弹窗。
            self._activity_click((0.25, 0.40, 0.78, 0.85), ["确认", "确定", "Confirm"], timeout=3, delay=0.8)  # 只确认已经主动请求的退出。
        return bool(self.wait_until(self._in_crown_world, time_out=25, settle_time=1))  # 必须确认已离开副本，不能只看右上角日历图标。

    def _in_crown_world(self):  # 区分大世界与也有日历快捷键的赛场。
        return bool(self.ocr(0.77, 0.06, 0.84, 0.117, match=WORLD) and not self.ocr(0.004, 0.20, 0.10, 0.27, match=EXIT_INSTANCE))  # 赛场有 Backspace 退出提示。
