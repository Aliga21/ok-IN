import re  # 匹配中英文剧情提示。
import time  # 使用单调时钟限制点击频率。

from src.tasks.AutomaticTask import AutomaticTask


CONTINUE_TEXT = ["空白区域继续", "Click Blank Area to Continue"]  # 保留现有提示的默认配置。
CONTINUE_HINT = re.compile(r'^.{0,12}?(?:空白\s*区域\s*继续|Click\s+Blank\s+Area\s+to\s+Continue)\s*$', re.I)
STORY_SKIP = re.compile(  # 匹配带或不带按键标记的完整控件文案。
    r"^.{0,12}?"  # 兼容 OCR 对斜杠前按键图标的识别差异。
    r"(?:跳\s*过(?:剧情|对话)?|skip(?:\s+(?:story|dialogue|cutscene))?)$",  # 匹配中英文跳过提示。
    re.I,  # 英文不区分大小写。
)  # 结束剧情控件匹配。
STORY_MODE = re.compile(r"^(?:手动|自动|manual|auto)(?:播放(?:中)?|\s+play(?:ing)?)?$", re.I)  # 确认左上角显示剧情播放模式。


class SkipTask(AutomaticTask):  # 常驻检测剧情控件和继续提示。
    def __init__(self, *args, **kwargs):  # 初始化触发器和持久配置。
        super().__init__(*args, **kwargs)  # 初始化框架状态。
        self.name = "Auto Skip Story"  # 使用能区分剧情功能的任务名称。
        self.description = '跳过剧情对话，自动关闭“空白区域继续”提示。'  # 说明前台触发范围。
        self.trigger_interval = 0.65  # 及时处理剧情按钮并限制 OCR 频率。
        self.default_config.update({  # 沿用已有配置键。
            "_enabled": True,  # 新安装默认开启。
            "Skip Text": CONTINUE_TEXT.copy(),  # 保留可配置的空白处继续提示。
            "OCR Area Top": 0.60,  # 兼容继续提示搜索区上边界。
            "OCR Area Bottom": 0.95,  # 兼容继续提示搜索区下边界。
            "OCR Area Left": 0.50,  # 兼容继续提示搜索区左边界。
            "OCR Area Right": 0.95,  # 兼容继续提示搜索区右边界。
            "Click Cooldown": 3,  # 保留空白处继续的防重复间隔。
        })  # 完成持久配置。
        self.config_description.update({  # 保留原有配置项的翻译键。
            "Skip Text": "Skip hint text to detect. 待检测的跳过提示文字。",  # 指定可点击空白处继续的文案。
            "OCR Area Top": "Top Y coordinate of OCR search area (0.0~1.0). OCR搜索区域顶部Y坐标。",  # 描述上边界。
            "OCR Area Bottom": "Bottom Y coordinate of OCR search area (0.0~1.0). OCR搜索区域底部Y坐标。",  # 描述下边界。
            "OCR Area Left": "Left X coordinate of OCR search area (0.0~1.0). OCR搜索区域左侧X坐标。",  # 描述左边界。
            "OCR Area Right": "Right X coordinate of OCR search area (0.0~1.0). OCR搜索区域右侧X坐标。",  # 描述右边界。
            "Click Cooldown": "Minimum interval between clicks in seconds (avoid repeat). 两次点击之间的最小间隔秒数（防重复点击）。",  # 描述继续点击间隔。
        })  # 完成配置说明。
        self._last_continue_at = float("-inf")  # 第一次看到继续提示时立即处理。
        from src.tasks.TaskPresentation import apply_task_presentation
        apply_task_presentation(self)

    def run(self):  # 每次触发最多执行一个前台动作。
        window = self.hwnd  # 获取当前框架绑定的游戏窗口。
        if not window or not window.is_foreground():  # 游戏位于前台时才检测和操作。
            return False  # 让框架继续处理其他任务。
        story_button = self.ocr(0.86, 0.91, 0.98, 0.975, match=STORY_SKIP, threshold=0.73)  # 查找右下角的 F／鼠标跳过提示。
        if story_button and self.ocr(0.095, 0.018, 0.24, 0.082, match=STORY_MODE) and window.is_foreground():  # 同时确认是剧情播放界面且仍在前台。
            self.send_key("f", down_time=0.06, after_sleep=0.30)  # 用实机显示的快捷键跳过当前句。
            self.log_info(self.tr("已识别剧情跳过提示并发送 F"))  # 记录动作供实机验证。
            return True  # 已处理当前剧情帧。
        now = time.monotonic()  # 测量继续提示的点击间隔。
        if now - self._last_continue_at < self.config.get("Click Cooldown"):  # 保留原有的继续点击冷却。
            return False  # 冷却期间继续扫描剧情按钮。
        # 固定提示贴近屏幕底边，旧配置的0.95下界会将它裁掉。
        hint = self.ocr(.72, .92, 1, 1, match=CONTINUE_HINT, threshold=.73)
        if hint and window.is_foreground():
            self._last_continue_at = now
            self.send_key('f', down_time=.12, after_sleep=.5)
            self.log_info(self.tr('已识别空白区域继续并发送 F：{text}').format(text=hint[0].name))
            return True
        area = self.box_of_screen(  # 根据现有配置构建空白处继续搜索区域。
            self.config.get("OCR Area Left"), self.config.get("OCR Area Top"),  # 读取左边界和上边界。
            self.config.get("OCR Area Right"), self.config.get("OCR Area Bottom"),  # 读取右边界和下边界。
        )  # 获得相对区域对应的像素框。
        continue_boxes = self.ocr(box=area, match=self.config.get("Skip Text"))  # 匹配用户已配置的继续提示。
        if not continue_boxes or not window.is_foreground():  # 没有看到文案或失去焦点时等待下一帧。
            return False  # 不发送点击。
        self._last_continue_at = now  # 记录本次继续操作。
        self.click_relative(0.5, 0.5, after_sleep=0.35)  # 延续点击游戏客户区中心的行为。
        self.log_info(self.tr("已点击继续提示：{text}").format(text=continue_boxes[0].name))  # 记录实际匹配到的文字。
        return True  # 已处理继续提示。

    def validate_config(self, key, value):
        """验证配置项的合法性"""
        config = self.config if self.config is not None else self.default_config

        if key in ("OCR Area Top", "OCR Area Bottom", "OCR Area Left", "OCR Area Right"):
            val = float(value)
            if not (0.0 <= val <= 1.0):
                return "Value must be between 0.0 and 1.0. 数值必须在0.0到1.0之间。"

        if key == "OCR Area Top":
            bottom = float(config.get("OCR Area Bottom", 0.95))
            if float(value) >= bottom:
                return "Top must be less than Bottom. 顶部值必须小于底部值。"
        if key == "OCR Area Bottom":
            top = float(config.get("OCR Area Top", 0.60))
            if float(value) <= top:
                return "Bottom must be greater than Top. 底部值必须大于顶部值。"
        if key == "OCR Area Left":
            right = float(config.get("OCR Area Right", 0.95))
            if float(value) >= right:
                return "Left must be less than Right. 左侧值必须小于右侧值。"
        if key == "OCR Area Right":
            left = float(config.get("OCR Area Left", 0.50))
            if float(value) <= left:
                return "Right must be greater than Left. 右侧值必须大于左侧值。"

        if key == "Click Cooldown":
            val = float(value)
            if not (0.0 <= val <= 60.0):
                return "Click Cooldown must be between 0.0 and 60.0 seconds. 冷却时间必须在0.0到60.0秒之间。"

        return None
