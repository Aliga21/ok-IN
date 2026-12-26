"""常驻等待抛竿。只有连续的钓鱼提示才能触发输入。"""
import math
from pathlib import Path
import threading
import re
import time
from dataclasses import dataclass

import cv2
import numpy as np
import win32api
import win32con
import win32gui
from ok import og
from src.tasks.AutomaticTask import AutomaticTask
from ok.gui.Communicate import communicate
from PySide6.QtWidgets import QInputDialog
from qfluentwidgets import FluentIcon

HSV_CONFIG_KEYS = ("Green HSV Min", "Green HSV Max", "Fish HSV Min", "Fish HSV Max")
FISHING_STAGES = ("等待", "咬钩", "拉扯", "收线")


@dataclass(frozen=True)
class Observation:
    stage: str = "未知"
    key: str = ""
    progress: float | None = None


class FishingRound:
    """每次只决定当前帧的一个动作，不缓存待发送的输入。"""

    def __init__(self, config, now):
        self.config = config
        self.started = self.since = self.last_progress = now
        self.stage = "等待"
        self.candidate = None
        self.lost = None
        self.best = None
        self.wait_seen = False
        self.next_click = 0
        self.fighting = self.reeled = self.skipped = False
        self.result = ""

    def step(self, obs, now):
        if self.result:
            return
        limit = {"拉扯": "Pull Stage Timeout", "收线": "Reel Stage Timeout",
                 "动画": "Reel Stage Timeout"}.get(self.stage, "Bite Wait Timeout")
        if now - self.since >= float(self.config[limit]) or now - self.started >= 900:
            self.result = self.stage + "超时"
            return
        if self.stage == "拉扯" and now - self.last_progress >= float(self.config["Pull No Progress Timeout"]):
            self.result = "未能确认拉扯进展"
            return

        stage = obs.stage
        if ((stage in ("动画", "获鱼") and not self.reeled)
                or (stage in ("等待", "咬钩") and self.fighting)
                or (self.stage == "动画" and stage not in ("获鱼", "失败", "动画"))):
            stage = "未知"
        if stage == "未知":
            self.candidate = None
            if self.lost is None:
                self.lost = now
            if self.wait_seen and self.stage == "等待" and now - self.lost >= 2:
                self.result = "等待中钓鱼界面消失，未确认获鱼"
            elif now - self.lost >= (12 if self.reeled else 5):
                self.result = "画面不明确，未确认获鱼"
            return
        if self.candidate != (stage, obs.key):
            self.candidate = (stage, obs.key)
            return
        self.lost = None
        if stage in ("获鱼", "失败"):
            self.result = stage
            return
        if stage == "等待":
            self.wait_seen = True
            return
        if stage == "咬钩":
            if self.stage != stage:
                self.stage, self.since = stage, now
            # 提竿时鱼尚未明显移动，先按住一个方向，拉扯开始后按鱼向切换。
            if now - self.since < 1.5:
                return "A"
            # 不重复提竿，等待逃鱼提示或阶段超时。
            return
        if stage != self.stage:
            self.stage = stage
            self.since = self.last_progress = now
            self.best = None
        if stage == "动画":
            if obs.key == "F" and not self.skipped:
                self.skipped = True
                return "F"
            return
        self.fighting = True
        if stage == "收线":
            if now < self.next_click:
                return
            self.next_click = now + max(.1, float(self.config["Right Click Interval Ms"]) / 1000)
            self.reeled = True
            return "RIGHT"
        if obs.progress is not None and (self.best is None or obs.progress > self.best + .04):
            self.best, self.last_progress = obs.progress, now
        if obs.key in ("A", "D"):
            return obs.key


class FishingVision:
    """把游戏客户区等比缩到高 405 的参考画布。模板只含录屏中的提示字和图标。"""

    def __init__(self):
        with np.load(Path(__file__).resolve().parents[2] / "assets" / "fishing.npz") as data:
            self.templates = dict(data)
        self.reset()

    def reset(self):
        self.previous = None
        self.direction = ""
        self.last_motion = 0

    def marker(self, image, gray, now):
        # 黄色体力圆盘会缩成月牙。镜头跟着鱼走，用背景位移抵消镜头平移。
        mid = gray.shape[1] // 2
        roi = image[95:270, mid-155:mid+155]
        mask = cv2.inRange(roi, (65, 188, 223), (218, 255, 255))
        stats = cv2.connectedComponentsWithStats(mask)[2][1:]
        found = [(x+w/2, size) for x, y, w, h, size in stats
                 if 2 <= w <= 13 and 4 <= h <= 13 and 7 <= size <= 115]
        if len(found) != 1:
            self.previous = None
            self.direction = ""
            return "", None
        x, size = found[0]
        scene = gray[82:270]
        delta = 0
        if self.previous is not None:
            old, old_x, stamp = self.previous
            if old.shape == scene.shape and now - stamp < .35:
                delta = x - old_x
                points = cv2.goodFeaturesToTrack(old, 70, .02, 15)
                if points is not None:
                    moved, valid, _ = cv2.calcOpticalFlowPyrLK(old, scene, points, None)
                    shifts = (moved - points)[valid == 1]
                    if len(shifts) >= 8:
                        delta -= np.median(shifts[:, 0])
        self.previous = scene, x, now
        if 1.4 < abs(delta) < 50:
            self.direction = "A" if delta > 0 else "D"
            self.last_motion = now
        elif now - self.last_motion > .32:
            self.direction = "A" if x > 163 else "D" if x < 147 else ""
        return self.direction, 1 - min(1., size / 68.)

    def read(self, frame, reeled, now):
        h, w = frame.shape[:2]
        width = round(405 * w / h)
        if width < 400:
            return Observation()
        image = cv2.resize(frame[:, :, :3], (width, 405), interpolation=cv2.INTER_AREA)
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        m = width // 2
        hint = gray[363:, -195:]
        top = gray[22:57, m-100:m+100]

        def match(name, area):
            scores = cv2.matchTemplate(area, self.templates[name], cv2.TM_CCOEFF_NORMED)
            _, score, _, pos = cv2.minMaxLoc(scores)
            return score, pos[0]

        banner = match("banner", top)[0]
        if match("fail", top)[0] > max(.76, banner + .05):
            return Observation("失败")
        if match("cancel", hint)[0] > .67:
            fish, x = match("fish", gray[42:80, m-125:m+125])
            if match("pull", hint)[0] > .67:
                if fish <= .52:
                    return Observation()
                key, progress = self.marker(image, gray, now)
                return Observation("拉扯", key, progress)
            self.previous = None
            self.direction = ""
            wait = match("wait", hint)[0]
            reel = match("reel", hint)[0]
            if fish > .52 and reel > .73 and reel > wait + .06:
                return Observation("收线", progress=1 - x / 227)
            bite = match("bite", hint)[0]
            if bite > max(.8, wait + .04, reel + .04):
                return Observation("咬钩")
            if wait > max(.73, reel + .06, bite + .04):
                return Observation("等待")
        elif reeled:
            if match("kg", gray[120:260, m+20:m+200])[0] > .8:
                return Observation("获鱼")
            if match("skip", hint)[0] > .73:
                return Observation("动画", "F")
        self.previous = None
        self.direction = ""
        return Observation()


class FishingTask(AutomaticTask):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._held = None
        self.input_lock = threading.RLock()
        self.vision = None
        self._wait_for_exit = False
        # 任务基本信息
        self.name = "Auto Fishing"
        self.description = '每次抛竿后，自动提竿、拉鱼和收线。'
        self.trigger_interval = .25
        self.icon = FluentIcon.EMOJI_TAB_SYMBOLS  # 鱼钩/鱼相关图标

        # ========== 任务默认配置 ==========
        self.default_config.update({
            "_enabled": True,
            # --- 阶段1：咬钩检测区域（屏幕上方） ---
            "Bite OCR Area Left": 0.30,
            "Bite OCR Area Top": 0.05,
            "Bite OCR Area Right": 0.70,
            "Bite OCR Area Bottom": 0.20,
            "Bite Wait Timeout": 60,  # 等待咬钩最长秒数

            # --- 阶段2：进度条区域（屏幕顶部水平条，用于 OpenCV 颜色分析） ---
            "Bar Area Left": 0.10,
            "Bar Area Top": 0.05,
            "Bar Area Right": 0.90,
            "Bar Area Bottom": 0.18,
            "Green HSV Min": [35, 150, 150],   # 绿色标记 HSV 下界（OpenCV H:0-179）
            "Green HSV Max": [85, 255, 255],   # 绿色标记 HSV 上界
            "Fish HSV Min": [0, 0, 200],       # 鱼图标（白色/亮色）HSV 下界
            "Fish HSV Max": [179, 30, 255],    # 鱼图标（白色/亮色）HSV 上界
            "Pull Key Hold Ms": 80,            # 单次按 A/D 保持毫秒数
            "Pull Loop Interval Ms": 10,       # 每次判断的间隔毫秒数
            "Pull Stage Timeout": 45,          # 拉鱼阶段最长秒数（防卡死）
            "Pull No Progress Timeout": 8,     # N秒进度条无推进视为失败

            # --- 阶段3：收线阶段 ---
            "Reel OCR Area Left": 0.70,
            "Reel OCR Area Top": 0.75,
            "Reel OCR Area Right": 0.98,
            "Reel OCR Area Bottom": 0.98,
            "Right Click Interval Ms": 100,     # 右键点击间隔毫秒数
            "Reel Stage Timeout": 20,          # 收线阶段最长秒数

            # --- 通用：右下角跳过按钮检测 ---
            "Skip Check Area Left": 0.80,
            "Skip Check Area Top": 0.85,
            "Skip Check Area Right": 0.99,
            "Skip Check Area Bottom": 0.99,
            "Skip Check Interval": 1.0,        # 跳过检测间隔（秒）

            # --- 取消钓鱼提示（用于判断仍在钓鱼模式） ---
            "Cancel Fishing Area Left": 0.80,
            "Cancel Fishing Area Top": 0.90,
            "Cancel Fishing Area Right": 0.99,
            "Cancel Fishing Area Bottom": 0.99,
        })
        for key in HSV_CONFIG_KEYS:
            self.config_type[key] = {
                "type": "button",
                "text": "Modify",
                "callback": lambda _checked=False, key=key: self._edit_hsv(key),
            }

        from src.tasks.TaskPresentation import apply_task_presentation
        apply_task_presentation(self)

    def _edit_hsv(self, key):
        current = ", ".join(map(str, self.config.get(key)))
        value, accepted = QInputDialog.getText(og.main_window, self.tr(key), "H, S, V", text=current)
        if not accepted:
            return
        try:
            channels = [int(channel) for channel in value.replace("，", ",").split(",")]
        except ValueError:
            communicate.config_validation.emit(self.tr("Enter three integers separated by commas."))
            return
        self.config[key] = channels

    def _observe(self, frame, reeled):
        obs = self.vision.read(frame, reeled, time.monotonic())
        if obs.stage == "未知" and reeled and self._held is None:
            # 只在疑似结算时补查文字，避免在拉扯和收线过程中等待大范围识别。
            now = time.monotonic()
            if now >= self.next_result_check:
                self.next_result_check = now + .5
                boxes = self.ocr(.02, .18, .96, .79, frame=frame, log=False)
                text = re.sub(r"\s+", "", "".join(str(b.name) for b in boxes)).upper()
                if re.search("钓鱼失败|鱼儿?逃[走跑]了|脱钩了", text):
                    return Observation("失败")
                if re.search(r"钓鱼成功|成功钓到|钓到了|获得.{1,16}\d+[.．]\d+KG", text):
                    return Observation("获鱼")
        return obs

    def _running(self):
        return (self.enabled and not self.paused and not self.executor.paused
                and not self.executor.exit_event.is_set())

    def _focused(self):
        window = self.hwnd
        return bool(window and window.hwnd and window.hwnd == win32gui.GetForegroundWindow()
                    and not win32gui.IsIconic(window.hwnd))

    @staticmethod
    def _send(key, down):
        if key == "RIGHT":
            flag = win32con.MOUSEEVENTF_RIGHTDOWN if down else win32con.MOUSEEVENTF_RIGHTUP
            win32api.mouse_event(flag, 0, 0, 0, 0)
        else:
            win32api.keybd_event(ord(key), 0, 0 if down else win32con.KEYEVENTF_KEYUP, 0)

    def _release(self):
        with self.input_lock:
            if self._held:
                self._send(self._held, False)
                self._held = None

    def _direction(self, key):
        with self.input_lock:
            if self._held != key:
                self._release()
            if not key:
                return True
            if not self._running() or not self._focused():
                self._release()
                return False
            self.hold_until = time.monotonic() + .3
            if not self._held:
                self._held = key
                self._send(key, True)
            return True

    def _guard(self, done):
        # 截图阻塞或框架暂停时也会松开方向键。
        while not done.wait(.01):
            with self.input_lock:
                if self._held in ("A", "D") and (not self._running() or not self._focused()
                                                  or time.monotonic() >= self.hold_until):
                    self._release()

    def _delay(self, seconds):
        end = time.monotonic() + seconds
        while self._running() and self._focused():
            remaining = end - time.monotonic()
            if remaining <= 0:
                return True
            time.sleep(min(.01, remaining))
        return False

    def _pulse(self, key):
        hold = .02 if key == "RIGHT" else .08
        if not self._running() or not self._focused():
            return False
        try:
            self._held = key
            self._send(key, True)
            return self._delay(hold)
        finally:
            self._release()

    def run(self):
        if not self._running() or not self._focused():
            return False
        frame = self.frame
        if frame is None:
            return False
        if self.vision is None:
            self.vision = FishingVision()
        first = self._observe(frame, False)
        if first.stage not in FISHING_STAGES:
            self._wait_for_exit = False
            return False
        # 超时后不在同一个钓鱼画面反复接管。
        if self._wait_for_exit:
            return False

        session = FishingRound(self.config, time.monotonic())
        session.step(first, session.started)
        self.next_result_check = 0
        done = threading.Event()
        guard = threading.Thread(target=self._guard, args=(done,), daemon=True)
        guard.start()
        try:
            previous = None
            last_log = 0
            last_direction = None
            while self._running() and self._focused():
                frame = self.executor.next_frame(time_out=1)
                if not self._running() or not self._focused():
                    break
                captured = time.monotonic()
                obs = self._observe(frame, session.reeled) if frame is not None else Observation()
                now = time.monotonic()
                if now - captured > .3 and obs.stage not in ("获鱼", "失败"):
                    obs = Observation()
                if previous is None and obs.stage not in FISHING_STAGES:
                    return False
                action = session.step(obs, now)
                direction = action if action in ("A", "D") else None
                if not self._direction(direction):
                    break
                if session.result:
                    self._wait_for_exit = obs.stage in FISHING_STAGES
                    report = self.log_info if session.result == "获鱼" else self.log_warning
                    report(self.tr("自动钓鱼结束：{result}").format(result=self.tr(session.result)))
                    return True
                if session.stage != previous:
                    self.log_info(self.tr("钓鱼阶段：{stage}").format(stage=self.tr(session.stage)))
                    previous = session.stage
                if direction != last_direction or now - last_log >= 1:
                    last_direction = direction
                    self.log_debug(f"钓鱼：画面={obs.stage} 方向={obs.key or '-'} "
                                   f"进展={obs.progress} 动作={action or '-'}")
                    last_log = now
                if action and not direction and not self._pulse(action):
                    break
                if not self._delay(max(.01, min(.06, float(self.config["Pull Loop Interval Ms"]) / 1000))):
                    break
            self.log_info(self.tr("任务停止、暂停或游戏失去焦点，已停止钓鱼。"))
            return False
        finally:
            done.set()
            self._release()
            guard.join()
            self.vision.reset()

    def validate_config(self, key, value):
        """验证配置项合法性，返回错误字符串（中英双语）；合法返回 None。"""
        cfg = self.config if self.config is not None else self.default_config

        # 所有 OCR / 区域坐标必须在 0.0~1.0 之间
        area_suffixes = (
            "Area Left", "Area Top", "Area Right", "Area Bottom",
            "OCR Area Left", "OCR Area Top", "OCR Area Right", "OCR Area Bottom",
            "Check Area Left", "Check Area Top", "Check Area Right", "Check Area Bottom",
        )
        if key.endswith(area_suffixes):
            try:
                val = float(value)
            except (TypeError, ValueError):
                return "Must be a float 0.0~1.0. 必须是 0.0~1.0 之间的浮点数。"
            if not (0.0 <= val <= 1.0):
                return "Value must be between 0.0 and 1.0. 数值必须在 0.0 到 1.0 之间。"

        # Left/Right & Top/Bottom 的配对大小关系检查
        for suffix_pair in [
            ("OCR Area Left", "OCR Area Right"),
            ("OCR Area Top", "OCR Area Bottom"),
            ("Area Left", "Area Right"),
            ("Area Top", "Area Bottom"),
            ("Check Area Left", "Check Area Right"),
            ("Check Area Top", "Check Area Bottom"),
        ]:
            left_key, right_key = suffix_pair
            if key == left_key:
                rv = float(cfg.get(right_key, 1.0))
                if float(value) >= rv:
                    return f"Left must be < Right. 左侧必须小于右侧。"
            if key == right_key:
                lv = float(cfg.get(left_key, 0.0))
                if float(value) <= lv:
                    return f"Right must be > Left. 右侧必须大于左侧。"

        # 超时时长合理性
        if key in ("Bite Wait Timeout", "Pull Stage Timeout", "Pull No Progress Timeout",
                    "Reel Stage Timeout", "Skip Check Interval"):
            try:
                val = float(value)
            except (TypeError, ValueError):
                return "Must be a positive number. 必须是正数。"
            if not math.isfinite(val) or val <= 0:
                return "Must be > 0. 必须大于 0。"
            if key == "Bite Wait Timeout" and val > 600:
                return "Too large (<= 600s recommended). 过大（建议 <= 600 秒）。"
            if key == "Pull Stage Timeout" and val > 600:
                return "Too large (<= 600s recommended). 过大（建议 <= 600 秒）。"

        # 毫秒级间隔合理性
        if key in ("Pull Key Hold Ms", "Pull Loop Interval Ms", "Right Click Interval Ms"):
            try:
                val = int(value)
            except (TypeError, ValueError):
                return "Must be an integer (ms). 必须是整数（毫秒）。"
            if val < 0:
                return "Must be >= 0. 必须 >= 0。"
            if key in ("Pull Key Hold Ms", "Right Click Interval Ms") and val > 2000:
                return "Too large (<= 2000ms). 过大（建议 <= 2000 毫秒）。"

        # HSV 数组校验：必须是 3 个数字组成
        if key in HSV_CONFIG_KEYS:
            arr = list(value) if isinstance(value, (list, tuple)) else None
            if arr is None or len(arr) != 3:
                return "Must be [H,S,V] list. 必须是长度为 3 的 [H,S,V] 数组。"
            for i, v in enumerate(arr):
                if not isinstance(v, (int, float)):
                    return "Each element must be a number. 每个元素必须是数字。"
                # H:0~179, S:0~255, V:0~255
                if i == 0 and not (0 <= int(v) <= 179):
                    return "H must be 0~179. H 分量必须在 0~179 之间。"
                if i in (1, 2) and not (0 <= int(v) <= 255):
                    return "S/V must be 0~255. S/V 分量必须在 0~255 之间。"

        return None
