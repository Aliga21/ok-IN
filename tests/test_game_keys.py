import unittest
from unittest.mock import Mock, patch
from src.tasks.GameKeys import DEFAULTS, resolve_menu_key


class GameKeysTests(unittest.TestCase):
    def test_default_menus(self):
        for key in ('l', 'm', 'j', 'h', 'p'):
            self.assertEqual(resolve_menu_key(key, DEFAULTS), key)

    def test_custom_menu_and_other_inputs(self):
        self.assertEqual(resolve_menu_key('m', {'地图': ' F8 '}), 'f8')
        for key in ('f', 'esc', 'q', 'e', 'w', 'space'):
            self.assertEqual(resolve_menu_key(key, {'地图': 'f8'}), key)

    def test_empty_setting_falls_back(self):
        self.assertEqual(resolve_menu_key('m', {'地图': ''}), 'm')

    def test_task_forwards_configured_key_and_timing(self):
        from src.tasks.MyBaseTask import MyBaseTask
        from ok import BaseTask
        task = MyBaseTask.__new__(MyBaseTask)
        task.get_global_config = Mock(return_value={'地图': 'f8'})
        with patch.object(BaseTask, 'send_key') as send:
            task.send_key('m', down_time=.12, after_sleep=.8)
            send.assert_called_once_with('f8', down_time=.12, after_sleep=.8)
        with patch.object(BaseTask, 'send_key') as send:
            task.send_key('f', down_time=.12)
            send.assert_called_once_with('f', down_time=.12)
        task.get_global_config.assert_called_once_with('无限暖暖快捷键')
