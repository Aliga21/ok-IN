"""模拟提交和到账。设置 FLASH_SPLIT_REPLAY 可额外回放实机截屏，全程不发送输入。"""
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import cv2 as cv
import numpy as np

from src.tasks.FlashDismantle import Dismantle, allowed, order, reward, unlocked
from src.tasks.FlashTask import FlashTask, Item, Ledger, Pause, Screen


class SplitTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ex = SimpleNamespace(scene=None, method=SimpleNamespace(width=1920, height=1080))
        t = self.t = FlashTask(executor=ex, app=None)
        t.book = Ledger(Path(folder.name))
        t.config = {**t.default_config, "Inspect Only": False, "Auto Dismantle": True}
        t.inspect = False
        for name in ("check", "tap", "hover", "send_key", "info_set", "log_info", "log_debug",
                     "log_warning", "sleep", "upgrade_rounds", "foreground_step"):
            setattr(t, name, Mock())
        self.d = Dismantle(t)
        self.item = Item("星月仪", "脚部", 10, "紫色", False)

    def test_only_unlocked_ordinary_five_star_ten(self):
        self.assertTrue(allowed(self.item))
        for changes in (dict(locked=True), dict(locked=None), dict(level=0), dict(level=9),
                        dict(color="彩色"), dict(color="未识别"), dict(stars=4), dict(part="")):
            self.assertFalse(allowed(replace(self.item, **changes)))

    def test_switch_is_visible_and_off_by_default(self):
        t = self.t
        self.assertIs(t.default_config["Auto Dismantle"], False)
        self.assertFalse(t.config_type.get("Auto Dismantle", {}).get("hidden"))
        self.assertTrue(t.config_type["Single Selection"]["hidden"])
        for key, value in (("Auto Dismantle", False), ("Auto Dismantle", "true"), ("Inspect Only", True)):
            with patch.dict(t.config, {key: value}):
                with self.assertRaises(Pause):
                    self.d.run()
        t.tap.assert_not_called()

    def test_start_from_split_never_upgrades(self):
        t = self.t
        t.screen = Mock()
        t.screen.return_value.score.return_value = .96
        t.known_targets = Mock(return_value={self.item.key})
        with patch("src.tasks.FlashTask.Ledger", return_value=t.book), patch.object(Dismantle, "run") as run:
            t.run()
            run.assert_called_once_with(from_split=True)
        t.foreground_step.assert_not_called()
        t.upgrade_rounds.assert_not_called()

    def test_inspect_and_legacy_setting_cannot_submit(self):
        t = self.t
        t.config.update({"Inspect Only": True, "Single Selection": True})
        t.foreground_step.return_value = False
        with patch("src.tasks.FlashTask.Ledger", return_value=t.book), patch.object(Dismantle, "run") as run:
            t.run()
            run.assert_not_called()
        t.tap.assert_not_called()

    def test_no_upgrade_targets_still_cleans_when_enabled(self):
        t = self.t
        t.screen = Mock()
        t.screen.return_value.score.return_value = .1
        with patch("src.tasks.FlashTask.Ledger", return_value=t.book), patch.object(Dismantle, "run") as run:
            t.run()
            run.assert_called_once_with()
        t.upgrade_rounds.assert_not_called()

    def simulate(self):
        t = self.t
        s = Mock()
        s.showing_reward = False
        s.split_count.return_value = 0
        s.score.side_effect = lambda name, *args: (int(s.showing_reward) if name in ("split_reward","split_particle")
                                                  else int(name not in ("split_up", "lock")))
        t.tap.side_effect = lambda x,y,*args: setattr(s, "showing_reward", x == 1736)
        t.send_key.side_effect = lambda *args,**kwargs: setattr(s, "showing_reward", False)
        s.gray = np.zeros((1080, 1917), np.uint8)
        s.cards.return_value = [(210, 300)]
        t.screen = Mock(return_value=s)
        self.d.detail = Mock(return_value=self.item)
        self.d.selected = Mock(return_value=34921)
        self.d.particles = Mock(return_value=34921)
        return s

    def test_card_changed_or_already_selected(self):
        s = self.simulate()
        self.d.detail.side_effect = [self.item, self.item, replace(self.item, part="手部")]
        with self.assertRaises(Pause):
            self.d.batch(s, [(210, 300)])
        s.split_count.return_value = 1
        with self.assertRaises(Pause):
            self.d.batch(s, [(210, 300)])
        self.t.tap.assert_not_called()

    def test_wrong_selection_no_submit(self):
        s = self.simulate()
        self.d.selected.side_effect = Pause("选择不符")
        with self.assertRaises(Pause):
            self.d.batch(s, [(210, 300)])
        self.t.tap.assert_called_once_with(280, 368, .3)

    def test_missing_deposit_blocks_restart_and_double_submission(self):
        s = self.simulate()
        with self.assertRaisesRegex(Pause, "到账"):
            self.d.batch(s, [(210, 300)])
        self.t.book = Ledger(self.t.book.path.parent)
        with self.assertRaisesRegex(Pause, "待核验"):
            self.d.batch(s, [(210, 300)])
        self.assertEqual(self.t.tap.call_args_list, [call(280, 368, .3), call(1736, 990, 1.2)])

    def test_five_at_most_then_one_submission(self):
        s = self.simulate()
        s.cards.return_value = [(48+i*162, 116) for i in range(7)]
        self.d.collect = Mock()
        self.assertEqual(self.d.batch(s, s.cards.return_value), 5)
        self.assertEqual(self.t.tap.call_count, 6)
        self.assertEqual(self.t.tap.call_args, call(1736, 990, 1.2))
        self.d.collect.assert_called_once_with(34921, 5)

    def test_rescan_after_each_receipt(self):
        t = self.t
        s = self.simulate()
        t.edge = Mock(return_value=True)
        self.d.particles.side_effect = [34921, 35221, 35221, 35221, 35521, 35521]
        def repack(*args, **kwargs):
            s.showing_reward = False
            s.cards.return_value = [(48, 116)] if t.send_key.call_count == 1 else []
            self.d.selected.return_value += 300
        t.send_key.side_effect = repack
        self.assertEqual(self.d.run(from_split=True), 2)
        self.assertEqual(t.tap.call_args_list, [call(280, 368, .3), call(1736, 990, 1.2),
                                                call(118, 184, .3), call(1736, 990, 1.2)])
        self.assertIsNone(t.book.data["待核验"])

    @unittest.skipUnless(os.getenv("FLASH_SPLIT_REPLAY"), "需要分解前后截图")
    def test_real_screens(self):
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr
        ocr = ONNXPaddleOcr(use_angle_cls=False, use_openvino=True)
        def boxes(frame, log):
            return [SimpleNamespace(x=i, name=row[1][0], confidence=row[1][1])
                    for i, row in enumerate(ocr.ocr(frame, cls=False)[0] or [])]
        def snapshot(name):
            return Screen(cv.imread(str(Path(os.environ["FLASH_SPLIT_REPLAY"])/(name+".png"))))
        t = self.t
        t.ocr = boxes
        s = snapshot("sorted")
        self.assertTrue(order(s))
        self.assertFalse(order(snapshot("split")))
        cards = s.cards(True, True)
        self.assertEqual(len(cards), 11)
        locked = snapshot("list")
        self.assertTrue(locked.cards(ten=True))
        self.assertFalse(any(unlocked(locked, p) for p in locked.cards(ten=True)))
        found = [self.d.detail(snapshot(f"hover{i}"), s, pos) for i, pos in enumerate(cards)]
        self.assertEqual(found[8:10], [self.item, self.item])
        self.assertEqual(found[3], Item("镜中萤", "脚部", 10, "红色", False))
        self.assertEqual(found[-1], Item("梦之舞", "手部", 10, "蓝色", False))
        red = snapshot("chosen0")
        received = snapshot("received")
        self.assertEqual(self.d.selected(red, received, [(48, 116)]), 35221)
        red.image[801:896, 1250:1372] = snapshot("selected").image[801:896, 1250:1372]
        with self.assertRaises(Pause):
            self.d.selected(red, received, [(48, 116)])
        selected = snapshot("selected")
        with self.assertRaises(Pause):
            self.d.selected(selected, s, [cards[9]])
        self.assertTrue(reward(snapshot("after")))
        before = snapshot("before3")
        positions = before.cards(True, True)
        for n in range(1,6):
            screen = snapshot("chosen3" if n == 1 else f"multi{n}")
            self.assertEqual(self.d.selected(screen, before, positions[:n]), 36121)
        with self.assertRaises(Pause):
            self.d.selected(screen, before, positions[:4])
        with self.assertRaises(Pause):
            self.d.selected(screen, before, [positions[0]]*5)
        two = snapshot("after5")
        self.assertEqual(self.d.selected(snapshot("choice2"), two, two.cards(True, True)), 37621)
        with self.assertRaises(Pause):
            self.d.selected(snapshot("choice2"), two, two.cards(True, True)[::-1])
        t.screen = Mock(side_effect=[snapshot("reward5")]*4+[two]*2)
        self.d.collect(36121, 5)
        t.send_key.assert_called_once()
        t.send_key.reset_mock()
        cleaned = snapshot("cleaned")
        t.screen = Mock(side_effect=[snapshot("reward2")]*4+[cleaned]*2)
        self.d.collect(37621, 2)
        self.assertEqual(cleaned.cards(True, True), [])
        self.assertEqual(cleaned.split_count(), 0)
        t.send_key.assert_called_once()
        t.send_key.reset_mock()
        t.screen = Mock(side_effect=[s]+[snapshot("hover8")]*3+[selected]*4+
                        [snapshot("reward")]*6+[snapshot("received")]*2)
        self.assertTrue(self.d.batch(s, [cards[8]]))
        self.assertEqual(t.send_key.call_count, 2)
        self.assertIsNone(t.book.data["待核验"])
        self.assertEqual(t.tap.call_args_list, [call(280, 368, .3), call(1736, 990, 1.2)])
