import unittest  # 使用无设备单元测试。
from types import SimpleNamespace  # 构造框架所需的只读设备信息。
from unittest.mock import Mock  # 隔离真实游戏输入。

from src.tasks.MiraCrownTask import MiraCrownTask  # 测试独立任务。
from src.tasks.DailyWishesTask import DailyWishesTask  # 确认每日任务已经解耦。
from ok import Box  # 使用真实 OCR 框数据结构。


class CrownTests(unittest.TestCase):  # 覆盖分类数量变化和失败路径。
    def task(self):  # 用最小执行器实例化真实任务。
        executor = SimpleNamespace(scene=None, method=SimpleNamespace(width=1920, height=1080))  # 不连接设备。
        task = MiraCrownTask(executor=executor, app=None)  # 验证构造函数可以正常运行。
        task.info_set = Mock()  # 捕获进度，不发送界面信号。
        task.log_warning = Mock()  # 捕获异常说明。
        task.sleep = Mock()  # 单元测试不等待真实动画。
        task.move_relative = Mock()  # 单元测试不移动真实鼠标。
        task._open_crown_calendar = Mock(return_value=True)  # 模拟日历导航。
        task._calendar_scores = Mock(return_value={"搭配赛": (90, 90), "巅峰赛": (12, 24)})  # 仅巅峰赛缺星仍需进入。
        task._enter_crown = Mock(return_value=True)  # 模拟赛事入口。
        return task  # 返回真实任务和被隔离的外部行为。

    def test_daily_is_independent(self):  # 每日任务不能再调用赛事处理。
        self.assertFalse(hasattr(DailyWishesTask, "_check_crown"))  # 验证旧入口彻底移除。
        self.assertFalse(hasattr(DailyWishesTask, "_play_crown_rounds"))  # 战斗逻辑也已经移出每日混入类。

    def test_valid_scores_only(self):  # 缺失或错误星数不能被当作满星。
        for text in ("0/0", "25/24", "未开放", "12"):  # 覆盖错误上限、越界和缺失。
            self.assertIsNone(MiraCrownTask._parse_score(text))  # 拒绝无效进度。
        self.assertEqual(MiraCrownTask._parse_score("星数 12／24"), (12, 24))  # 支持全角斜杠。

    def test_full_calendar_skips_contests(self):  # 两项同时满星才提前结束。
        task = self.task()  # 创建隔离任务。
        task._calendar_scores.return_value = {"搭配赛": (90, 90), "巅峰赛": (24, 24)}  # 两项均完成。
        task.run()  # 执行主流程。
        task._enter_crown.assert_not_called()  # 不重打满星赛事。

    def walk(self, count, circular):  # 模拟任意数量和边界行为的分类条。
        task = self.task()  # 创建真实控制流程。
        titles = [f"赛区{i}搭配赛" for i in range(count)]  # 分类数超出现有四项。
        cursor = [count // 2]  # 从中间分类启动以检查双向覆盖。
        task._category_title = lambda: titles[cursor[0]]  # 返回当前选中标题。
        def switch(key, old):  # 模拟一次 Q/E 切换。
            next_index = cursor[0] + (-1 if key == "q" else 1)  # 左右移动。
            next_index = next_index % count if circular else min(count - 1, max(0, next_index))  # 支持循环或边界停止。
            cursor[0] = next_index  # 更新选中分类。
            return titles[next_index] if titles[next_index] != old else None  # 返回真实变化。
        task._switch_category = switch  # 替代设备操作。
        task._inspect_category = Mock(return_value=True)  # 模拟每个分类均已满星。
        task.run()  # 运行完整遍历逻辑。
        self.assertCountEqual([call.args[0] for call in task._inspect_category.call_args_list], titles)  # 每个分类恰好检查一次。
        return task  # 供其他断言复用。

    def test_six_bounded_categories(self):  # 新增分类和非循环边界都不能漏项。
        self.walk(6, False)  # 从中间走到两端。

    def test_five_circular_categories(self):  # 循环分类不能无限运行或重复挑战。
        self.walk(5, True)  # 五个分类均处理一次。

    def test_no_tab_input_not_reported_complete(self):  # 分类输入失效必须报告未核验。
        task = self.walk(1, False)  # 只读到同一个分类。
        task.log_warning.assert_called()  # 明确记录切换失败。
        self.assertTrue(any("未核验" in str(call) for call in task.info_set.call_args_list))  # 不声称全部满星。

    def test_calendar_rows_not_mixed(self):  # 分数必须关联相同行标题。
        task = self.task()  # 创建真实 OCR 解析器。
        task.ocr = Mock(return_value=[Box(1300, 400, 100, 20, name="搭配赛"), Box(1550, 400, 100, 20, name="90/90"), Box(1300, 450, 100, 20, name="巅峰赛"), Box(1550, 450, 100, 20, name="12/24")])  # 两行不同进度。
        scores = MiraCrownTask._calendar_scores(task)  # 使用真实行匹配逻辑。
        self.assertEqual(scores, {"搭配赛": (90, 90), "巅峰赛": (12, 24)})  # 不串行或取到其他分数。

    def test_missing_award_stops_before_click(self):  # 未识别赛事嘉奖时不能盲目挑战。
        task = self.task()  # 创建隔离任务。
        task._category_title = lambda: "赛区搭配赛"  # 已进入有效赛区。
        task.wait_until = lambda func, **kwargs: None  # 模拟进度无法识别。
        task._crown_click_relative = Mock()  # 捕获任何错误点击。
        self.assertFalse(task._inspect_category("赛区搭配赛"))  # 必须保留失败状态。
        task._crown_click_relative.assert_not_called()  # 不操作关卡。

    def test_both_directions_scanned_when_missing_stars(self):  # 未满星但当前屏没有缺星门时需要左右寻找。
        task = self.task()  # 创建隔离任务。
        task._category_title = lambda: "赛区搭配赛"  # 固定有效分类。
        task.wait_until = lambda func, **kwargs: (3, 9)  # 总进度仍然缺星。
        task._visible_stages = lambda: [Box(500, 400, 80, 30, name="第1场")]  # 仅显示一个已满星场次。
        task._crown_stage_was_challenged = lambda box: True  # 当前屏无需重打。
        task._drag_stages = Mock()  # 模拟到边界后画面不再移动。
        self.assertFalse(task._inspect_category("赛区搭配赛"))  # 不能把扫描到头误报满星。
        self.assertEqual([call.args[0] for call in task._drag_stages.call_args_list], ["left", "right"])  # 两个方向均覆盖。

    def test_no_gain_does_not_repeat_challenge(self):  # 推荐搭配分数不足时不得无限重打。
        task = self.task()  # 使用真实关卡扫描流程。
        task._category_title = lambda: "赛区搭配赛"  # 模拟已选中分类。
        task.wait_until = lambda func, **kwargs: (1, 3)  # 挑战前后分数没有提高。
        task._visible_stages = lambda: [Box(500, 400, 80, 30, name="第1场")]  # 唯一缺星关卡。
        task._crown_stage_was_challenged = lambda box: False  # 关卡始终未满星。
        task._crown_click_relative = Mock()  # 不实际点击游戏。
        task._activity_click = Mock(return_value=True)  # 模拟成功进入挑战。
        task._play_crown_rounds = Mock(return_value=True)  # 模拟完成搭配并退出。
        task._restore_category = Mock(return_value=True)  # 模拟回到原分类。
        task._drag_stages = Mock()  # 已经位于唯一关卡。
        self.assertTrue(task._inspect_category("赛区搭配赛"))  # 已完成本场挑战，无需为缺星重打。
        task._play_crown_rounds.assert_called_once()  # 每次运行最多尝试同一关卡一次。
        task._restore_category.assert_called_once()  # 必须恢复后核验进度。

    def test_world_exit_reopens_original_category(self):  # 副本退出到世界时重新进入指定赛区。
        task = self.task()  # 创建隔离任务。
        current = [None]  # 初始处于世界界面。
        task._category_title = lambda: current[0]  # 模拟当前分类标题。
        def enter():  # 从日历重新进入赛事。
            current[0] = "赛区甲搭配赛"  # 默认进入另一个分类。
            return True  # 大厅导航成功。
        def switch(key, old):  # 模拟找回目标分类。
            current[0] = "赛区乙巅峰赛"  # 切换到原来的赛区。
            return current[0]  # 返回核验过的标题。
        task._enter_crown = Mock(side_effect=enter)  # 注入进入行为。
        task._switch_category = switch  # 注入分类切换。
        self.assertTrue(task._restore_category("赛区乙巅峰赛"))  # 恢复到正确分类。
        task._open_crown_calendar.assert_called_once()  # 世界退出必须重新打开日历。

    def test_drag_releases_mouse_when_interrupted(self):  # 停止任务时不能遗留鼠标按住状态。
        task = self.task()  # 创建隔离任务。
        task._executor.device_manager = SimpleNamespace(hwnd_window=SimpleNamespace(is_foreground=lambda: True))  # 模拟前台游戏。
        task.move_relative = Mock()  # 不移动实际鼠标。
        task.mouse_down = Mock()  # 不实际按键。
        task.mouse_up = Mock()  # 记录释放行为。
        task.sleep = Mock(side_effect=RuntimeError("任务停止"))  # 模拟拖动中用户停止任务。
        with self.assertRaises(RuntimeError):  # 停止信号应向上传递。
            task._drag_stages("left")  # 在拖动中触发停止。
        task.mouse_up.assert_called_once()  # finally 必须释放鼠标。

    def test_click_holds_and_releases_mouse(self):  # 验证修正后的点击确实跨帧按住鼠标。
        task = self.task()  # 使用真实点击方法。
        task._executor.device_manager = SimpleNamespace(hwnd_window=SimpleNamespace(is_foreground=lambda: True))  # 模拟游戏前台。
        task.mouse_down = Mock()  # 隔离鼠标按下。
        task.mouse_up = Mock()  # 隔离鼠标松开。
        task._crown_click_relative(0.5, 0.4, down_time=0.12, after_sleep=0.6)  # 点击测试坐标。
        task.mouse_down.assert_called_once()  # 必须实际发送按下操作。
        task.sleep.assert_any_call(0.12)  # 按下时长不能被框架忽略。
        task.mouse_up.assert_called_once()  # 必须释放鼠标。

    def test_first_clear_closes_score_and_reward(self):  # 首次通关需要处理两层结算页。
        task = self.task()  # 创建隔离任务。
        task.ocr = Mock(side_effect=[[], [], [], [object()], [], []])  # 每层先检查评分详情，再检查奖励标题。
        task._crown_result_visible = Mock(side_effect=[True, False, False])  # 第一层出现成绩页。
        task.send_key = Mock()  # 记录继续操作。
        task._dismiss_crown_results()  # 执行真实结算处理。
        self.assertEqual(task.send_key.call_count, 2)  # 关闭两层后停止，不误触后续对话。


if __name__ == "__main__":  # 允许单独执行此测试文件。
    unittest.main()  # 汇报测试结果。
