"""工具页的奇想手账。窗口以外只保留本次统计结果。"""
from datetime import datetime
import json

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QSortFilterProxyModel, Qt, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QTableView, QVBoxLayout, QWidget,
)
from qfluentwidgets import ComboBox, LineEdit

from src.journal import CATALOG_URL, MAX_SIZE, report, unpack_snapshot
from src.ui.AtelierTab import button, label


SECTIONS = (
    ('共鸣统计', 'pools', ('卡池', '最后一抽', '记录数', '星冕', '五星', '四星', '三星', '缺号', '池编号'),
     '双击卡池查看明细。「最后一抽」显示手账记录到了第几抽，「缺号」是其中未列明的抽数。'),
    ('抽取明细', 'details', ('卡池', '第几抽', '稀有度', '套装与部位或物品编号', '间隔抽数', '池编号'),
     '间隔按同一稀有度计算。手账未提供的数值显示为横线。'),
    ('共鸣衣橱', 'outfits', ('套装', '稀有度', '第一套', '第二套', '卡池', '第一套未收集', '已解锁进化', '获赠件数'),
     '按手账记录统计共鸣套装。赠送的部件计入收集，不增加抽数。'),
    ('祝福闪光', 'sparkles', ('套装', '已获颜色', '头部', '手部', '脚部', '还差'),
     '按各部位收集到的颜色统计。'),
    ('日程与探索', 'overview', ('分类', '项目', '手账数值'),
     '显示手账更新时的数据，挖掘到期时间按北京时间计算。'),
)


class JournalModel(QAbstractTableModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.rows = ()
        self.headers = ()

    def reset_rows(self, headers, rows):
        self.beginResetModel()
        self.headers, self.rows = headers, rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal and 0 <= section < len(self.headers):
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        if index.isValid() and role in (Qt.DisplayRole, Qt.ToolTipRole):
            return self.rows[index.row()][index.column()]
        if index.isValid() and role == Qt.TextAlignmentRole:
            if isinstance(self.rows[index.row()][index.column()], int):
                return Qt.AlignCenter


class JournalFilter(QSortFilterProxyModel):
    pool = None

    def filterAcceptsRow(self, row, parent):
        if self.pool is not None and self.sourceModel().rows[row][-1] != self.pool:
            return False
        return super().filterAcceptsRow(row, parent)


class JournalPanel(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName('panel')
        self._dialog = self._profile = self._report = self._request = None
        self._network = QNetworkAccessManager(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(9)
        top = QHBoxLayout()
        top.addWidget(label('奇想手账', 'title'), 1)
        self.clear_button = button('清除并退出', 'link', self._clear)
        self.clear_button.setToolTip('清除本次统计和内置手账登录状态，不影响游戏账号。')
        self.clear_button.hide()
        top.addWidget(self.clear_button)
        layout.addLayout(top)
        intro = label('不用开游戏。登录官方手账后，查看各池抽数、套装收集、祝福闪光和日程。', 'body')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        actions = QHBoxLayout()
        self.sync = button('同步奇想手账', 'primary', self._sync)
        actions.addWidget(self.sync)
        self.import_button = button('导入手账文件', 'secondary', self._import_file)
        actions.addWidget(self.import_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.status = label('登录和统计结果仅在本次使用期间保留。', 'note')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.results = QWidget()
        box = QVBoxLayout(self.results)
        box.setContentsMargins(0, 4, 0, 0)
        self.summary = label('', 'status')
        self.summary.setWordWrap(True)
        self.summary.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(self.summary)
        tools = QHBoxLayout()
        self.section = ComboBox()
        self.section.setAccessibleName('手账分类')
        self.section.addItems([row[0] for row in SECTIONS])
        tools.addWidget(self.section)
        self.back = button('返回卡池', 'link', lambda: self.section.setCurrentIndex(0))
        self.back.hide()
        tools.addWidget(self.back)
        self.search = LineEdit()
        self.search.setPlaceholderText('搜索卡池、套装、部位或编号')
        self.search.setAccessibleName('搜索手账')
        self.search.setClearButtonEnabled(True)
        tools.addWidget(self.search, 1)
        self.count = label('', 'note')
        tools.addWidget(self.count)
        box.addLayout(tools)
        self.model = JournalModel(self)
        self.filtered = JournalFilter(self)
        self.filtered.setSourceModel(self.model)
        self.filtered.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.filtered.setFilterKeyColumn(-1)
        self.table = QTableView()
        self.table.setAccessibleName('手账统计结果')
        self.table.setModel(self.filtered)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(True)
        self.table.setFixedHeight(284)
        self.table.horizontalHeader().setMinimumSectionSize(55)
        self.table.horizontalHeader().setResizeContentsPrecision(120)
        self.table.setSortingEnabled(True)
        self.table.doubleClicked.connect(self._open_pool)
        box.addWidget(self.table)
        self.hint = label('', 'note')
        self.hint.setWordWrap(True)
        box.addWidget(self.hint)
        layout.addWidget(self.results)
        self.results.hide()
        self.search.textChanged.connect(self._filter)
        self.section.currentIndexChanged.connect(self._section)

    def _sync(self):
        if self._dialog:
            self._dialog.raise_()
            return
        try:
            from src.ui.JournalWindow import JournalWindow, session
            if self._profile is None:
                self._profile = session(self)
            self._dialog = JournalWindow(self._profile, self.window())
        except (ImportError, RuntimeError, OSError):
            self.status.setText('无法打开内置手账，请检查安装是否完整，或导入已有手账文件。')
            return
        self.clear_button.show()
        self._dialog.received.connect(self._receive)
        self._dialog.finished.connect(self._closed)
        self._dialog.open()

    def _closed(self, result):
        self._dialog = None
        if not result:
            self.status.setText('本次同步已取消。' + ('下方仍是上一次的结果。' if self._report else ''))

    def _clear(self):
        if self._dialog:
            self._dialog.reject()
        if self._profile:
            self._profile.deleteLater()
            self._profile = None
        if self._request:
            request, self._request = self._request, None
            request.abort()
        self._report = None
        self.model.reset_rows((), ())
        self.search.clear()
        self.summary.clear()
        self.results.hide()
        self.clear_button.hide()
        self.sync.setEnabled(True)
        self.import_button.setEnabled(True)
        self.status.setText('已清除工具中的手账数据和内置网页登录状态。')

    def _import_file(self):
        path, _ = QFileDialog.getOpenFileName(self, '选择原始手账数据', '', '奇想手账 (*.json *.bin *.snappy)')
        if not path:
            return
        try:
            with open(path, 'rb') as stream:
                book = unpack_snapshot(stream.read(MAX_SIZE+1).removeprefix(b'\xef\xbb\xbf'))
            if not isinstance(book, dict) or not ('info_from_self' in book or 'info_from_gm' in book):
                raise ValueError()
        except (OSError, TypeError, ValueError, RecursionError, OverflowError):
            self._failed('请选择奇想手账原始数据文件。')
            return
        self._receive(book, None, '已导入')

    def _receive(self, book, catalog, source='已同步'):
        if isinstance(catalog, dict) and catalog.get('list'):
            self._render(book, catalog, source)
            return
        # 单独导入的手账不含套装中文名。只下载国服公开目录，绝不上传文件或角色资料。
        self.clear_button.show()
        self.sync.setEnabled(False)
        self.import_button.setEnabled(False)
        self.status.setText('正在读取官方套装目录…')
        request = QNetworkRequest(QUrl(CATALOG_URL))
        request.setTransferTimeout(12000)
        request.setHeader(QNetworkRequest.ContentTypeHeader, 'application/json')
        request.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.ManualRedirectPolicy)
        reply = self._network.post(request, b'{"client_id":1106}')
        self._request = reply

        def done():
            reply.deleteLater()
            if self._request != reply:
                return
            self._request = None
            self.sync.setEnabled(True)
            self.import_button.setEnabled(True)
            index = {}
            if not reply.error().value and 0 < reply.bytesAvailable() <= MAX_SIZE:
                try:
                    payload = json.loads(bytes(reply.readAll()))
                    if isinstance(payload, dict) and isinstance(payload.get('data'), dict):
                        index = payload['data']
                except (ValueError, RecursionError):
                    pass
            self._render(book, index, source)

        reply.finished.connect(done)

    def _failed(self, message):
        self.status.setText(message + (' 下方仍是上一次的结果。' if self._report else ''))

    def _render(self, book, catalog, source):
        try:
            result = report(book, catalog)
        except (TypeError, ValueError, OverflowError, RecursionError):
            self._failed('手账没有可用数据，请检查官方页面是否已同步。')
            return
        self._report = result
        self.summary.setText(result.summary)
        self.status.setText(f'{source} · {datetime.now():%m-%d %H:%M}  {result.notes}')
        self.clear_button.show()
        self.results.show()
        section = next((i for i, (_, key, _, _) in enumerate(SECTIONS) if getattr(result, key)), 0)
        if self.section.currentIndex() == section:
            self._section()
        else:
            self.section.setCurrentIndex(section)

    def _section(self, *_):
        if not self._report:
            return
        _, key, headers, hint = SECTIONS[self.section.currentIndex()]
        self.back.hide()
        self.filtered.pool = None
        self.search.clear()
        self.table.sortByColumn(-1, Qt.AscendingOrder)
        self.model.reset_rows(headers, getattr(self._report, key))
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.resizeColumnsToContents()
        for column in range(len(headers)):
            width = self.table.columnWidth(column)
            self.table.setColumnWidth(column, min(295, max(width+10, 66)))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.hint.setText(hint)
        self._filter()

    def _filter(self, *_):
        self.filtered.setFilterFixedString(self.search.text().strip())
        count = self.filtered.rowCount()
        self.count.setText(f'{count} 条' if count else ('无匹配' if self.search.text() else '暂无记录'))

    def _open_pool(self, index):
        if self.section.currentIndex() == 0 and index.isValid():
            pid = self.filtered.index(index.row(), self.model.columnCount()-1).data()
            self.section.setCurrentIndex(1)
            self.filtered.pool = pid
            self.filtered.invalidate()
            self.back.show()
            self._filter()
