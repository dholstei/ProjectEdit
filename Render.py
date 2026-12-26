"""Read-only, offline Markdown preview for ProjectEdit."""
import json
from pathlib import Path

from PyQt6.QtCore import QUrl, Qt
from PyQt6.QtGui import QFontDatabase, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QPlainTextEdit, QPushButton, QStackedWidget, QVBoxLayout,
)
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings, QWebEngineUrlRequestInterceptor
from PyQt6.QtWebEngineWidgets import QWebEngineView

ASSETS = Path(__file__).resolve().parent / "preview"
ALLOWED = {(ASSETS / name).resolve() for name in (
    "index.html", "preview.css", "preview.js", "vendor/mermaid.min.js",
    "vendor/markdown-it.min.js",
)}


class LocalOnly(QWebEngineUrlRequestInterceptor):
    """Keep the preview on the packaged assets, including subresource requests."""
    def interceptRequest(self, info):
        url = info.requestUrl()
        if not url.isLocalFile() or url.host() or Path(url.toLocalFile()).resolve() not in ALLOWED:
            info.block(True)


class PreviewPage(QWebEnginePage):
    def acceptNavigationRequest(self, url, kind, main):
        return main and url == QUrl.fromLocalFile(str(ASSETS / "index.html"))


class PreviewView(QWebEngineView):
    """Use the same offline page and navigation policy for charts and notes."""
    def __init__(self, parent):
        super().__init__(parent)
        page = PreviewPage(self)
        self.interceptor = LocalOnly(page)
        page.setUrlRequestInterceptor(self.interceptor)
        for flag in ("LocalContentCanAccessRemoteUrls", "JavascriptCanOpenWindows",
                     "JavascriptCanAccessClipboard", "AllowRunningInsecureContent"):
            page.settings().setAttribute(getattr(QWebEngineSettings.WebAttribute, flag), False)
        self.setPage(page)
        self.setAcceptDrops(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)


class NoteWindow(QDialog):
    """Read a single live task's Markdown, even before the schedule is valid."""
    def __init__(self, parent, title, body):
        super().__init__(parent)
        self.setWindowTitle(title + " — Task notes")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(700, 480)
        self.body = body
        self.view = PreviewView(self)
        layout = QVBoxLayout(self)
        layout.addWidget(self.view)
        buttons = QHBoxLayout()
        buttons.addStretch()
        self.expand = QPushButton("Expand")
        self.expand.clicked.connect(self._expand)
        buttons.addWidget(self.expand)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        buttons.addWidget(close)
        layout.addLayout(buttons)
        QShortcut(QKeySequence("Esc"), self, activated=self.reject)
        self.view.loadFinished.connect(self._loaded)
        self.view.load(QUrl.fromLocalFile(str(ASSETS / "index.html")))

    def _expand(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()
        self.expand.setText("Restore" if self.isMaximized() else "Expand")

    def _loaded(self, success):
        if success:
            self.view.page().runJavaScript("renderText(output, noteParser, " + json.dumps(self.body) + ")")
        else:
            self.reject()
            self.parent()._error("Task notes", "Unable to load the local preview files.")


class RenderWindow(QDialog):
    """Preview a Markdown snapshot. Ctrl+R updates it from the active source."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("Render — ProjectEdit")
        self.resize(1170, 740)
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint)
        self.filename = None
        self.loaded = False
        self.markdown = ""
        self.view = PreviewView(self)
        self.page = self.view.page()
        self.view.loadFinished.connect(self._loaded)
        self.source = QPlainTextEdit(self)
        self.source.setReadOnly(True)
        self.source.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        self.content = QStackedWidget(self)
        self.content.addWidget(self.view)
        self.content.addWidget(self.source)
        self.label = QLabel()
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setStyleSheet("font-weight: bold; padding: 4px;")
        bar = QHBoxLayout()
        bar.addWidget(self.label, 1)
        self.toggle = QPushButton("Markdown")
        self.toggle.clicked.connect(self.toggle_source)
        bar.addWidget(self.toggle)
        for text, callback in [("Open .md…", self.open_markdown), ("Refresh", self.refresh),
                               ("−", lambda: self.zoom(-1)), ("100%", lambda: self.zoom(0)),
                               ("+", lambda: self.zoom(1))]:
            button = QPushButton(text)
            button.clicked.connect(callback)
            button.setAutoDefault(False)
            bar.addWidget(button)
        layout = QVBoxLayout(self)
        layout.addLayout(bar)
        layout.addWidget(self.content)
        QShortcut(QKeySequence("Ctrl+R"), self, activated=self.refresh)
        self.view.load(QUrl.fromLocalFile(str(ASSETS / "index.html")))

    def _loaded(self, success):
        self.loaded = success
        if success:
            self._render()
        else:
            self.parent()._error("Project Render", "Unable to load the local preview files.")

    def _render(self):
        if self.loaded:
            self.page.runJavaScript("previewMarkdown(" + json.dumps(self.markdown) + ")")

    def show_markdown(self, markdown, filename=None):
        self.filename = filename
        self.markdown = markdown
        self.label.setText(filename.name if filename else "Project preview")
        self.source.setPlainText(markdown)
        self.content.setCurrentIndex(0)
        self.toggle.setText("Markdown")
        self._render()
        self.showNormal() if self.isMinimized() else self.show()
        self.raise_()
        self.activateWindow()

    def open_markdown(self):
        filename, _ = QFileDialog.getOpenFileName(self, "Preview Markdown", "", "Markdown (*.md *.markdown)")
        if filename:
            self.load_markdown(Path(filename))

    def load_markdown(self, path):
        try:
            if path.stat().st_size > 4 * 1024 * 1024:
                raise ValueError("Markdown preview is limited to 4 MiB.")
            text = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError, ValueError) as exc:
            QMessageBox.warning(self, "Open Markdown", str(exc))
            return
        self.show_markdown(text, path)

    def refresh(self):
        if self.filename is not None:
            self.load_markdown(self.filename)
        else:
            self.parent().project_render()

    def toggle_source(self):
        showing_source = self.content.currentIndex() == 1
        self.content.setCurrentIndex(0 if showing_source else 1)
        self.toggle.setText("Markdown" if showing_source else "Preview")

    def zoom(self, step):
        factor = self.view.zoomFactor() + step * 0.1 if step else 1.0
        self.view.setZoomFactor(max(0.4, min(3.0, factor)))
