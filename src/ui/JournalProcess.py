"""将内置网页与游戏助手分开运行。两端只通过私有管道传状态和统计结果。"""
import json
import logging
from pathlib import Path
import sys

from PySide6.QtCore import QObject, QProcess, QUrl, Signal
from PySide6.QtNetwork import QNetworkRequest
from PySide6.QtWidgets import QApplication

from src.journal import CATALOG_URL, MAX_SIZE, Report, number


PREFIX = b'OKIN-JOURNAL '
LIMIT = 32*1024*1024


def public_catalog(network, callback):
    """官网未同时返回目录或从本机导入时，单独获取公开套装名称。"""
    request = QNetworkRequest(QUrl(CATALOG_URL))
    request.setTransferTimeout(12000)
    request.setHeader(QNetworkRequest.ContentTypeHeader, 'application/json')
    request.setAttribute(QNetworkRequest.RedirectPolicyAttribute, QNetworkRequest.ManualRedirectPolicy)
    reply = network.post(request, b'{"client_id":1106}')

    def done():
        reply.deleteLater()
        index = {}
        if not reply.error().value and 0 < reply.bytesAvailable() <= MAX_SIZE:
            try:
                payload = json.loads(bytes(reply.readAll()))
                if isinstance(payload, dict) and isinstance(payload.get('data'), dict):
                    index = payload['data']
            except (ValueError, RecursionError):
                pass
        callback(reply, index)

    reply.finished.connect(done)
    return reply


class JournalProcess(QObject):
    opened = Signal()
    dismissed = Signal(bool)
    received = Signal(object)
    failed = Signal(str)

    def __init__(self, parent):
        super().__init__(parent)
        self.process = None
        self._data = bytearray()
        QApplication.instance().aboutToQuit.connect(self.stop)

    def show(self):
        if self.process is not None:
            if self.process.state() == QProcess.Running:
                self.process.write(b'show\n')
            return
        p = QProcess(self)
        self.process = p
        self._data.clear()
        # Windows 的 pythonw 不一定有标准输出。使用同一运行环境的控制台解释器和 Qt 管道。
        exe = Path(sys.executable)
        if exe.name.lower() == 'pythonw.exe':
            exe = exe.with_name('python.exe')
        p.setWorkingDirectory(str(Path(__file__).resolve().parents[2]))
        p.setStandardErrorFile(QProcess.nullDevice())
        p.readyReadStandardOutput.connect(lambda: self._read(p))
        p.finished.connect(lambda code, status: self._ended(p, code))
        p.errorOccurred.connect(lambda error: self._error(p, error))
        p.start(str(exe), ['-s', '-u', '-m', 'src.ui.JournalWindow'])

    def _error(self, p, error):
        if p is self.process and error == QProcess.FailedToStart:
            self._ended(p, None)

    def _ended(self, p, code):
        if p is not self.process:
            return
        self.process = None
        self._data.clear()
        logging.getLogger(__name__).warning('手账窗口异常退出，退出码 %s', code)
        p.deleteLater()
        reason = '无法启动手账窗口' if code is None else '手账窗口已退出'
        self.failed.emit(f'{reason}，请重新点「同步奇想手账」。')

    def _read(self, p):
        if p is not self.process:
            return
        start = len(self._data)
        self._data.extend(p.readAllStandardOutput().data())
        if len(self._data) > LIMIT:
            self.stop()
            self.failed.emit('本次手账数据过大，请重新同步。')
            return
        while (end := self._data.find(b'\n', start)) >= 0:
            start = 0
            line = bytes(self._data[:end]).rstrip(b'\r')
            del self._data[:end+1]
            if not line.startswith(PREFIX):
                continue
            message = line[len(PREFIX):]
            if message == b'open':
                self.opened.emit()
            elif message in (b'cancel', b'back'):
                self.dismissed.emit(message == b'back')
            elif message.startswith(b'result '):
                try:
                    payload = json.loads(message[7:])
                    result = Report(**payload)
                    if not isinstance(result.notes, str) or any(
                            v is not None and (type(v) is not int or number(v) is None)
                            for v in (result.total, result.timestamp)):
                        raise ValueError()
                    for rows, width in ((result.pools, 9), (result.details, 6), (result.outfits, 8),
                                        (result.sparkles, 6), (result.overview, 3)):
                        if not isinstance(rows, list) or any(
                                not isinstance(row, list) or len(row) != width or
                                any(type(v) is not str and (type(v) is not int or abs(v) >= 2**63) for v in row)
                                for row in rows):
                            raise ValueError()
                except (ValueError, TypeError, RecursionError):
                    self.acknowledge(False)
                    self.failed.emit('没有读完本次手账，请重新加载。')
                    continue
                self.received.emit(result)

    def acknowledge(self, ok):
        if self.process is not None and self.process.state() == QProcess.Running:
            self.process.write(b'saved\n' if ok else b'failed\n')

    def stop(self):
        p, self.process = self.process, None
        self._data.clear()
        if p is not None:
            p.closeWriteChannel()
            if p.state() != QProcess.NotRunning and not p.waitForFinished(1800):
                p.kill()
                p.waitForFinished(1000)
            p.deleteLater()
