"""独立的临时手账窗口。只接收官网在当前页自行加载的手账及公开目录。"""
import base64
import json
import os
import sys
from threading import Thread

from PySide6.QtCore import QObject, QTimer, QUrl, Qt, Signal, Slot
from PySide6.QtNetwork import QNetworkAccessManager
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from src.journal import report, unpack_snapshot
from src.ui.JournalProcess import LIMIT, PREFIX, public_catalog


URL = 'https://myl.nuanpaper.com/tools/journal'

# 仅在手账顶层页面接收这两份响应，不改动网站的请求，也不读取请求头、表单或浏览器存储。
WATCH = r"""
(() => {
    const here = () => location.origin === "https://myl.nuanpaper.com" &&
        /^\/tools\/journal(?:\/|$)/.test(location.pathname);
    if (!here() || window !== window.top) return;
    const paths = new Map([
        ["/v1/strategy/user/note/book/info", "book"],
        ["/v1/strategy/main/suit/list", "catalog"]
    ]);
    const queue = Object.create(null);
    function receive() {
        if (!here() || this.status !== 200 || !this.responseURL) return;
        const url = new URL(this.responseURL);
        const key = paths.get(url.pathname);
        if (!key || url.origin !== "https://myl-api.nuanpaper.com") return;
        const response = this.response;
        let bytes;
        if (response instanceof ArrayBuffer) bytes = new Uint8Array(response);
        else bytes = new TextEncoder().encode(typeof response === "string" ? response : JSON.stringify(response));
        if (!bytes.length || bytes.length > 16777216) { queue.error = true; return; }
        const chunks = [];
        for (let i = 0; i < bytes.length; i += 24576)
            chunks.push(btoa(String.fromCharCode(...bytes.subarray(i, i+24576))));
        queue[key] = chunks.join("");
    }
    const open = XMLHttpRequest.prototype.open;
    XMLHttpRequest.prototype.open = function(...args) {
        const result = open.apply(this, args);
        this.addEventListener("load", receive, {once:true});
        return result;
    };
    Object.defineProperty(window, "__okInJournalRead", {value() {
        if (!here() || !Object.keys(queue).length) return "";
        const output = JSON.stringify(queue);
        for (const key of Object.keys(queue)) delete queue[key];
        return output;
    }});
})();
"""
READ = 'typeof window.__okInJournalRead === "function" ? window.__okInJournalRead() : ""'


def official(url):
    return (url.scheme() == 'https' and url.host() == 'myl.nuanpaper.com'
            and url.port(443) == 443 and not url.userInfo()
            and (url.path() == '/tools/journal' or url.path().startswith('/tools/journal/')))


class JournalPage(QWebEnginePage):
    def javaScriptConsoleMessage(self, *args):
        # 官网页面有调试输出，不将内容转到助手日志。
        pass

    def acceptNavigationRequest(self, url, kind, main):
        if main:
            return official(url)
        return url.scheme() in ('https', 'about', 'blob', 'data')

    def chooseFiles(self, mode, old_files, accepted_types):
        return []


def session(parent):
    profile = QWebEngineProfile(parent)
    profile.downloadRequested.connect(lambda download: download.cancel())
    return profile


class JournalWindow(QDialog):
    received = Signal(object)

    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self.setWindowTitle('奇想手账 · myl.nuanpaper.com')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(1040, 770)
        self._reading = self._done = False
        self._sending = self._saved = False
        self._network = QNetworkAccessManager(self)
        self._book = self._catalog = None
        self._version = 0
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.hint = QLabel('请在官方页面登录，手账加载后会自动同步到工具。')
        self.hint.setWordWrap(True)
        bar.addWidget(self.hint, 1)
        self.reload_button = QPushButton('重新加载手账')
        self.reload_button.clicked.connect(self.load)
        bar.addWidget(self.reload_button)
        self.back = QPushButton('取消')
        self.back.clicked.connect(self.reject)
        bar.addWidget(self.back)
        layout.addLayout(bar)
        self.view = QWebEngineView(self)
        self.view.setContextMenuPolicy(Qt.NoContextMenu)
        self.page = JournalPage(profile, self.view)
        self.view.setPage(self.page)
        self.view.setZoomFactor(.84)
        settings = self.page.settings()
        for setting in ('LocalContentCanAccessFileUrls', 'JavascriptCanAccessClipboard',
                        'JavascriptCanPaste', 'JavascriptCanOpenWindows', 'AllowRunningInsecureContent'):
            settings.setAttribute(getattr(QWebEngineSettings.WebAttribute, setting), False)
        script = QWebEngineScript()
        script.setName('奇想手账')
        script.setSourceCode(WATCH)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        self.page.scripts().insert(script)
        layout.addWidget(self.view)
        self.timer = QTimer(self)
        self.timer.setInterval(550)
        self.timer.timeout.connect(self._read)
        self.page.loadStarted.connect(self._reset)
        self.page.loadFinished.connect(self._loaded)
        self.page.renderProcessTerminated.connect(self._page_exit)
        self.finished.connect(self._shutdown)
        self.load()

    def load(self):
        self.hint.setText('正在打开官方奇想手账…')
        self.view.setUrl(QUrl(URL))

    def _reset(self):
        self._version += 1
        self._book = self._catalog = None
        self._reading = False
        self.timer.stop()

    def _page_exit(self, status, code):
        if self._done or self._saved or self._sending:
            return
        self._reset()
        self.hint.setText(f'网页已停止运行（{code}）。请点「重新加载手账」重试。')

    def _loaded(self, ok):
        if self._done or self._saved or self._sending:
            return
        if not ok or not official(self.page.url()):
            self.hint.setText('手账页面未能打开，请检查网络后重新加载。')
            return
        self.hint.setText('请在官方页面点「登录查看」，按提示完成手账授权。数据加载后会自动同步。')
        self.timer.start()
        version = self._version
        QTimer.singleShot(35000, self, lambda: self._check_waiting(version))

    def _check_waiting(self, version):
        if not (self._done or self._saved or self._sending) and version == self._version and not self._book and self.page.url().path().rstrip('/') == '/tools/journal':
            self.hint.setText('还没有收到手账。若官网已经显示角色数据，请点「重新加载手账」。')

    def _shutdown(self):
        self._done = True
        self._reset()
        self.view.stop()

    def _read(self):
        if self._reading or self._done or not official(self.page.url()):
            return
        self._reading = True
        current = self._version
        # 页面销毁期间也可能收到回调。回调本身不访问网页，也不销毁 Qt 对象。
        def ready(value):
            if not self._done and current == self._version:
                QTimer.singleShot(0, self, lambda: self._read_done(current, value))
        self.page.runJavaScript(READ, ready)

    def _read_done(self, current, value):
        if self._done or current != self._version:
            return
        self._reading = False
        if not value or not official(self.page.url()):
            return
        try:
            if not isinstance(value, str) or len(value) > 32*1024*1024:
                raise ValueError()
            payload = json.loads(value)
            if not isinstance(payload, dict) or payload.get('error'):
                raise ValueError()
            if 'catalog' in payload:
                envelope = json.loads(base64.b64decode(payload['catalog'], validate=True))
                if isinstance(envelope, dict) and isinstance(envelope.get('data'), dict):
                    self._catalog = envelope['data']
            if 'book' in payload:
                self._book = None
                book = unpack_snapshot(base64.b64decode(payload['book'], validate=True))
                if not isinstance(book, dict):
                    raise ValueError()
                if book.get('flag') in (1, 2, '1', '2') or not (book.get('info_from_gm') or book.get('info_from_self')):
                    self.hint.setText('请在手账中确认角色并完成授权，等数据更新后重新加载。')
                    return
                self._book = book
                self.hint.setText('已收到手账，正在核对套装资料…')
                QTimer.singleShot(2600, self, lambda: self._deliver(current))
            if self._book and self._catalog:
                self._deliver(current)
        except (ValueError, TypeError, RecursionError, OverflowError):
            self.hint.setText('这次未能读完手账，请确认官网已有数据后重新加载。')

    def _deliver(self, current):
        if self._done or self._sending or self._saved or current != self._version or not self._book or not official(self.page.url()):
            return
        self.timer.stop()
        self._sending = True
        self.reload_button.setEnabled(False)
        self.back.setEnabled(False)
        self.view.setEnabled(False)
        book, self._book = self._book, None
        if self._catalog and self._catalog.get('list'):
            self._summarize(book, self._catalog)
        else:
            public_catalog(self._network, lambda _, index: self._summarize(book, index))

    def _summarize(self, book, catalog):
        if self._done:
            return
        try:
            result = report(book, catalog)
        except (TypeError, ValueError, OverflowError, RecursionError):
            self.confirm(False)
            return
        self.hint.setText('正在将统计结果送回工具页…')
        self.received.emit(result)

    def confirm(self, saved):
        if self._done or not self._sending:
            return
        self._sending = False
        self._saved = saved
        self.back.setEnabled(True)
        if saved:
            self.hint.setText('手账已同步。点「返回工具」查看统计结果。')
            self.reload_button.hide()
            self.back.setText('返回工具')
            self.back.setDefault(True)
            self.back.setFocus()
        else:
            self.hint.setText('这次未能同步，请确认官网有数据后重新加载。')
            self.reload_button.setEnabled(True)
            self.view.setEnabled(True)


def _send(message):
    sys.stdout.buffer.write(PREFIX + message + b'\n')
    sys.stdout.buffer.flush()


class SessionController(QObject):
    command = Signal(bytes)

    def __init__(self, app):
        super().__init__(app)
        self.window = None
        self.profile = session(self)
        self.command.connect(self.handle, Qt.QueuedConnection)

    def listen(self):
        # 主程序关闭时标准输入收到 EOF，手账和临时登录状态一起退出。
        buffer = b''
        try:
            while part := os.read(sys.stdin.fileno(), 512):
                buffer += part
                while b'\n' in buffer:
                    line, buffer = buffer.split(b'\n', 1)
                    self.command.emit(line.strip())
        except (OSError, ValueError):
            pass
        self.command.emit(b'quit')

    @Slot(bytes)
    def handle(self, line):
        if line == b'quit':
            if self.window:
                self.window.reject()
            QTimer.singleShot(0, QApplication.instance().quit)
        elif line == b'show':
            self.open()
        elif self.window and line in (b'saved', b'failed'):
            self.window.confirm(line == b'saved')

    def open(self):
        if not self.window:
            self.window = JournalWindow(self.profile)
            self.window.received.connect(self.publish)
            self.window.finished.connect(self.closed)
        self.window.showNormal()
        self.window.raise_()
        self.window.activateWindow()
        _send(b'open')

    def publish(self, result):
        # 管道只传展示用的汇总，不传原始手账、账号或任何浏览器数据。
        try:
            payload = json.dumps(vars(result), ensure_ascii=False, separators=(',', ':')).encode('utf-8')
        except (TypeError, ValueError):
            self.window.confirm(False)
            return
        if len(payload) + 128 > LIMIT:
            self.window.confirm(False)
            return
        _send(b'result ' + payload)

    def closed(self, _):
        saved = self.window._saved
        self.window = None
        _send(b'back' if saved else b'cancel')


if __name__ == '__main__':
    # 浏览器先于 QApplication 初始化，独立使用软件渲染，不影响游戏和主窗口。
    os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = '--disable-gpu'
    os.environ['QT_QUICK_BACKEND'] = 'software'
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    app = QApplication([sys.argv[0]])
    app.setQuitOnLastWindowClosed(False)
    controller = SessionController(app)
    Thread(target=controller.listen, daemon=True).start()
    QTimer.singleShot(0, controller.open)
    sys.exit(app.exec())
