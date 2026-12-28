from ok import TriggerTask
from src.ocr_memory import MemoryBoundOcr


class AutomaticTask(MemoryBoundOcr, TriggerTask):
    """开启日常时沿用用户选择，避免把已关闭的自动功能重新打开。"""

    def on_create(self):
        super().on_create()
        self.enable_after_start = self.enabled

    def enable(self):
        super().enable()
        self.enable_after_start = True

    def disable(self):
        self.enable_after_start = False
        super().disable()
