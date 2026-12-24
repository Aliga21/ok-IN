"""Exercise the installed UI in a separate process without sending input to a game."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys
import traceback

from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from win32com.propsys import propsys, pscon

from ok import OK, og
from src import app_icons
from ok.gui.Communicate import communicate
from ok.gui.MainWindow import MainWindow
from src.config import config
from src.ui.AtelierTab import AtelierTab, DailyWishesTask


def check_icons(window):
    panel = window.icon_panel
    store = propsys.SHGetPropertyStoreForWindow(int(window.winId()), propsys.IID_IPropertyStore)
    assert store.GetValue(pscon.PKEY_AppUserModel_ID).GetValue() == app_icons.APP_ID
    assert panel.folder != app_icons.ROOT / "configs"
    with (patch("src.ui.AppIconPanel.QFileDialog.getOpenFileName",
                return_value=(str(app_icons.ROOT / "icons/icon.png"), "")),
          patch("src.ui.AppIconPanel.IconPreview.exec", side_effect=[0, 1])):
        previous = panel.path
        panel.choose.click()
        assert panel.path == previous
        panel.choose.click()
        assert panel.path != app_icons.DEFAULT and panel.reset.isEnabled()
    for restoring in (False, True):
        if restoring:
            panel.reset.click()
            assert panel.path == app_icons.DEFAULT
        assert app_icons.current_icon(panel.folder) == panel.path
        assert store.GetValue(pscon.PKEY_AppUserModel_RelaunchIconResource).GetValue() == f"{panel.path},0"
        key = window.windowIcon().cacheKey()
        assert window.tray.icon().cacheKey() == key
        for card in (panel, window.about_tab.version_card, window.start_tab.start_card):
            assert card.iconLabel.getIcon().cacheKey() == key


def check_window(window):
    home = window.stackedWidget.findChild(AtelierTab)
    assert window.stackedWidget.currentWidget() == home
    assert not window.windowIcon().isNull() and not window.tray.icon().isNull()
    check_icons(window)
    assert window.navigationInterface.panel.returnButton.isHidden()
    assert not hasattr(window, "template_tab") and not hasattr(window, "edit_task_tab")
    assert len(window.onetime_tab.card_widgets) == 4
    assert len(window.trigger_tab.card_widgets) == 3
    assert home.start_button.isEnabled()
    assert home.start_button.text() in ("启动游戏", "选择位置")
    with (patch("src.ui.GameLaunchPanel.find_launcher", return_value=None),
          patch("os.startfile") as launch):
        home.launch_panel.refresh()
        home._refresh()
        assert home.start_button.text() == "选择位置"
        home.start_button.click()
        launch.assert_not_called()
        QTest.qWait(400)
        assert window.stackedWidget.currentWidget() == window.start_tab
    path = str(Path.cwd() / "launcher.exe")
    with (patch("src.ui.GameLaunchPanel.find_launcher", return_value=path),
          patch("src.ui.GameLaunchPanel.show_running_launcher", return_value=False),
          patch("os.startfile") as launch):
        window.start_tab.start_card.start_button.click()
        launch.assert_called_once_with(path, cwd=str(Path.cwd()))
        launch.reset_mock()
        window.switchTo(home)
        QTest.qWait(400)
        home.start_button.click()
        launch.assert_called_once_with(path, cwd=str(Path.cwd()))
    task = home.get_task(DailyWishesTask)

    def begin(daily):
        assert daily is task
        daily.info_clear()
        daily._enabled = daily.running = True
        daily.executor.current_task = daily
        daily.info_set("当前步骤", "朝夕心愿")
        communicate.starting_emulator.emit(True, "", 0)

    session = SimpleNamespace(
        device_manager=SimpleNamespace(hwnd_window=SimpleNamespace(hwnd=1, exists=True)),
        current_task=task, get_task_by_class=home.executor.get_task_by_class)
    with (patch.object(home, "executor", session),
          patch.object(window.app.start_controller, "start", side_effect=begin),
          patch.object(task.executor, "start"),
          patch.object(og.my_app.task_window, "focus", return_value=True)):
        home._refresh()
        with patch.object(home.launch_panel, "launch") as launch:
            home.open_launcher()
            launch.assert_not_called()
        home.start_button.click()
        assert home.status.text() == "朝夕心愿" and home.start_button.text() == "暂停"
        home.start_button.click()
        assert task.paused and home.start_button.text() == "继续"
        home.start_button.click()
        assert not task.paused and home.start_button.text() == "暂停"
        home.stop_button.click()
        assert not task.enabled
        task.running = False
        task.executor.current_task = None
        home._refresh()
        assert home.start_button.isEnabled() and home.status.text() == "日常已停止"
        home.start_button.click()
        assert task.enabled
        task.disable()
        task.running = False
        task.executor.current_task = None
        communicate.task_done.emit(task)
        assert home.status.text() == "本次日常已结束"

    home.connection.click()
    QTest.qWait(400)
    assert window.stackedWidget.currentWidget() == window.start_tab
    assert not window.start_tab.debug_widget.isVisible()
    assert not window.start_tab.overlay_widget.isVisible()
    for page in (window.onetime_tab, window.trigger_tab, window.setting_tab, window.about_tab, home):
        window.switchTo(page)
        QTest.qWait(400)
        assert window.stackedWidget.currentWidget() == page


def check_install():
    assert Path(sys.executable).resolve().parent == Path.cwd() / "runtime"
    assert Path("ok-IN.exe").is_file()
    config.update(check_mutex=False, config_folder=".work/configs", screenshots_folder=".work/screenshots")
    config["windows"]["exe"] = ["ok-IN-test-no-game.exe"]
    original_show = MainWindow.show
    passed = False

    def show_hidden(window):
        window.setAttribute(Qt.WA_DontShowOnScreen)
        original_show(window)

    def verify():
        nonlocal passed
        try:
            check_window(og.main_window)
            passed = True
        except Exception:
            traceback.print_exc()
        finally:
            app.quit()

    with (patch.object(MainWindow, "bring_to_front", return_value=None),
          patch.object(MainWindow, "show", show_hidden)):
        app = OK(config)
        QTimer.singleShot(2000, verify)
        QTimer.singleShot(45000, app.quit)
        try:
            app.start()
        except SystemExit as error:
            if error.code:
                raise
        if not passed:
            raise RuntimeError("The installed application did not pass its UI check")
        print("Installed UI check passed")


if __name__ == "__main__":
    check_install()
