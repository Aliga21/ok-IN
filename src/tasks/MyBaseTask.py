from ok import BaseTask
from src.ocr_memory import MemoryBoundOcr
from src.tasks.GameKeys import OPTION, KEY_NAMES, resolve_menu_key


class MyBaseTask(MemoryBoundOcr, BaseTask):
    def mouse_up(self, name=None, key="left"):
        # 前台交互在失焦后会忽略松开事件。无论窗口是否仍在，都要结束本次按住。
        import mouse
        mouse.release(key)
        self.executor.reset_scene()

    def scroll_relative(self, x, y, count):
        if not self.hwnd or not self.hwnd.is_foreground():
            raise RuntimeError("游戏不在前台，已停止滚动。")
        return super().scroll_relative(x, y, count)

    def send_key(self, key, *args, **kwargs):
        if isinstance(key, str) and key.lower() in KEY_NAMES:
            key = resolve_menu_key(key, self.get_global_config(OPTION))
        return super().send_key(key, *args, **kwargs)


class EventTask(MyBaseTask):
    version_group = '3.0 版本任务'

    def _stop(self, message):
        self.info_set('当前步骤', '未完成')
        self.info_set('提示', message)
        self.log_warning(message)
