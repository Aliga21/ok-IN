"""Check the official stable release without blocking the main window."""
import re
from threading import Thread
from time import time

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from qfluentwidgets import (DotInfoBadge, FluentIcon, InfoBar, InfoBarPosition,
                            PrimaryPushButton, PushButton, SettingCard)
import requests
from ok.gui.Communicate import communicate


RELEASES = "https://github.com/Aliga21/ok-IN/releases"
VERSION = r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}"


def latest_version():
    # The public latest-release redirect does not require a GitHub API token.
    with requests.get(f"{RELEASES}/latest", params={"check": int(time() // 300)},
                      allow_redirects=False, timeout=(4, 6)) as response:
        target = response.headers.get("Location", "")
        match = re.fullmatch(re.escape(RELEASES) + rf"/tag/v({VERSION})", target)
        if response.is_redirect and match:
            return match.group(1)
    return None


def version_number(version):
    return tuple(int(part) for part in version.split("."))


class UpdateCard(SettingCard):
    checked = Signal(str, bool)

    def __init__(self, window):
        self.current = window.config["version"]
        super().__init__(FluentIcon.UPDATE, "软件更新", f"当前版本 v{self.current}")
        self.main = window
        self.starting_game = False
        communicate.starting_emulator.connect(self.game_status)
        self.new_version = None
        self.toast = None
        self.check_button = PushButton("检查更新")
        self.check_button.clicked.connect(lambda: self.check())
        self.update_button = PrimaryPushButton("更新")
        self.update_button.clicked.connect(self.download)
        self.update_button.hide()
        for button in (self.check_button, self.update_button):
            self.hBoxLayout.addWidget(button)
            self.hBoxLayout.addSpacing(12)
        item = window.navigationInterface.widget(window.about_tab.objectName())
        self.badge = DotInfoBadge(item)
        self.badge.setFixedSize(8, 8)
        self.badge.move(24, 4)
        self.badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.badge.hide()
        self.checked.connect(self.show_result)
        self.startup = QTimer(self, singleShot=True)
        self.startup.timeout.connect(lambda: self.check(automatic=True))
        self.startup.start(500)

    def game_status(self, done, *_):
        self.starting_game = not done
        if not done and self.toast:
            self.toast.close()

    def busy(self):
        return (not self.main.executor.paused or self.starting_game
                or self.main.basic_global_config.get("Auto Start Game When App Starts"))

    def check(self, automatic=False):
        self.startup.stop()
        if not self.check_button.isEnabled() or (automatic and self.busy()):
            return
        self.check_button.setEnabled(False)
        self.setContent("正在检查更新…")

        def fetch():
            try:
                version = latest_version()
            except requests.RequestException:
                version = None
            try:
                self.checked.emit(version or "", automatic)
            except RuntimeError:
                pass  # The user closed the window while the request was in flight.

        Thread(target=fetch, name="ReleaseCheck", daemon=True).start()

    def show_result(self, version, automatic):
        self.check_button.setEnabled(True)
        if not version:
            self.setContent("无法检查更新，请检查网络后重试。")
            return
        newer = version_number(version) > version_number(self.current)
        self.new_version = version if newer else None
        self.badge.setVisible(newer)
        self.update_button.setVisible(newer)
        if self.toast:
            self.toast.close()
        if not newer:
            self.setContent("已是最新版本" if version_number(version) == version_number(self.current)
                            else f"当前版本高于最新正式版 v{version}")
            return
        self.setContent(f"发现新版本 v{version}，点击更新下载安装包。")
        if automatic and not self.busy():
            self.show_toast(version)

    def show_toast(self, version):
        bar = InfoBar(FluentIcon.UPDATE, "发现新版本", f"ok-IN v{version} 已发布",
                      isClosable=False, duration=-1, position=InfoBarPosition.TOP,
                      parent=self.main)
        update = PrimaryPushButton("更新", bar)
        update.clicked.connect(self.download)
        cancel = PushButton("取消", bar)
        cancel.clicked.connect(bar.close)
        bar.addWidget(update)
        bar.addWidget(cancel)
        self.toast = bar
        bar.closedSignal.connect(self.clear_toast)
        bar.show()

    def clear_toast(self):
        self.toast = None

    def download(self):
        if not self.new_version:
            return
        if self.toast:
            self.toast.close()
        self.main.switchTo(self.main.about_tab)
        version = self.new_version
        url = f"{RELEASES}/download/v{version}/ok-IN-{version}-windows-x64-setup.exe"
        if QDesktopServices.openUrl(QUrl(url)):
            self.setContent("下载后请从托盘退出助手，再安装到原目录。")
        else:
            self.setContent("浏览器未打开，请点击下方的「下载新版」。")
