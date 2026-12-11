"""Theme browsing stays separate from configuration transactions."""
from PySide6.QtCore import QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QLineEdit, QListWidget,
                              QListWidgetItem, QPushButton, QSplitter, QVBoxLayout, QWidget)

from .motion import ScreenPreview
from .themes import CATALOG_URL


class ThemeBrowser(QWidget):
    refresh_requested = Signal()
    community_requested = Signal()
    download_requested = Signal(str)
    palette_requested = Signal(object)
    picker_requested = Signal()

    def __init__(self):
        super().__init__()
        self.themes = []
        self.selected = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        actions = QHBoxLayout()
        self.search = QLineEdit(placeholderText=self.tr("Find a theme…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        actions.addWidget(self.search, 1)
        community = QPushButton(self.tr("Load community themes"))
        community.clicked.connect(self.community_requested)
        actions.addWidget(community)
        refresh = QPushButton(self.tr("Installed"))
        refresh.clicked.connect(self.refresh_requested)
        actions.addWidget(refresh)
        layout.addLayout(actions)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter, 1)
        self.list = QListWidget(accessibleName=self.tr("Desktop themes"))
        self.list.setMinimumWidth(170)
        self.list.currentItemChanged.connect(self.select)
        splitter.addWidget(self.list)
        detail = QWidget()
        detail_layout = QVBoxLayout(detail)
        self.title = QLabel(self.tr("Choose a desktop theme"))
        self.title.setProperty("role", "heading")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        detail_layout.addWidget(self.title)
        self.preview = ScreenPreview(self.tr("Desktop preview"))
        self.preview.setMinimumHeight(190)
        detail_layout.addWidget(self.preview, 1)
        self.note = QLabel(self.tr("Palette previews are illustrative. Downloading adds theme files; it does not change the desktop."))
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        detail_layout.addWidget(self.note)
        self.use_palette = QPushButton(self.tr("Use these colors in OmaDialbox"))
        self.use_palette.clicked.connect(lambda: self.palette_requested.emit(self.selected) if self.selected else None)
        self.use_palette.setEnabled(False)
        detail_layout.addWidget(self.use_palette)
        splitter.addWidget(detail)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([220, 500])
        self.repository = QLineEdit(placeholderText=self.tr("Or paste a GitHub theme repository URL"))
        self.repository.setAccessibleName(self.tr("Theme repository"))
        layout.addWidget(self.repository)
        bottom = QHBoxLayout()
        download = QPushButton(self.tr("Review download…"))
        download.clicked.connect(lambda: self.download_requested.emit(self.repository.text().strip()))
        bottom.addWidget(download)
        picker = QPushButton(self.tr("Open Omarchy theme picker"))
        picker.clicked.connect(self.picker_requested)
        bottom.addWidget(picker)
        catalogue = QPushButton(self.tr("Official catalogue"))
        catalogue.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(CATALOG_URL)))
        bottom.addWidget(catalogue)
        layout.addLayout(bottom)

    def load(self, themes):
        self.themes = themes
        self.list.clear()
        self.selected = None
        for theme in themes:
            item = QListWidgetItem(theme.name + (self.tr(" · Installed") if theme.path else ""))
            item.setData(Qt.ItemDataRole.UserRole, theme)
            if theme.path:
                swatch = QPixmap(30, 18)
                painter = QPainter(swatch)
                painter.fillRect(0, 0, 15, 18, QColor(theme.background))
                painter.fillRect(15, 0, 15, 18, QColor(theme.accent))
                painter.end()
                item.setIcon(QIcon(swatch))
            self.list.addItem(item)
        self.filter(self.search.text())
        if self.list.count():
            self.list.setCurrentRow(0)

    def filter(self, text):
        for row in range(self.list.count()):
            item = self.list.item(row)
            item.setHidden(text.casefold() not in item.text().casefold())

    def select(self, item, previous=None):
        if item is None:
            self.selected = None
            self.use_palette.setEnabled(False)
            return
        theme = item.data(Qt.ItemDataRole.UserRole)
        self.selected = theme
        self.title.setText(theme.name)
        self.repository.setText(theme.source)
        self.use_palette.setEnabled(theme.path is not None)
        self.preview.setVisible(theme.path is not None)
        self.preview.canvas_color = QColor(theme.background)
        self.preview.panel = QColor(theme.background).lighter(120)
        self.preview.ink = QColor(theme.foreground)
        self.preview.show_media(None)
        self.preview.filename = ""
        self.preview.update()
        self.note.setText(self.tr("Installed palette preview. Use its colors in this app, or switch your desktop through Omarchy’s theme picker.")
                          if theme.path else self.tr("Community repository. Download it to inspect its palette; no preview assets have been fetched."))
