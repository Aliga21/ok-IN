import win32con
import win32gui
import win32process
from PySide6.QtCore import QObject, QCoreApplication, QTimer
from ok.gui.Communicate import communicate

from ok import Logger

logger = Logger.get_logger(__name__)


class TaskWindow(QObject):
    """只在一次性任务开始、恢复时切回游戏，不在用户切走后循环抢焦点。"""

    def __init__(self, parent):
        super().__init__(parent)
        self.active = None
        self.pinned = None
        self.retry = QTimer(self)
        self.retry.setSingleShot(True)
        self.retry.timeout.connect(self.retry_focus)

    @staticmethod
    def set_level(hwnd, level):
        win32gui.SetWindowPos(hwnd, level, 0, 0, 0, 0,
                              win32con.SWP_NOMOVE | win32con.SWP_NOSIZE | win32con.SWP_NOACTIVATE)

    def restore(self):
        self.retry.stop()
        self.active = None
        if self.pinned:
            hwnd, pid = self.pinned
            try:
                if win32gui.IsWindow(hwnd) and win32process.GetWindowThreadProcessId(hwnd)[1] == pid:
                    self.set_level(hwnd, win32con.HWND_NOTOPMOST)
                self.pinned = None
            except Exception as exc:
                logger.warning(f"无法恢复游戏窗口层级：{exc}")

    @staticmethod
    def ready(task):
        return (task.enabled and task.running and not task.paused and not task.executor.paused
                and not task.executor.exit_event.is_set())

    def on_task(self, task):
        if task is None or task not in task.executor.onetime_tasks:
            return
        if not self.ready(task):
            if task is self.active:
                self.restore()
            return
        if task is self.active or task.executor.current_task is not task:
            return
        self.restore()
        self.active = task
        if not self.focus(task):
            self.retry.start(250)

    def on_pause(self, paused):
        if paused:
            self.restore()
        else:
            from ok import og
            self.on_task(og.executor.current_task)

    def retry_focus(self):
        task = self.active
        if task and self.ready(task) and task.executor.current_task is task:
            if not self.focus(task):
                task.log_warning("请手动切回游戏窗口，自动切换未成功。")

    def focus(self, task):
        try:
            window = task.hwnd
            if not window or not window.hwnd:
                return False
            if not window.is_foreground() or win32gui.IsIconic(window.hwnd):
                window.bring_to_front()
            hwnd = window.hwnd
            if not window.is_foreground() or win32gui.IsIconic(hwnd):
                return False
            if not (win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE) & win32con.WS_EX_TOPMOST):
                pid = win32process.GetWindowThreadProcessId(hwnd)[1]
                self.set_level(hwnd, win32con.HWND_TOPMOST)
                self.pinned = hwnd, pid
            return True
        except Exception as exc:
            logger.warning(f"无法切回游戏或置顶：{exc}")
            return False


class Globals(QObject):

    def __init__(self, exit_event):
        super().__init__()

    def on_show_main_window(self, window):
        from src.ui.AtelierTab import AtelierTab

        if not hasattr(self, "task_window"):
            self.task_window = TaskWindow(self)
            communicate.task.connect(self.task_window.on_task)
            communicate.executor_paused.connect(self.task_window.on_pause)
            QCoreApplication.instance().aboutToQuit.connect(self.task_window.restore)

        home = window.stackedWidget.findChild(AtelierTab)
        if home is not None:
            from src.ui.Theme import apply_theme
            apply_theme(window, home)
            window.switchTo(home)
