"""共鸣统计、抽数计算和官方助手常用入口。"""
from functools import partial

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QGridLayout
from qfluentwidgets import FluentIcon, SpinBox, isDarkTheme, qconfig

from ok.gui.widget.CustomTab import CustomTab
from src.ui.JournalPanel import JournalPanel
from src.ui.AtelierTab import button, label, panel
from src.ui.Theme import home_style


OFFICIAL = (
    ('手账网页版', '仅在浏览器查看，使用上方同步按钮可导入助手', 'https://myl.nuanpaper.com/tools/journal'),
    ('搭配灵感', '打开美好定格簿', 'https://myl.nuanpaper.com/home?tabindex=2'),
    ('奇迹大陆地图', '查看各地的探索点', 'https://myl.nuanpaper.com/tools/map'),
    ('鸭梨没压力', '打开助手首页', 'https://myl.nuanpaper.com/home'),
)


def budget(diamonds, crystals, target, reserved):
    available = max(0, diamonds-reserved)
    total = crystals + available//120
    missing = max(0, (target-crystals)*120-available)
    return total, missing


def note(text):
    obj = label(text, 'note')
    obj.setWordWrap(True)
    return obj


class ToolsTab(CustomTab):
    name = '工具'

    def __init__(self):
        super().__init__()
        self.icon = FluentIcon.PIE_SINGLE
        self.view.setObjectName('home')
        self.vBoxLayout.setContentsMargins(24, 20, 24, 22)
        self.vBoxLayout.setSpacing(16)
        self.add_widget(label('工具', 'heading'))
        self.journal = JournalPanel()
        self.add_widget(self.journal)
        self.add_widget(self._calculator())
        self.add_widget(self._official())
        self.vBoxLayout.addStretch(1)
        self._style()
        qconfig.themeChangedFinished.connect(self._style)

    def _style(self):
        self.view.setStyleSheet(home_style(isDarkTheme()))

    def _calculator(self):
        frame, layout = panel()
        layout.addWidget(label('抽数计算', 'title'))
        fields = QGridLayout()
        fields.setHorizontalSpacing(14)
        self.values = []
        for index, (name, value) in enumerate((('钻石', 0), ('可用水晶', 0), ('目标抽数', 100), ('预留钻石', 0))):
            spin = SpinBox()
            spin.setRange(1 if index == 2 else 0, 9999999)
            spin.setValue(value)
            spin.setAccessibleName(name)
            fields.addWidget(label(name, 'body'), index//2, 2*(index % 2))
            fields.addWidget(spin, index//2, 2*(index % 2)+1)
            self.values.append(spin)
            spin.valueChanged.connect(self._calculate)
        layout.addLayout(fields)
        self.answer = label('', 'status')
        self.answer.setWordWrap(True)
        layout.addWidget(self.answer)
        self._calculate()
        layout.addWidget(note('每抽按 120 钻石或 1 枚水晶计算。请手动填写当前池能用的水晶，预留钻石不参与计算。'))
        return frame

    def _calculate(self, *_):
        diamonds, crystals, target, reserved = (field.value() for field in self.values)
        count, need = budget(diamonds, crystals, target, reserved)
        delta = f'距离目标还差 {need:,} 钻石' if need else '已够目标抽数'
        self.answer.setText(f'可抽 {count:,} 次   ·   {delta}')

    def _official(self):
        frame, layout = panel()
        layout.addWidget(label('官方助手', 'title'))
        layout.addWidget(note('点击后在浏览器中打开。需要登录时，请在官方页面操作。'))
        grid = QGridLayout()
        for index, (name, hint, url) in enumerate(OFFICIAL):
            link = button(name, 'secondary', partial(self._open_link, url))
            link.setToolTip(hint)
            grid.addWidget(link, index//2, index % 2)
        layout.addLayout(grid)
        self.link_error = note('')
        self.link_error.hide()
        layout.addWidget(self.link_error)
        return frame

    def _open_link(self, url):
        opened = QDesktopServices.openUrl(QUrl(url))
        self.link_error.setText('浏览器未能打开这个页面。' if not opened else '')
        self.link_error.setVisible(not opened)
