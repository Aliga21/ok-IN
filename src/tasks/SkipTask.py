import re
import time

from src.tasks.AutomaticTask import AutomaticTask
from src.tasks.TaskControls import area_box, check_setting
from src.tasks.TaskPresentation import apply_task_presentation


CONTINUE_TEXT = ["空白区域继续", "Click Blank Area to Continue"]
CONTINUE_HINT = re.compile(r'^.{0,12}?(?:空白\s*区域\s*继续|Click\s+Blank\s+Area\s+to\s+Continue)\s*$', re.I)
STORY_SKIP = re.compile(
    r"^.{0,12}?"
    r"(?:跳\s*过(?:剧情|对话)?|skip(?:\s+(?:story|dialogue|cutscene))?)$",
    re.I,
)
STORY_MODE = re.compile(r"^(?:手动|自动|manual|auto)(?:播放(?:中)?|\s+play(?:ing)?)?$", re.I)


class SkipTask(AutomaticTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Auto Skip Story"
        self.description = '跳过剧情对话，自动关闭“空白区域继续”提示。'
        self.trigger_interval = 0.65
        self.default_config.update({
            "_enabled": True,
            "Skip Text": CONTINUE_TEXT.copy(),
            "OCR Area Top": 0.60,
            "OCR Area Bottom": 0.95,
            "OCR Area Left": 0.50,
            "OCR Area Right": 0.95,
            "Click Cooldown": 3,
        })
        self._last_continue_at = float("-inf")
        apply_task_presentation(self)

    def run(self):
        window = self.hwnd
        if not window or not window.is_foreground():
            return False
        story_button = self.ocr(0.86, 0.91, 0.98, 0.975, match=STORY_SKIP, threshold=0.73)
        if story_button and self.ocr(0.095, 0.018, 0.24, 0.082, match=STORY_MODE) and window.is_foreground():
            self.send_key("f", down_time=0.06, after_sleep=0.30)
            self.log_info("已识别剧情跳过提示并发送 F")
            return True
        now = time.monotonic()
        if now - self._last_continue_at < float(self.config.get("Click Cooldown", 3)):
            return False

        hint = self.ocr(.72, .92, 1, 1, match=CONTINUE_HINT, threshold=.73)
        if hint and window.is_foreground():
            self._last_continue_at = now
            self.send_key('f', down_time=.12, after_sleep=.5)
            self.log_info(f'已识别空白区域继续并发送 F：{hint[0].name}')
            return True
        match = self.config.get("Skip Text")
        continue_boxes = match and self.ocr(box=area_box(self), match=match)
        if not continue_boxes or not window.is_foreground():
            return False
        self._last_continue_at = now
        self.click_relative(0.5, 0.5, after_sleep=0.35)
        self.log_info(f"已点击继续提示：{continue_boxes[0].name}")
        return True

    def validate_config(self, key, value):
        return check_setting(self, key, value, {"Click Cooldown": (0, 60)})
