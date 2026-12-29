"""Check the official stable release without blocking the main window."""
from threading import Event, Thread

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QLabel, QProgressBar
from qfluentwidgets import (DotInfoBadge, FluentIcon, InfoBar, InfoBarPosition,
                            MessageBox, PrimaryPushButton, PushButton, SettingCard,
                            isDarkTheme, qconfig)
import requests
from ok import og
from ok.gui.Communicate import communicate
from src.app_update import (UpdateError, clear_installed_download, download_release, installed,
                            latest_version, start_installer, version_number)


def tr(text):
    app = getattr(og, "app", None)
    return app.tr(text) if app is not None else text


class UpdateCard(SettingCard):
    checked = Signal(str, bool)
    progress = Signal(int, int)
    downloaded = Signal(str, str, object)

    def __init__(self, window):
        self.current = window.config["version"]
        super().__init__(FluentIcon.UPDATE, tr("软件更新"), tr("当前版本 v{version}").format(
            version=self.current))
        self.main = window
        self.cancel = Event()
        self._base_height = self.height() or 70
        self.downloading = False
        self.progress.connect(self.show_progress)
        self.downloaded.connect(self.finish_download)
        self.starting_game = False
        communicate.starting_emulator.connect(self.game_status)
        self.new_version = None
        self.toast = None
        # 版本徽标与进度条：只在有新版本/下载时出现，按钮位置保持不变。
        self.tag = QLabel(tr("新版本"))
        self.tag.setFixedHeight(20)
        self.tag.hide()
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.bar.setFixedSize(220, 4)
        self.bar.hide()
        self.vBoxLayout.addWidget(self.bar, 0, Qt.AlignLeft)
        self.check_button = PushButton(tr("检查更新"))
        self.check_button.clicked.connect(lambda: self.check())
        self.update_button = PrimaryPushButton(tr("更新"))
        self.update_button.clicked.connect(self.download)
        self.update_button.hide()
        for widget in (self.tag, self.check_button, self.update_button):
            self.hBoxLayout.addWidget(widget)
            self.hBoxLayout.addSpacing(12)
        self._restyle()
        qconfig.themeChangedFinished.connect(self._restyle)
        item = window.navigationInterface.widget(window.setting_tab.objectName())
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

    def _restyle(self):
        accent = "#ffadc8" if isDarkTheme() else "#9d345b"
        tag_bg = "rgba(255, 173, 200, 0.16)" if isDarkTheme() else "#fbe5e9"
        track = "#3d3037" if isDarkTheme() else "#f2e6e9"
        chunk = "#ae3f66" if isDarkTheme() else "#a43860"
        self.tag.setStyleSheet(
            f"QLabel {{ color: {accent}; background: {tag_bg}; border-radius: 10px;"
            f" padding: 0 8px; font-size: 11px; font-weight: 600; }}")
        self.bar.setStyleSheet(
            f"QProgressBar {{ background: {track}; border: none; border-radius: 2px; }}"
            f"QProgressBar::chunk {{ background: {chunk}; border-radius: 2px; }}")

    def _show_bar(self, visible):
        self.bar.setVisible(visible)
        self.setFixedHeight(self._base_height + 20 if visible else self._base_height)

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
        self.update_button.setEnabled(False)
        self.setContent(tr("正在检查更新…"))

        def fetch():
            try:
                version = latest_version()
            except (requests.RequestException, OSError, ValueError, UpdateError):
                version = None
            try:
                self.checked.emit(version or "", automatic)
            except RuntimeError:
                pass  # The user closed the window while the request was in flight.

        try:
            Thread(target=fetch, name="ReleaseCheck", daemon=True).start()
        except RuntimeError:
            self.show_result("", automatic)

    def show_result(self, version, automatic):
        self.check_button.setEnabled(True)
        self.update_button.setEnabled(True)
        try:
            latest, current = version_number(version), version_number(self.current)
        except UpdateError:
            self.setContent(tr("无法检查更新，请检查网络后重试。"))
            return
        newer = latest > current
        self.new_version = version if newer else None
        self.badge.setVisible(newer)
        self.update_button.setVisible(newer)
        self.tag.setVisible(newer)
        if self.toast:
            self.toast.close()
        if not newer:
            self.setContent(tr("已是最新版本") if latest == current
                            else tr("当前版本高于最新正式版 v{version}").format(version=version))
            return
        self.setContent(tr("发现新版本 v{version}，更新后会自动重启助手。").format(version=version))
        if automatic and not self.busy():
            self.show_toast(version)

    def show_toast(self, version):
        bar = InfoBar(FluentIcon.UPDATE, tr("发现新版本"), tr("ok-IN v{version} 已发布").format(
            version=version), isClosable=False, duration=-1, position=InfoBarPosition.TOP,
            parent=self.main)
        update = PrimaryPushButton(tr("更新"), bar)
        update.clicked.connect(self.download)
        cancel = PushButton(tr("取消"), bar)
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
            self.setContent(tr("正在取消下载…"))
            return
        if not self.new_version or not self.check_button.isEnabled():
            return
        if self.toast:
            self.toast.close()
        self.main.switchTo(self.main.setting_tab)
        QTimer.singleShot(200, lambda: self.main.setting_tab.ensureWidgetVisible(self))
        if self.busy():
            self.setContent(tr("请先停止正在运行的任务，再点击更新。"))
            return
        if not installed():
            dialog = MessageBox(tr("安装桌面版"), tr("你正在从源码运行。将单独安装并打开桌面版，"
                                                  "不会覆盖源码。源码目录里的个人设置不会自动迁移。"),
                                self.main)
            dialog.yesButton.setText(tr("安装桌面版"))
            dialog.cancelButton.setText(tr("取消"))
            if not dialog.exec():
                return
        version = self.new_version
        self.downloading = True
        self.cancel.clear()
        self.check_button.setEnabled(False)
        self.update_button.setText(tr("取消下载"))
        self.setContent(tr("正在下载 v{version}…").format(version=version))
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self._show_bar(True)

        def fetch():
            verified = None
            try:
                path = download_release(self.current, version, self.progress.emit, self.cancel)
                if path is not None:
                    verified = path.stat()
                message = ""
            except UpdateError as error:
                message = str(error)
            except requests.RequestException:
                message = tr("网络连接失败，请重新下载。")
            except OSError:
                message = tr("下载失败，请检查磁盘空间和目录权限。")
            except Exception:
                message = tr("下载失败，请稍后重试。")
            try:
                self.downloaded.emit(version, message, verified)
            except RuntimeError:
                pass

        try:
            Thread(target=fetch, name="ReleaseDownload", daemon=True).start()
        except RuntimeError:
            self.finish_download(version, tr("下载失败，请稍后重试。"), None)

    def show_progress(self, received, total):
        if self.cancel.is_set() or not self.downloading:
            return
        size = f"{received // 1048576} MB"
        if total:
            self.bar.setRange(0, 100)
            self.bar.setValue(received * 100 // total)
            size += f" / {total // 1048576} MB · {received * 100 // total}%"
        else:
            self.bar.setRange(0, 0)
        self.setContent(f"{tr('正在下载')} {size}")

    def finish_download(self, version, message, verified):
        self.downloading = False
        self._show_bar(False)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.check_button.setEnabled(True)
        self.update_button.setEnabled(True)
        self.update_button.setText(tr("更新"))
        if self.cancel.is_set() or (verified is None and not message):
            self.setContent(tr("已取消下载。"))
        elif message:
            self.setContent(message)
        elif self.main.app.exit_event.is_set():
            return
        elif self.busy():
            self.setContent(tr("已下载。请停止任务后再点更新。"))
        else:
            try:
                start_installer(version, verified=verified)
            except UpdateError as error:
                self.setContent(str(error))
                return
            except OSError:
                self.setContent(tr("安装包未能启动，请重试。"))
                return
            self.setContent(tr("正在安装，完成后将自动重启助手。"))
            self.main.tray_quit()
