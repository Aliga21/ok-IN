"""独立的临时手账窗口。只接收官网在当前页自行加载的手账及公开目录。"""
import base64
import json

from PySide6.QtCore import QTimer, QUrl, Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineScript, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView

from src.journal import unpack_snapshot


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
    received = Signal(object, object)

    def __init__(self, profile, parent=None):
        super().__init__(parent)
        self.setWindowTitle('奇想手账 · myl.nuanpaper.com')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(1040, 770)
        self._reading = self._done = False
        self._book = self._catalog = None
        self._version = 0
        layout = QVBoxLayout(self)
        bar = QHBoxLayout()
        self.hint = QLabel('请在官方页面登录，手账加载后会自动同步到工具。')
        self.hint.setWordWrap(True)
        bar.addWidget(self.hint, 1)
        reload_button = QPushButton('重新加载手账')
        reload_button.clicked.connect(self.load)
        bar.addWidget(reload_button)
        cancel = QPushButton('取消')
        cancel.clicked.connect(self.reject)
        bar.addWidget(cancel)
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

    def _loaded(self, ok):
        if self._done:
            return
        if not ok or not official(self.page.url()):
            self.hint.setText('手账页面未能打开，请检查网络后重新加载。')
            return
        self.hint.setText('请在官方页面点「登录查看」，按提示完成手账授权。数据加载后会自动同步。')
        self.timer.start()
        version = self._version
        QTimer.singleShot(35000, self, lambda: self._check_waiting(version))

    def _check_waiting(self, version):
        if not self._done and version == self._version and not self._book and self.page.url().path().rstrip('/') == '/tools/journal':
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
        self.page.runJavaScript(READ, lambda value: self._read_done(current, value))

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
        if self._done or current != self._version or not self._book or not official(self.page.url()):
            return
        self.timer.stop()
        self.received.emit(self._book, self._catalog)
        self.accept()
