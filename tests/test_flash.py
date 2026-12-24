import json
import os
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

import cv2 as cv
import numpy as np

from src.tasks.FlashTask import FlashTask, Item, Ledger, PARTS, Pause, Screen, plan, protect


class FlashTests(unittest.TestCase):
    def setUp(self):
        self.item = Item("咏月","脚部",0,"白色",False)
        self.colors = dict(zip(["白色","黄色","红色","紫色","彩色"],[False,False,True,True,False]))
        self.full = dict.fromkeys(self.colors,True)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.book = Ledger(self.folder)
        executor = SimpleNamespace(scene=None,method=SimpleNamespace(width=1920,height=1080))
        self.task = t = FlashTask(executor=executor,app=None)
        t.config = t.default_config.copy()
        t.book = self.book
        t.tap = Mock()
        t.hover = Mock()
        t.log_info = Mock()
        t.inspect = False
        t.remaining = 1
        t.check = Mock()
        t.sleep = Mock()

    def test_decisions(self):
        self.assertEqual(plan(self.item,self.colors),"强化")
        self.assertEqual(plan(self.item,dict(self.full,彩色=False)),"只缺彩色")
        self.assertEqual(plan(self.item,self.full),"分解")
        self.assertTrue(protect(self.full,"彩色"))
        self.assertTrue(protect(self.colors,"白色"))
        self.assertFalse(protect(self.colors,"红色"))
        for change in [dict(level=10),dict(level=1),dict(locked=True),dict(locked=None),
                       dict(stars=4),dict(part=""),dict(color="彩色")]:
            with self.assertRaises(Pause):
                plan(replace(self.item,**change),self.full)
        for colors in [{},dict(self.full,红色=None),dict(self.full,灰色=True)]:
            with self.assertRaises(Pause):
                plan(self.item,colors)

    def test_persistence(self):
        for part in PARTS:
            for _ in range(2):
                self.book.update(replace(self.item,part=part),self.full if part!="脚部" else self.colors)
        again = Ledger(self.folder)
        self.assertEqual(len(again.rows),3)
        self.assertIn("咏月·脚部 缺白色、黄色、彩色",again.report())
        self.assertIn("咏月·手部 五色已齐",again.report())
        with self.assertRaises(Pause):
            again.update(replace(self.item,part="手部"),self.colors)
        again.pending("待确认")
        self.assertEqual(Ledger(self.folder).data["待核验"],"待确认")

    def test_readonly_and_unknown(self):
        t = self.task
        self.assertTrue(t.config["Inspect Only"])
        t.inspect = True
        with self.assertRaises(Pause):
            t.upgrade(self.item,self.colors)
        with self.assertRaises(Pause):
            t.single(self.item,self.full)
        t.tap.assert_not_called()
        with self.assertRaises(Pause):
            Screen(np.zeros((1080,1920,3),np.uint8)).page()

    def test_single_requires_fresh_same_part(self):
        t = self.task
        t.config["Single Selection"] = True
        self.book.update(replace(self.item,part="手部"),self.full)
        for colors in [self.full,self.colors,dict(self.full,彩色=False)]:
            with self.assertRaises(Pause):
                t.single(self.item,colors)
        t.tap.assert_not_called()

    def test_already_locked_never_toggle(self):
        t = self.task
        s = Mock()
        s.score.return_value = 1
        s.cards.return_value = []
        s.locked.return_value = True
        t.screen = Mock(return_value=s)
        t.part = Mock(return_value="脚部")
        t.retain(self.item)
        t.tap.assert_not_called()
        s.locked.side_effect = [False,False,False,True,True]
        t.retain(self.item)
        t.tap.assert_called_once_with(336,1014)

    def test_changed_preview_blocks_spend(self):
        t = self.task
        t.targets = {self.item.key}
        self.book.update(self.item,self.colors)
        t.screen = Mock()
        t.stable = Mock(side_effect=[72000,4,(self.item,self.colors),("另一个",self.colors)])
        with self.assertRaises(Pause):
            t.upgrade(self.item,self.colors)
        self.assertEqual(t.tap.call_args_list,[call(1696,761)])

    def test_upgrade_and_return(self):
        t = self.task
        t.targets = {self.item.key}
        self.book.update(self.item,self.colors)
        t.screen = Mock()
        t.screen.return_value.image = np.zeros((1080,1917,3),np.uint8)
        t.preview = Mock(return_value=("咏月",self.colors))
        t.stable = Mock(side_effect=[72000,4,(self.item,self.colors),("咏月",self.colors),None])
        t.result_color = Mock(return_value="白色")
        t.return_to_list = Mock(return_value="脚部")
        t.retain = Mock()
        t.upgrade(self.item,self.colors)
        t.retain.assert_called_once_with(self.item, False)
        self.assertEqual(t.tap.call_args_list,[call(1696,761),call(1736,990,2),call(515,560,1)])
        self.assertTrue(self.book.rows[self.item.key]["白色"])
        self.assertIsNone(self.book.data["待核验"])

    @unittest.skipUnless(os.getenv("FLASH_SHOTS"),"需要本次用户截图")
    def test_screenshots(self):
        def shot(prefix):
            path = next(Path(os.environ["FLASH_SHOTS"]).glob("codex-clipboard-"+prefix+"*.png"))
            return Screen(cv.imread(str(path)))
        t = self.task
        for key,part,locked in [("74beb","头部",False),("efb76","手部",True),("2bb435","脚部",True)]:
            s = shot(key)
            self.assertEqual(t.part(s),part)
            self.assertEqual(t.start_page(s),"祝福闪光")
            self.assertEqual(s.locked(),locked)
        self.assertEqual(len(shot("74beb").cards()),4)
        self.assertFalse(shot("efb76").cards())
        self.assertEqual(shot("926a80").colors(),self.colors)
        self.assertTrue(all(shot("6c394").colors().values()))
        for key in ["bd7e9","f2436"]:
            s = shot(key)
            self.assertFalse(any(s.colors().values()))
            s.materials(True)
            with self.assertRaises(Pause):
                s.materials(False)
        shot("926a80").materials(False)
        self.assertTrue(shot("f71979").result())
        self.assertEqual(shot("5b8a0").split_count(),0)
        self.assertEqual(shot("163c60").split_count(),0)
        self.assertEqual(shot("6a885").split_count(),1)
        shot("7bb047").tooltip()
        shot("163c60").tooltip()
        self.assertEqual(len(shot("5b8a0").cards(split=True)),28)

        from onnxocr.onnx_paddleocr import ONNXPaddleOcr
        engine = ONNXPaddleOcr(use_angle_cls=False,use_openvino=True)
        t.executor.__dict__.update(paused=False,debug=False,text_fix={},ocr_po_translation=None,
                                   config={"ocr":{"default":{"lib":"onnxocr"}}},ocr_lib=lambda lib:engine)
        # 该截屏带有窗口标题栏，测试裁出与游戏捕获相同的客户区。
        raw = cv.imread(str(next(Path(os.environ["FLASH_SHOTS"]).glob("codex-clipboard-f6a7d4*.png"))))
        feather = Screen(raw[31:1111,1:1921])
        item, colors = t.preview(feather,"头部")
        self.assertEqual(item, Item("光之羽","头部",0,"黄色",False))
        self.assertEqual(colors,dict.fromkeys(["黄色","蓝色","绿色","粉色","彩色"],True))
        self.assertEqual(feather.material_filter(),3)
        self.assertEqual(shot("926a80").material_filter(),4)
        with self.assertRaises(Pause):
            shot("5b8a0").material_filter()
        with self.assertRaises(Pause):
            shot("bd7e9").material_filter()
        with self.assertRaises(Pause):
            feather.materials(False)
        self.assertEqual(t.preview(shot("926a80"),"脚部"),(self.item,self.colors))
        self.assertEqual(t.preview(shot("6c394"),"头部")[0].name,"稚意酣眠")
        self.assertEqual(t.preview(shot("bd7e9"),"脚部",True)[0],"稚意沫影")
        self.assertEqual(t.detail(shot("163c60")),("唯有晨光","脚部","黄色"))
        self.assertEqual(t.text(shot("f71979"),(1136,578,1205,628),"[一-鿿]色"),"红色")
        self.assertEqual(t.owned_count(shot("f71979")),2)
        small = lambda key: Screen(cv.resize(shot(key).image,(1280,720),interpolation=cv.INTER_AREA))
        self.assertEqual(small("926a80").colors(),self.colors)
        self.assertTrue(small("2bb435").locked())
        self.assertFalse(small("74beb").locked())
        self.assertTrue(t.edge(shot("2bb435"),True))
        self.assertFalse(t.past_zero(shot("2bb435")))
        self.assertTrue(t.past_zero(shot("74beb")))
        self.assertFalse(t.past_zero(shot("efb76")))
        self.assertTrue(t.edge(shot("efb76"),False))

    def test_stop_blocks_input(self):
        t = FlashTask(executor=self.task.executor,app=None)
        t._enabled = False
        t.click_relative = Mock()
        with self.assertRaises(Pause):
            t.tap(1736,990)
        t.click_relative.assert_not_called()

    @unittest.skipUnless(os.getenv("FLASH_REPLAY"),"需要完整的一轮普通色强化截图")
    def test_replay_batch_with_delayed_result(self):
        """FLASH_REPLAY 指向同一件普通色的 empty 到 completed 截图及 target.json。"""
        from onnxocr.onnx_paddleocr import ONNXPaddleOcr
        from src.tasks.FlashTask import InsufficientMaterials
        folder = Path(os.environ["FLASH_REPLAY"])
        target = json.loads((folder/"target.json").read_text(encoding="utf8"))
        item,colors = Item(**target["目标"]),target["颜色"]
        frames = {name:Screen(cv.imread(str(folder/(name+".png"))))
                  for name in ("empty","materials","result","advance","completed")}
        t = self.task
        engine = ONNXPaddleOcr(use_angle_cls=False,use_openvino=True)
        t.executor.__dict__.update(paused=False,debug=False,text_fix={},ocr_po_translation=None,
                                   config={"ocr":{"default":{"lib":"onnxocr"}}},ocr_lib=lambda lib:engine)
        t.config["Collect Rainbow"] = True
        t.targets = {item.key}
        t.book.update(item,colors)
        self.assertEqual(t.preview(frames["empty"],item.part),(item,colors))
        self.assertTrue(frames["materials"].reaches_ten())
        partial = Screen(frames["materials"].frame.copy())
        partial.gray[185:236,1623:1656] = 230
        with self.assertRaises(InsufficientMaterials):
            t.preview(partial,item.part,True)

        stage = "empty"
        delayed = []
        def tap(x,y,*args):
            nonlocal stage
            old,stage = {(1696,761):("empty","materials"),(1736,990):("materials","result"),
                         (515,560):("result","advance"),(66,51):("advance","completed")}[x,y]
            delayed.extend([old,old])
        t.tap.side_effect = tap
        t.screen = lambda:frames[delayed.pop(0) if delayed else stage]
        t.upgrade(item,colors)
        self.assertEqual(t.tap.call_args_list,[call(1696,761),call(1736,990,2),
                                               call(515,560,1),call(66,51,.95)])
        self.assertEqual(stage,"completed")
        self.assertEqual(t.book.rows[item.key],colors)
        self.assertIsNone(t.book.data["待核验"])

    def test_hover_uses_client(self):
        t = FlashTask(executor=self.task.executor,app=None)
        t.check = Mock()
        t.sleep = Mock()
        t.executor.interaction = Mock()
        t.executor.reset_scene = Mock()
        t.hover(1000,540)
        t.executor.interaction.move.assert_called_once_with(1001,540)

    def test_interrupted_lock_never_retries(self):
        t = self.task
        t.targets = {self.item.key}
        self.book.update(self.item,self.colors)
        t.stable = Mock(side_effect=[72000,4,(self.item,self.colors),("咏月",self.colors),None])
        t.result_color = Mock(return_value="红色")
        t.screen = Mock()
        t.screen.return_value.image = np.zeros((1080,1917,3),np.uint8)
        t.preview = Mock(return_value=("咏月",self.colors))
        t.return_to_list = Mock(return_value="手部")
        t.retain = Mock()
        with self.assertRaises(Pause):
            t.upgrade(self.item,self.colors)
        t.retain.assert_not_called()
        self.assertIn("红色",Ledger(self.folder).data["待核验"])

    def test_mixed_list_never_submits(self):
        t = self.task
        t.config["Single Selection"] = True
        self.book.update(self.item,self.full)
        before, after = Mock(), Mock()
        before.split_count.return_value=0
        before.cards.return_value=[(47,116),(209,116)]
        before.score.return_value=.2
        before.gray=np.full((1080,1917),110,np.uint8)
        after.gray=before.gray//2
        after.split_count.return_value=1
        t.screen=Mock(return_value=before)
        target=("咏月","脚部","白色")
        def advance(read):
            if read.__name__=="origin":
                return (47,116)
            if read.__name__=="detail":
                return next(details)
            return read(after if read.__name__=="receipt" else before)
        details=iter([("咏月","手部","白色"),target,target])
        t.stable=advance
        with self.assertRaisesRegex(Pause,"未提交"):
            t.single(self.item,self.full)
        self.assertEqual(t.tap.call_args_list,[call(1345,950),call(281,184)])

    def test_bottom_first(self):
        t = self.task
        t.inspect = True
        t.log_debug = Mock()
        t.part = Mock(return_value="脚部")
        first,bottom,upper = Mock(),Mock(),Mock()
        t.screen = Mock(side_effect=[first,first,first,bottom,upper])
        t.thumb = Mock(side_effect=lambda s: (1895, {first:105,bottom:849,upper:777}[s],100))
        t.edge = Mock(side_effect=lambda s,down:s is bottom and down)
        t.drag_thumb = Mock()
        t.past_zero = Mock(side_effect=lambda s:s is upper)
        bottom.cards.return_value = []
        upper.cards.return_value = []
        self.assertFalse(t.scan("脚部"))
        self.assertEqual(t.drag_thumb.call_args_list,[call(first,True),call(bottom,False)])
        first.cards.assert_not_called()

    def test_stop_after_two_extra_drags_when_stuck(self):
        t = self.task
        t.thumb = Mock(return_value=(1895,430,100))
        t.screen = Mock()
        t.part = Mock(return_value="手部")
        t.drag_thumb = Mock()
        t.edge = Mock(return_value=False)
        with self.assertRaises(Pause):
            t.reposition(Mock(),"手部",True)
        self.assertEqual(t.drag_thumb.call_count,3)

    def test_scroll_animation_recheck_without_dragging_again(self):
        t = self.task
        t.thumb = Mock(side_effect=[(1895,817,132),(1895,792,121),(1895,751,132)])
        t.screen = Mock(side_effect=["遮挡","稳定"])
        t.part = Mock(return_value="脚部")
        t.drag_thumb = Mock()
        t.sleep = Mock()
        self.assertEqual(t.reposition("开始","脚部",False),"稳定")
        t.drag_thumb.assert_called_once_with("开始",False)

    def test_faded_scrollbar_overlap_needs_two_columns(self):
        before = Screen(np.zeros((1080,1917,3),np.uint8))
        after = Screen(before.image.copy())
        before.cards = lambda: [(1410,271),(1569,271)]
        after.cards = lambda: [(1410,501),(1569,501)]
        rng = np.random.default_rng(159)
        for x,y in before.cards():
            icon = rng.integers(0,256,(71,108),dtype=np.uint8)
            before.gray[y+27:y+98,x+16:x+124] = icon
            after.gray[y+257:y+328,x+16:x+124] = icon
            self.assertEqual(self.task.overlapping_cards(before,after),x==1569)
        self.assertFalse(self.task.overlapping_cards(after,before))

    def test_faded_scrollbar_must_reach_real_bottom(self):
        t = self.task
        t.thumb = Mock(side_effect=[(1895,710,110),(1895,835,78),(1895,835,78),(1895,839,110)])
        t.screen = Mock(side_effect=["部分","渐隐","到底"])
        t.part = Mock(return_value="脚部")
        t.edge = Mock(side_effect=lambda s,down:s=="到底")
        t.drag_thumb = Mock()
        t.sleep = Mock()
        self.assertEqual(t.reposition("开始","脚部",True),"到底")
        self.assertEqual(t.drag_thumb.call_args_list,[call("开始",True),call("渐隐",True)])

    def test_two_extra_drags_use_fresh_thumb_and_confirm_bottom(self):
        t = self.task
        t.thumb = Mock(side_effect=[(1895,n,105) for n in (104,799,827,844)])
        t.screen = Mock(side_effect=["部分","接近","到底"])
        t.part = Mock(return_value="手部")
        t.edge = Mock(side_effect=[False,False,True])
        t.drag_thumb = Mock()
        self.assertEqual(t.reposition("开始","手部",True),"到底")
        self.assertEqual(t.drag_thumb.call_args_list,
                         [call("开始",True),call("部分",True),call("接近",True)])

    def test_result_badges_and_unrelated_screen(self):
        frame = np.zeros((1080,1917,3),np.uint8)
        self.assertIsNone(Screen(frame).result_badge())
        for label,expected in (("rainbow","彩色"),("yellow","黄色"),("new_yellow","黄色")):
            frame[582:618,1097:1192] = cv.imread(f"assets/flash_{label}_result.png")
            s = Screen(frame)
            self.assertEqual(s.result_badge(),expected)
            self.assertFalse(s.result())
            self.assertFalse(s.rainbow_max())

    def test_advance_title_normalizes_only_part(self):
        t = self.task
        s = Screen(np.zeros((1080,1917,3),np.uint8))
        t.ocr = Mock(return_value=[SimpleNamespace(x=0,name="瑰爱·腳部", confidence=.98)])
        self.assertEqual(t.text(s,(1368,60,1745,119),r"[一-鿿]{2,12}[·・.]?(头部|手部|脚部)"),
                         "瑰爱·脚部")

    def test_upgrade_needs_multiple_signals_when_title_is_faint(self):
        s = Screen(np.full((1080,1920,3),180,np.uint8))
        scores = dict(upgrade=.78, five=.96, base=.94, empty=.98, plus=.94)
        s.score = lambda k,*args: scores.get(k,0)
        self.assertEqual(s.page(),"upgrade")
        for key in scores:
            original = scores[key]
            scores[key] = .3
            with self.assertRaises(Pause):
                s.page()
            scores[key] = original

    def test_selected_stars_still_require_pink_and_unlocked(self):
        from src.tasks.FlashTask import T
        s = Screen(np.zeros((1080,1920,3),np.uint8))
        x,y = 1410,410
        for k,dx,dy in [("zero",7,116),("selected_stars",58,2)]:
            h,w = T[k].shape
            s.gray[y+dy:y+dy+h,x+dx:x+dx+w] = T[k]
        s.image[y+28:y+99,x+5:x+15] = (155,190,224)
        self.assertEqual(s.cards(),[])
        s.image[y+141:y+145,x+10:x+128] = (172,164,245)
        self.assertEqual(s.cards(),[(x,y)])
        # 整排受图案影响时，缺少最左的第五颗星不能当作五星。
        original_score = s.score
        s.score = lambda k,*args: {"stars":.64,"selected_stars":.80}.get(k,original_score(k,*args))
        self.assertEqual(s.cards(),[(x,y)])
        s.gray[y+2:y+20,x+58:x+74] = 0
        self.assertEqual(s.cards(),[])
        s.gray[y+2:y+20,x+58:x+74] = T["selected_first_star"]
        h,w = T["lock"].shape
        s.gray[y+103:y+103+h,x+106:x+106+w] = T["lock"]
        self.assertEqual(s.cards(),[])

    def test_release_on_drag_stop(self):
        from unittest.mock import patch
        t = self.task
        t.thumb = Mock(return_value=(1895,430,100))
        t.move_relative = Mock()
        t.check.side_effect = [None,None,Pause("已停止")]
        with patch("mouse.press") as press, patch("mouse.release") as release:
            with self.assertRaises(Pause):
                t.drag_thumb(Mock(),True)
            press.assert_called_once_with("left")
            release.assert_called_once_with("left")

    def entry_setup(self, pages):
        t = self.task
        def screen(page):
            s = Mock(frame=page)
            s.score.side_effect = lambda k,*args: float(k in {
                "list":{"list","head","depot"}, "upgrade":{"upgrade"},
                "split":{"split"}, "advance":{"advance"}}.get(page,set()))
            s.page.return_value = page
            return s
        def read(x,y,r,b,frame):
            names = []
            if x == 0 and frame == "menu":
                names = ["美鸭梨"]
            if x == .01 and frame == "menu":
                names = ["祝福闪光"]
            if x == .6 and frame == "world":
                names = ["共鸣","换装"]
            return [SimpleNamespace(name=name,confidence=.98) for name in names]
        t.screen = Mock(side_effect=[screen(page) for page in pages])
        t.ocr = Mock(side_effect=read)
        t.send_key = Mock()
        t.click_box = Mock()
        return t

    def test_world_entry_waits_for_animation(self):
        t = self.entry_setup(["world","world","menu","loading","list","list"])
        t.enter()
        t.send_key.assert_called_once_with("esc",down_time=.08,after_sleep=1.2)
        t.click_box.assert_called_once()

    def test_menu_entry_no_escape(self):
        t = self.entry_setup(["menu"]*3+["list"]*2)
        t.enter()
        t.send_key.assert_not_called()
        t.click_box.assert_called_once()

    def test_list_entry_no_navigation(self):
        t = self.entry_setup(["list"]*2)
        t.enter()
        t.send_key.assert_not_called()
        t.click_box.assert_not_called()

    def test_unknown_or_subpage_no_navigation(self):
        for page in ("unknown","upgrade","advance","split"):
            t = self.entry_setup([page]*2)
            with self.assertRaisesRegex(Pause,"请先返回大世界"):
                t.enter()
            t.send_key.assert_not_called()
            t.click_box.assert_not_called()

    def test_full_returns_to_next_before_single_selection(self):
        t = self.task
        t.config["Single Selection"] = True
        t.review_parts = set()
        t.part = Mock(return_value="头部")
        t.edge = Mock(return_value=True)
        t.log_debug = Mock()
        t.screen = Mock()
        t.screen.return_value.cards.return_value = [(1,2),(3,4)]
        t.return_to_list = Mock(return_value="头部")
        t.upgrade = Mock()
        t.single = Mock()
        first = Item("光之羽","头部",0,"黄色",False)
        t.select = Mock(side_effect=[(first,self.full),(replace(first,name="第二件"),dict(self.full,彩色=False))])
        self.assertFalse(t.scan("头部"))
        self.assertEqual(t.return_to_list.call_count,2)
        self.assertEqual(t.review_parts,{"头部"})
        self.assertIn("光之羽·头部 五色已齐",Ledger(self.folder).report())
        self.assertNotIn("光之羽·手部",t.book.rows)
        t.upgrade.assert_not_called()
        t.single.assert_not_called()

    def test_all_check_patterns_ignore_color_names(self):
        from itertools import product
        for bits in product((False, True), repeat=5):
            colors = dict(zip(("第1格","第2格","第3格","第4格","彩色"),bits))
            expected = "强化" if not all(bits[:4]) else ("分解" if bits[4] else "只缺彩色")
            self.assertEqual(plan(self.item,colors),expected)

    def test_unknown_labels_and_fifth_check(self):
        s = Screen(np.full((1080,1917,3),175,np.uint8))
        s.page = Mock(return_value="upgrade")
        s.score = lambda key,x,y: .25 if y == 926 else .98
        self.assertEqual(plan(self.item,s.colors()),"只缺彩色")
        self.book.update(self.item,s.colors())
        s.score = lambda key,x,y: .98
        self.assertEqual(self.book.update(self.item,s.colors()),"分解")
        self.assertEqual(self.book.update(self.item,self.full),"分解")
        self.assertIn("五色已齐",Ledger(self.folder).report())
        s.score = lambda key,x,y: .7 if y == 926 else .98
        with self.assertRaisesRegex(Pause,"第5格"):
            s.colors()
        from src.tasks.FlashTask import T
        s.gray[930:948,85:103] = T["tick"][4:-4,4:-4]
        self.assertTrue(s.colors()["彩色"])
