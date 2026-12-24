import unittest
from unittest.mock import Mock
from src.tasks.DailyActivities import DailyActivities, HEART_TRIAL


class NavigationTests(unittest.TestCase):
    def task(self):
        task = DailyActivities()
        task.ocr = Mock()
        task.wait_ocr = Mock()
        task.click_box = Mock()
        task.scroll_relative = Mock()
        task.sleep = Mock()
        task.send_key = Mock()
        task.log_warning = Mock()
        return task

    def test_scroll_up_before_selecting_trial(self):
        task = self.task()
        target = object()
        task.ocr.side_effect = [[object()], [], [object()], [target]]
        self.assertTrue(task._find_realm_entry(HEART_TRIAL))
        task.scroll_relative.assert_called_once_with(.25, .48, 5)
        task.click_box.assert_called_once_with(target, after_sleep=.8)

    def test_unknown_page_does_not_scroll(self):
        task = self.task()
        task.ocr.return_value = []
        self.assertFalse(task._find_realm_entry(HEART_TRIAL))
        task.scroll_relative.assert_not_called()

    def test_map_open_from_world_uses_m(self):
        task = self.task()
        task.wait_ocr.side_effect = [[], [object()]]
        task.ocr.return_value = [object()]
        self.assertTrue(task._star_map())
        task.send_key.assert_called_once_with('m', down_time=.12, after_sleep=.8)

    def test_unknown_world_does_not_open_map(self):
        task = self.task()
        task.wait_ocr.return_value = []
        task.ocr.return_value = []
        self.assertFalse(task._star_map())
        task.send_key.assert_not_called()

    def test_failed_anchor_recovery_never_teleports(self):
        task = self.task()
        task.wait_ocr.return_value = []
        task._recover_star_anchor = Mock(return_value=False)
        task._activity_click = Mock()
        self.assertFalse(task._use_star_warp(['繁星之滨']))
        task._activity_click.assert_not_called()

if __name__ == '__main__':
    unittest.main()
