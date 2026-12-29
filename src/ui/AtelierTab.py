"""首页使用任务页的同一组任务和开关。"""
from functools import partial

from PySide6.QtCore import QSize, QSignalBlocker, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QIcon
from PySide6.QtWidgets import (QBoxLayout, QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QSizePolicy, QVBoxLayout, QWidget)
from qfluentwidgets import FluentIcon, SwitchButton, isDarkTheme, qconfig

from ok.gui.Communicate import communicate
from ok.gui.widget.CustomTab import CustomTab
from src.tasks.DailyWishesTask import DailyWishesTask
from src.tasks.FishingTask import FishingTask
from src.tasks.LoginTask import LoginTask
from src.tasks.SkipTask import SkipTask
from src.ui.Theme import home_style

STEPS = ("月卡奖励", "美鸭梨挖掘", "邮件", "朝夕心愿", "星海拾光", "奇迹之旅", "每周免费礼包")
STEP_ICONS = (FluentIcon.CALENDAR, FluentIcon.TILES, FluentIcon.MAIL, FluentIcon.HEART,
              FluentIcon.ASTERISK, FluentIcon.GLOBE, FluentIcon.TAG)
TRIGGERS = ((LoginTask, "自动登录", "启动游戏后自动登录", FluentIcon.PEOPLE),
            (SkipTask, "跳过剧情", "自动跳过可跳过的剧情", FluentIcon.SKIP_FORWARD),
            (FishingTask, "自动钓鱼", "钓鱼前请先手动抛竿", FluentIcon.GAME))
QUICK = (("PlayMusicTask", "弹琴", FluentIcon.MUSIC),
         ("MiraCrownTask", "奇迹之冠", FluentIcon.CERTIFICATE),
         ("FlashTask", "祝福闪光", FluentIcon.BRIGHTNESS))
DONE_WORDS = ("已领取", "已收获", "已检查", "已领完", "已完成", "满星", "已激化",
              "已跳过", "已分解", "已处理",
              "claimed", "harvested", "checked", "completed", "collected", "dismantled",
              "skipped", "processed")
ISSUE_WORDS = ("未显示", "未识别", "未完成", "未核验", "未找到", "未确认", "失败", "错误",
               "无法", "暂不", "请先", "有误",
               "not found", "not verified", "not checked", "not recognized", "no claim",
               "failed", "error", "cannot", "unable", "not completed", "not claimed", "未能")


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


def hairline():
    rule = QFrame()
    rule.setObjectName("hairline")
    rule.setFixedHeight(1)
    return rule


class AtelierTab(CustomTab):
    name = "首页"
    add_after_default_tabs = False

    def __init__(self):
        super().__init__()
        self.icon = FluentIcon.HOME
        self.view.setObjectName("home")
        self.vBoxLayout.setContentsMargins(24, 18, 24, 18)
        self.vBoxLayout.setSpacing(12)
        self.vBoxLayout.setAlignment(Qt.AlignmentFlag(0))
        self._starting = False
        self._launcher_opened = False
        self.launch_panel = None
        self._result = ""
        self.step_chips = {}
        self.trigger_buttons = {}
        self.segments = []
        self._icon_specs = {}

        self.addLayout(self._head())
        self.add_widget(self._hero())
        self.panels = QBoxLayout(QBoxLayout.LeftToRight)
        self.panels.setSpacing(14)
        self.panels.addWidget(self._progress(), 5)
        self.panels.addWidget(self._shortcuts(), 4)
        self.addLayout(self.panels, 1)
        self.add_widget(self._strip())
        self._style()
        qconfig.themeChangedFinished.connect(self._style)
        communicate.task.connect(self._refresh)
        communicate.task_done.connect(self._finished)
        communicate.starting_emulator.connect(self._start_status)
        self.timer = QTimer(self, interval=750)
        self.timer.timeout.connect(self._refresh)

    # ---------- 主题与图标 ----------

    def _accent(self):
        return QColor("#ffadc8" if isDarkTheme() else "#9d345b")

    def _paint_icon(self, widget, icon, size, color):
        if color == "white":
            tint = QColor("#ffffff")
        elif color == "faint":
            tint = QColor("#a9949f" if isDarkTheme() else "#9c8892")
        else:
            tint = color or self._accent()
        pixmap = icon.icon(color=tint).pixmap(size, size)
        if isinstance(widget, QPushButton):
            widget.setIcon(QIcon(pixmap))
            widget.setIconSize(QSize(size, size))
        else:
            widget.setPixmap(pixmap)

    def _icon(self, widget, icon, size=15, color=None):
        """记住图标的画笔参数，切换主题时按当前强调色重绘。"""
        spec = icon, size, color
        if self._icon_specs.get(widget) != spec:
            self._icon_specs[widget] = spec
            self._paint_icon(widget, *spec)
        return widget

    def _tile(self, icon, box=28):
        widget = QLabel()
        widget.setObjectName("tile")
        widget.setFixedSize(box, box)
        widget.setAlignment(Qt.AlignCenter)
        return self._icon(widget, icon, 15)

    def _style(self):
        self.view.setStyleSheet(home_style(isDarkTheme()))
        for widget, (icon, size, color) in list(self._icon_specs.items()):
            self._paint_icon(widget, icon, size, color)

    # ---------- 顶部：标题、连接状态、日常设置 ----------

    def _head(self):
        self.head = QBoxLayout(QBoxLayout.LeftToRight)
        row = self.head
        row.setSpacing(12)
        copy = QVBoxLayout()
        copy.setSpacing(3)
        copy.addWidget(label(self.tr("一键日常"), "heading"))
        copy.addWidget(label(self.tr("今日 {count} 项检查 · 完成后自动停止").format(count=len(STEPS)),
                             "subtitle"))
        row.addLayout(copy, 1)

        pill = QFrame()
        pill.setObjectName("statusPill")
        pill.setFixedHeight(32)
        pill_row = QHBoxLayout(pill)
        pill_row.setContentsMargins(10, 0, 8, 0)
        pill_row.setSpacing(6)
        self.led = QLabel()
        self.led.setObjectName("led")
        self.led.setFixedSize(7, 7)
        self.conn_text = label(self.tr("未连接游戏"), "connText")
        divider = QFrame()
        divider.setObjectName("pillDivider")
        divider.setFixedSize(1, 12)
        self.connection = button(self.tr("连接设置"), "link", self.open_connection)
        self.connection.setToolTip(self.tr("打开游戏连接设置"))
        pill_row.addWidget(self.led)
        pill_row.addWidget(self.conn_text)
        pill_row.addWidget(divider)
        pill_row.addWidget(self.connection)

        settings = button(self.tr("日常设置"), "settings", partial(self._settings, "DailyWishesTask"))
        self._icon(settings, FluentIcon.SETTING, 13)
        settings.setFixedHeight(32)

        tools = QHBoxLayout()
        tools.setSpacing(10)
        tools.addWidget(pill)
        tools.addWidget(settings)
        tools.addStretch(1)
        row.addLayout(tools)
        return row

    # ---------- 主操作卡 ----------

    def _hero(self):
        frame = QFrame()
        frame.setObjectName("hero")
        frame.setMinimumHeight(126)
        frame.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        row = QHBoxLayout(frame)
        row.setContentsMargins(20, 16, 20, 16)
        row.setSpacing(16)

        copy = QVBoxLayout()
        copy.setSpacing(3)
        eyebrow = QHBoxLayout()
        eyebrow.setSpacing(8)
        eyebrow.addWidget(label(self.tr("今日进度"), "eyebrow"))
        self.count = label(f"0 / {len(STEPS)}", "count")
        eyebrow.addWidget(self.count)
        eyebrow.addStretch(1)
        copy.addLayout(eyebrow)
        self.status = label(self.tr("准备就绪"), "heroTitle")
        self.status.setWordWrap(True)
        copy.addWidget(self.status)
        self.hint = label(self.tr("运行时请保持游戏在前台，可随时暂停。"), "heroHint")
        self.hint.setWordWrap(True)
        copy.addWidget(self.hint)

        seg_row = QHBoxLayout()
        seg_row.setSpacing(10)
        segs = QWidget()
        segs.setFixedWidth(168)
        segs_row = QHBoxLayout(segs)
        segs_row.setContentsMargins(0, 0, 0, 0)
        segs_row.setSpacing(5)
        for _ in STEPS:
            segment = QFrame()
            segment.setObjectName("seg")
            segment.setFixedHeight(6)
            segment.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            segment.setProperty("on", "0")
            segs_row.addWidget(segment)
            self.segments.append(segment)
        seg_row.addWidget(segs)
        self.caption = label(self.tr("尚未开始"), "segCaption")
        seg_row.addWidget(self.caption)
        seg_row.addStretch(1)
        copy.addLayout(seg_row)
        copy.addStretch(1)
        row.addLayout(copy, 1)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.start_button = button(self.tr("开始日常"), "primary", self._daily_action)
        self.start_button.setFixedHeight(42)
        self.start_button.setMinimumWidth(118)
        self.stop_button = button(self.tr("停止"), "secondary", self._stop)
        self.stop_button.setFixedHeight(38)
        self.stop_button.hide()
        actions.addWidget(self.start_button)
        actions.addWidget(self.stop_button)
        row.addLayout(actions)
        self._action_button(self.tr("开始日常"), False)
        return frame

    # ---------- 今日进度 ----------

    def _progress(self):
        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label(self.tr("今日进度"), "cardTitle"))
        head.addStretch(1)
        self.meta = label(self.tr("已完成 {done} / {total}").format(done=0, total=len(STEPS)), "cardMeta")
        head.addWidget(self.meta)
        layout.addLayout(head)

        self.progress = QProgressBar()
        self.progress.setObjectName("progress")
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(4)
        layout.addWidget(self.progress)

        rows = QVBoxLayout()
        rows.setSpacing(0)
        for index, name in enumerate(STEPS):
            if index:
                rows.addWidget(hairline())
            row = QFrame()
            row.setObjectName("row")
            row.setMinimumHeight(40)
            row.setMaximumHeight(56)
            row.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
            row.setCursor(Qt.ArrowCursor)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(8, 0, 8, 0)
            row_layout.setSpacing(10)
            row_layout.addWidget(self._tile(STEP_ICONS[index]))
            row_layout.addWidget(label(self.tr(name), "rowName"), 1)
            chip = label(self.tr("待检查"), "chip")
            chip.setFixedHeight(22)
            chip.setMaximumWidth(220)
            chip.setProperty("state", "pending")
            chip.setAlignment(Qt.AlignCenter)
            row_layout.addWidget(chip)
            rows.addWidget(row, 1)
            self.step_chips[name] = chip
        layout.addLayout(rows, 1)

        self.tip = QFrame()
        self.tip.setObjectName("tip")
        tip_row = QHBoxLayout(self.tip)
        tip_row.setContentsMargins(10, 6, 10, 6)
        tip_row.setSpacing(8)
        tip_icon = QLabel()
        self._icon(tip_icon, FluentIcon.INFO, 13, "faint")
        tip_row.addWidget(tip_icon)
        self.note = label("", "tipText")
        self.note.setWordWrap(True)
        tip_row.addWidget(self.note, 1)
        layout.addWidget(self.tip)
        return frame

    # ---------- 自动功能与常用任务 ----------

    def _shortcuts(self):
        column = QWidget()
        column.setMinimumWidth(0)
        column_layout = QVBoxLayout(column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(14)

        frame = QFrame()
        frame.setObjectName("panel")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)
        layout.addWidget(label(self.tr("自动功能"), "cardTitle"))

        for cls, text, desc, icon in TRIGGERS:
            row = QWidget()
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 4, 0, 4)
            row_layout.setSpacing(10)
            row_layout.addWidget(self._tile(icon))
            copy = QVBoxLayout()
            copy.setSpacing(1)
            copy.addWidget(label(self.tr(text), "rowName"))
            copy.addWidget(label(self.tr(desc), "rowSub"))
            row_layout.addLayout(copy, 1)
            switch = SwitchButton()
            switch.setAccessibleName(text)
            switch.setOnText("")
            switch.setOffText("")
            switch.checkedChanged.connect(partial(self._toggle, cls))
            row_layout.addWidget(switch)
            self.trigger_buttons[cls] = switch
            layout.addWidget(row)
        layout.addWidget(hairline())
        layout.addWidget(label(self.tr("常用任务"), "sectionTitle"))

        links = QHBoxLayout()
        links.setSpacing(8)
        for name, text, icon in QUICK:
            pill = button(self.tr(text), "pill", partial(self._settings, name))
            pill.setFixedHeight(30)
            self._icon(pill, icon, 13)
            links.addWidget(pill)
        links.addStretch(1)
        layout.addLayout(links)
        column_layout.addWidget(frame)

        tools = QFrame()
        tools.setObjectName("panel")
        layout = QVBoxLayout(tools)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)
        heading = QHBoxLayout()
        heading.addWidget(label(self.tr("活动与工具"), "cardTitle"))
        heading.addStretch(1)
        heading.addWidget(button(self.tr("全部任务 ›"), "link",
                                 lambda: self.window().switchTo(self.window().onetime_tab)))
        layout.addLayout(heading)
        events = QHBoxLayout()
        events.setSpacing(8)
        for name, title, icon in (
            ("DivinationTask", "真真占卜", FluentIcon.ASTERISK),
            ("MasqueradeTask", "盗心奇幻夜", FluentIcon.TAG),
        ):
            pill = button(self.tr(title), "pill", partial(self._settings, name))
            pill.setFixedHeight(30)
            self._icon(pill, icon, 13)
            events.addWidget(pill)
        events.addStretch(1)
        layout.addLayout(events)
        link = button(self.tr("奇想手账与抽数计算"), "link", self.open_tools)
        self._icon(link, FluentIcon.PIE_SINGLE, 15)
        layout.addWidget(link, 0, Qt.AlignLeft)
        layout.addStretch(1)
        column_layout.addWidget(tools, 1)
        return column

    # ---------- 底部提示 ----------

    def _strip(self):
        frame = QFrame()
        frame.setObjectName("strip")
        frame.setFixedHeight(40)
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 0, 10, 0)
        row.setSpacing(8)
        icon = QLabel()
        self._icon(icon, FluentIcon.INFO, 13, "faint")
        row.addWidget(icon)
        text = label(self.tr("运行时请保持游戏在前台，需要自己操作时先暂停。"), "stripText")
        text.setWordWrap(False)
        row.addWidget(text, 1)
        guide = button(self.tr("使用说明 ›"), "link", self.open_guide)
        row.addWidget(guide)
        return frame

    # ---------- 交互 ----------

    def open_connection(self):
        self.window().switchTo(self.window().start_tab)

    def open_tools(self):
        from src.ui.ToolsTab import ToolsTab
        tools = self.window().stackedWidget.findChild(ToolsTab)
        if tools is not None:
            self.window().switchTo(tools)

    def open_guide(self):
        links = self.window().config.get("links") or {}
        url = (links.get("default") or {}).get("github")
        if url:
            QDesktopServices.openUrl(QUrl(url))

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
            self._result = self.tr("日常已停止")
            self._refresh()

    def _start_status(self, done, error, _seconds):
        if done and self._starting:
            self._starting = False
            if error:
                self._result = self.tr("启动失败，请检查游戏连接")
            self._refresh()

    def _finished(self, task):
        if isinstance(task, DailyWishesTask):
            scores = [task.info.get(key) for key in ("朝夕心愿", "星海拾光")]
            if not all(scores):
                self._result = self.tr("日常未跑完，请检查下方提示")
            elif task.config.get("Inspect Only"):
                self._result = self.tr("已查看日常进度")
            elif scores[0] != "500/500":
                self._result = self.tr("朝夕心愿还没满，已跳过星海")
            elif scores[1] != "500/500":
                self._result = self.tr("朝夕心愿已满，星海还差一些积分")
            else:
                self._result = self.tr("朝夕心愿和星海拾光都已满分")
            self._refresh()

    # ---------- 状态刷新 ----------

    @staticmethod
    def _chip_state(value, is_current):
        if is_current:
            return "running"
        if not value:
            return "pending"
        # 任务值会随语言变化，英文按小写比较。
        text = value.lower()
        if any(word in text for word in ISSUE_WORDS):
            return "error"
        if "/" in text:
            left, _, right = text.partition("/")
            if left.isdecimal() and right.isdecimal():
                if int(right) <= 0 or int(left) > int(right):
                    return "error"
                return "done" if int(left) == int(right) else "pending"
        if any(word in text for word in DONE_WORDS):
            return "done"
        if "没有可领取的附件" in text or "挖掘中" in text or "队列空闲" in text:
            return "done"
        return "pending"

    def _set_chip(self, chip, state, text):
        if chip.text() != text:
            chip.setText(text)
        if chip.property("state") != state:
            chip.setProperty("state", state)
            chip.style().unpolish(chip)
            chip.style().polish(chip)

    def _set_tip(self, text, accent):
        state = "accent" if accent else "normal"
        if self.note.text() != text:
            self.note.setText(text)
        if self.tip.property("state") != state:
            self.tip.setProperty("state", state)
            self.tip.style().unpolish(self.tip)
            self.tip.style().polish(self.tip)
        if self.note.property("state") != state:
            self.note.setProperty("state", state)
            self.note.style().unpolish(self.note)
            self.note.style().polish(self.note)

    def _set_connection(self, connected):
        self.conn_text.setText(self.tr("游戏已连接") if connected else self.tr("未连接游戏"))
        off = "0" if connected else "1"
        if self.led.property("off") != off:
            self.led.setProperty("off", off)
            self.led.style().unpolish(self.led)
            self.led.style().polish(self.led)

    def _action_button(self, text, pause):
        self.start_button.setText(text)
        self._icon(self.start_button, FluentIcon.PAUSE if pause else FluentIcon.PLAY, 13, "white")

    def _refresh(self, *_):
        if self.executor is None:
            return
        connected = self.game_connected()
        if connected:
            self._launcher_opened = False
            if self.launch_panel and self.launch_panel.busy:
                self.launch_panel.stop_watching()
                self.launch_panel.message.setText(self.tr("游戏已连接。"))
        self._set_connection(connected)

        task = self.get_task(DailyWishesTask)
        if not task:
            self.status.setText(self.tr("日常任务未加载"))
            self.start_button.setEnabled(False)
            return

        info = task.info
        active = task.enabled
        step = str(info.get("当前步骤") or "")
        hint = (self.tr("运行时请保持游戏在前台，需要自己操作时先暂停。") if connected
                else self.tr("请先打开无限暖暖，或检查连接设置。"))
        state = self._result or (self.tr("准备就绪") if connected else self.tr("等待游戏启动"))
        action, pause = self.tr("开始日常"), False
        if active:
            self._result = self.tr("日常已停止")
            if task.paused:
                state, action = self.tr("日常已暂停"), self.tr("继续")
                hint = self.tr("点击继续，从暂停处接着运行。")
            elif task.running:
                state, action, pause = (self.tr("正在执行 · {step}").format(step=self.tr(step))
                                        if step else self.tr("日常进行中")), self.tr("暂停"), True
            else:
                state, action = self.tr("等待执行"), self.tr("排队中")
        elif self._starting:
            state, action = self.tr("正在连接游戏"), self.tr("启动中")
        elif not connected:
            found = bool(self.launch_panel and self.launch_panel.path)
            state = self.tr("等待游戏启动") if found else self.tr("未找到启动器")
            action = self.tr("启动游戏") if found else self.tr("选择位置")
            if not found:
                hint = self.tr("可以手动打开游戏，也可以选择官方启动器的位置。")
            elif self._launcher_opened:
                hint = self.launch_panel.message.text()
                if self.launch_panel.busy:
                    action = self.tr("启动中")
            else:
                hint = self.tr("点击后通过官方启动器打开无限暖暖。")
        elif info.get("Error"):
            state = self.tr("日常中断，请检查下方提示")

        self.status.setText(str(state))
        self.hint.setText(hint)
        self._action_button(action, pause)
        self.start_button.setEnabled((task.running or task.paused) if active else
                                     (not self._starting and not task.running
                                      and not (self.launch_panel and self.launch_panel.busy)))
        self.stop_button.setVisible(active)

        done = 0
        for index, name in enumerate(STEPS):
            value = str(info.get(name) or "")
            # 任务侧写入的步骤名已按当前语言翻译，中英都要能对上。
            current = active and (step in (name, self.tr(name)) or (name == "邮件" and step == "领取邮件"))
            chip_state = self._chip_state(value, current)
            self._set_chip(self.step_chips[name], chip_state,
                           self.tr("进行中") if chip_state == "running"
                           else (self.tr(value) if value else self.tr("待检查")))
            self.step_chips[name].setToolTip(value)
            if chip_state == "done":
                done += 1
            segment = self.segments[index]
            on = "1" if chip_state == "done" else ("2" if chip_state == "running" else "0")
            if segment.property("on") != on:
                segment.setProperty("on", on)
                segment.style().unpolish(segment)
                segment.style().polish(segment)

        total = len(STEPS)
        self.count.setText(f"{done} / {total}")
        self.meta.setText(self.tr("已完成 {done} / {total}").format(done=done, total=total))
        self.progress.setValue(done * 100 // total)
        if active and done < total:
            self.caption.setText(self.tr("已完成 {done} 项 · 剩余 {left} 项")
                                 .format(done=done, left=total - done))
        elif done:
            self.caption.setText(self.tr("已完成 {done} 项").format(done=done))
        else:
            self.caption.setText(self.tr("尚未开始"))

        notes = [f"{self.tr(key)}  {info[key]}" for key in ("无畏心芒试炼", "祝福闪光幻境", "剩余体力", "素材激化", "星海摆饰", "星绘图册") if info.get(key)]
        notes.extend(str(info[key]) for key in ("Warning", "Error") if info.get(key))
        if notes:
            self._set_tip(" · ".join(notes), True)
        elif active:
            self._set_tip(self.tr("运行时请保持游戏在前台，可随时暂停。"), False)
        else:
            self._set_tip(self.tr("当前只查看进度，不执行日常。") if task.config.get("Inspect Only") else self.tr("开始前请在「日常设置」中确认要做的项目。"), False)

        for cls, switch in self.trigger_buttons.items():
            trigger = self.get_task(cls)
            switch.setEnabled(trigger is not None)
            with QSignalBlocker(switch):
                switch.setChecked(bool(trigger and trigger.enabled))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = self.viewport().width() >= 780
        if hasattr(self, "panels"):
            self.panels.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)
        if hasattr(self, "head"):
            self.head.setDirection(QBoxLayout.LeftToRight if wide else QBoxLayout.TopToBottom)
            self.head.setStretch(0, 1 if wide else 0)

    def showEvent(self, event):
        super().showEvent(event)
        self._refresh()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)
