import re

from ok import BaseTask
from src.ocr_memory import MemoryBoundOcr

class MyBaseTask(MemoryBoundOcr, BaseTask):

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

    def send_key(self, key, *args, **kwargs):
        from src.tasks.GameKeys import OPTION, KEY_NAMES, resolve_menu_key
        if isinstance(key, str) and key.lower() in KEY_NAMES:
            key = resolve_menu_key(key, self.get_global_config(OPTION))
        return super().send_key(key, *args, **kwargs)
