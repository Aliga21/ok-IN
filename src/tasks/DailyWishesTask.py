import re  # 匹配界面短语和心愿进度。
from dataclasses import dataclass  # 保留两类日常各自的页面坐标。
from pathlib import Path  # 根据项目路径加载月卡识别图。

import cv2  # 识别朝夕心愿右侧的圆形奖励图标。

from src.tasks.DailyActivities import DailyActivities, MAP, TITLE  # 执行实机核验过的试炼和星海路径。
from src.tasks.LoginTask import LoginTask  # 复用现有的进服输入方式。
from src.tasks import MaterialEscalation as escalation
from src.tasks.MyBaseTask import MyBaseTask  # 使用项目的一次性任务基类。


LOGIN_TEXT = ["点击进入游戏", "Tap to Enter Game", "Click to Enter Game"]  # 匹配已登录角色的进服入口。
CALENDAR_TITLE = ["奇想日历", "Whim Calendar"]  # 匹配日历页标题。
DETAIL_TITLE = ["每日灵感", "Daily Inspiration"]  # 匹配包含两个日常标签的实机页面。
PEAR_PAL = ["美鸭梨", "Pear-Pal"]  # 匹配 Esc 菜单的标题。
DIG_TITLE = ["美鸭梨挖掘", "Dig, Pear-Pal!"]  # 匹配游戏中的挖掘入口和页面标题。
DIG_RESULTS = ["挖掘产出", "Digging Results"]  # 匹配实机收获结算弹窗。
DIG_HARVEST = ["一键收获", "键收获", "Harvest All"]  # 兼容实机 OCR 漏读“一”。
DIG_REPEAT = ["再次挖掘", "Dig Again"]  # 复用游戏提供的原队列续挖操作。
DIG_QUEUE = re.compile(r"(\d+)\s*[/／]\s*(\d+)")  # 从队列文字中读取占用格数和上限。
JOURNEY_TITLE = ["奇迹之旅", "Mira Journey"]  # 匹配 J 打开的通行证标题。
JOURNEY_CLAIM = ["一键领取", "键领取", "Claim All"]  # 兼容实机 OCR 漏读“一”。
JOURNEY_REWARD_POPUP = ["恭喜获得", "Rewards Obtained", "Rewards Received"]  # 识别等级奖励结算弹窗。
WEEKLY_TASKS = ["本周任务", "Weekly Tasks"]  # 匹配旅行任务的周任务页签。
SEASON_TASKS = ["本期任务", "Season Tasks", "Seasonal Tasks"]  # 匹配旅行任务的本期页签。
SCORE = re.compile(r"^([0-5]00|0)/500$")  # 只接受游戏实际使用的积分档位。
PHOTO_WISH = re.compile(r"(?:0/1.{0,4}(?:张)?照片|(?:take|capture).*0/1.*photo)", re.I)  # 识别尚未完成的单张拍照心愿。
CONTINUE = re.compile(r"空白(?:区域|处).*继续|(?:blank|empty).*continue", re.I)  # 匹配明确的继续提示。
MONTHLY_REWARD = re.compile(r"闪闪宝藏罐已开启|满月回馈剩[余餘]|shining treasure jar.*open", re.I)  # 实机奖励页的专属文字。
MONTHLY_INTRO_IMAGE = Path(__file__).resolve().parents[2] / "assets" / "monthly_gift_intro.png"  # 裁自实机第一屏的睡鸭面部。
STAR_BELL_TASK = re.compile(r"召唤摇铃|流转之枢|summon.*bell", re.I)  # 匹配当天的召唤摇铃任务。
STAR_PLACE_TASK = re.compile(r"放置.{0,16}摆饰|place.*(?:decoration|ornament)", re.I)  # 匹配当天的放置摆饰任务。
STAR_LIKE_TASK = re.compile(r"星绘图册.{0,24}点赞|like.*lookbook|lookbook.*like", re.I)  # 匹配当天的图册点赞任务。
STAR_UNFINISHED = re.compile(r"(?:^|[^\d])0\s*[/／]\s*1(?:[^\d]|$)")  # 仅处理游戏标为 0/1 的支线。
STAR_DETAIL_SCORE = re.compile(r"^[1-5]00$")  # 详情右侧显示刷新后的当前积分。


@dataclass(frozen=True)  # 两个页面共享流程，但坐标和道具不同。
class DailyPage:  # 所有坐标量自 1920×1080 的游戏客户区。
    name: str  # 日常的显示名称。
    entrance_y: int  # 奇想日历卡片中心高度。
    tab_x: int  # 详情页标签中心横坐标。
    reward_top: int  # 右侧第一档圆心。
    ticket_y: int  # 右侧一键完成道具中心高度。
    ticket_name: tuple[str, str]  # 一键完成道具的中英文名称。
    task_points: tuple[tuple[int, int], ...]  # 详情里的六个任务卡片中心。
    text_left: float  # 底部任务描述的起始位置。


WISHES = DailyPage(  # 标记实机朝夕心愿布局。
    "朝夕心愿", 501, 842, 269, 791, ("逐愿之行", "Wishward Journey"),  # 使用朝夕心愿的入口和道具名称。
    ((268, 365), (548, 590), (790, 365), (1115, 480), (1340, 658), (1555, 383)),  # 六个心愿瓶，包括暖暖的初始心愿。
    0.282,  # 底部描述位于任务积分图标右侧。
)  # 结束朝夕心愿布局。
STARLIT = DailyPage(  # 标记实机星海拾光布局。
    "星海拾光", 879, 1084, 249, 771, ("星途之证", "Starbound Token"),  # 使用星海拾光的入口和道具名称。
    ((447, 455), (694, 459), (930, 440), (1154, 426), (1366, 446), (1593, 431)),  # 六个星海任务卡片。
    0.332,  # 星海任务描述比朝夕心愿稍靠右。
)  # 结束星海拾光布局。


class DailyWishesTask(DailyActivities, MyBaseTask):  # 在现有一次性任务中处理每日各项目。
    def __init__(self, *args, **kwargs):  # 初始化任务显示信息。
        super().__init__(*args, **kwargs)  # 初始化框架任务状态。
        self.name = "Daily Inspiration"  # 设置与游戏菜单一致的名称。
        self.description = '完成每日心愿和星海任务，领取奖励，续派挖掘，并使用剩余体力。'  # 描述完整的每日流程。
        self.default_config.update({"Inspect Only": False, "Use Daily Completion Items": False, "Allow Lookbook Likes": False})  # 单独设置点赞与道具消耗。
        self.config_description["Inspect Only"] = "Read both daily lists without doing tasks, claiming rewards, or using items."  # 为已完成账号提供巡检模式。
        self.config_description["Use Daily Completion Items"] = "Use one owned completion item for each unfinished daily category when available."  # 说明每类只消耗一张现有道具。
        self.config_description["Allow Lookbook Likes"] = "Allow one like on a Lookbook creation when it is an unfinished Starlit Moments task."  # 说明每次运行的点赞范围。
        self.default_config.update(escalation.DEFAULTS)
        self.config_type[escalation.PRODUCT] = {'type': 'drop_down', 'options': list(escalation.PRODUCTS)}
        self.config_type[escalation.FILTER] = {
            'type': 'drop_down', 'options': list(escalation.FILTERS), 'sub_configs': escalation.FILTERS,
        }
        for key in (escalation.PIECES, escalation.WEIGHT):
            self.config_type[key] = {'min': 1, 'max': escalation.MAX_STOCK}
        self._monthly_intro = cv2.imread(str(MONTHLY_INTRO_IMAGE), cv2.IMREAD_GRAYSCALE) if MONTHLY_INTRO_IMAGE.is_file() else None  # 加载不含账号信息的图像局部。
        from src.tasks.TaskPresentation import apply_task_presentation
        apply_task_presentation(self)

    def run(self):  # 从进服页、世界或日历页运行。
        self.info_set("当前步骤", self.tr("检查游戏状态"))
        if self.ocr(0.25, 0.67, 0.75, 0.85, match=LOGIN_TEXT):  # 仅在识别到保存角色的入口时尝试自动进服。
            login = self.get_task_by_class(LoginTask)  # 获取已载入用户配置的登录任务。
            if not login or not login.run(accept_agreement=False):  # 复用登录任务的二次校验和点击。
                self.log_warning(self.tr("未能操作进服入口，请检查游戏窗口或手动进服。"))  # 报告进服失败。
                return  # 保持在当前页面。
            if not self.wait_until(self._login_closed, time_out=15, settle_time=1.2):  # 等待进服入口持续消失。
                self.log_warning(self.tr("点击后仍停在进服页，请检查游戏是否接收输入。"))  # 区分输入失败和加载等待。
                return  # 停止向仍在进服页的游戏发送按键。
        self.info_set("当前步骤", self.tr("月卡奖励"))
        if not self._claim_monthly_gift():  # 优先处理已经显示的月卡弹窗。
            return  # 弹窗未处理时不能打开奇想日历。
        if not self.config.get("Inspect Only"):
            self.info_set("当前步骤", self.tr("无畏心芒试炼"))
        if not self.config.get("Inspect Only") and not self._daily_heart_trial():  # 满分后仍需独立清理试炼次数。
            self.log_warning(self.tr("无畏心芒试炼未能核验，继续前先确认奇想日历。"))  # 记录实际中断步骤。
            if not self._recover_daily_calendar():  # 只从已识别的幻境界面返回。
                return  # 未知状态不继续发送游戏输入。
        for page in (WISHES, STARLIT):  # 依次处理大地图和星海日常。
            self.info_set("当前步骤", self.tr(page.name))
            if not self._process_page(page):  # 页面无法确认时停止流程。
                if self._recover_daily_calendar() and self._process_page(page):
                    continue  # 已知页面恢复后只重试一次。
                self.log_warning(self.tr("无法核验「{page}」页面或进度，请查看当前界面。").format(page=self.tr(page.name)))  # 报告具体卡住的页面。
                return  # 停止后续输入。
        if not self.config.get("Inspect Only"):  # 巡检模式继续跳过所有领奖动作。
            if self.info.get('无畏心芒试炼') == self.tr('已领完 3/3'):
                self.info_set("当前步骤", self.tr("素材激化"))
                exchanged = escalation.escalate_remaining(self)
                if not self._recover_daily_calendar():
                    self.log_warning(self.tr('素材激化后未能返回日历，后续领奖已暂停。'))
                    return
                if exchanged and not self._process_page(WISHES):
                    return  # 消耗体力后重新核对150体力目标和奖励。
            else:
                self.info_set('素材激化', self.tr('等待心芒试炼核验，暂不消耗剩余体力'))
            if "月卡奖励" not in self.info:  # 没有出现弹窗时也给出本次检查结果。
                self.info_set("月卡奖励", self.tr("未显示领取弹窗"))  # 区分领取成功和未出现弹窗。
            self.info_set("当前步骤", self.tr("美鸭梨挖掘"))
            if self._handle_pear_pal_digging():  # 检查已经完成的挖掘并返回世界。
                self.info_set("当前步骤", self.tr("奇迹之旅"))
                self._claim_mira_journey()  # 完成日常检查后再领取通行证奖励。
                self.info_set("当前步骤", self.tr("每周免费礼包"))
                self._claim_weekly_shop_gift()

    def _claim_weekly_shop_gift(self):
        """每天检查每周礼包，是否可领以商店实际状态为准。"""
        from src.tasks.WeeklyShopGift import claim_weekly_gift
        return claim_weekly_gift(self)

    def _sees_monthly_reward(self):  # 用专属文案识别月卡第二屏。
        return bool(self.ocr(0.36, 0.21, 0.76, 0.37, match=MONTHLY_REWARD) or self.ocr(0.46, 0.54, 0.67, 0.66, match=MONTHLY_REWARD))  # 奖励标题或剩余天数均可确认。

    def _sees_monthly_intro(self):  # 比对只有图案的月卡首屏。
        if self._monthly_intro is None:  # 文件缺失时仍能识别带字的奖励第二屏。
            return False  # 不把未知图案当作月卡。
        height, width = self.frame.shape[:2]  # 获取实际客户区分辨率。
        crop = self.frame[int(height * 0.34):int(height * 0.64), int(width * 0.41):int(width * 0.66)]  # 只在画面中央查找鸭子面部。
        region = cv2.resize(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), (480, 324), interpolation=cv2.INTER_AREA)  # 对齐不同分辨率的截图。
        for scale in (1.0, 0.92, 1.08):  # 给图案入场动画少量尺寸容差。
            sample = cv2.resize(self._monthly_intro, None, fx=scale, fy=scale, interpolation=cv2.INTER_LINEAR)  # 调整参考图尺寸。
            match = cv2.matchTemplate(region, sample, cv2.TM_CCOEFF_NORMED)  # 对比灰度纹理以兼容亮度变化。
            if cv2.minMaxLoc(match)[1] >= 0.84:  # 只接受高相似度的面部纹样。
                return True  # 找到月卡第一屏视觉标志。
        return False  # 中央没有匹配的图案。

    def _monthly_continue_hint(self):  # 识别月卡右下角显示的 F／空白区域继续。
        return self.ocr(0.79, 0.92, 0.99, 0.975, match=CONTINUE)  # 限定到实机提示的位置。

    def _claim_monthly_gift(self):  # 处理进服或跨日弹出的已开通月卡奖励。
        if not self._monthly_continue_hint():  # 普通世界界面没有这条提示。
            return True  # 无需操作即可继续日常。
        reward_visible = self._sees_monthly_reward()  # 支持任务从奖励第二屏开始。
        if not reward_visible and not self._sees_monthly_intro():  # 同时验证月卡特有文字或图案。
            return True  # 其他继续提示交给原流程。
        if self.config.get("Inspect Only"):  # 巡检模式保持月卡界面。
            self.log_warning(self.tr("月卡弹窗阻挡奇想日历，请先处理弹窗后再巡检。"))  # 说明此时无法只读进入日历。
            return False  # 不发送领奖按键。
        if not reward_visible:  # 第一屏需要先打开宝藏罐。
            self.send_key("f", down_time=0.08, after_sleep=0.7)  # 使用实机显示的前台快捷键。
            if not self.wait_until(self._sees_monthly_reward, time_out=6):  # 确认看到了发放奖励的第二屏。
                self.log_warning(self.tr("已尝试开启月卡宝藏罐，但未确认奖励画面。"))  # 保留异常界面核对。
                return False  # 不盲目连续按键。
        if not self.wait_until(self._monthly_continue_hint, time_out=4):  # 等待第二屏可以关闭。
            self.log_warning(self.tr("已显示月卡奖励，但未找到关闭提示。"))  # 区分领取和界面关闭问题。
            return False  # 不在提示未出现时发键。
        self.send_key("f", down_time=0.08, after_sleep=0.65)  # 关闭确认过的奖励第二屏。
        if not self.wait_until(lambda: not self._sees_monthly_reward(), time_out=5, settle_time=0.35):  # 验证奖励画面已持续消失。
            self.log_warning(self.tr("月卡奖励已显示，但奖励界面仍未关闭。"))  # 提示日常流程被阻挡。
            return False  # 保留月卡画面。
        self.info_set("月卡奖励", self.tr("已领取"))  # 在每日行程显示结果。
        self.log_info(self.tr("已领取月卡奖励并返回游戏。"))  # 只在奖励第二屏出现后报告成功。
        return True  # 继续后续日常。

    def _leave_daily_pages(self):  # 从日常详情或日历退出到世界快捷键可用的界面。
        if self.ocr(0, 0, 0.20, 0.12, match=DETAIL_TITLE) and not self._return_to_calendar():  # 先从详情返回奇想日历。
            return False  # 未确认上一层页面时停止。
        if self.ocr(0, 0, 0.20, 0.12, match=CALENDAR_TITLE):  # 只在确认是日历时按返回键。
            self.send_key("esc", down_time=0.08, after_sleep=0.55)  # 返回世界。
        return True  # 可以使用世界快捷键。

    def _handle_pear_pal_digging(self):  # 收获完成的挖掘，复用原物资和时长续挖。
        if not self.ocr(0, 0, 0.2, 0.12, match=DIG_TITLE):  # 兼容已经打开挖掘页的情况。
            if not self._leave_daily_pages():  # 先退出日常详情和日历。
                return False  # 未知界面不继续输入。
            if not self.ocr(0, 0, 0.2, 0.12, match=PEAR_PAL):  # 只有未打开美鸭梨时才按 Esc。
                self.send_key("esc", down_time=0.08, after_sleep=0.65)  # 打开美鸭梨菜单。
            if not self.wait_ocr(0, 0, 0.2, 0.12, match=PEAR_PAL, time_out=4):  # 核验菜单标题。
                self.log_warning(self.tr("未打开美鸭梨菜单，无法检查挖掘。"))  # 报告导航失败。
                return False  # 当前界面不明。
            entries = self.wait_ocr(0.07, 0.20, 0.54, 0.80, match=DIG_TITLE, time_out=3)  # 只在菜单图标区寻找挖掘。
            if not entries:  # 入口可能仍锁定或处于其他菜单页。
                self.log_warning(self.tr("当前美鸭梨菜单未显示挖掘入口。"))  # 记录这次未能检查。
                return self._close_pear_pal_menu()  # 退出已知菜单，继续奇迹之旅。
            self.click_box(entries[0], relative_y=-1.5, after_sleep=1.0)  # 点击 OCR 标签上方的挖掘图标。
            if not self.wait_ocr(0, 0, 0.2, 0.12, match=DIG_TITLE, time_out=4):  # 只在确认挖掘页面后继续。
                self.log_warning(self.tr("未进入美鸭梨挖掘页面。"))  # 报告入口点击失败。
                return False  # 保留游戏画面。
        expected = None  # 直接从收获弹窗开始时，收获前的数量未知。
        if not self.ocr(0.39, 0.18, 0.61, 0.34, match=DIG_RESULTS):  # 尚未进入收获结算时才检查完成按钮。
            queue = self._pear_pal_dig_queue()  # 记录收获前的队列数量。
            harvest = self.ocr(0.89, 0.68, 0.995, 0.79, match=DIG_HARVEST)  # 可收获时右侧显示“一键收获”。
            if not harvest:  # 没有完成的队列时保持现有安排。
                if queue is not None:  # 能读取队列时区分挖掘中和空闲。
                    status = (self.tr("挖掘中 {used}/{total}").format(used=queue[0], total=queue[1])
                              if queue[0] else self.tr("队列空闲"))  # 显示当前状态。
                    self.info_set("美鸭梨挖掘", status)  # 在任务面板显示状态。
                self.log_info(self.tr("美鸭梨挖掘没有待收获的队列。"))  # 挖掘中和空闲都无需操作。
                return self._leave_pear_pal_digging()  # 返回世界。
            expected = queue[0] if queue is not None else None  # 续挖后应恢复原有占用数量。
            self.click_relative(0.946, 0.706, after_sleep=1.0)  # 按实机位置点击文字上方的金色收获按钮。
            if not self.wait_ocr(0.39, 0.18, 0.61, 0.34, match=DIG_RESULTS, time_out=5):  # 确认收获结算已打开。
                self.log_warning(self.tr("未确认美鸭梨挖掘的收获结果。"))  # 避免重复点击收获。
                return False  # 保留当前画面。
        previous = self._pear_pal_dig_queue()  # 读取收获后仍在挖掘的队列数量。
        actions = self.wait_ocr(0.49, 0.68, 0.68, 0.82, match=DIG_REPEAT, time_out=4)  # 只识别结算弹窗的再次挖掘按钮。
        if previous is None or not actions:  # 需要明确的续挖按钮和作为基线的队列数量。
            self.log_warning(self.tr("未确认美鸭梨再次挖掘的按钮或队列数量。"))  # 保留收获结算供核对。
            return False  # 不选择新的挖掘项目。
        target = expected if expected is not None and expected > previous[0] else previous[0] + 1  # 缺少收获前数量时至少确认新增一项。
        self.click_box(actions[0], after_sleep=0.9)  # 续挖刚收获的物资及原时长。
        resumed = self.wait_until(lambda: (current := self._pear_pal_dig_queue()) and current[0] >= target and current, time_out=5)  # 等待队列恢复预期数量。
        if not resumed:  # 结算后队列应回补刚才收获的项目。
            self.log_warning(self.tr("已操作再次挖掘，但未确认队列恢复到 {target} 项。").format(target=target))  # 程序不将点击等同于续挖成功。
            return False  # 保留可能出现的提示。
        self.info_set("美鸭梨挖掘", self.tr("已收获并续挖"))  # 在日常任务面板报告成功。
        self.log_info(self.tr("美鸭梨挖掘已收获并续挖，队列 {used}/{total}。").format(used=resumed[0], total=resumed[1]))  # 记录队列验证结果。
        return self._leave_pear_pal_digging()  # 返回世界并继续通行证。

    def _pear_pal_dig_queue(self):  # 读取队列占用数量和上限。
        for box in self.ocr(0.88, 0.145, 0.994, 0.215):  # 只读取挖掘页面右侧的队列标题。
            match = DIG_QUEUE.search(box.name)  # 支持文字和数字分框。
            if match and 0 <= int(match[1]) <= int(match[2]):  # 排除不符合队列规则的数字。
                return int(match[1]), int(match[2])  # 保留零队列状态。
        return None  # 无法确认队列数量。

    def _leave_pear_pal_digging(self):  # 从挖掘先返回美鸭梨，再返回世界。
        self.send_key("esc", down_time=0.08, after_sleep=0.55)  # 关闭挖掘页。
        if not self.wait_ocr(0, 0, 0.2, 0.12, match=PEAR_PAL, time_out=1.5):  # 等待挖掘页切换回菜单。
            if self.ocr(0, 0, 0.2, 0.12, match=DIG_TITLE):  # 入场动画可能吞掉首次 Esc。
                self.click_relative(0.036, 0.047, after_sleep=0.65)  # 点击实机左上角返回箭头。
        if not self.wait_ocr(0, 0, 0.2, 0.12, match=PEAR_PAL, time_out=4):  # 确认已经回到菜单。
            self.log_warning(self.tr("未确认从美鸭梨挖掘返回菜单。"))  # 报告返回失败。
            return False  # 不继续发送快捷键。
        return self._close_pear_pal_menu()  # 关闭已确认的菜单。

    def _close_pear_pal_menu(self):  # 关闭已确认的美鸭梨菜单。
        self.send_key("esc", down_time=0.08, after_sleep=0.65)  # 返回游戏世界。
        closed = self.wait_until(lambda: not self.ocr(0, 0, 0.2, 0.12, match=PEAR_PAL), time_out=4)  # 等待菜单标题消失。
        if not closed:  # 菜单可能尚未接收按键。
            self.log_warning(self.tr("美鸭梨菜单未关闭。"))  # 记录界面停留位置。
        return bool(closed)  # 只有退出菜单后才继续通行证。

    def _claim_mira_journey(self):  # 先领旅行任务阅历，再领升级后的旅行秘宝。
        if not self._open_mira_journey():  # 确认通行证页面已打开。
            self.log_warning(self.tr("未打开奇迹之旅，未核验通行证奖励。"))  # 报告打开失败。
            return  # 不在其他界面点击领奖。
        if not self._open_journey_tab("e", ["旅行任务", "Journey Tasks"], (0.14, 0.34, 0.25, 0.51), WEEKLY_TASKS):  # 用本周任务标签确认旅行任务页。
            self.log_warning(self.tr("未识别到奇迹之旅的旅行任务页。"))  # 报告任务页定位失败。
            return  # 避免在未知页继续。
        for name, labels in (("本周任务", WEEKLY_TASKS), ("本期任务", SEASON_TASKS)):  # 分别查看两类任务。
            tabs = self.ocr(0.14, 0.34, 0.25, 0.51, match=labels)  # 将点击限制在左侧任务分类。
            if not tabs:  # 分类无法识别时停止领奖流程。
                self.log_warning(self.tr("未识别到奇迹之旅的{page}。").format(page=self.tr(name)))  # 记录未核验的分类。
                return  # 不猜测分类位置。
            self.click_box(tabs[0], after_sleep=0.65)  # 前台切换到对应任务分类。
            if not self._claim_journey_page(name):  # 等待本次领取结算。
                return  # 领取结果未核验时不切换下一页。
        if not self._open_journey_tab("q", ["旅行秘宝", "Journey Treasures"], (0.13, 0.43, 0.23, 0.54), ["旅途序曲", "Journey Overture"]):  # 用奖励档位标签确认秘宝页。
            self.log_warning(self.tr("未识别到奇迹之旅的旅行秘宝页。"))  # 报告等级奖励页定位失败。
            return  # 避免在旅行任务页误判等级奖励。
        if self._claim_journey_page("旅行秘宝"):  # 领取当前已解锁的等级奖励。
            self.info_set("奇迹之旅", self.tr("已检查可领奖励"))  # 为日常任务补充通行证状态。

    def _open_mira_journey(self):  # 从已知日常页面返回世界，再按 J。
        if self.ocr(0, 0, 0.20, 0.12, match=JOURNEY_TITLE):  # 兼容已经打开通行证的状态。
            return True  # 可以直接查看通行证标签。
        if not self._leave_daily_pages():  # 顺序检查日常页面并返回世界。
            return False  # 未确认上一层页面时停止。
        self.send_key("j", down_time=0.08, after_sleep=1.5)  # 打开通行证并等待入场动画释放页签输入。
        return bool(self.wait_ocr(0, 0, 0.20, 0.12, match=JOURNEY_TITLE, time_out=5))  # 用左上标题验证切换完成。

    def _open_journey_tab(self, key, labels, marker_area, marker):  # 切换旅行任务或旅行秘宝并验证页面内容。
        if self.ocr(*marker_area, match=marker):  # 已在目标页时直接复用。
            return True  # 避免不必要的切换。
        self.send_key(key, down_time=0.08, after_sleep=0.7)  # 用实机显示的 Q／E 快捷键切页。
        if self.wait_ocr(*marker_area, match=marker, time_out=1.6):  # 检查快捷键是否生效。
            return True  # 目标页已出现。
        tabs = self.ocr(0.38, 0.012, 0.61, 0.11, match=labels)  # 快捷键被动画吞掉时读取顶部标签。
        if not tabs:  # 没有看到准备点击的标签。
            return False  # 保留当前画面。
        self.move(*tabs[0].center())  # 先移动鼠标以便游戏更新悬停状态。
        self.sleep(0.18)  # 等待前台光标到达控件。
        self.click_box(tabs[0], after_sleep=0.7)  # 使用确认过的顶部页签补一次切换。
        return bool(self.wait_ocr(*marker_area, match=marker, time_out=4))  # 验证目标页独有文字。

    def _claim_journey_page(self, name):  # 只处理通行证底部的“一键领取”按钮。
        if not self.ocr(0, 0, 0.20, 0.12, match=JOURNEY_TITLE):  # 点击前再次确认仍处于奇迹之旅。
            self.log_warning(self.tr("奇迹之旅{page}页失去焦点或被覆盖。").format(page=self.tr(name)))  # 说明无法继续核验。
            return False  # 避免在切换后的界面点击。
        buttons = self.ocr(0.52, 0.86, 0.73, 0.98, match=JOURNEY_CLAIM)  # 领奖按钮在购买入口左侧的独立区域。
        if not buttons:  # 没有可领取内容时实机界面会隐藏按钮。
            self.log_info(self.tr("奇迹之旅{page}未显示可领奖励。").format(page=self.tr(name)))  # 记录空奖状态。
            return True  # 继续检查其他页签。
        self.click_box(buttons[0], after_sleep=1.0)  # 前台点击一次“一键领取”。
        result = self.wait_until(self._journey_claim_result, time_out=5, settle_time=0.3)  # 等待任务阅历结算或等级奖励弹窗。
        if result == "popup" and self._close_journey_reward_popup():  # 关闭已确认的等级奖励弹窗。
            result = "cleared"  # 弹窗关闭且领取按钮已消失。
        if result == "cleared":  # 确认通行证页面恢复且领取按钮持续消失。
            self.log_info(self.tr("已领取奇迹之旅{page}奖励。").format(page=self.tr(name)))  # 仅在游戏反馈生效后报告成功。
            return True  # 继续检查下一页。
        self.log_warning(self.tr("未确认奇迹之旅{page}领奖完成。").format(page=self.tr(name)))  # 保留失败画面供核对。
        return False  # 避免重复点击。

    def _journey_claim_result(self):  # 区分结算弹窗、已返回通行证和处理中。
        if self.ocr(0.40, 0.18, 0.61, 0.34, match=JOURNEY_REWARD_POPUP):  # 优先识别上层奖励标题。
            return "popup"  # 后面的通行证文字仍可能被 OCR 读到。
        if self.ocr(0, 0, 0.20, 0.12, match=JOURNEY_TITLE) and not self.ocr(0.52, 0.86, 0.73, 0.98, match=JOURNEY_CLAIM):  # 同时校验标题和领奖状态。
            return "cleared"  # 没有再显示领取按钮。
        return None  # 页面正在更新或未识别。

    def _close_journey_reward_popup(self):  # 结束等级奖励结算。
        if not self.wait_ocr(0.80, 0.92, 0.99, 0.975, match=CONTINUE, time_out=4):  # 等待右下的 F／空白区域继续提示。
            return False  # 未识别到可关闭的提示时保留画面。
        self.send_key("f", down_time=0.08, after_sleep=0.65)  # 使用实机提示的前台 F 键关闭弹窗。
        return bool(self.wait_until(lambda: self._journey_claim_result() == "cleared", time_out=5, settle_time=0.3))  # 确认弹窗消失并回到领奖后的通行证。

    def _process_page(self, page):  # 读取一个日常标签并按配置处理。
        if not self._open_calendar():  # 打开两种日常共用的奇想日历。
            return False  # 保留当前画面。
        progress = self.wait_until(lambda: self._calendar_progress(page), time_out=5)  # 等到卡片显示积分或完成勾选。
        if progress is None:  # 确认游戏实际显示的进度。
            return False  # 未确认的页面不发送点击。
        inspect_only = self.config.get("Inspect Only")  # 巡检模式即使满档也要打开详情。
        if (inspect_only or not progress[1]) and not self._open_detail(page):  # 仅为巡检和未完成的日常进入详情。
            return False  # 详情未确认时停止输入。
        score = progress[0]  # 只使用日历卡片实际识别的分数。
        if inspect_only:  # 巡检模式逐个读取当天的任务说明。
            self._read_tasks(page)  # 只切换卡片并记录识别结果。
        elif not progress[1]:  # 只有尚未显示完成勾选时处理任务和领取。
            texts = self._read_tasks(page)  # 记录待处理目标。
            if score < 500 and self.config.get("Use Daily Completion Items"):  # 仅在开启时使用已有道具。
                self._use_ticket(page)  # 检测持有数量和显式使用按钮。
            elif score < 500 and page is WISHES and any(re.search(r'祝福闪光.*0\s*/\s*1.*次', text) for text in texts):
                if not self._complete_blessing_once():
                    self.log_warning(self.tr('祝福闪光快速挑战未完成，保留真实每日积分。'))
                if not self._recover_daily_calendar():
                    return False
            elif score < 500 and page is WISHES and any(PHOTO_WISH.search(s.replace(" ", "")) for s in texts):  # 只在大地图尝试通用拍照心愿。
                if not self._return_to_calendar():  # 从详情确认返回日历。
                    return False  # 避免在未知页面启动相机。
                self.send_key("esc", after_sleep=0.7)  # 从日历返回世界。
                self._take_photo()  # 尝试拍照后重新核对积分。
            elif score < 500 and page is STARLIT:  # 星海只选择当前出现并且已支持的短任务。
                if not self._finish_simple_star_tasks(score):  # 每次操作后从实机核对分数。
                    return False  # 当前界面或进度无法核验。
            if not self._open_calendar():  # 刷新使用道具或任务执行后的状态。
                return False  # 保留可能仍在处理的弹窗。
            progress = self.wait_until(lambda: self._calendar_progress(page), time_out=5)  # 获取刷新后的状态。
            if progress is None:  # 不能从操作次数推断实际积分。
                return False  # 报告状态未核验。
            score = progress[0]  # 记录游戏实际显示的分数。
            if not progress[1]:  # 完成勾选出现后跳过领奖点击。
                if not self._open_detail(page):  # 重新进入对应的领奖页。
                    return False  # 不在日历上猜测奖档坐标。
                if page is STARLIT:  # 星海日历卡片可能比详情页晚刷新一层。
                    score = self._star_detail_score() or score  # 以实际详情 badge 的分数为准。
                self._claim_rewards(page, score)  # 处理当前亮起的奖档。
        self.info_set(page.name, f"{score}/500")  # 在任务面板显示两种日常的实际积分。
        if score < 500:  # 未达到满档时保留任务页。
            self.log_warning(self.tr("{page}当前 {score}/500，仍有待完成的任务。").format(page=self.tr(page.name), score=score))  # 如实报告剩余日常。
        else:  # 只有游戏积分满档才报告完成。
            self.log_info(self.tr("{page}积分已达 500/500。").format(page=self.tr(page.name)))  # 区分积分完成与奖励核验。
        return True  # 本页已巡检，可以进入另一类日常。

    def _finish_simple_star_tasks(self, score):  # 按实际任务和积分选择能最短完成的已支持项。
        actions = [(STAR_PLACE_TASK, self._star_place), (STAR_BELL_TASK, self._star_bell)]  # 优先尝试 200 分摆饰，再补摇铃。
        if self.config.get("Allow Lookbook Likes"):  # 用户主动开启时允许 200 分的点赞备选。
            actions.insert(0, (STAR_LIKE_TASK, self._star_like))  # 优先执行无需前往特定地图的选项。
        if score <= 200:  # 起始分低时先用摇铃进入星海，适合后续摆放。
            actions.sort(key=lambda item: item[0] is not STAR_BELL_TASK)  # 保持另外两项的原顺序。
        for pattern, action in actions:  # 每个任务最多尝试一次。
            if score >= 500:  # 达到领奖门槛即停止做任务。
                break  # 保留其余任务未做。
            if not self._select_unfinished_star_task(pattern):  # 只执行今天确实出现的未完成目标。
                continue  # 尝试下一项。
            if not action():  # 执行经核验的任务入口与前台操作。
                self.log_warning(self.tr("星海任务未执行完成，匹配规则 {pattern}。").format(pattern=pattern.pattern))  # 记录失败的是哪个选项。
            if not self._recover_daily_calendar() or not self._open_detail(STARLIT):  # 返回详情触发服务器积分刷新。
                return False  # 保留未知状态。
            score = self._star_detail_score() or score  # 只依据游戏显示的积分决定是否停下。
        return True  # 详情状态已刷新，可返回日历领奖。

    def _star_detail_score(self):  # 读取右侧奖励栏中唯一的当前积分数字。
        boxes = self.ocr(0.845, 0.19, 0.891, 0.65, match=STAR_DETAIL_SCORE)  # 只识别当前积分小标签。
        return int(boxes[0].name) if len(boxes) == 1 else None  # 读不到时保留先前已核验分数。

    def _select_unfinished_star_task(self, pattern):  # 在当天六张任务卡中定位目标。
        for x, y in STARLIT.task_points:  # 扫描实际显示的卡片，支持任务位置变化。
            if not self._tab_selected(STARLIT):  # 避免误操作其他页面。
                return False  # 当前页面未核验。
            self.click_relative(x / 1920, y / 1080, after_sleep=0.5)  # 查看卡片进度。
            text = " ".join(box.name for box in self.ocr(STARLIT.text_left, 0.821, 0.866, 0.922, threshold=0.66))  # 读取任务说明。
            if pattern.search(text) and STAR_UNFINISHED.search(text):  # 仅选择状态为 0/1 的任务。
                return True  # 停留在待操作卡片。
        return False  # 今天没有对应可做任务。

    def _recover_daily_calendar(self):  # 从每日流程可能打开的已知菜单逐层返回。
        from src.tasks.DailyActivities import MONSTER_REALM, REALMS  # 使用活动页对应的标题。
        known_pages = [MONSTER_REALM] + REALMS + MAP + PEAR_PAL + ["祝福闪光幻境", "Realm of Eureka", "星绘图册", "Lookbook", "详情界面", "Details"]  # 只关闭可确认的菜单。
        for _ in range(5):  # 限制菜单回退次数。
            if not self.ocr(*TITLE, match=known_pages):  # 世界或日历详情由已有打开方法处理。
                break  # 避免对未知页面连续发送 Esc。
            self.send_key("esc", after_sleep=0.65)  # 只退出一个已知层级。
        if self.ocr(*TITLE, match=CALENDAR_TITLE + DETAIL_TITLE) or self.ocr(0.60, 0.06, 0.88, 0.13, match=re.compile('奇想日历|Whim Calendar')):
            return self._open_calendar()  # 回到奇想日历。
        return False  # 当前状态无法核验。

    def _login_closed(self):  # 检查是否已经离开进服页。
        return not self.ocr(0.25, 0.67, 0.75, 0.85, match=LOGIN_TEXT)  # 检测固定位置的进服提示是否消失。

    def _calendar_progress(self, page):  # 读取卡片的积分或实机上替代积分的完成勾选。
        delta = (page.entrance_y - 501) / 1080  # 两张日常卡片使用相同的内部布局。
        for box in self.ocr(0.34, 0.46 + delta, 0.47, 0.54 + delta, threshold=0.65):  # 先读取明确的数字积分。
            match = SCORE.fullmatch(re.sub(r"\s+", "", box.name).replace("／", "/"))  # 允许 OCR 在斜杠附近插入空格。
            if match:  # 仅接受符合档位的分数。
                return int(match[1]), False  # 数字状态下仍可能有可领取奖励。
        height, width = self.frame.shape[:2]  # 将勾选区域换算为实际画面大小。
        stamp = self.frame[int(height * (0.445 + delta)):int(height * (0.524 + delta)), int(width * 0.375):int(width * 0.442)]  # 裁剪卡片右下角勾选图案。
        green = cv2.inRange(cv2.cvtColor(stamp, cv2.COLOR_BGR2HSV), (32, 75, 48), (92, 255, 225))  # 提取完成印记的绿色。
        if cv2.countNonZero(green) / green.size > 0.13:  # 要求有足够面积的绿色印记。
            return 500, True  # 卡片已切换为完成状态。
        return None  # 识别失败时由上层停止或重试。

    def _open_calendar(self):  # 从世界、日历或详情定位日历。
        self._dismiss_continue()  # 先关闭已确认的奖励遮罩，再检查底层标题。
        if self.ocr(0, 0, 0.2, 0.12, match=CALENDAR_TITLE):  # 先检查日历是否已打开。
            return True  # 保持现有页面。
        if self.ocr(0, 0, 0.2, 0.12, match=DETAIL_TITLE):  # 详情页可以直接返回日历。
            return self._return_to_calendar()  # 等待返回操作生效。
        for _ in range(6):  # 给进服加载留出有上限的等待时间。
            if not self._claim_monthly_gift():  # 角色载入后可能才弹出月卡，因此在日历重试前再检查。
                return False  # 月卡未处理时停止导航。
            self._dismiss_continue()  # 处理明确标识的过场继续提示。
            self.send_key("l", down_time=0.08, after_sleep=0.45)  # 使用 PC 默认的奇想日历快捷键。
            if self.wait_ocr(0, 0, 0.2, 0.12, match=CALENDAR_TITLE, time_out=6):  # 等到日历标题出现。
                return True  # 避免再次按 L 关闭日历。
        return False  # 日历始终未打开。

    def _return_to_calendar(self):  # 从详情页返回上一层。
        self._dismiss_continue()
        if self.ocr(0, 0, 0.2, 0.12, match=CALENDAR_TITLE):
            return True
        self.send_key("esc", after_sleep=0.5)  # 执行前台 Esc。
        return bool(self.wait_ocr(0, 0, 0.2, 0.12, match=CALENDAR_TITLE, time_out=5))  # 确认返回的实际页面。

    def _open_detail(self, page):  # 从已确认的日历进入指定日常详情。
        if not self.ocr(0, 0, 0.2, 0.12, match=DETAIL_TITLE):
            if not self.ocr(0, 0, 0.2, 0.12, match=CALENDAR_TITLE):
                return False
            self.click_relative(303 / 1920, page.entrance_y / 1080, after_sleep=1.3)
        if not self.wait_ocr(0, 0, 0.2, 0.12, match=DETAIL_TITLE, time_out=6):  # 等待每日灵感标题出现。
            return False  # 前台点击未生效或当前页面异常。
        for _ in range(2):
            if self.wait_until(lambda: self._tab_selected(page), time_out=2):
                return True
            if not self.ocr(0, 0, 0.2, 0.12, match=DETAIL_TITLE):
                return False
            self.send_key("e" if page is STARLIT else "q", down_time=0.12, after_sleep=0.8)
        return bool(self.wait_until(lambda: self._tab_selected(page), time_out=3))

    def _tab_selected(self, page):  # 判断指定标签是否呈现实机金色选中背景。
        height, width = self.frame.shape[:2]  # 获取游戏客户区大小。
        x = page.tab_x / 1920  # 换算标签中心到相对横坐标。
        strip = self.frame[int(height * 0.072):int(height * 0.089), int(width * (x - 0.045)):int(width * (x + 0.045))]  # 在文字下方采样高亮背景。
        gold = cv2.inRange(cv2.cvtColor(strip, cv2.COLOR_BGR2HSV), (10, 25, 135), (42, 245, 255))  # 查找实机选中状态的金色。
        return cv2.countNonZero(gold) / gold.size > 0.40  # 排除未选中标签的暗色背景。

    def _reward_rows(self, page):  # 识别详情页纵向排列的可领奖档。
        height, width = self.frame.shape[:2]  # 取得当前截图分辨率。
        left, top = int(width * 0.907), int(height * 0.203)  # 定位右侧奖励条的左上角。
        region = self.frame[top:int(height * 0.69), left:int(width * 0.966)]  # 保留各档奖励周围的边缘。
        region = cv2.resize(region, (113, 526))  # 还原参考分辨率的奖励图标尺度。
        hsv = cv2.cvtColor(region, cv2.COLOR_BGR2HSV)  # 分离色相和亮度。
        mask = cv2.inRange(hsv, (0, 0, 125), (30, 255, 255))  # 取出与可领奖励相符的亮色部分。
        circles = cv2.HoughCircles(mask, cv2.HOUGH_GRADIENT, 1, 65, param1=60, param2=12, minRadius=24, maxRadius=38)  # 检测约三十像素半径的奖档图标。
        if circles is None:  # 没有奖档圆环。
            return {}  # 上层等待或停止。
        rows = {}  # 以从上到下的奖档序号记录实际圆心。
        for x, y, _ in circles[0]:  # 遍历检测到的圆心。
            y_ref = top * 1080 / height + y  # 换算为参考坐标。
            row = round((y_ref - page.reward_top) / 105)  # 找到最接近的实际奖档。
            if 0 <= row < 5 and abs(page.reward_top + row * 105 - y_ref) <= 15 and 30 < x < 77:  # 过滤不在实际列和行内的圆。
                rows[row] = ((left / width) + x / 1920, y_ref / 1080)  # 保存检测结果的相对位置。
        return rows  # 返回可领候选。

    def _claim_rewards(self, page, score):  # 只在识别到详情和可领外圈时点击。
        if score == 0:  # 零分时未达到任何奖档。
            return  # 不操作奖励栏。
        for _ in range(5):  # 最多处理五个奖励档位。
            if not self._tab_selected(page):  # 每次点击前都确认还是指定的日常标签。
                self.log_warning(self.tr("奖励操作后离开了{page}页，未核验剩余奖励。").format(page=self.tr(page.name)))  # 说明核验被中断。
                return  # 避免在弹窗或其他页面继续点击。
            ready = {row: point for row, point in self._reward_rows(page).items() if score >= (5 - row) * 100}  # 排除积分尚未达到的档位。
            if not ready:  # 没有识别到可领奖励。
                return  # 已领取或当前没有可领档位。
            row = min(ready)  # 每次优先处理最上方的可领图标。
            self.click_relative(*ready[row], after_sleep=0.8)  # 点击识别到的奖档中心。
            self._dismiss_continue()  # 关闭明确标有继续提示的领奖弹窗。
            if not self.wait_until(lambda: self._tab_selected(page), time_out=4):
                if not self._open_calendar() or not self._open_detail(page):
                    self.log_warning(self.tr("{page}领奖后未能恢复详情，奖励状态未核验。").format(page=self.tr(page.name)))
                    return
            if self._tab_selected(page) and row in self._reward_rows(page):  # 检查同一奖档是否仍亮起。
                self.log_warning(self.tr("点击后仍检测到同一档奖励，已停止重复点击。"))  # 报告领奖结果未核验。
                return  # 防止反复点击同一目标。

    def _read_tasks(self, page):  # 前台依次选择六个卡片并记录底部说明。
        tasks = []  # 仅保存实际读取到的不同任务文本。
        for index, (x, y) in enumerate(page.task_points, start=1):  # 按页面从左至右检查卡片。
            if not self._tab_selected(page):  # 每次点击前检查仍在同一标签。
                break  # 避免在界面改变后误点。
            self.click_relative(x / 1920, y / 1080, after_sleep=0.65)  # 用前台点击选择卡片并等待详情动画。
            boxes = self.ocr(page.text_left, 0.821, 0.866, 0.922, threshold=0.66)  # 只读取底部任务描述。
            text = " ".join(box.name for box in sorted(boxes, key=lambda box: (box.y, box.x))).strip()  # 将两行说明合并为一条。
            if text and text not in tasks:  # 点击后文字有变化才作为新条目。
                tasks.append(text)  # 保存识别结果供拍照匹配。
                self.log_info(self.tr("{page} {index}/6 {description}").format(page=self.tr(page.name), index=index, description=text))  # 把内容写入任务日志供巡检。
        if len(tasks) < len(page.task_points):  # 说明 OCR 未读到全部不同条目。
            self.log_warning(self.tr("{page}读取到 {found}/{total} 条不同任务说明。").format(
                page=self.tr(page.name), found=len(tasks), total=len(page.task_points)))  # 避免误报已完整巡检。
        return tasks  # 上层使用已识别的任务内容。

    def _use_ticket(self, page):  # 使用一张已经持有的一键完成道具。
        y = page.ticket_y / 1080  # 将实机道具中心换算为相对坐标。
        count = self.ocr(0.917, y + 0.030, 0.956, y + 0.071, match=re.compile(r"^[1-9]\d*\s*[/／]\s*1$"))  # 库存不足或识别不到时跳过。
        if not count or not self._tab_selected(page):  # 确认道具所在标签和数量。
            return  # 不点击无道具的入口。
        self.click_relative(1798 / 1920, y, after_sleep=0.5)  # 打开道具使用弹窗。
        name = re.compile("|".join(map(re.escape, page.ticket_name)), re.I)  # OCR 可在说明句中发现道具名。
        if not self.wait_ocr(0.23, 0.19, 0.78, 0.78, match=name, time_out=3):  # 将确认操作限制在指定道具的弹窗。
            self.log_warning(self.tr("未核验{name}弹窗。").format(name=self.tr(page.ticket_name[0])))  # 提示道具流程未确认。
            return  # 保留当前界面。
        buttons = self.wait_ocr(0.27, 0.47, 0.76, 0.86, match=["使用", "确认使用", "确认", "Use", "Confirm"], time_out=3)  # 等待明确的使用动作。
        if buttons:  # 只在弹窗按钮被识别时操作一次。
            self.click_box(buttons[0], after_sleep=0.9)  # 使用现有道具后等待结算。
            self._dismiss_continue()  # 处理带明确继续提示的奖励页。

    def _take_photo(self):  # 使用 PC 默认相机快捷键拍一张日常照片。
        self.send_key("p", down_time=0.08, after_sleep=0.5)  # 打开大喵相机。
        photo_labels = ["拍照", "拍摄", "相机设置", "相机", "Camera", "Take Photo"]  # 用相机操作文字确认模式。
        if not self.wait_ocr(match=photo_labels, time_out=5):  # 等到相机显示可操作文字。
            self.log_warning(self.tr("未确认进入相机，跳过拍照。"))  # 保留未知场景以便核对。
            return  # 避免在世界中误发空格。
        self.send_key("space", down_time=0.08, after_sleep=1.2)  # 使用默认快门并等待预览。
        self.send_key("esc", after_sleep=0.6)  # 退出拍照预览或相机。
        if self.ocr(match=photo_labels):  # 若一次返回仅关闭了预览，则再退出相机。
            self.send_key("esc", after_sleep=0.6)  # 回到游戏世界等待重新打开日历。

    def _dismiss_continue(self):  # 只有出现明确的继续提示才处理覆盖层。
        for _ in range(3):
            hint = self.ocr(0.47, 0.57, 0.99, 0.99, match=CONTINUE)
            reward = self.ocr(0.25, 0.08, 0.78, 0.40, match=JOURNEY_REWARD_POPUP)
            if not hint or not reward:
                return  # 普通页面的继续文案和月卡交给各自流程。
            self.send_key("f", down_time=0.12, after_sleep=0.9)
