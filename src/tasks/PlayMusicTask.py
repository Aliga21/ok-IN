"""读取本机乐谱，在游戏演奏页按步骤播放。"""
import ctypes
import json
import math
import os
from pathlib import Path
import string
from threading import RLock
import time

from ok import BaseTask, og
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import FluentIcon
import win32api
import win32con
import win32gui

from src.ocr_memory import MemoryBoundOcr
from src.tasks.TaskControls import area_box, check_setting, focus_game, focused, guard_inputs


SHEET_FOLDER = os.path.join("configs", "sheets")
MOUSE = {
    "mouse_left": (win32con.MOUSEEVENTF_LEFTDOWN, win32con.MOUSEEVENTF_LEFTUP),
    "mouse_right": (win32con.MOUSEEVENTF_RIGHTDOWN, win32con.MOUSEEVENTF_RIGHTUP),
    "mouse_middle": (win32con.MOUSEEVENTF_MIDDLEDOWN, win32con.MOUSEEVENTF_MIDDLEUP),
}
VK_CODE = {
    'backspace': 0x08, 'tab': 0x09, 'clear': 0x0C, 'enter': 0x0D,
    'shift': 0x10, 'ctrl': 0x11, 'alt': 0x12, 'pause': 0x13,
    'caps_lock': 0x14, 'esc': 0x1B, 'space': 0x20,
    'page_up': 0x21, 'page_down': 0x22, 'end': 0x23, 'home': 0x24,
    'left_arrow': 0x25, 'up_arrow': 0x26, 'right_arrow': 0x27, 'down_arrow': 0x28,
    'print_screen': 0x2C, 'ins': 0x2D, 'del': 0x2E,
    **{f'numpad_{i}': 0x60 + i for i in range(10)},
    **{f'f{i}': 0x6F + i for i in range(1, 13)},
    'num_lock': 0x90, 'scroll_lock': 0x91,
    'left_shift': 0xA0, 'right_shift': 0xA1,
    'left_control': 0xA2, 'right_control': 0xA3,
    'left_menu': 0xA4, 'right_menu': 0xA5,
}


def _key_code(key):
    if len(key) == 1 and key in string.printable:
        code = ctypes.windll.user32.VkKeyScanA(ord(key)) & 0xFF
        return None if code == 0xFF else code
    return VK_CODE.get(key.lower())


def _validate_steps(steps):
    """先检查整个文件。循环不能回退或越过父循环的边界。"""
    if not isinstance(steps, list) or not steps:
        raise ValueError("乐谱没有演奏内容。")
    ends = [len(steps)]
    for i, step in enumerate(steps):
        while ends[-1] == i:
            ends.pop()
        if not isinstance(step, dict):
            raise ValueError("乐谱步骤格式有误。")
        kind = step.get("type")
        if kind == "loop":
            count = int(step.get("loop_count", 0))
            stop = i + 1 + int(step.get("loop_steps", 0))
            if count < 0 or not i < stop <= ends[-1]:
                raise ValueError("乐谱的重复段范围有误。")
            ends.append(stop)
        elif kind == "gap":
            delay = float(step.get("duration", 0))
            if delay < 0 or not math.isfinite(delay):
                raise ValueError("乐谱的等待时间有误。")
        elif kind in ("keyboard", "mouse"):
            if step.get("key") is not None and not isinstance(step["key"], str):
                raise ValueError("乐谱的按键名称有误。")
            if kind == "mouse" and (pos := step.get("position")) is not None:
                if not isinstance(pos, list) or len(pos) != 2:
                    raise ValueError("乐谱的鼠标位置有误。")
                step["position"] = [int(v) for v in pos]
    return steps


class PlayMusicTask(MemoryBoundOcr, BaseTask):
    def __init__(self, *args, **kwargs):
        """初始化自动弹奏任务"""
        super().__init__(*args, **kwargs)

        self.name = "Play Music Sheet"
        self.description = '自动演奏你选择的乐谱。'
        self.icon = FluentIcon.MUSIC

        sheets = self._list_sheets()
        self.default_config.update({
            "Music Sheet": sheets[0] if sheets else "",
            "Performance Title": ["演奏"],
            "Exit Performance Text": ["退出演奏", "Exit Performance"],
            "Check Area Left": 0.7,
            "Check Area Top": 0.7,
            "Check Area Right": 1.0,
            "Check Area Bottom": 1.0,
            "Performance Check Interval": 1.0,
            "Time Scale": 1.0,
            "Start Delay": 1.0,
            "Wait Timeout": 20,
            "MIDI Base Note": 60,
        })

        self.config_description.update({
            "Music Sheet": "选择要演奏的曲子。",
            "Time Scale": "调整演奏速度，1 为原速。",
            "Start Delay": "点击开始后，等待多少秒再弹琴。",
            "Wait Timeout": "最多等待多少秒进入弹琴页面。",
            "MIDI Base Note": "导入曲谱时的最低音，默认 60，一般不用改。",
        })
        self.config_type.update({
            "Music Sheet": {
                "type": "drop_down",
                "options": sheets,
            },
            "Open Sheets Folder": {
                "type": "button",
                "text": "打开乐谱文件夹",
                "icon": FluentIcon.FOLDER,
                "callback": self._open_sheets_folder,
            },
            "Convert MIDI to Sheet": {
                "type": "button",
                "text": "导入曲谱",
                "icon": FluentIcon.MUSIC,
                "callback": self._convert_midi,
            },
        })

        for key in ('Performance Title', 'Exit Performance Text', 'Check Area Left',
                    'Check Area Top', 'Check Area Right', 'Check Area Bottom',
                    'Performance Check Interval'):
            self.config_type[key] = {'hidden': True}
        self.pressing_keys = set()
        self.input_lock = RLock()
        self._last_perf_check = -math.inf

    def run(self):
        path = self._resolve_sheet_path(self.config.get("Music Sheet"))
        if not path:
            self.log_info("请先选择一个可用的乐谱。", notify=True)
            return
        try:
            with open(path, encoding="utf-8-sig") as file:
                data = json.load(file)
            steps = _validate_steps(data.get("steps") if isinstance(data, dict) else data)
        except (OSError, TypeError, ValueError, OverflowError, RecursionError) as exc:
            self.log_info(f"无法读取乐谱：{exc}", notify=True)
            return

        self.log_info("等待进入演奏界面…")
        title = self.config.get("Performance Title") or ["演奏"]
        if not self.wait_ocr(match=title, time_out=float(self.config.get("Wait Timeout", 20))):
            self.log_info("未检测到演奏界面，已超时。", notify=True)
            return
        if not focus_game(self):
            self.log_info("请先切回游戏再开始演奏。", notify=True)
            return
        self.sleep(float(self.config.get("Start Delay", 1)))
        self._last_perf_check = -math.inf
        self.log_info("开始弹奏…")
        with guard_inputs(self._guard, self._release_all_keys):
            success = self._execute_steps(steps, float(self.config.get("Time Scale", 1)))
        if success:
            self.log_info("乐谱弹奏完成。", notify=True)
        else:
            self.log_info("演奏已中止，请确认游戏仍在前台的演奏页面。")

    @staticmethod
    def _sheets_dir():
        folder = Path.cwd() / SHEET_FOLDER
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _list_sheets(self):
        try:
            return sorted(p.name for p in self._sheets_dir().iterdir()
                          if p.suffix.lower() == ".json" and p.is_file())
        except OSError:
            return []

    def _resolve_sheet_path(self, name):
        if not name:
            return None
        try:
            path = Path(name)
            if not path.is_absolute():
                candidate = self._sheets_dir() / path
                if candidate.is_file():
                    return candidate
            return path if path.is_file() else None
        except (TypeError, ValueError, OSError):
            return None

    def _open_sheets_folder(self):
        try:
            os.startfile(self._sheets_dir())
        except OSError as exc:
            self.log_info(f"打开乐谱目录失败：{exc}", notify=True)

    def _convert_midi(self):
        from src.midi_sheet_converter import convert_midi_to_sheet
        path, _ = QFileDialog.getOpenFileName(None, "选择要导入的曲谱", "",
                                               "曲谱文件 (*.mid *.midi);;所有文件 (*)")
        if not path:
            return
        try:
            output = self._sheets_dir() / (Path(path).stem + ".json")
            result = convert_midi_to_sheet(path, str(output), int(self.config.get("MIDI Base Note", 60)))
        except (OSError, ValueError, TypeError) as exc:
            self.log_info(f"导入曲谱失败：{exc}", notify=True)
            return
        if not result["success"]:
            self.log_info(result["message"], notify=True)
            return
        self.config_type["Music Sheet"]["options"] = self._list_sheets()
        self.config["Music Sheet"] = output.name
        self._refresh_sheet_dropdown(output.name)
        self.log_info(f"已导入并选中 {output.name}", notify=True)

    def _refresh_sheet_dropdown(self, name):
        tab = getattr(getattr(og, "main_window", None), "onetime_tab", None)
        for card in getattr(tab, "card_widgets", ()):
            if getattr(card, "task", None) is not self:
                continue
            widget = card.config_widget_by_key.get("Music Sheet")
            if widget and hasattr(widget, "combo_box"):
                text = og.app.tr(name)
                with QSignalBlocker(widget.combo_box):
                    if text not in widget.tr_options:
                        widget.tr_options.append(text)
                        widget.combo_box.addItem(text)
                    widget.tr_dict[text] = name
                    widget.combo_box.setCurrentIndex(widget.tr_options.index(text))
            return

    def _check_performance_periodic(self):
        if not focused(self.hwnd):
            return False
        now = time.monotonic()
        if now - self._last_perf_check < float(self.config.get("Performance Check Interval", 1)):
            return True
        match = self.config.get("Exit Performance Text") or ["退出演奏", "Exit Performance"]
        if not self.ocr(box=area_box(self, "Check Area"), match=match, log=False):
            return False
        self._last_perf_check = now
        return focused(self.hwnd)

    def _execute_steps(self, steps, time_scale=1.0):
        # 只保存当前循环的起止位置和剩余次数，不展开长乐谱。
        loops = []
        i = 0
        while i < len(steps) or loops:
            if not self.enabled:
                return False
            if self.paused or self.executor.paused:
                self._release_all_keys()
                self._last_perf_check = -math.inf
                self.sleep(.05)
                continue
            if loops and i == loops[-1][1]:
                start, end, count = loops.pop()
                if count > 1:
                    loops.append((start, end, count - 1))
                    i = start
                continue
            step = steps[i]
            i += 1
            kind = step.get("type")
            if kind == "loop":
                count = int(step.get("loop_count", 0))
                end = i + int(step.get("loop_steps", 0))
                if count and end > i:
                    loops.append((i, end, count))
                else:
                    i = end
            elif kind == "gap":
                delay = float(step.get("duration", 0)) * time_scale
                if delay > 0:
                    self.sleep(delay)
            elif kind in ("keyboard", "mouse"):
                if not self._check_performance_periodic():
                    return False
                with self.input_lock:
                    if not self._can_play() or not self._play_input(step):
                        return False
        return self._can_play()

    def _can_play(self):
        return self.enabled and not (self.paused or self.executor.paused) and focused(self.hwnd)

    def _guard(self, done):
        while not done.wait(.02):
            with self.input_lock:
                if self.pressing_keys and not self._can_play():
                    self._release_all_keys()
                    self._last_perf_check = -math.inf

    def _play_input(self, step):
        if step["type"] == "mouse":
            if pos := step.get("position"):
                point = tuple(pos)
                hwnd = self.hwnd.hwnd
                _, _, width, height = win32gui.GetClientRect(hwnd)
                if not (0 <= point[0] < width and 0 <= point[1] < height):
                    return False
                win32api.SetCursorPos(win32gui.ClientToScreen(hwnd, point))
                if not focused(self.hwnd):
                    return False
            key = step.get("key") or "mouse_left"
            if key not in MOUSE:
                return True
        else:
            key = _key_code(step.get("key") or "")
            if key is None:
                return True
        if step.get("action") in ("press", "release"):
            self._send(key, step["action"] == "release")
        return True

    def _send(self, key, release):
        if key in MOUSE:
            win32api.mouse_event(MOUSE[key][int(release)], 0, 0, 0, 0)
        else:
            win32api.keybd_event(key, 0, win32con.KEYEVENTF_KEYUP if release else 0, 0)
        if release:
            self.pressing_keys.discard(key)
        else:
            self.pressing_keys.add(key)

    def _release_all_keys(self):
        with self.input_lock:
            for key in self.pressing_keys.copy():
                try:
                    self._send(key, True)
                except (OSError, win32api.error) as exc:
                    self.log_warning(f"未能松开按键：{exc}")

    def validate_config(self, key, value):
        if key == "Music Sheet" and self._resolve_sheet_path(value) is None and self._list_sheets():
            return "所选乐谱不存在，请重新选择。"
        return check_setting(self, key, value, {
            "Time Scale": (.1, 5), "Wait Timeout": (1, 120), "MIDI Base Note": (36, 84),
            "Performance Check Interval": (.1, 30), "Start Delay": (0, math.inf),
        })
