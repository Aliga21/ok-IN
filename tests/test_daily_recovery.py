import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from src.tasks.DailyWishesTask import DailyWishesTask, STARLIT
from src.tasks.WeeklyShopGift import claim_weekly_gift


class DailyRecoveryTests(unittest.TestCase):
    def task(self):
        task = DailyWishesTask(executor=SimpleNamespace(scene=None), app=None)
        task.ocr = Mock(return_value=[])
        task.send_key = Mock()
        task.click_relative = Mock()
        return task

    def test_continue_text_without_reward_does_not_click(self):
        task = self.task()
        task.ocr.side_effect = [[object()], []]
        task._dismiss_continue()
        task.send_key.assert_not_called()
        task.click_relative.assert_not_called()

    def test_reward_overlay_closes_with_key(self):
        task = self.task()
        task.ocr.side_effect = [[object()], [object()], [], []]
        task._dismiss_continue()
        task.send_key.assert_called_once_with('f', down_time=0.12, after_sleep=0.9)

    def test_wrong_detail_tab_switches_to_starlit(self):
        task = self.task()
        task.ocr.return_value = [object()]
        task.wait_ocr = Mock(return_value=[object()])
        task.wait_until = Mock(side_effect=[False, True])
        self.assertTrue(task._open_detail(STARLIT))
        task.send_key.assert_called_once_with('e', down_time=0.12, after_sleep=0.8)
        task.click_relative.assert_not_called()

    def test_unknown_shop_entry_sends_no_input(self):
        task = self.task()
        task.info_set = Mock()
        self.assertFalse(claim_weekly_gift(task))
        task.send_key.assert_not_called()

    @patch('src.tasks.MaterialEscalation.escalate_remaining', return_value=False)
    def test_after_skipping_materials_dig_only_if_calendar_recovered(self, exchange):
        for recovered in (False, True):
            with self.subTest(recovered=recovered):
                task = self.task()
                task.config = {}
                task.info['无畏心芒试炼'] = '已领完 3/3'
                task._claim_monthly_gift = Mock(return_value=True)
                task._daily_heart_trial = Mock(return_value=True)
                task._process_page = Mock(return_value=True)
                task._recover_daily_calendar = Mock(return_value=recovered)
                task._handle_pear_pal_digging = Mock(return_value=False)
                task.log_warning = Mock()
                task.run()
                exchange.assert_called_with(task)
                task._recover_daily_calendar.assert_called_once()
                self.assertEqual(task._process_page.call_count, 2)
                self.assertEqual(task._handle_pear_pal_digging.called, recovered)

if __name__ == '__main__':
    unittest.main()
