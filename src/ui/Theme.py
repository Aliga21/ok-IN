"""ok-IN 的首页配色和侧栏。"""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from qfluentwidgets import FluentIcon, PushButton, setThemeColor


def home_style(dark):
    ink, muted, accent, surface, border, blush = (
        ("#fff5f8", "#d7c6cf", "#ffadc8", "#312931", "#513e49", "#512e42") if dark else
        ("#362732", "#74616c", "#9d345b", "#ffffff", "#eee2e4", "#fbe5e9")
    )
    return f"""
    QWidget#home {{ background: transparent; }}
    #home QLabel {{ color: {ink}; background: transparent; font: 15px 'Microsoft YaHei UI'; }}
    #home QLabel#heading {{ font-size: 24px; font-weight: 700; }}
    #home QLabel#title {{ font-size: 17px; font-weight: 600; min-height: 32px; }}
    #home QLabel#status {{ font-size: 20px; font-weight: 600; }}
    #home QLabel#note {{ color: {muted}; font-size: 13px; }}
    #home QLabel#warning {{ color: {accent}; font-size: 13px; }}
    #home QFrame#panel {{ background: {surface}; border: 1px solid {border}; border-radius: 16px; }}
    #home QFrame#divider {{ background: {border}; }}
    #home QFrame#banner {{ border-radius: 16px; background:
      qlineargradient(x1:0,y1:0,x2:1,y2:0.45,stop:0 {blush}, stop:1 {surface}); }}
    #home QPushButton {{ color: {accent}; background: transparent; border: none;
      font: 600 14px 'Microsoft YaHei UI'; border-radius: 9px; padding: 7px 5px; }}
    #home QPushButton#link:hover {{ background: {blush}; }}
    #home QPushButton#secondary {{ background: {blush}; padding: 12px 20px; }}
    #home QPushButton#primary {{ color: white; background: #a43860; padding: 12px 24px; }}
    #home QPushButton#primary:hover {{ background: #8d2c50; }}
    #home QPushButton#primary:disabled {{ background: {border}; color: {muted}; }}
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
    nav.setExpandWidth(156)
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
                item.setText(name)
                item.setToolTip(name)
                layout.insertWidget(index, item, 0, Qt.AlignTop)
    if window.ok_config.get("navigation_expanded", True):
        nav.expand(False)
    if hasattr(window.about_tab, "group"):
        window.about_tab.group.hide()
    from src.ui.UpdateCard import UpdateCard
    window.about_tab.update_card = UpdateCard(window)
    window.about_tab.vBoxLayout.insertWidget(1, window.about_tab.update_card)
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
    connection = PushButton(FluentIcon.LINK, "游戏连接设置")
    connection.clicked.connect(home.open_connection)
    window.setting_tab.vBoxLayout.insertWidget(0, connection, 0, Qt.AlignLeft)

    names = {"Play Music Sheet": "自动弹琴", "Auto Fishing": "自动钓鱼", "Manage Eurekas": "祝福闪光",
             "Daily Inspiration": "一键日常", "Auto Skip Story": "跳过剧情", "Auto Login": "自动登录",
             "Mira Crown": "奇迹之冠"}
    for tab in (window.onetime_tab, window.trigger_tab):
        if tab:
            for card in tab.card_widgets:
                if card.task.name in names:
                    card.card.titleLabel.setText(names[card.task.name])
                arrow = card.card.expandButton
                policy = arrow.sizePolicy()
                policy.setRetainSizeWhenHidden(True)
                arrow.setSizePolicy(policy)
