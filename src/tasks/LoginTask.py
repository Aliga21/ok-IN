"""在登录页确认按钮仍然存在后再进入游戏。"""
import re
import time

import win32api
import win32con
import win32gui

from src.tasks.AutomaticTask import AutomaticTask
from src.tasks.TaskControls import area_box, check_setting, focus_game, focused
from src.tasks.TaskPresentation import apply_task_presentation


LOGIN_TEXT = ["点击进入游戏", "Tap to Enter Game", "Click to Enter Game"]
LOGIN_CLICK_SETTLE_TIME = 2
# 避免将「不同意」、Disagree 或协议正文当成按钮。
AGREE_TEXTS = re.compile(r"^\s*(?:同意(?:并继续|并进入游戏)?|Agree(?: and continue)?)\s*$", re.I)


class LoginTask(AutomaticTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "Auto Login"
        self.description = "自动进入游戏。"
        self.trigger_interval = 3
        self.logged_in = False
        self.default_config.update({
            "_enabled": True,
            "Login Text": LOGIN_TEXT.copy(),
            "OCR Area Top": 0.40,
            "OCR Area Bottom": 0.85,
            "OCR Area Left": 0.25,
            "OCR Area Right": 0.75,
            "Verify Time": LOGIN_CLICK_SETTLE_TIME,
            "Click Offset X": 0,
            "Click Offset Y": 0,
        })

        apply_task_presentation(self)

    def run(self, accept_agreement=True):
        if self.logged_in:
            return False
        try:
            area = area_box(self)
            texts = self.ocr(box=area, log=self.debug)
            if not texts:
                return False
            login = self.config.get("Login Text", self.default_config["Login Text"])
            if login == LOGIN_TEXT[:2]:  # 兼容上个版本保存的默认设置。
                login = LOGIN_TEXT
            matches = login and self.find_boxes(texts, match=login, boundary=area)
            dx = dy = 0
            if matches:
                self.sleep(float(self.config.get("Verify Time", LOGIN_CLICK_SETTLE_TIME)))
                fresh = self.ocr(box=area, log=False)
                matches = fresh and self.find_boxes(fresh, match=login, boundary=area)
                dx = int(self.config.get("Click Offset X", 0))
                dy = int(self.config.get("Click Offset Y", 0))
            elif accept_agreement:
                matches = self.find_boxes(texts, match=AGREE_TEXTS, boundary=area)
            if not matches or not focus_game(self):
                return False
            return self._click(matches[0], dx, dy)
        except (OSError, win32api.error, ValueError, TypeError, RuntimeError) as exc:
            self.log_warning(f"暂时无法进入游戏：{exc}")
            return False

    def _click(self, box, dx, dy):
        window = self.hwnd
        if not focused(window):
            return False
        hwnd = window.hwnd
        x = int(box.x + max(0, min(box.width - 1, box.width / 2 + dx)))
        y = int(box.y + max(0, min(box.height - 1, box.height / 2 + dy)))
        pos = win32gui.ClientToScreen(hwnd, (x, y))
        win32api.SetCursorPos(pos)
        self.sleep(.3)
        if (window.hwnd != hwnd or not focused(window) or win32api.GetCursorPos() != pos
                or win32gui.ClientToScreen(hwnd, (x, y)) != pos):
            return False
        win32api.mouse_event(win32con.MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
        try:
            time.sleep(.1)  # 不在按下期间等待任务恢复。
        finally:
            win32api.mouse_event(win32con.MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
        self.sleep(1)
        return True

    def validate_config(self, key, value):
        return check_setting(self, key, value, {
            "Verify Time": (0, 30), "Click Offset X": (-100, 100), "Click Offset Y": (-100, 100),
        })
