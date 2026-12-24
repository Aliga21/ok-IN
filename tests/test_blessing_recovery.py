import unittest
from unittest.mock import Mock, patch
from src.tasks.DailyActivities import DailyActivities
from src.tasks.BlessingRecovery import FOUR, clear_overflow_once


class BlessingRecoveryTests(unittest.TestCase):
    def test_four_star_filter_never_matches_five(self):
        self.assertIsNotNone(FOUR.fullmatch('4星及以下素材'))
        self.assertIsNone(FOUR.fullmatch('5星及以下素材'))

    def test_existing_selection_stops_before_dismantle(self):
        task = Mock()
        task.ocr.side_effect = [[], [object()], []]
        task.wait_ocr.return_value = [object()]
        self.assertFalse(clear_overflow_once(task))
        task._activity_click.assert_not_called()

    def test_repeated_overflow_does_not_dismantle_again(self):
        task = DailyActivities()
        task.log_warning = Mock()
        with patch('src.tasks.BlessingRecovery.clear_overflow_once') as clear:
            self.assertFalse(task._retry_blessing_after_cleanup(False))
            clear.assert_not_called()

    def test_retry_disables_second_cleanup(self):
        task = DailyActivities()
        task.ocr = Mock(return_value=[])
        task.sleep = Mock()
        task.wait_ocr = Mock(return_value=[object()])
        task._complete_blessing_once = Mock(return_value=True)
        with patch('src.tasks.BlessingRecovery.clear_overflow_once', return_value=True) as clear:
            self.assertTrue(task._retry_blessing_after_cleanup(True))
            clear.assert_called_once()
            task._complete_blessing_once.assert_called_once_with(allow_cleanup=False)

if __name__ == '__main__':
    unittest.main()
