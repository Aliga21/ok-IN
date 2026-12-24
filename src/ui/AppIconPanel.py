from io import BytesIO
from pathlib import Path

import pythoncom
from PIL import Image
from PIL.ImageQt import ImageQt
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLabel
from qfluentwidgets import BodyLabel, MessageBoxBase, PushButton, SettingCard, SubtitleLabel

from src import app_icons


class IconPreview(MessageBoxBase):
    def __init__(self, data, window):
        super().__init__(window)
        self.viewLayout.addWidget(SubtitleLabel("预览图标"))
        # Read the largest frame instead of stretching the 16 px tray image.
        with Image.open(BytesIO(data), formats=("ICO",)) as icon:
            pixmap = QPixmap.fromImage(ImageQt(icon.convert("RGBA")))
        row = QHBoxLayout()
        row.addStretch()
        for size in (96, 40, 20):
            image = QLabel()
            image.setPixmap(pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            row.addWidget(image, 0, Qt.AlignBottom)
            row.addSpacing(14)
        row.addStretch()
        self.viewLayout.addLayout(row)
        self.viewLayout.addWidget(BodyLabel("图片已居中裁成正方形，原图不会被修改。"))
        self.yesButton.setText("应用图标")
        self.cancelButton.setText("取消")


class AppIconPanel(SettingCard):
    description = "同步到桌面、任务栏和系统托盘"

    def __init__(self, window):
        self.folder = Path(window.config["config_folder"]).resolve()
        self.path = app_icons.current_icon(self.folder)
        super().__init__(str(self.path), "应用图标", self.description)
        self.main = window
        self.iconLabel.setFixedSize(46, 46)
        self.reset = PushButton("恢复默认")
        self.choose = PushButton("选择图片")
        self.reset.clicked.connect(lambda: self.save(None))
        self.choose.clicked.connect(self.select_image)
        for button in (self.reset, self.choose):
            self.hBoxLayout.addWidget(button)
            self.hBoxLayout.addSpacing(12)
        self.apply_icon()

    def select_image(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, "选择图标图片", "", "图片 (*.png *.jpg *.jpeg *.webp *.bmp *.ico)")
        if not filename:
            return
        try:
            data = app_icons.make_icon(filename)
            preview = IconPreview(data, self.main)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            self.setContent("图片过大或无法读取，请换一张图片。")
            return
        if preview.exec():
            self.save(data)
        preview.deleteLater()

    def save(self, data):
        old = self.path
        try:
            self.path = app_icons.save_icon(self.folder, data)
        except OSError:
            self.setContent("保存失败，请检查设置目录是否可写。")
            return
        if self.apply_icon() and old != app_icons.DEFAULT and old != self.path:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass

    def apply_icon(self):
        window = self.main
        icon = QIcon(str(self.path))
        window.app.icon = icon
        window.config["gui_icon"] = str(self.path)
        QApplication.instance().setWindowIcon(icon)
        window.setWindowIcon(icon)
        window.tray.setIcon(icon)
        window.titleBar.iconLabel.setFixedSize(32, 32)
        window.titleBar.iconLabel.setPixmap(icon.pixmap(32, 32))
        for card in (self, window.start_tab.start_card, window.about_tab.version_card):
            card.iconLabel.setIcon(icon)
        self.reset.setEnabled(self.path != app_icons.DEFAULT)
        self.setContent(self.description)
        try:
            app_icons.set_taskbar_icon(int(window.winId()), self.path)
            # Isolated checks and alternate profiles must not touch real shortcuts.
            if self.folder == app_icons.ROOT / "configs" and app_icons.sync_shortcuts(self.path):
                self.setContent("部分快捷方式未更新，请重启助手后重试。")
                return False
        except (OSError, pythoncom.com_error):
            self.setContent("系统图标未完全更新，请重启助手后重试。")
            return False
        return True
