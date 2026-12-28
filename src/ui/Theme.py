"""ok-IN 的首页配色和侧栏。"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from qfluentwidgets import FluentIcon, PushButton, StrongBodyLabel, setThemeColor


def group_onetime_tasks(tab):
    """只给一次性任务加分组，原有任务卡片及设置不变。"""
    from ok.gui.Communicate import communicate

    headings = []

    def rebuild():
        for heading in headings:
            tab.vBoxLayout.removeWidget(heading)
            heading.deleteLater()
        headings.clear()
        if not any(getattr(row.task, 'version_group', '') for row in tab.card_widgets):
            return
        last = None
        for row in tab.card_widgets:
            group = getattr(row.task, 'version_group', '常用任务')
            if group != last:
                heading = StrongBodyLabel(group, tab.view)
                heading.setContentsMargins(6, 9, 0, 1)
                tab.vBoxLayout.insertWidget(tab.vBoxLayout.indexOf(row), heading)
                headings.append(heading)
                last = group

    rebuild()
    communicate.task_list_updated.connect(rebuild)


def home_style(dark):
    (ink, muted, faint, accent, accent_strong, accent_hover, surface, border, blush,
     deep, track) = (
        ("#fff5f8", "#d7c6cf", "#a9949f", "#ffadc8", "#ae3f66", "#c24a72", "#312931",
         "#443640", "#4e2d40", "#ff9dbb", "#3d3037") if dark else
        ("#362732", "#74616c", "#9c8892", "#9d345b", "#a43860", "#8d2c50", "#ffffff",
         "#eee2e4", "#fbe5e9", "#7e2346", "#f2e6e9")
    )
    hero = ("qlineargradient(x1:0, y1:0, x2:1, y2:0.55, stop:0 #55313f, stop:0.55 #3c2d36, "
            "stop:1 #312931)" if dark else
            "qlineargradient(x1:0, y1:0, x2:1, y2:0.55, stop:0 #fbe5e9, stop:0.5 #fdf6f7, "
            "stop:1 #ffffff)")
    blank = "rgba(255, 173, 200, 0.16)" if dark else "rgba(164, 56, 96, 0.16)"
    done_bg = "rgba(255, 173, 200, 0.14)" if dark else "rgba(157, 52, 91, 0.08)"
    error_bg = "rgba(255, 157, 187, 0.16)" if dark else "rgba(126, 35, 70, 0.10)"
    hover = "rgba(255, 173, 200, 0.10)" if dark else "#fdf6f7"
    secondary_border = "#5c4652" if dark else border
    return f"""
    QWidget#home {{ background: transparent; }}
    #home QLabel {{ color: {ink}; background: transparent; font-family: 'Microsoft YaHei UI';
      font-size: 13px; }}
    #home QLabel#title {{ font-size: 17px; font-weight: 600; min-height: 32px; }}
    #home QLabel#status {{ font-size: 18px; font-weight: 600; }}
    #home QLabel#note {{ color: {muted}; font-size: 13px; }}
    #home QLabel#heading {{ font-size: 23px; font-weight: 700; }}
    #home QLabel#subtitle {{ font-size: 12px; color: {muted}; }}
    #home QLabel#eyebrow {{ font-size: 11px; font-weight: 700; color: {faint}; }}
    #home QLabel#count {{ font-size: 12px; font-weight: 700; color: {accent}; }}
    #home QLabel#heroTitle {{ font-size: 22px; font-weight: 700; }}
    #home QLabel#heroHint {{ font-size: 12px; color: {muted}; }}
    #home QLabel#segCaption {{ font-size: 11px; color: {faint}; }}
    #home QLabel#connText {{ font-size: 12px; }}
    #home QLabel#rowSub {{ font-size: 11px; color: {muted}; }}
    #home QLabel#sectionTitle {{ font-size: 12px; font-weight: 700; color: {muted}; }}
    #home QLabel#cardTitle {{ font-size: 14px; font-weight: 700; }}
    #home QLabel#cardMeta {{ font-size: 11px; color: {faint}; }}
    #home QLabel#rowName {{ font-size: 13px; }}
    #home QLabel#tile {{ background: {blush}; border-radius: 8px; }}
    #home QLabel#chip {{ font-size: 11px; font-weight: 600; border-radius: 11px;
      padding: 0 8px; min-height: 22px; }}
    #home QLabel#chip[state="pending"] {{ color: {faint}; background: transparent; }}
    #home QLabel#chip[state="running"] {{ color: #ffffff; background: {accent_strong}; }}
    #home QLabel#chip[state="done"] {{ color: {accent}; background: {done_bg}; }}
    #home QLabel#chip[state="error"] {{ color: {deep}; background: {error_bg}; }}
    #home QLabel#led {{ background: {accent_strong}; border-radius: 4px; }}
    #home QLabel#led[off="1"] {{ background: {faint}; }}
    #home QLabel#tipText {{ font-size: 12px; color: {muted}; }}
    #home QLabel#tipText[state="accent"] {{ color: {accent}; }}
    #home QLabel#stripText {{ font-size: 12px; color: {muted}; }}
    #home QFrame#panel {{ background: {surface}; border: 1px solid {border}; border-radius: 16px; }}
    #home QFrame#hero {{ background: {hero}; border: 1px solid {border}; border-radius: 18px; }}
    #home QFrame#hairline {{ background: {border}; max-height: 1px; }}
    #home QFrame#tip {{ background: {hover}; border: 1px solid transparent; border-radius: 9px; }}
    #home QFrame#tip[state="accent"] {{ background: {blush}; }}
    #home QFrame#strip {{ background: {surface}; border: 1px solid {border}; border-radius: 12px; }}
    #home QFrame#statusPill {{ background: {surface}; border: 1px solid {border}; border-radius: 16px; }}
    #home QFrame#pillDivider {{ background: {border}; max-width: 1px; }}
    #home QFrame#seg {{ background: {blank}; border-radius: 3px; }}
    #home QFrame#seg[on="1"] {{ background: {accent_strong}; }}
    #home QFrame#seg[on="2"] {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
      stop:0 {accent_strong}, stop:0.5 {accent_strong}, stop:0.5 {blank}, stop:1 {blank}); }}
    #home QFrame#row {{ background: transparent; border-radius: 9px; }}
    #home QFrame#row:hover {{ background: {hover}; }}
    #home QProgressBar#progress {{ background: {track}; border: none; border-radius: 2px;
      max-height: 4px; min-height: 4px; }}
    #home QProgressBar#progress::chunk {{ background: {accent_strong}; border-radius: 2px; }}
    #home QPushButton {{ color: {accent}; background: transparent; border: none;
      font-family: 'Microsoft YaHei UI'; font-size: 12px; font-weight: 600;
      border-radius: 8px; padding: 6px 4px; }}
    #home QPushButton#link:hover {{ background: {blush}; }}
    #home QPushButton#settings {{ color: {ink}; border: 1px solid {border};
      background: {surface}; padding: 6px 12px; font-size: 12px; }}
    #home QPushButton#settings:hover {{ background: {hover}; }}
    #home QPushButton#primary {{ color: #ffffff; background: {accent_strong};
      font-size: 13px; padding: 0 20px; min-height: 34px; border-radius: 10px; }}
    #home QPushButton#primary:hover {{ background: {accent_hover}; }}
    #home QPushButton#primary:disabled {{ background: {track}; color: {faint}; }}
    #home QPushButton#secondary {{ color: {muted}; border: 1px solid {secondary_border};
      background: transparent; font-size: 12px; padding: 0 14px; min-height: 32px; border-radius: 10px; }}
    #home QPushButton#secondary:hover {{ color: {ink}; background: {hover}; }}
    #home QPushButton#pill {{ color: {ink}; border: 1px solid {border}; background: {surface};
      font-size: 12px; font-weight: 500; border-radius: 15px; padding: 0 12px; }}
    #home QPushButton#pill:hover {{ background: {blush}; border-color: {blush}; }}
    #home QPushButton:focus {{ border: 1px solid {accent}; }}
    """


def apply_theme(window, home):
    from src.ui.AppIconPanel import AppIconPanel
    window.icon_panel = AppIconPanel(window)
    window.setting_tab.vBoxLayout.insertWidget(0, window.icon_panel)
    window.setMicaEffectEnabled(False)
    window.setCustomBackgroundColor(QColor("#fffbf8"), QColor("#241f24"))
    window.titleBar.titleLabel.setStyleSheet("font-size: 15px; font-weight: 600;")
    setThemeColor("#a43860")

    nav = window.navigationInterface
    nav.setReturnButtonVisible(False)
    nav.setExpandWidth(168)
    nav.setMinimumExpandWidth(990)
    # 保留连接页面供首次连接和故障排查使用。
    nav.widget(window.start_tab.objectName()).hide()
    for layout, pages in (
        (nav.panel.scrollLayout, ((home, "首页"), (window.onetime_tab, "任务"),
                                  (window.trigger_tab, "自动功能"))),
        (nav.panel.bottomLayout, ((window.setting_tab, "设置"), (window.about_tab, "关于"))),
    ):
        for index, (page, name) in enumerate(pages):
            if page is not None:
                item = nav.widget(page.objectName())
                item.setText(window.app.tr(name))
                item.setToolTip(window.app.tr(name))
                layout.insertWidget(index, item, 0, Qt.AlignTop)
    if window.ok_config.get("navigation_expanded", True):
        nav.expand(False)
    if hasattr(window.about_tab, "group"):
        window.about_tab.group.hide()
    from src.ui.UpdateCard import UpdateCard
    window.setting_tab.update_card = UpdateCard(window)
    window.setting_tab.vBoxLayout.insertWidget(1, window.setting_tab.update_card)
    # Both entry points share the same update state and download.
    window.about_tab.update_card = window.setting_tab.update_card
    check = PushButton(FluentIcon.UPDATE, window.app.tr("检查更新"))
    def open_updates():
        window.switchTo(window.setting_tab)
        card = window.setting_tab.update_card
        window.setting_tab.ensureWidgetVisible(card)
        if not card.downloading:
            card.check()
    check.clicked.connect(open_updates)
    window.about_tab.vBoxLayout.insertWidget(1, check, 0, Qt.AlignLeft)
    start = window.start_tab
    from src.ui.GameLaunchPanel import GameLaunchPanel
    home.launch_panel = GameLaunchPanel(window.executor.device_manager)
    start.vBoxLayout.insertWidget(1, home.launch_panel)
    # 仅启动游戏时不同时开启登录、跳过剧情等自动功能。
    start_card = start.start_card
    start_card.start_button.clicked.disconnect(start_card.clicked)

    def start_or_connect():
        if window.executor.paused and not home.game_connected():
            home.open_launcher()
        else:
            start_card.clicked()

    start_card.start_button.clicked.connect(start_or_connect)
    start.start_card.capture_button.hide()
    start.interaction_container.hide()
    for index in range(start.vBoxLayout.count()):
        card = start.vBoxLayout.itemAt(index).widget()
        if getattr(card, "widget", None) in (start.debug_widget, start.overlay_widget):
            card.hide()
    connection = PushButton(FluentIcon.LINK, window.app.tr("游戏连接设置"))
    connection.clicked.connect(home.open_connection)
    window.setting_tab.vBoxLayout.insertWidget(0, connection, 0, Qt.AlignLeft)

    names = {"Play Music Sheet": "自动弹琴", "Auto Fishing": "自动钓鱼", "Manage Eurekas": "祝福闪光",
             "Daily Inspiration": "一键日常", "Auto Skip Story": "跳过剧情", "Auto Login": "自动登录",
             "Mira Crown": "奇迹之冠", "Artists Exam": "艺术家们，请作答！",
             "Cicia Travel": "西西亚游记 · 领取奖励", "Frog Press": "蛙蛙，压压！"}
    if window.onetime_tab:
        group_onetime_tasks(window.onetime_tab)
    for tab in (window.onetime_tab, window.trigger_tab):
        if tab:
            for card in tab.card_widgets:
                if card.task.name in names:
                    card.card.titleLabel.setText(names[card.task.name])
                arrow = card.card.expandButton
                policy = arrow.sizePolicy()
                policy.setRetainSizeWhenHidden(True)
                arrow.setSizePolicy(policy)
