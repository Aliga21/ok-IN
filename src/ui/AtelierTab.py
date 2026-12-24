"""首页使用任务页的同一组任务和开关。"""
from functools import partial

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import QBoxLayout, QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from qfluentwidgets import FluentIcon, SwitchButton, isDarkTheme, qconfig

from ok.gui.Communicate import communicate
from ok.gui.widget.CustomTab import CustomTab
from src.tasks.DailyWishesTask import DailyWishesTask
from src.tasks.FishingTask import FishingTask
from src.tasks.LoginTask import LoginTask
from src.tasks.SkipTask import SkipTask
from src.ui.Theme import home_style


def label(text, role):
    widget = QLabel(text)
    widget.setObjectName(role)
    widget.setTextFormat(Qt.PlainText)
    return widget


def button(text, role, action):
    widget = QPushButton(text)
    widget.setObjectName(role)
    widget.setCursor(Qt.PointingHandCursor)
    widget.clicked.connect(action)
    return widget


def panel():
    frame = QFrame()
    frame.setObjectName("panel")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(8)
    return frame, layout


class AtelierTab(CustomTab):
    name = "首页"
    add_after_default_tabs = False

    def __init__(self):
        super().__init__()
        self.icon = FluentIcon.HOME
        self.view.setObjectName("home")
        self.vBoxLayout.setContentsMargins(24, 20, 24, 22)
        self.vBoxLayout.setSpacing(16)
        self._starting = False
        self._launcher_opened = False
        self.launch_panel = None
        self._result = ""
        self.step_states = {}
        self.trigger_buttons = {}

        top = QHBoxLayout()
        top.addWidget(label("一键日常", "heading"), 1)
        self.connection = button("游戏连接设置", "link", self.open_connection)
        self.connection.setToolTip("打开游戏连接设置")
        top.addWidget(self.connection)
        self.addLayout(top)

        banner = QFrame()
        banner.setObjectName("banner")
        actions = QHBoxLayout(banner)
        actions.setContentsMargins(22, 20, 22, 20)
        copy = QVBoxLayout()
        self.status = label("准备就绪", "status")
        self.status.setWordWrap(True)
        self.hint = label("", "note")
        self.hint.setWordWrap(True)
        copy.addWidget(self.status)
        copy.addWidget(self.hint)
        actions.addLayout(copy, 1)
        self.start_button = button("开始日常", "primary", self._daily_action)
        self.stop_button = button("停止", "secondary", self._stop)
        self.stop_button.hide()
        actions.addWidget(self.start_button)
        actions.addWidget(self.stop_button)
        self.add_widget(banner)

        self.panels = QBoxLayout(QBoxLayout.LeftToRight)
        self.panels.setSpacing(16)
        self.panels.addWidget(self._progress(), 5)
        self.panels.addWidget(self._shortcuts(), 4)
        self.addLayout(self.panels)
        self.vBoxLayout.addStretch(1)
        self._style()
        qconfig.themeChangedFinished.connect(self._style)
        communicate.task.connect(self._refresh)
        communicate.task_done.connect(self._finished)
        communicate.starting_emulator.connect(self._start_status)
        self.timer = QTimer(self, interval=750)
        self.timer.timeout.connect(self._refresh)

    def _style(self):
        self.view.setStyleSheet(home_style(isDarkTheme()))

    def _progress(self):
        frame, layout = panel()
        title = QHBoxLayout()
        title.addWidget(label("今日进度", "title"), 1)
        title.addWidget(button("日常设置", "link", partial(self._settings, "DailyWishesTask")))
        layout.addLayout(title)
        for name in ("月卡奖励", "朝夕心愿", "星海拾光", "美鸭梨挖掘", "奇迹之旅", "每周免费礼包"):
            row = QHBoxLayout()
            field = label(name, "item")
            field.setMinimumHeight(38)
            row.addWidget(field)
            state = label("待检查", "note")
            state.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            state.setWordWrap(True)
            self.step_states[name] = state
            row.addWidget(state, 1)
            layout.addLayout(row)
        self.note = label("", "warning")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        layout.addStretch()
        return frame

    def _shortcuts(self):
        frame, layout = panel()
        layout.addWidget(label("自动功能", "title"))
        for cls, text in ((LoginTask, "自动登录"), (SkipTask, "跳过剧情"), (FishingTask, "自动钓鱼")):
            row = QHBoxLayout()
            name = label(text, "item")
            name.setMinimumHeight(40)
            row.addWidget(name, 1)
            switch = SwitchButton()
            switch.setAccessibleName(text)
            switch.setOnText("")
            switch.setOffText("")
            switch.checkedChanged.connect(partial(self._toggle, cls))
            row.addWidget(switch)
            self.trigger_buttons[cls] = switch
            layout.addLayout(row)
        rule = QFrame()
        rule.setObjectName("divider")
        rule.setFixedHeight(1)
        layout.addWidget(rule)
        layout.addSpacing(6)
        layout.addWidget(label("常用任务", "title"))
        links = QHBoxLayout()
        for name, text in (("PlayMusicTask", "弹琴"), ("MiraCrownTask", "奇迹之冠"), ("FlashTask", "祝福闪光")):
            links.addWidget(button(text, "link", partial(self._settings, name)))
        links.addStretch()
        layout.addLayout(links)
        layout.addStretch()
        return frame

    def open_connection(self):
        self.window().switchTo(self.window().start_tab)

    def game_connected(self):
        window = self.executor.device_manager.hwnd_window
        return bool(window and window.hwnd and window.exists)

    def open_launcher(self):
        if self.game_connected():
            self._refresh()
            return
        self._launcher_opened = self.launch_panel.launch()
        if not self._launcher_opened:
            self.open_connection()
        self._refresh()

    def _settings(self, name):
        tab = self.window().onetime_tab
        self.window().switchTo(tab)
        for card in tab.card_widgets:
            if type(card.task).__name__ == name:
                card.setExpand(True)
                QTimer.singleShot(250, lambda: tab.ensureWidgetVisible(card.card))
                break

    def _toggle(self, cls, enabled):
        for card in self.window().trigger_tab.card_widgets:
            if isinstance(card.task, cls):
                card.enable_button.setChecked(enabled)
                break

    def _daily_action(self):
        task = self.get_task(DailyWishesTask)
        if not task or self._starting:
            return
        if not task.enabled and not self.game_connected():
            self.open_launcher()
            return
        if task.enabled:
            if task.paused:
                task.unpause()
            elif task.running and self.executor.current_task is task:
                task.pause()
        else:
            self._starting = True
            self._result = ""
            self.window().app.start_controller.start(task)
        self._refresh()

    def _stop(self):
        task = self.get_task(DailyWishesTask)
        if task and task.enabled:
            task.disable()
            task.unpause()
            self._result = "日常已停止"
            self._refresh()

    def _start_status(self, done, error, _seconds):
        if done and self._starting:
            self._starting = False
            if error:
                self._result = "启动失败，请检查游戏连接"
            self._refresh()

    def _finished(self, task):
        if isinstance(task, DailyWishesTask):
            self._result = "本次日常已结束"
            self._refresh()

    def _refresh(self, *_):
        if self.executor is None:
            return
        connected = self.game_connected()
        if connected:
            self._launcher_opened = False
        self.connection.setText("●  游戏已连接" if connected else "未连接游戏  ·  连接设置 ›")
        task = self.get_task(DailyWishesTask)
        if not task:
            self.status.setText("日常任务未加载")
            self.start_button.setEnabled(False)
            return
        info = task.info
        active = task.enabled
        hint = "运行时请保持游戏在前台" if connected else "请先打开无限暖暖，或检查连接设置。"
        state, action = self._result or ("准备就绪" if connected else "等待游戏启动"), "开始日常"
        if active:
            self._result = "日常已停止"
            if task.paused:
                state, action = "日常已暂停", "继续"
                hint = "点击继续，从暂停处接着运行。"
            elif task.running:
                state, action = info.get("当前步骤") or "日常进行中", "暂停"
            else:
                state, action = "等待执行", "排队中"
        elif self._starting:
            state, action = "正在连接游戏", "启动中"
        elif not connected:
            found = bool(self.launch_panel and self.launch_panel.path)
            state = "等待游戏启动" if found else "未找到启动器"
            action = "启动游戏" if found else "选择位置"
            if not found:
                hint = "可以手动打开游戏，也可以选择官方启动器的位置。"
            elif self._launcher_opened:
                hint = "请在官方启动器右下角点「启动游戏」。看不到窗口时，请从任务栏切换。"
            else:
                hint = "已找到无限暖暖启动器，打开后请点击「启动游戏」。"
        elif info.get("Error"):
            state = "日常中断，请检查下方提示"
        self.status.setText(str(state))
        self.hint.setText(hint)
        self.start_button.setText(action)
        self.start_button.setEnabled((task.running or task.paused) if active else
                                     (not self._starting and not task.running))
        self.stop_button.setVisible(active)
        for name, field in self.step_states.items():
            field.setText(str(info.get(name) or "待检查"))
        notes = [f"{key}  {info[key]}" for key in ("无畏心芒试炼", "素材激化") if info.get(key)]
        notes.extend(str(info[key]) for key in ("Warning", "Error") if info.get(key))
        self.note.setText("\n".join(notes))
        self.note.setVisible(bool(self.note.text()))
        for cls, switch in self.trigger_buttons.items():
            trigger = self.get_task(cls)
            switch.setEnabled(trigger is not None)
            with QSignalBlocker(switch):
                switch.setChecked(bool(trigger and trigger.enabled))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "panels"):
            self.panels.setDirection(QBoxLayout.LeftToRight if self.viewport().width() >= 710
                                     else QBoxLayout.TopToBottom)

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)
