import os
import tempfile
import unittest
from pathlib import Path
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import cv2 as cv
import numpy as np
from src.tasks.FlashTask import FlashTask, FocusLost, Item, Ledger, ListChanged, PARTS, Pause, Screen


class FlashFocusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        window = SimpleNamespace(hwnd=42)
        executor = SimpleNamespace(scene=None, method=SimpleNamespace(width=1920, height=1080),
                                   device_manager=SimpleNamespace(hwnd_window=window),
                                   exit_event=Event(), paused=False, interaction=Mock())
        t = self.t = FlashTask(executor=executor, app=None)
        t._enabled, t._paused, t.inspect = True, False, True
        t.config = t.default_config.copy()
        t.book = Ledger(Path(self.tmp.name))
        t.sleep, t.info_set, t.log_info, t.log_debug = Mock(), Mock(), Mock(), Mock()
        api = patch("src.tasks.FlashTask.win32gui")
        self.gui = api.start()
        self.addCleanup(api.stop)
        self.gui.GetForegroundWindow.return_value = 42
        self.gui.IsIconic.return_value = False
        self.gui.GetClientRect.return_value = (0, 0, 1920, 1080)
        self.gui.WindowFromPoint.return_value = 42
        self.gui.ClientToScreen.side_effect = lambda hwnd,p: (p[0]+100, p[1]+60)
        self.item = Item("光之羽", "头部", 0, "黄色", False)
        self.colors = dict.fromkeys(["黄色","蓝色","绿色","粉色","彩色"], True)

    def test_focus_must_stay_back_before_entry(self):
        t = self.t
        self.gui.GetForegroundWindow.side_effect = [7, 42, 7, 42, 42, 42, 42]
        t.enter = Mock(side_effect=t.check)
        t.foreground_step()
        self.assertEqual(t.sleep.call_count, 5)
        self.assertEqual(t.enter.call_count, 2)
        self.assertFalse(t.executor.interaction.mock_calls)
        self.gui.SetForegroundWindow.assert_not_called()

    def test_notification_covers_target(self):
        t = self.t
        self.gui.WindowFromPoint.return_value = 7
        with self.assertRaises(FocusLost) as lost:
            t.tap(958.5,540)
        self.gui.WindowFromPoint.assert_called_once_with((1060,600))
        self.assertFalse(t.executor.interaction.mock_calls)
        self.gui.WindowFromPoint.side_effect = [7, 42, 42, 42]
        t.wait_visible(lost.exception.point)
        self.assertEqual(t.sleep.call_count, 4)

    def test_minimized_timeout_and_stop(self):
        t = self.t
        self.gui.IsIconic.return_value = True
        with patch("src.tasks.FlashTask.time.monotonic", side_effect=[0, 1, 121]):
            with self.assertRaisesRegex(Pause,"超时"):
                t.wait_visible(None)
        t.sleep.side_effect = lambda _: t.executor.exit_event.set()
        with self.assertRaisesRegex(Pause,"已停止"):
            t.wait_visible(None)
        self.assertFalse(t.executor.interaction.mock_calls)

    def test_changed_handle_and_manual_pause(self):
        t = self.t
        t.check()
        t.hwnd.hwnd = 43
        with self.assertRaisesRegex(Pause,"已更换"):
            t.wait_visible(None)
        t._paused = True
        with self.assertRaisesRegex(Pause,"已停止"):
            t.check()

    def test_capture_interrupted_discards_frame(self):
        self.gui.GetForegroundWindow.side_effect = [42, 7]
        self.t.executor.next_frame = Mock(return_value=None)
        with self.assertRaises(FocusLost):
            self.t.screen()

    def test_drag_releases_before_waiting(self):
        t = self.t
        t.thumb = Mock(return_value=(1895,430,100))
        t.move_relative = Mock()
        self.gui.GetForegroundWindow.side_effect = [42,42,7]
        with patch("mouse.press") as press, patch("mouse.release") as release:
            with self.assertRaises(FocusLost):
                t.drag_thumb(Mock(),True)
            press.assert_called_once_with("left")
            release.assert_called_once_with("left")
            t.sleep.assert_not_called()

    def test_never_repeat_unconfirmed_action(self):
        t = self.t
        t.scan = Mock(side_effect=FocusLost())
        t.book.pending("升级或锁定待确认")
        with self.assertRaisesRegex(Pause,"待核验"):
            t.foreground_step("头部")
        t.book.pending(None)
        with self.assertRaisesRegex(Pause,"分解核验中断"):
            t.foreground_step("头部",review=True)
        self.assertEqual(t.scan.call_count, 2)
        self.assertFalse(t.executor.interaction.mock_calls)

    def test_rescan_only_verified_same_list(self):
        t = self.t
        t.scan = Mock(side_effect=[ListChanged("滚动条渐隐"),False])
        t.screen = Mock()
        t.list_ready = Mock(return_value="手部")
        self.assertFalse(t.foreground_step("手部"))
        self.assertEqual(t.scan.call_count,2)
        t.scan = Mock(side_effect=ListChanged("列表重排"))
        t.list_ready.return_value = "脚部"
        with self.assertRaisesRegex(Pause,"原部位"):
            t.foreground_step("手部")
        t.scan.assert_called_once()
        t.list_ready.return_value = "手部"
        t.book.pending("强化已提交")
        with self.assertRaises(ListChanged):
            t.foreground_step("手部")
        self.assertEqual(t.scan.call_count,2)
        self.assertFalse(t.executor.interaction.mock_calls)

    def test_rescan_cap_and_stop_during_retry(self):
        t = self.t
        t.scan = Mock(side_effect=ListChanged("列表重排"))
        t.list_ready = Mock(return_value="手部")
        t.screen = Mock()
        with self.assertRaises(ListChanged):
            t.foreground_step("手部")
        self.assertEqual(t.scan.call_count,3)
        del t.screen
        t.executor.next_frame = Mock(return_value=None)
        t.sleep.side_effect = lambda _: t.executor.exit_event.set()
        with self.assertRaisesRegex(Pause,"已停止"):
            t.stable(t.part)
        t.executor.next_frame.assert_called_once()
        self.assertFalse(t.executor.interaction.mock_calls)

    def test_unknown_or_loaded_preview_stops(self):
        t = self.t
        t.scan = Mock(side_effect=FocusLost())
        t.return_to_list = Mock()
        s = Mock()
        t.screen = Mock(return_value=s)
        s.page.return_value = "upgrade"
        s.empty_preview.side_effect = Pause("已放入材料")
        with self.assertRaisesRegex(Pause,"已放入材料"):
            t.foreground_step("手部")
        s.page.side_effect = Pause("未知弹窗")
        with self.assertRaisesRegex(Pause,"未知弹窗"):
            t.foreground_step("脚部")
        t.return_to_list.assert_not_called()
        self.assertFalse(t.executor.interaction.mock_calls)

    def test_resume_same_page_without_repeating_checked_card(self):
        t = self.t
        s = Mock()
        s.page.return_value = "list"
        s.cards.return_value = [(1400,200),(1560,200)]
        s.gray = np.random.default_rng(1).integers(0,256,(1080,1917),dtype=np.uint8)
        t.screen = Mock(return_value=s)
        t.part = t.list_ready = Mock(return_value="头部")
        t.edge = Mock(return_value=True)
        t.thumb = Mock(return_value=(1895,430,100))
        t.hover, t.tap, t.upgrade = Mock(), Mock(), Mock()
        t.return_to_list = Mock(return_value="头部")
        t.select = Mock(side_effect=[(self.item,self.colors), FocusLost(),
                                     (Item("咏月","头部",0,"白色",False),self.colors)])
        self.assertFalse(t.foreground_step("头部"))
        self.assertEqual(t.select.call_args_list,
                         [call("头部",(1560,200)),call("头部",(1400,200)),call("头部",(1400,200))])
        self.assertEqual(set(t.book.rows), {"光之羽·头部","咏月·头部"})
        t.upgrade.assert_not_called()
        t.tap.assert_not_called()
        # 同样的卡片位置，图案发生改变，不能复用上次进度。
        changed = Mock(gray=s.gray.copy())
        changed.cards.return_value = s.cards()
        changed.gray[227:298,1576:1684] = 0
        self.assertEqual(t.resume_index(changed),0)

    def test_run_continues_through_last_part(self):
        t = self.t
        t.log_warning = Mock()
        current = PARTS[0]
        interruptions = []
        s = Mock()
        s.page.return_value = "list"
        s.cards.return_value = [(1400,200),(1560,200)]
        s.gray = np.random.default_rng(2).integers(0,256,(1080,1917),dtype=np.uint8)
        t.screen = Mock(return_value=s)
        t.list_ready = t.part = lambda screen: current
        t.edge = Mock(return_value=True)
        t.thumb = Mock(return_value=(1895,430,100))
        t.hover = Mock()
        def switch(x,y):
            nonlocal current
            t.check()
            self.assertEqual(x,1342)
            current = PARTS[(y-163)//107]
        t.tap = Mock(side_effect=switch)
        def select(part,pos):
            self.assertEqual(part,current)
            if pos[0] == 1400 and part not in interruptions:
                interruptions.append(part)
                self.gui.GetForegroundWindow.return_value = 7
            t.check()
            name = "光之羽" if pos[0]==1560 else "咏月"
            return Item(name,part,0,"黄色",False), dict(self.colors,彩色=name=="光之羽")
        def sleep(delay):
            if delay==.15:
                self.gui.GetForegroundWindow.return_value = 42
        t.sleep.side_effect = sleep
        t.select = Mock(side_effect=select)
        t.return_to_list = lambda: current
        t.upgrade, t.single = Mock(), Mock()
        with patch("src.tasks.FlashTask.Ledger",return_value=t.book):
            t.run()
        self.assertEqual(interruptions,list(PARTS))
        self.assertEqual(t.select.call_count,9)
        self.assertEqual(t.tap.call_args_list,[call(1342,270),call(1342,377)])
        records = Ledger(Path(self.tmp.name)).rows
        self.assertEqual(len(records),6)
        for part in PARTS:
            self.assertTrue(records["光之羽·"+part]["彩色"])
            self.assertFalse(records["咏月·"+part]["彩色"])
        t.upgrade.assert_not_called()
        t.single.assert_not_called()
        t.log_warning.assert_not_called()
        t.info_set.assert_any_call("祝福闪光","检查结束")

    @unittest.skipUnless(os.getenv("FLASH_SHOTS"),"需要用户截图")
    def test_real_preview_interruption(self):
        t = self.t
        def shot(prefix):
            path = next(Path(os.environ["FLASH_SHOTS"]).glob("codex-clipboard-"+prefix+"*.png"))
            return Screen(cv.imread(str(path)))
        preview, listing = shot("6c394"), shot("74beb")
        t.scan = Mock(side_effect=[FocusLost(), False])
        t.tap, t.hover = Mock(), Mock()
        t.screen = Mock(side_effect=[preview,preview,listing,listing])
        self.assertFalse(t.foreground_step("头部"))
        t.tap.assert_called_once_with(66,51,.95)
        t._checkpoint = listing, 2
        self.assertEqual(t.resume_index(shot("74beb")),2)
        self.assertEqual(t.resume_index(shot("2bb435")),0)
