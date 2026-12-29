"""工具页的奇想手账。窗口以外只保留本次统计结果。"""
from datetime import datetime
from itertools import chain

from PySide6.QtCore import (
    QAbstractTableModel, QItemSelection, QItemSelectionModel, QModelIndex, QSignalBlocker, Qt,
)
from PySide6.QtNetwork import QNetworkAccessManager
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QTableView, QVBoxLayout, QWidget,
)
from qfluentwidgets import ComboBox, LineEdit

from src.journal import MAX_SIZE, report, unpack_snapshot
from src.ui.AtelierTab import button, label
from src.ui.JournalProcess import JournalProcess, public_catalog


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
        self.headers = self.rows = self._text = self._visible = self._matches = ()
        self._column = -1
        self._reverse = False

    def reset_rows(self, headers, rows):
        # 每个单元格只转换一次。分隔符避免把相邻两列误当成一个字段。
        text = ['\0'.join(map(str, row)).casefold() for row in rows]
        self.beginResetModel()
        self.headers, self.rows, self._text = headers, rows, text
        self._visible = self._matches = range(len(rows))
        self._column = -1
        self.endResetModel()

    def search(self, query):
        query = query.strip().casefold()
        matches = ([i for i, text in enumerate(self._text) if query in text]
                   if query else range(len(self.rows)))
        self.beginResetModel()
        self._matches = matches
        self._visible = self._ordered(matches)
        self.endResetModel()

    def _ordered(self, indices):
        if self._column < 0:
            return indices

        def key(i):
            value = self.rows[i][self._column]
            # 间隔抽数混有数字和「—」，数字按大小排。
            return isinstance(value, str), value

        return sorted(indices, key=key, reverse=self._reverse)

    def sort(self, column, order=Qt.AscendingOrder):
        if column >= len(self.headers) or (column == self._column and self._reverse == (order == Qt.DescendingOrder)):
            return
        self._column, self._reverse = column, order == Qt.DescendingOrder
        self.layoutAboutToBeChanged.emit()
        old = self.persistentIndexList()
        before = self._visible
        self._visible = self._ordered(self._matches)
        if old:
            positions = {source: i for i, source in enumerate(self._visible)}
            self.changePersistentIndexList(old, [
                self.index(positions[before[index.row()]], index.column()) for index in old
            ])
        self.layoutChanged.emit()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._visible)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal and 0 <= section < len(self.headers):
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid() or index.row() >= len(self._visible) or index.column() >= len(self.headers):
            return
        value = self.rows[self._visible[index.row()]][index.column()]
        if role in (Qt.DisplayRole, Qt.ToolTipRole):
            return value
        if role == Qt.TextAlignmentRole and isinstance(value, int):
            return Qt.AlignCenter


class JournalPanel(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName('panel')
        self._report = self._request = None
        self.browser = JournalProcess(self)
        self.browser.received.connect(self._synced)
        self.browser.opened.connect(self._opened)
        self.browser.dismissed.connect(self._closed)
        self.browser.failed.connect(self._browser_failed)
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
        self.table = QTableView()
        self.table.setAccessibleName('手账统计结果')
        self.table.setModel(self.model)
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
        self.clear_button.show()
        self.import_button.setEnabled(False)
        self.status.setText('正在打开官方奇想手账…')
        self.browser.show()

    def _opened(self):
        self.sync.setText('查看手账窗口')
        self.status.setText('请在手账窗口完成登录。同步后点「返回工具」查看结果。')

    def _closed(self, saved):
        self.sync.setText('同步奇想手账')
        self.import_button.setEnabled(True)
        if not saved:
            self._failed('本次同步已取消。')
        else:
            if self.window().isMinimized():
                self.window().showNormal()
            self.window().raise_()
            self.window().activateWindow()

    def _browser_failed(self, reason):
        self.sync.setText('同步奇想手账')
        self.import_button.setEnabled(True)
        self._failed(reason)

    def _synced(self, result):
        try:
            self._display(result, '已同步')
        except (ValueError, OverflowError, TypeError, IndexError, RuntimeError):
            self._failed('没有读完本次手账，请重新加载。')
            self.browser.acknowledge(False)
            return
        self.browser.acknowledge(True)

    def _clear(self):
        self.browser.stop()
        self.sync.setText('同步奇想手账')
        if self._request:
            request, self._request = self._request, None
            request.abort()
        self._report = None
        self.model.reset_rows((), ())
        self.search.clear()
        self.back.hide()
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
                book = unpack_snapshot(stream.read(MAX_SIZE+4).removeprefix(b'\xef\xbb\xbf'))
            if not isinstance(book, dict) or not ('info_from_self' in book or 'info_from_gm' in book):
                raise ValueError()
        except (OSError, TypeError, ValueError, RecursionError, OverflowError):
            self._failed('请选择奇想手账原始数据文件。')
            return
        self._import_data(book)

    def _import_data(self, book):
        # 单独导入的手账不含套装中文名。只下载国服公开目录，绝不上传文件或角色资料。
        self.clear_button.show()
        self.sync.setEnabled(False)
        self.import_button.setEnabled(False)
        self.status.setText('正在读取官方套装目录…')
        def done(reply, index):
            if self._request != reply:
                return
            self._request = None
            self.sync.setEnabled(True)
            self.import_button.setEnabled(True)
            try:
                result = report(book, index)
            except (TypeError, ValueError, OverflowError, RecursionError):
                self._failed('手账没有可用数据，请检查官方页面是否已同步。')
                return
            self._display(result, '已导入')

        self._request = public_catalog(self._network, done)

    def _failed(self, message):
        self.status.setText(message + (' 下方仍是上一次的结果。' if self._report else ''))

    def _display(self, result, source):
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

    def _section(self, *_, pool=None):
        if not self._report:
            return
        _, key, headers, hint = SECTIONS[self.section.currentIndex()]
        rows = getattr(self._report, key)
        self.back.setVisible(pool is not None)
        if pool is not None:
            rows = [row for row in rows if row[-1] == pool]
        with QSignalBlocker(self.search):
            self.search.clear()
        self.model.reset_rows(headers, rows)
        self.table.sortByColumn(-1, Qt.AscendingOrder)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.table.resizeColumnsToContents()
        for column in range(len(headers)):
            width = self.table.columnWidth(column)
            self.table.setColumnWidth(column, min(295, max(width+10, 66)))
        self.table.horizontalHeader().setStretchLastSection(True)
        self.hint.setText(hint)
        self._show_count()

    def _filter(self, *_):
        # 以原始记录为准，避免搜索后把同一行号的其他记录选中。
        selection = self.table.selectionModel()
        current = selection.currentIndex()
        before = self.model._visible
        selected = {src for block in selection.selection() for src in before[block.top():block.bottom()+1]}
        self.model.search(self.search.text())
        self._show_count()
        visible = self.model._visible
        select_rows = QItemSelectionModel.Select | QItemSelectionModel.Rows
        if current.isValid():
            source = before[current.row()]
            try:
                row = visible.index(source)
            except ValueError:
                selected.discard(source)
            else:
                index = self.model.index(row, current.column())
                selection.setCurrentIndex(index, QItemSelectionModel.NoUpdate)
                if selected == {source}:
                    selection.select(index, select_rows)
                    return
        if selected:
            # 多选时把连续的行一次恢复，避免全选后逐行通知表格。
            keep = QItemSelection()
            first = None
            for i, source in enumerate(chain(visible, (None,))):
                if first is None and source in selected:
                    first = i
                elif first is not None and source not in selected:
                    keep.select(self.model.index(first, 0), self.model.index(i-1, 0))
                    first = None
            selection.select(keep, select_rows)

    def _show_count(self):
        count = self.model.rowCount()
        self.count.setText(f'{count} 条' if count else ('无匹配' if self.search.text() else '暂无记录'))

    def _open_pool(self, index):
        if self.section.currentIndex() == 0 and index.isValid():
            pid = self.model.index(index.row(), self.model.columnCount()-1).data()
            with QSignalBlocker(self.section):
                self.section.setCurrentIndex(1)
            self._section(pool=pid)
