"""不向游戏发送输入，模拟从空预览、放入、结果到返回列表的全过程。"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import numpy as np

from src.tasks.FlashTask import (ClickBlocked, FlashTask, FocusLost, InsufficientMaterials, Item, Ledger,
                                 Pause, Screen, Unclear)


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.item = Item("镜中萤","脚部",0,"黄色",False)
        self.colors = dict(蓝色=False,红色=False,黄色=False,绿色=True,彩色=False)
        ex = SimpleNamespace(scene=None,method=SimpleNamespace(width=1920,height=1080))
        t = self.task = FlashTask(executor=ex,app=None)
        t.book = Ledger(self.folder)
        t.book.update(self.item,self.colors)
        t.targets = {self.item.key}
        t.config = {"Inspect Only":False, "Upgrade Limit":2}
        t.remaining, t.inspect = 2, False
        t.check, t.sleep, t.log_info, t.info_set = Mock(), Mock(), Mock(), Mock()
        t.hover = Mock()
        self.stage = "empty"
        self.color = "绿色"
        self.coins = "72000"
        self.locked = False
        self.title = "镜中萤·脚部"
        s = self.screen = Mock()
        s.image = np.zeros((1080,1917,3),np.uint8)
        s.page.return_value = "upgrade"
        s.material_filter.return_value = 4
        s.result.side_effect = lambda: self.stage == "result"
        s.result_badge.return_value = None
        s.score.return_value = .99
        s.cards.return_value = []
        s.locked.side_effect = lambda: self.locked
        t.screen = Mock(return_value=s)
        t.part = Mock(return_value="脚部")
        t.ocr = Mock(side_effect=lambda **kw: [
            SimpleNamespace(name="2" if self.colors.get(self.color) else "1",confidence=.995)])
        t.text = lambda screen,rect,pattern: (self.coins if rect==(1745,19,1904,78)
                                             else self.item.name if rect==(1240,87,1690,148)
                                             else self.title if "头部" in pattern else self.color)
        s.rainbow_max.return_value = True
        s.colors.side_effect = lambda: dict(self.colors,彩色=True)
        def preview(screen,part,ready=False):
            self.assertEqual(self.stage,"loaded" if ready else "empty")
            return (self.item.name if ready else self.item),self.colors.copy()
        t.preview = Mock(side_effect=preview)
        def tap(x,y,*args):
            transitions = {
                (1696,761):("empty","loaded"),
                (1736,990):("loaded","result"),
                (515,560):("result","advance"),
                (66,51):("advance","list"),
                (336,1014):("list","list"),
            }
            old,new = transitions[x,y]
            self.assertEqual(self.stage,old)
            if (x,y)==(336,1014):
                self.assertFalse(self.locked)
                self.locked = True
            self.stage = new
        t.tap = Mock(side_effect=tap)

    def test_duplicate_returns_then_new_locks_before_next(self):
        t = self.task
        t.upgrade(self.item,self.colors)
        self.assertEqual(self.stage,"list")
        self.assertFalse(self.locked)
        self.assertEqual(t.remaining,1)
        self.assertIsNone(t.book.data["待核验"])
        self.stage, self.color = "empty","红色"
        t.upgrade(self.item,self.colors)
        self.assertEqual(t.remaining,0)
        self.assertTrue(self.locked)
        cycle = [call(1696,761),call(1736,990,2),call(515,560,1),call(66,51,.95)]
        self.assertEqual(t.tap.call_args_list,cycle*2+[call(336,1014)])
        book = Ledger(self.folder)
        self.assertTrue(book.rows[self.item.key]["红色"])
        self.assertIsNone(book.data["待核验"])
        with self.assertRaises(Pause):
            t.upgrade(self.item,book.rows[self.item.key])
        self.assertEqual(t.tap.call_count,9)

    def test_recover_multiple_reads_without_repeat_inputs(self):
        t = self.task
        self.color = "红色"
        # 放入后和结果页先出现不清晰帧，数量也有一帧未读清。
        before = (self.item,self.colors)
        ready = (self.item.name,self.colors)
        t.preview.side_effect = [before,before,ready,Unclear("扫光"),ready,ready,ready]
        self.screen.result_badge.side_effect = [Unclear("结果未显示"),None,None]
        t.ocr.side_effect = [[], *[[SimpleNamespace(name="1",confidence=.99)]]*2]
        self.screen.locked.side_effect = [False,False,False,False,Unclear("锁动画"),True,True]
        t.upgrade(self.item,self.colors)
        self.assertEqual(t.tap.call_args_list,[
            call(1696,761),call(1736,990,2),call(515,560,1),call(66,51,.95),call(336,1014)])
        self.assertTrue(self.locked)
        self.assertIsNone(Ledger(self.folder).data["待核验"])

    def test_result_focus_loss_recovers_only_by_reading(self):
        t = self.task
        t.wait_visible = Mock()
        self.screen.result.side_effect = [True,FocusLost(),True,True,False,False]
        t.upgrade(self.item,self.colors)
        t.wait_visible.assert_called_once_with(None)
        self.assertEqual(t.tap.call_args_list.count(call(1736,990,2)),1)
        self.assertEqual(self.stage,"list")
        self.assertIsNone(t.book.data["待核验"])

    def test_no_second_click_when_lock_confirmation_never_arrives(self):
        t = self.task
        self.color = "红色"
        self.screen.locked.side_effect = lambda: False
        with self.assertRaisesRegex(Unclear,"闭锁"):
            t.upgrade(self.item,self.colors)
        self.assertEqual(t.tap.call_args_list.count(call(336,1014)),1)
        self.assertTrue(Ledger(self.folder).data["待核验"])
        with self.assertRaises(Pause):
            t.upgrade(self.item,self.colors)
        self.assertEqual(t.tap.call_count,5)

    def test_closed_during_retry_must_not_toggle(self):
        self.color = "红色"
        self.screen.locked.side_effect = [True,Unclear("锁反光"),False]
        with self.assertRaisesRegex(Pause,"冲突"):
            self.task.upgrade(self.item,self.colors)
        self.assertNotIn(call(336,1014),self.task.tap.call_args_list)

    def test_already_locked_at_last_check(self):
        self.color = "红色"
        self.screen.locked.side_effect = [False,False,True,True,True]
        self.task.upgrade(self.item,self.colors)
        self.assertNotIn(call(336,1014),self.task.tap.call_args_list)
        self.assertIsNone(self.task.book.data["待核验"])

    def test_incomplete_fill_stops_entire_run(self):
        t = self.task
        t.log_warning = Mock()
        t.enter = Mock()
        t.scan = Mock(side_effect=lambda *a,**kw:t.upgrade(self.item,self.colors))
        t.preview.side_effect = [(self.item,self.colors)]*2+[InsufficientMaterials("无法升到10级")]
        with patch("src.tasks.FlashTask.Ledger",return_value=t.book):
            t.run()
        t.scan.assert_called_once()
        t.tap.assert_called_once_with(1696,761)
        self.assertEqual(t.remaining,2)
        self.assertIsNone(t.book.data["待核验"])

    def test_empty_slot_timeout_never_refills(self):
        t = self.task
        t.preview.side_effect = [(self.item,self.colors)]*2+[Unclear("材料槽为空")]*8
        with self.assertRaisesRegex(InsufficientMaterials,"10 级"):
            t.upgrade(self.item,self.colors)
        t.tap.assert_called_once_with(1696,761)
        self.assertIsNone(t.book.data["待核验"])

    def test_recheck_after_slow_save(self):
        t = self.task
        ready = (self.item.name,self.colors)
        t.preview.side_effect = [(self.item,self.colors)]*2+[ready]*3+[InsufficientMaterials("等级9")]
        with patch("src.tasks.FlashTask.time.monotonic",side_effect=[0,1]):
            with self.assertRaises(InsufficientMaterials):
                t.upgrade(self.item,self.colors)
        t.tap.assert_called_once_with(1696,761)
        self.assertIsNone(Ledger(self.folder).data["待核验"])

    def test_temporary_write_error_retries_only_file(self):
        t = self.task
        self.color = "红色"
        write = Path.write_text
        failures = []
        def busy(path,*args,**kwargs):
            if self.locked and len(failures)<2:
                failures.append(path)
                raise PermissionError()
            return write(path,*args,**kwargs)
        with patch.object(Path,"write_text",busy),patch("src.tasks.FlashTask.time.sleep"):
            t.upgrade(self.item,self.colors)
        self.assertEqual(len(failures),2)
        self.assertEqual(t.tap.call_args_list.count(call(1736,990,2)),1)
        self.assertEqual(t.tap.call_args_list.count(call(336,1014)),1)
        book = Ledger(self.folder)
        self.assertTrue(book.rows[self.item.key]["红色"])
        self.assertIsNone(book.data["待核验"])

    def test_focus_loss_after_fill_never_refills(self):
        t = self.task
        t.wait_visible = Mock()
        t.hover.side_effect = [FocusLost(),None]
        t.upgrade(self.item,self.colors)
        t.wait_visible.assert_called_once_with(None)
        self.assertEqual(t.tap.call_args_list.count(call(1696,761)),1)
        self.assertEqual(t.tap.call_args_list.count(call(1736,990,2)),1)

    def test_blocked_before_dispatch_waits_then_sends_once(self):
        t = self.task
        t.wait_visible = Mock()
        send = Mock(side_effect=t.tap.side_effect)
        def tap(x,y,*args):
            if (x,y)==(1736,990) and not t.wait_visible.called:
                raise ClickBlocked((.91,.92))
            send(x,y,*args)
        t.tap.side_effect = tap
        t.upgrade(self.item,self.colors)
        t.wait_visible.assert_called_once_with((.91,.92))
        self.assertEqual(send.call_args_list.count(call(1736,990,2)),1)
        self.assertEqual(send.call_args_list.count(call(1696,761)),1)
        self.assertIsNone(t.book.data["待核验"])

    def test_blocked_before_dispatch_changed_item_never_submits(self):
        t = self.task
        t.wait_visible = lambda point:self.screen.image.fill(120)
        t.tap.side_effect = [None,ClickBlocked((.91,.92))]
        t.preview.side_effect = [(self.item,self.colors)]*2+[(self.item.name,self.colors)]*4
        with self.assertRaisesRegex(Pause,"等待期间"):
            t.upgrade(self.item,self.colors)
        self.assertEqual(t.tap.call_count,2)
        self.assertIsNone(Ledger(self.folder).data["待核验"])

    def test_loss_inside_input_never_resends(self):
        t = self.task
        t.tap.side_effect = [None,FocusLost()]
        t.preview.side_effect = [(self.item,self.colors)]*2+[(self.item.name,self.colors)]*3
        with self.assertRaises(FocusLost):
            t.upgrade(self.item,self.colors)
        self.assertTrue(Ledger(self.folder).data["待核验"])
        self.assertEqual(t.tap.call_count,2)

    def test_level_below_ten_at_final_check(self):
        t = self.task
        ready = (self.item.name,self.colors)
        t.preview.side_effect = [(self.item,self.colors)]*2+[ready,ready,InsufficientMaterials("等级9")]
        with self.assertRaises(InsufficientMaterials):
            t.upgrade(self.item,self.colors)
        t.tap.assert_called_once_with(1696,761)
        self.assertIsNone(t.book.data["待核验"])

    def test_independent_ten_digits_and_green_required(self):
        from src.tasks.FlashTask import T
        s = Screen(np.zeros((1080,1917,3),np.uint8))
        s.gray[186:236,1424:1660] = T["ready"]
        s.image[194:221,1603:1646] = (50,150,100)
        self.assertTrue(s.reaches_ten())
        s.image[194:221,1603:1646] = 150
        self.assertFalse(s.reaches_ten())
        s.image[194:221,1603:1646] = (50,150,100)
        s.gray[186:236,1623:1656] = 230
        self.assertGreater(s.score("ready",1424,186),.85)
        self.assertFalse(s.reaches_ten())
        with patch.object(s,"score",wraps=s.score) as score:
            score.side_effect = lambda k,*args: .99 if k=="five" else Screen.score(s,k,*args)
            with self.assertRaises(InsufficientMaterials):
                s.materials(True)

    def test_final_save_failure_keeps_pending_and_original_colors(self):
        t = self.task
        self.color = "红色"
        original = Path.replace
        def interrupted(source,target):
            if self.locked:
                raise PermissionError()
            return original(source,target)
        with patch.object(Path,"replace",interrupted),patch("src.tasks.FlashTask.time.sleep"):
            with self.assertRaises(PermissionError):
                t.upgrade(self.item,self.colors)
        book = Ledger(self.folder)
        self.assertEqual(t.book.data,book.data)
        self.assertFalse(book.rows[self.item.key]["红色"])
        self.assertTrue(book.data["待核验"])
        self.assertEqual(t.tap.call_args_list.count(call(336,1014)),1)

    def test_duplicate_rainbow_is_kept(self):
        self.color = "彩色"
        self.colors["彩色"] = True
        self.task.book.update(self.item,self.colors)
        self.task.upgrade(self.item,self.colors)
        self.assertTrue(self.locked)

    def test_rainbow_only_opt_in_until_five(self):
        t = self.task
        self.colors.update(黄色=True,蓝色=True,红色=True)
        t.book.update(self.item,self.colors)
        self.assertEqual(t.known_targets(),set())
        t.config["Collect Rainbow"] = True
        self.assertEqual(t.known_targets(),{self.item.key})
        t.upgrade(self.item,self.colors)
        self.assertFalse(self.locked)
        self.assertIn(self.item.key,t.targets)
        self.stage,self.color = "empty","彩色"
        t.upgrade(self.item,self.colors)
        self.assertTrue(self.locked)
        self.assertFalse(t.known_targets() or t.targets)
        self.assertTrue(all(t.book.rows[self.item.key].values()))
        self.assertEqual(t.ocr.call_count,2)

    def test_rainbow_without_max_confirmation_stops(self):
        self.color = "彩色"
        self.screen.rainbow_max.return_value = False
        with self.assertRaisesRegex(Pause,"彩色满级页"):
            self.task.upgrade(self.item,self.colors)
        self.assertTrue(self.task.book.data["待核验"])
        self.assertFalse(self.locked)

    def test_last_ordinary_keeps_target_in_rainbow_mode(self):
        t = self.task
        t.config["Collect Rainbow"] = True
        self.colors.update(黄色=True,红色=True)
        t.book.update(self.item,self.colors)
        self.color = "蓝色"
        t.upgrade(self.item,self.colors)
        self.assertTrue(self.locked)
        self.assertIn(self.item.key,t.targets)
        self.assertFalse(t.book.rows[self.item.key]["彩色"])

    def test_rainbow_already_locked_not_toggled(self):
        self.color,self.locked = "彩色",True
        self.task.upgrade(self.item,self.colors)
        self.assertNotIn(call(336,1014),self.task.tap.call_args_list)
        self.assertTrue(self.task.book.rows[self.item.key]["彩色"])

    def test_rainbow_missing_tick_stops_before_return(self):
        self.color = "彩色"
        self.screen.colors.side_effect = lambda: self.colors
        with self.assertRaisesRegex(Pause,"彩色满级页"):
            self.task.upgrade(self.item,self.colors)
        self.assertEqual(self.stage,"advance")
        self.assertFalse(self.locked)

    def test_collect_rainbow_switch_visible_and_off_by_default(self):
        t = self.task
        self.assertIs(t.default_config["Collect Rainbow"], False)
        self.assertFalse(t.config_type.get("Collect Rainbow",{}).get("hidden"))
        self.assertIn("不使用臻彩材料",t.config_description["Collect Rainbow"])

    def test_count_over_one_prevents_lock_even_if_previously_missing(self):
        self.color = "黄色"
        self.task.ocr.side_effect = lambda **kw: [SimpleNamespace(name="12",confidence=.99)]
        self.task.upgrade(self.item,self.colors)
        self.assertFalse(self.locked)
        self.assertEqual(self.stage,"list")
        self.assertTrue(self.task.book.rows[self.item.key]["黄色"])
        self.assertNotIn(call(336,1014),self.task.tap.call_args_list)

    def test_conflicting_counts_do_not_toggle(self):
        self.color = "黄色"
        self.task.ocr.side_effect = [[SimpleNamespace(name=n,confidence=.99)] for n in ["1","2"]]
        with self.assertRaisesRegex(Pause,"画面变化"):
            self.task.upgrade(self.item,self.colors)
        self.assertTrue(self.task.book.data["待核验"])
        self.assertFalse(self.locked)

    def test_unknown_count_never_treated_as_one(self):
        for name,score in [("0",1), ("1/6",1), ("1",.65), ("",1), ("未拥有",1)]:
            self.task.ocr.side_effect = lambda **kw: [SimpleNamespace(name=name,confidence=score)]
            with self.assertRaisesRegex(Pause,"同色数量"):
                self.task.owned_count(self.screen)

    def test_last_ordinary_color_removes_target_without_rainbow(self):
        self.colors.update(黄色=True,红色=True)
        self.task.book.update(self.item,self.colors)
        self.color = "蓝色"
        self.task.upgrade(self.item,self.colors)
        self.assertTrue(self.locked)
        self.assertNotIn(self.item.key,self.task.targets)
        row = Ledger(self.folder).rows[self.item.key]
        self.assertFalse(row["彩色"])
        self.assertTrue(all(list(row.values())[:4]))

    def test_insufficient_coins_before_fill(self):
        self.coins = "71692"
        with self.assertRaisesRegex(Pause,"还差 308"):
            self.task.upgrade(self.item,self.colors)
        self.task.tap.assert_not_called()
        self.assertIsNone(self.task.book.data["待核验"])
        self.assertEqual(self.task.remaining,2)

    def test_insufficient_materials_never_submit(self):
        t = self.task
        t.preview.side_effect = [(self.item,self.colors)]*2+[Pause("材料不足")]
        with self.assertRaisesRegex(Pause,"材料不足"):
            t.upgrade(self.item,self.colors)
        t.tap.assert_called_once_with(1696,761)
        self.assertEqual(t.remaining,2)
        self.assertIsNone(t.book.data["待核验"])

    def test_no_unlock_after_automatic_lock(self):
        self.color,self.locked = "黄色",True
        self.task.upgrade(self.item,self.colors)
        self.assertNotIn(call(336,1014),self.task.tap.call_args_list)
        self.assertTrue(self.locked)

    def test_unknown_color_stays_pending(self):
        self.color = "紫色"
        with self.assertRaisesRegex(Pause,"颜色与强化前"):
            self.task.upgrade(self.item,self.colors)
        self.assertIn("紫色",Ledger(self.folder).data["待核验"])
        self.assertEqual(self.stage,"result")

    def test_wrong_part_cannot_lock_or_continue(self):
        self.color,self.title = "蓝色","镜中萤·手部"
        with self.assertRaisesRegex(Pause,"身份不符"):
            self.task.upgrade(self.item,self.colors)
        self.assertFalse(self.locked)
        self.assertFalse(self.task.book.rows[self.item.key]["蓝色"])
        self.assertTrue(self.task.book.data["待核验"])

    def test_timeout_does_not_submit_twice(self):
        t = self.task
        self.screen.result.side_effect = lambda: False
        with self.assertRaisesRegex(Pause,"未看到升级结果"):
            t.upgrade(self.item,self.colors)
        with self.assertRaisesRegex(Pause,"已知缺色"):
            t.upgrade(self.item,self.colors)
        self.assertEqual(t.tap.call_args_list,[call(1696,761),call(1736,990,2)])

    def test_animation_obscures_second_result_frame(self):
        self.screen.result.side_effect = [True,False,True,True,False,False]
        self.task.upgrade(self.item,self.colors)
        self.assertFalse(self.locked)
        self.assertEqual(self.stage,"list")
        self.assertEqual(self.task.tap.call_args_list.count(call(1736,990,2)),1)

    def test_changed_last_frame_no_spend(self):
        t = self.task
        t.preview.side_effect = [(self.item,self.colors)]*2+[(self.item.name,self.colors)]*2+[
            ("风荷",self.colors)]
        with self.assertRaisesRegex(Pause,"升级目标"):
            t.upgrade(self.item,self.colors)
        t.tap.assert_called_once_with(1696,761)
        self.assertIsNone(t.book.data["待核验"])

    def test_only_confirmed_filter_option_allowed(self):
        t = self.task
        box = SimpleNamespace(x=30,y=190,width=170,height=36,name="4星及以下素材",confidence=.99)
        t.ocr = Mock(return_value=[box])
        self.screen.material_filter.return_value = 3
        t.tap = Mock()
        t.prepare_materials(self.item,self.colors)
        self.assertEqual(t.tap.call_args_list,[call(1547,763),call(1345,628)])
        self.screen.materials.assert_called_once_with(False)
        for name in ["5星及以下素材","3星及以下素材","4星"]:
            box.name = name
            with self.assertRaises(Pause):
                t.four_option(self.screen)
        box.name = "4星及以下素材"
        self.screen.page.return_value = "split"
        with self.assertRaises(Pause):
            t.four_option(self.screen)

    def test_unknown_target_or_only_rainbow_never_fill(self):
        t = self.task
        t.targets.clear()
        with self.assertRaises(Pause):
            t.upgrade(self.item,self.colors)
        t.targets.add(self.item.key)
        with self.assertRaises(Pause):
            t.upgrade(self.item,dict(self.colors,蓝色=True,红色=True,黄色=True))
        t.tap.assert_not_called()

    def test_run_rescans_after_every_spend_then_stops_at_limit(self):
        t = self.task
        t.book.update(Item("镜中萤","手部",0,"黄色",False),dict(self.colors,蓝色=True,红色=True,黄色=True))
        t.enter = Mock()
        def scan(part,review):
            self.assertEqual(t.targets,{self.item.key})
            self.assertEqual(part,"脚部")
            self.assertFalse(review)
            if self.stage=="list":
                self.stage,self.color = "empty","红色"
            t.upgrade(self.item,self.colors)
            return True
        t.scan = Mock(side_effect=scan)
        with patch("src.tasks.FlashTask.Ledger",return_value=t.book):
            t.run()
        self.assertEqual(t.scan.call_count,2)
        self.assertTrue(self.locked)
        t.info_set.assert_any_call("祝福闪光","已达到本次强化上限")

    def test_round_tries_each_target_before_repeating(self):
        t = self.task
        t.targets = {"雨铃落·脚部","光之羽·手部","咏月·手部"}
        t.remaining = 5
        order = []
        def step(part):
            key = sorted(k for k in t.targets - t.round_done if k.endswith(part))[0]
            t.round_done.add(key)
            order.append(key)
            t.remaining -= 1
            return True
        t.foreground_step = step
        t.upgrade_rounds({"光之羽·手部"})
        self.assertEqual(order,["咏月·手部","雨铃落·脚部","光之羽·手部","咏月·手部","雨铃落·脚部"])
        self.assertIsNone(t.round_done)

    def test_unavailable_does_not_loop(self):
        t = self.task
        t.foreground_step = Mock(return_value=False)
        t.upgrade_rounds()
        t.foreground_step.assert_called_once_with("脚部")
        t.tap.assert_not_called()

    def test_busy_ledger_only_retries_replace(self):
        book = self.task.book
        book.pending("返回待确认")
        replace = Path.replace
        calls = []
        def transient(source, target):
            calls.append(target)
            if len(calls)<3:
                raise PermissionError()
            return replace(source,target)
        with patch.object(Path,"replace",transient),patch("src.tasks.FlashTask.time.sleep"):
            book.pending(None)
        self.assertEqual(len(calls),3)
        self.assertIsNone(Ledger(self.folder).data["待核验"])
        self.task.tap.assert_not_called()

    def test_permanent_save_error_retains_pending(self):
        book = self.task.book
        book.pending("返回待确认")
        with patch.object(Path,"replace",side_effect=PermissionError()),patch("src.tasks.FlashTask.time.sleep"):
            with self.assertRaises(PermissionError):
                book.pending(None)
        self.assertEqual(book.data["待核验"],"返回待确认")
        self.assertEqual(Ledger(self.folder).data["待核验"],"返回待确认")
