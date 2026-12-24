"""Check the official stable release without blocking the main window."""
from threading import Event, Thread

from PySide6.QtCore import Qt, QTimer, Signal
from qfluentwidgets import (DotInfoBadge, FluentIcon, InfoBar, InfoBarPosition,
                            MessageBox, PrimaryPushButton, PushButton, SettingCard)
import requests
from ok.gui.Communicate import communicate
from src.app_update import (UpdateError, clear_installed_download, download_release, installed,
                            latest_version, start_installer, version_number)


class UpdateCard(SettingCard):
    checked = Signal(str, bool)
    progress = Signal(int, int)
    downloaded = Signal(str, str)

    def __init__(self, window):
        self.current = window.config["version"]
        super().__init__(FluentIcon.UPDATE, "软件更新", f"当前版本 v{self.current}")
        self.main = window
        self.cancel = Event()
        self.downloading = False
        self.progress.connect(self.show_progress)
        self.downloaded.connect(self.finish_download)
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
        QTimer.singleShot(6000, lambda: clear_installed_download(self.current))

    def game_status(self, done, *_):
        self.starting_game = not done
        if not done and self.toast:
            self.toast.close()

    def busy(self):
        return not self.main.executor.paused or self.starting_game or bool(self.main.executor.current_task)

    def check(self, automatic=False):
        self.startup.stop()
        if not self.check_button.isEnabled() or (automatic and (
                self.busy() or self.main.basic_global_config.get("Auto Start Game When App Starts"))):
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
        self.setContent(f"发现新版本 v{version}，更新后会自动重启助手。")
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
        if self.downloading:
            self.cancel.set()
            self.update_button.setEnabled(False)
            self.setContent("正在取消下载…")
            return
        if not self.new_version:
            return
        if self.toast:
            self.toast.close()
        self.main.switchTo(self.main.about_tab)
        if self.busy():
            self.setContent("请先停止正在运行的任务，再点击更新。")
            return
        if not installed():
            dialog = MessageBox("安装桌面版", "你正在从源码运行。将单独安装并打开桌面版，"
                                "不会覆盖源码。源码目录里的个人设置不会自动迁移。", self.main)
            dialog.yesButton.setText("安装桌面版")
            dialog.cancelButton.setText("取消")
            if not dialog.exec():
                return
        version = self.new_version
        self.downloading = True
        self.cancel.clear()
        self.check_button.setEnabled(False)
        self.update_button.setText("取消下载")
        self.setContent(f"正在下载 v{version}…")

        def fetch():
            try:
                download_release(self.current, version, self.progress.emit, self.cancel)
                message = ""
            except UpdateError as error:
                message = str(error)
            except requests.RequestException:
                message = "网络连接失败，请重新下载。"
            except OSError:
                message = "下载失败，请检查磁盘空间和目录权限。"
            except Exception:
                message = "下载失败，请稍后重试。"
            try:
                self.downloaded.emit(version, message)
            except RuntimeError:
                pass

        Thread(target=fetch, name="ReleaseDownload", daemon=True).start()

    def show_progress(self, received, total):
        if not self.cancel.is_set():
            size = f"{received // 1048576} MB"
            if total:
                size += f" / {total // 1048576} MB · {received * 100 // total}%"
            self.setContent("正在下载 " + size)

    def finish_download(self, version, message):
        self.downloading = False
        self.check_button.setEnabled(True)
        self.update_button.setEnabled(True)
        self.update_button.setText("更新")
        if self.cancel.is_set():
            self.setContent("已取消下载。")
        elif message:
            self.setContent(message)
        elif self.main.app.exit_event.is_set():
            return
        elif self.busy():
            self.setContent("已下载。请停止任务后再点更新。")
        else:
            try:
                start_installer(version)
            except (UpdateError, OSError):
                self.setContent("安装包未能启动，请重试。")
                return
            self.setContent("正在安装，完成后将自动重启助手。")
            self.main.tray_quit()
