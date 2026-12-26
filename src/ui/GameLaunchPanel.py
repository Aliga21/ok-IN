import os
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLabel, QVBoxLayout
from qfluentwidgets import (BodyLabel, CaptionLabel, CardWidget, PushButton, StrongBodyLabel,
                            isDarkTheme, qconfig)
from ok import og

from src.game_launch import find_launcher, is_launcher, preferences, show_running_launcher


def tr(text):
    app = getattr(og, "app", None)
    return app.tr(text) if app is not None else text


class GameLaunchPanel(CardWidget):
    """连接页和首页共用的启动位置。"""

    def __init__(self, device_manager):
        super().__init__()
        self.manager = device_manager
        self.settings = preferences()
        self.path = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(6)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(StrongBodyLabel(tr("游戏启动器")))
        self.status = QLabel()
        self.status.setFixedHeight(22)
        row.addWidget(self.status)
        row.addStretch(1)
        auto = PushButton(tr("自动查找"))
        auto.clicked.connect(self.discover)
        row.addWidget(auto)
        choose = PushButton(tr("手动选择"))
        choose.clicked.connect(self.choose)
        row.addWidget(choose)
        layout.addLayout(row)
        self.location = CaptionLabel()
        self.location.setWordWrap(True)
        self.message = BodyLabel()
        self.message.setWordWrap(True)
        layout.addWidget(self.location)
        layout.addWidget(self.message)
        qconfig.themeChangedFinished.connect(self._style_status)
        self.refresh()

    def _style_status(self):
        accent = "#ffadc8" if isDarkTheme() else "#9d345b"
        background = "rgba(255, 173, 200, 0.16)" if isDarkTheme() else "#fbe5e9"
        neutral = "#a9949f" if isDarkTheme() else "#9c8892"
        muted_bg = "rgba(255, 173, 200, 0.08)" if isDarkTheme() else "#f4eff0"
        found = bool(self.path)
        self.status.setStyleSheet(
            "QLabel { color: %s; background: %s; border-radius: 11px;"
            " padding: 0 8px; font-size: 11px; font-weight: 600; }"
            % ((accent, background) if found else (neutral, muted_bg)))

    def refresh(self, *, auto=False):
        previous = self.manager.config.get("pc_full_path")
        manual = self.settings.get("launcher")
        self.path = find_launcher(previous, None if auto else manual)
        keep_manual = auto and not self.path and is_launcher(manual)
        if keep_manual:
            self.path = manual
        elif auto:
            self.settings["launcher"] = ""
        self.status.setText(tr("已找到") if self.path else tr("未找到"))
        self._style_status()
        self.location.setText(self.path or tr("未找到官方启动器"))
        if keep_manual:
            self.message.setText(tr("未能自动找到启动器，已保留手动选择的位置。"))
            return
        self.message.setText(tr("打开启动器后，请在右下角点击「启动游戏」。") if self.path else
                             tr("请选择无限暖暖安装目录里的 launcher.exe。"))

    def discover(self):
        self.refresh(auto=True)

    def choose(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, tr("选择无限暖暖启动器"), str(Path(self.path).parent) if self.path else "",
            "无限暖暖启动器 (launcher.exe)")
        if not filename:
            return
        if not is_launcher(filename):
            self.message.setText(tr("这个文件不是无限暖暖启动器，请重新选择 launcher.exe。"))
            return
        self.settings["launcher"] = filename
        self.refresh()

    def launch(self):
        self.refresh()
        if not self.path:
            return False
        if show_running_launcher(self.path):
            self.message.setText(tr("启动器已打开，请从任务栏切换到「无限暖暖」，点击右下角的「启动游戏」。"))
            return True
        try:
            os.startfile(self.path, cwd=str(Path(self.path).parent))
        except OSError as error:
            self.message.setText(tr("启动器未能打开，请检查文件位置。") + (error.strerror or str(error)))
            return False
        return True
