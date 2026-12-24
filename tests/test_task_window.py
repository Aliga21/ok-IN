import unittest
from unittest.mock import Mock, patch

import win32con
from src.globals import TaskWindow


class TaskWindowTests(unittest.TestCase):
    def setUp(self):
        self.controller = TaskWindow(None)
        self.task = t = Mock(enabled=True, running=True, paused=False)
        t.executor.current_task = t
        t.executor.onetime_tasks = [t]
        t.executor.paused = False
        t.executor.exit_event.is_set.return_value = False
        t.hwnd.hwnd = 42
        t.hwnd.is_foreground.side_effect = [False, True]
        for name, value in (("win32gui.IsIconic", False), ("win32gui.IsWindow", True),
                            ("win32gui.GetWindowLong", 0), ("win32gui.SetWindowPos", None),
                            ("win32process.GetWindowThreadProcessId", (1, 77))):
            context = patch("src.globals." + name, return_value=value)
            setattr(self, name.split(".")[1], context.start())
            self.addCleanup(context.stop)

    def test_start_and_stop(self):
        self.controller.on_task(self.task)
        self.controller.on_task(self.task)
        self.task.hwnd.bring_to_front.assert_called_once()
        self.task.enabled = False
        self.controller.on_task(self.task)
        self.controller.restore()
        self.assertEqual([c.args[:2] for c in self.SetWindowPos.call_args_list],
                         [(42, win32con.HWND_TOPMOST), (42, win32con.HWND_NOTOPMOST)])

    def test_pause_and_resume(self):
        self.controller.on_task(self.task)
        self.controller.on_pause(True)
        self.task.hwnd.is_foreground.side_effect = [True, True]
        self.controller.on_task(self.task)
        self.assertEqual(self.SetWindowPos.call_count, 3)

    def test_preexisting_pin(self):
        self.GetWindowLong.return_value = win32con.WS_EX_TOPMOST
        self.controller.on_task(self.task)
        self.controller.restore()
        self.SetWindowPos.assert_not_called()

    def test_ignore_trigger_and_queue(self):
        self.controller.on_task(None)
        self.task.executor.onetime_tasks = []
        self.controller.on_task(self.task)
        self.task.executor.onetime_tasks = [self.task]
        self.task.running = False
        self.controller.on_task(self.task)
        self.task.hwnd.bring_to_front.assert_not_called()
        self.SetWindowPos.assert_not_called()

    def test_reused_handle(self):
        self.controller.on_task(self.task)
        self.GetWindowThreadProcessId.return_value = (1, 123)
        self.controller.restore()
        self.SetWindowPos.assert_called_once()

    def test_focus_failure_does_not_pin(self):
        self.task.hwnd.is_foreground.side_effect = [False, False]
        self.assertFalse(self.controller.focus(self.task))
        self.SetWindowPos.assert_not_called()
