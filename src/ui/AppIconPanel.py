from io import BytesIO
from pathlib import Path

import pythoncom
from PIL import Image
from PIL.ImageQt import ImageQt
from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QFileDialog, QHBoxLayout, QLabel, QWidget
from qfluentwidgets import (BodyLabel, MessageBoxBase, PushButton, SettingCard, SubtitleLabel,
                            isDarkTheme, qconfig)
from ok import og

from src import app_icons


def tr(text):
    app = getattr(og, "app", None)
    return app.tr(text) if app is not None else text


SYNC_TARGETS = (("desktop", "桌面快捷方式"), ("taskbar", "任务栏"), ("tray", "系统托盘"))


class IconPreview(MessageBoxBase):
    def __init__(self, data, window):
        super().__init__(window)
        self.viewLayout.addWidget(SubtitleLabel(tr("预览图标")))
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
        self.viewLayout.addWidget(BodyLabel(tr("图片已居中裁成正方形，原图不会被修改。")))
        self.yesButton.setText(tr("应用图标"))
        self.cancelButton.setText(tr("取消"))


class AppIconPanel(SettingCard):
    description = "同步到桌面、任务栏和系统托盘"

    def __init__(self, window):
        self.folder = Path(window.config["config_folder"]).resolve()
        self.path = app_icons.current_icon(self.folder)
        super().__init__(str(self.path), tr("应用图标"), tr(self.description))
        self.main = window
        self.iconLabel.setFixedSize(46, 46)
        self.reset = PushButton(tr("恢复默认"))
        self.choose = PushButton(tr("选择图片"))
        self.reset.clicked.connect(lambda: self.save(None))
        self.choose.clicked.connect(self.select_image)
        for button in (self.reset, self.choose):
            self.hBoxLayout.addWidget(button)
            self.hBoxLayout.addSpacing(12)
        # 三个同步目标的状态，随 apply_icon 的结果更新。
        self.sync = {"desktop": None, "taskbar": None, "tray": None}
        self.chips = QWidget()
        self.chips.setFixedHeight(20)
        chips_row = QHBoxLayout(self.chips)
        chips_row.setContentsMargins(0, 0, 0, 0)
        chips_row.setSpacing(8)
        self.sync_caption = QLabel()
        self.sync_caption.setObjectName("syncCaption")
        self.sync_caption.setFixedHeight(20)
        self.sync_caption.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        chips_row.addWidget(self.sync_caption)
        self.sync_chips = {}
        for key, text in SYNC_TARGETS:
            chip = QLabel()
            chip.setObjectName("syncChip")
            chip.setFixedHeight(20)
            chip.setAlignment(Qt.AlignCenter)
            chip.setProperty("synced", "0")
            chips_row.addWidget(chip)
            self.sync_chips[key] = chip
        chips_row.addStretch(1)
        self.vBoxLayout.addSpacing(5)
        self.vBoxLayout.addWidget(self.chips)
        self.setFixedHeight(self.height() + 28)
        qconfig.themeChangedFinished.connect(self._style_chips)
        self._style_chips()
        self.apply_icon()

    def _style_chips(self):
        accent = "#ffadc8" if isDarkTheme() else "#9d345b"
        tint = "rgba(255, 173, 200, 0.16)" if isDarkTheme() else "#fbe5e9"
        faint = "#a9949f" if isDarkTheme() else "#9c8892"
        border = "#513e49" if isDarkTheme() else "#e8d8dd"
        self.chips.setStyleSheet(
            "QLabel#syncCaption { color: %s; font-size: 11px; }"
            "QLabel#syncChip { color: %s; background: %s; border-radius: 10px;"
            " padding: 0 9px; font-size: 11px; font-weight: 600; }"
            "QLabel#syncChip[synced=\"0\"] { color: %s; background: transparent;"
            " border: 1px solid %s; }" % (faint, accent, tint, faint, border))

    def _refresh_sync(self):
        self.sync_caption.setText(tr("已同步") if all(self.sync.values())
                                  else tr("未完全同步"))
        for key, text in SYNC_TARGETS:
            synced = self.sync.get(key)
            chip = self.sync_chips[key]
            chip.setText(("✓ " if synced else "") + tr(text))
            state = "1" if synced else "0"
            if chip.property("synced") != state:
                chip.setProperty("synced", state)
                chip.style().unpolish(chip)
                chip.style().polish(chip)
            if synced:
                chip.setToolTip("")
            elif key == "desktop":
                chip.setToolTip(tr("仅在默认配置下同步桌面与开始菜单快捷方式。"))
            elif key == "taskbar":
                chip.setToolTip(tr("任务栏图标需要重启助手后才会刷新。"))
            else:
                chip.setToolTip(tr("没有可用的系统托盘。"))

    def select_image(self):
        filename, _ = QFileDialog.getOpenFileName(
            self, tr("选择图标图片"), "", "图片 (*.png *.jpg *.jpeg *.webp *.bmp *.ico)")
        if not filename:
            return
        try:
            data = app_icons.make_icon(filename)
            preview = IconPreview(data, self.main)
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            self.setContent(tr("图片过大或无法读取，请换一张图片。"))
            return
        if preview.exec():
            self.save(data)
        preview.deleteLater()

    def save(self, data):
        old = self.path
        try:
            self.path = app_icons.save_icon(self.folder, data)
        except OSError:
            self.setContent(tr("保存失败，请检查设置目录是否可写。"))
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
        self.setContent(tr(self.description))
        self.sync = {"desktop": None, "taskbar": None,
                     "tray": bool(getattr(window, "tray", None))}
        error = ""
        try:
            app_icons.set_taskbar_icon(int(window.winId()), self.path)
            self.sync["taskbar"] = True
        except (OSError, pythoncom.com_error):
            self.sync["taskbar"] = False
            error = tr("系统图标未完全更新，请重启助手后重试。")
        # Isolated checks and alternate profiles must not touch real shortcuts.
        if not error and self.folder == app_icons.ROOT / "configs":
            try:
                failed = app_icons.sync_shortcuts(self.path)
                self.sync["desktop"] = not failed
                if failed:
                    error = tr("部分快捷方式未更新，请重启助手后重试。")
            except (OSError, pythoncom.com_error):
                self.sync["desktop"] = False
                error = tr("部分快捷方式未更新，请重启助手后重试。")
        self._refresh_sync()
        if error:
            self.setContent(error)
            return False
        return True
