import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import cv2
import numpy as np
from ok import TriggerTask

from src.config import config
from src.tasks.FishingTask import FishingRound, FishingTask, Observation, FishingVision


class FishingTests(unittest.TestCase):
    def setUp(self):
        executor = SimpleNamespace(scene=None, method=SimpleNamespace(width=1920, height=1080),
                                   paused=False, exit_event=Mock(is_set=lambda: False),
                                   frame=object(), next_frame=Mock(return_value=object()))
        task = self.task = FishingTask(executor=executor, app=None)
        task.config = task.default_config.copy()
        task.on_create()
        task.log_info = Mock()
        task.log_debug = Mock()
        task.log_warning = Mock()
        task._focused = Mock(return_value=True)
        task._send = Mock()
        self.session = FishingRound(task.config, 0)

    def feed(self, stage, now, key=""):
        obs = Observation(stage, key)
        self.assertIsNone(self.session.step(obs, now))
        return self.session.step(obs, now + .05)

    def test_round(self):
        self.assertIsNone(self.feed("等待", 1))
        self.assertEqual(self.feed("咬钩", 2), "A")
        self.assertEqual(self.session.step(Observation("咬钩"), 2.3), "A")
        self.assertEqual(self.feed("拉扯", 3, "A"), "A")
        self.assertEqual(self.feed("拉扯", 4, "D"), "D")
        self.assertIsNone(self.feed("拉扯", 5))
        self.assertEqual(self.feed("收线", 6), "RIGHT")
        self.assertEqual(self.feed("拉扯", 7, "A"), "A")
        self.assertEqual(self.feed("收线", 8), "RIGHT")
        self.assertEqual(self.feed("动画", 9, "F"), "F")
        self.assertIsNone(self.session.step(Observation("动画", "F"), 9.5))
        self.feed("获鱼", 10)
        self.assertEqual(self.session.result, "获鱼")
        self.assertIsNone(self.session.step(Observation("收线"), 11))

    def test_no_blind_reel_or_skip(self):
        self.assertIsNone(self.feed("动画", .1, "F"))
        self.feed("拉扯", 1, "A")
        self.assertIsNone(self.session.step(Observation(), 2))
        self.assertIsNone(self.session.step(Observation("拉扯", "A"), 3))
        self.assertIsNone(self.session.step(Observation("收线"), 10))
        self.assertIn("未能确认", self.session.result)

    def test_lost_after_reel(self):
        self.feed("收线", 1)
        self.feed("未知", 2)
        self.feed("未知", 15)
        self.assertIn("未确认获鱼", self.session.result)

    def test_timeout_and_failure(self):
        self.feed("等待", 61)
        self.assertEqual(self.session.result, "等待超时")
        self.session = FishingRound(self.task.config, 0)
        self.feed("失败", 1)
        self.assertEqual(self.session.result, "失败")

    def test_prompt_conflicts_and_sizes(self):
        vision = FishingVision()
        def screen(hint, fish=False, banner=None):
            a = np.zeros((405, 720), np.uint8)
            def put(name, x, y):
                b = vision.templates[name]
                a[y:y+b.shape[0], x:x+b.shape[1]] = b
            put("cancel", 633, 383)
            put(hint, 622-vision.templates[hint].shape[1], 383)
            if fish:
                put("fish", 322, 55)
            if banner:
                put(banner, 324, 35)
            return cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)

        for hint, fish, banner, expected in [
                ("wait", False, None, "等待"), ("wait", True, None, "等待"),
                ("bite", False, "banner", "咬钩"), ("bite", False, "fail", "失败"),
                ("pull", True, None, "拉扯"), ("reel", False, None, "未知"),
                ("reel", True, None, "收线")]:
            for size in [(1280, 720), (1920, 1080)]:
                frame = cv2.resize(screen(hint, fish, banner), size)
                self.assertEqual(vision.read(frame, False, 1).stage, expected, hint)

    def test_marker_motion_and_loss(self):
        v = FishingVision()
        for i, (x, key) in enumerate([(360, ""), (366, "A"), (362, "D"), (None, "")]):
            frame = np.zeros((405, 720, 3), np.uint8)
            if x:
                cv2.circle(frame, (x, 175), 5, (135, 240, 255), -1)
            self.assertEqual(v.marker(frame, frame[:, :, 0], 1+i*.1)[0], key)

    def test_click_rate_and_immediate_stop(self):
        self.assertEqual(self.feed("收线", 1), "RIGHT")
        self.assertIsNone(self.session.step(Observation("收线"), 1.14))
        self.assertEqual(self.session.step(Observation("收线"), 1.16), "RIGHT")
        self.assertIsNone(self.session.step(Observation("拉扯", "A"), 1.28))
        self.assertIsNone(self.session.step(Observation("收线"), 1.3))

    def test_hold_reverse_release(self):
        for key in ("A", "A", "D", None):
            self.task._direction(key)
        self.assertEqual(self.task._send.call_args_list,
                         [call("A", True), call("A", False), call("D", True), call("D", False)])

    def test_guard(self):
        for reason in ("pause", "stop", "focus", "timeout"):
            task = self.task
            task.executor.paused = False
            task._enabled = True
            task._focused.return_value = True
            task._send.reset_mock()
            task._direction("D")
            task.executor.paused = reason == "pause"
            task._enabled = reason != "stop"
            task._focused.return_value = reason != "focus"
            if reason == "timeout":
                task.hold_until = 0
            task._guard(Mock(wait=Mock(side_effect=[False, True])))
            self.assertEqual(task._send.call_args_list, [call("D", True), call("D", False)])

    def test_stop_focus_and_errors_always_release(self):
        for key in ("RIGHT", "F"):
            for reason in ("stop", "focus", "error"):
                with self.subTest(key=key, reason=reason):
                    task = self.task
                    task._enabled = True
                    task._focused = Mock(return_value=True)
                    def interrupt(k, down):
                        if down:
                            if reason == "stop":
                                task._enabled = False
                            elif reason == "focus":
                                task._focused.return_value = False
                            else:
                                raise RuntimeError()
                    task._send = Mock(side_effect=interrupt)
                    if reason == "error":
                        with self.assertRaises(RuntimeError):
                            task._pulse(key)
                    else:
                        self.assertFalse(task._pulse(key))
                        self.assertFalse(task._pulse(key))
                    self.assertEqual(task._send.call_args_list, [call(key, True), call(key, False)])
                    self.assertIsNone(task._held)

    def test_resident_by_default(self):
        entry = ["src.tasks.FishingTask", "FishingTask"]
        self.assertNotIn(entry, config["onetime_tasks"])
        self.assertEqual(config["trigger_tasks"].count(entry), 1)
        self.assertIsInstance(self.task, TriggerTask)
        self.assertTrue(self.task.enabled)
        self.assertTrue(self.task.enable_after_start)
        self.assertGreater(self.task.trigger_interval, 0)

    def test_idle_returns_without_waiting_or_input(self):
        task = self.task
        task.executor.frame = np.zeros((405, 720, 3), np.uint8)
        self.assertFalse(task.run())
        task._observe = Mock(side_effect=[Observation("失败"), Observation("动画", "F"), Observation("获鱼")])
        for _ in range(3):
            self.assertFalse(task.run())
        task._focused.return_value = False
        self.assertFalse(task.run())
        task._focused.return_value = True
        task.executor.paused = True
        self.assertFalse(task.run())
        task.executor.paused = False
        task._enabled = False
        self.assertFalse(task.run())
        task.executor.next_frame.assert_not_called()
        task._send.assert_not_called()
        task.log_info.assert_not_called()
        task.log_warning.assert_not_called()

    def test_single_prompt_does_not_take_over(self):
        task = self.task
        task._observe = Mock(side_effect=[Observation("咬钩"), Observation()])
        self.assertFalse(task.run())
        task._send.assert_not_called()
        task.log_info.assert_not_called()

    def test_timeout_waits_for_new_cast(self):
        task = self.task
        task.config["Bite Wait Timeout"] = 0
        task._observe = Mock(side_effect=[Observation("等待")]*3 + [Observation()] +
                                        [Observation("咬钩")]*2 + [Observation("失败")]*2)
        self.assertTrue(task.run())
        self.assertFalse(task.run())
        self.assertFalse(task.run())
        task._send.assert_not_called()
        task.config["Bite Wait Timeout"] = 60
        self.assertTrue(task.run())
        self.assertEqual(task._send.call_args_list, [call("A", True), call("A", False)])
        self.assertTrue(task.enabled)

    def test_consecutive_casts(self):
        task = self.task
        observations = ([Observation("等待")]*2 + [Observation("咬钩")]*2 + [Observation("拉扯", "D")]*2
                        + [Observation("收线")]*2 + [Observation("获鱼")]*2)
        task._observe = Mock(side_effect=observations * 2)
        with patch.object(task, "_delay", return_value=True):
            for _ in range(2):
                self.assertTrue(task.run())
                self.assertTrue(task.enabled)
        self.assertEqual(task._send.call_args_list,
                         [call(k, d) for k in ("A", "D", "RIGHT") for d in (True, False)] * 2)
        task.log_info.assert_called_with("自动钓鱼结束：获鱼")

    @unittest.skipUnless(os.getenv("AUTONIKKI_FISHING_CLIP"), "需要本次手动钓鱼录屏")
    def test_recorded_rounds(self):
        # 只用于这段桌面录像，裁掉桌面及标题栏。运行时直接使用游戏客户区。
        video = cv2.VideoCapture(os.environ["AUTONIKKI_FISHING_CLIP"])
        self.assertTrue(video.isOpened())
        results, actions, phases = [], [], []
        try:
            i = -1
            while video.grab():
                i += 1
                if i % 6 or i < 840:
                    continue
                tick = i // 6
                if tick in (140, 350, 460):
                    session = FishingRound(self.task.config, tick/10)
                    vision = FishingVision()
                    results.append(session)
                if session.result:
                    continue
                ok, im = video.retrieve()
                self.assertTrue(ok)
                h, w = im.shape[:2]
                frame = im[round(.15*h):round(.9*h), round(.18477*w):round(.93477*w)]
                obs = vision.read(frame, session.reeled, tick/10)
                action = session.step(obs, tick/10)
                if action:
                    actions.append((tick, action))
                if action == "RIGHT":
                    self.assertTrue(any(lo <= tick < hi for lo, hi in
                                        [(552,587), (649,684), (722,757), (809,844), (874,902)]), tick)
                if session.stage in ("收线", "拉扯") and phases[-1:] != [session.stage]:
                    phases.append(session.stage)
        finally:
            video.release()
        self.assertEqual([s.result for s in results], ["失败", "等待中钓鱼界面消失，未确认获鱼", "获鱼"])
        self.assertEqual(phases, ["拉扯", "收线"]*5)
        self.assertFalse(any(350 <= t < 519 for t, k in actions))
        self.assertEqual(sum(k == "F" for t, k in actions), 1)
        self.assertTrue({"A", "D", "RIGHT"}.issubset({k for t, k in actions if t > 532}))
