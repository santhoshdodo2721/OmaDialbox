import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sqlite3
import subprocess
import tomllib
import re
import signal

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSettings, Qt, QTimer
from PySide6.QtGui import QIcon, QColor, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QGraphicsOpacityEffect, QGridLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QListWidget, QMainWindow, QPushButton,
    QProgressBar, QScrollArea, QSpinBox, QTabWidget, QTextEdit, QVBoxLayout, QWidget,
)

from . import __version__, bar_shortcut
from .cli import describe
from .appearance import AppearancePlan, sddm_preview_asset
from .core import AmbiguousWallpaper, BindingPlan, CATALOG, ConfigError, IdlePlan, MEDIA, POSITIONS, parse
from .greeter import LOCK_PRESETS, PALETTES
from .health import format_report, inspect_health, restart_shell
from .motion import APPEARANCE_PRESETS, AppearancePreview, LayoutView, ScreensaverPreview, ScreenPreview, SlidingPages, WallpaperView, stylesheet, application_palette
from .shell_config import MAX_IDLE_SECONDS, parse_timer
from .shortcut_editor import ShortcutEditor, installed_applications
from .plugin_browser import PluginBrowser
from .theme_browser import ThemeBrowser
from .themes import community_themes, download_theme, installed_themes, repository


def label(text=""):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setWordWrap(True)
    return item


def heading(text, role="heading"):
    item = label(text)
    item.setProperty("role", role)
    return item


class Window(QMainWindow):
    def __init__(self, backend, engine):
        super().__init__()
        self.backend = backend
        self.engine = engine
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.job = None
        self.preferences = QSettings("OmaDialbox", "OmaDialbox")
        self.motion = not self.preferences.value("reduceMotion", False, type=bool)
        self.timer = QTimer(self, interval=50)
        self.timer.timeout.connect(self.finish_job)
        self.setWindowTitle(f"OmaDialbox {__version__}")
        self.resize(1060, 720)
        self.setMinimumSize(710, 525)
        try:
            colors = tomllib.loads((backend.current / "theme/colors.toml").read_text())
            accent = colors.get("accent", "")
        except (OSError, ValueError):
            colors = {}
            accent = ""
        accent = accent if isinstance(accent, str) else ""
        app = QApplication.instance()
        app.setStyle("Fusion")
        self.accent = accent
        theme_background = colors.get("background", "")
        background = QColor(theme_background if isinstance(theme_background, str) else "")
        if not background.isValid():
            background = app.palette().window().color()
        self.desktop_appearance = "light" if background.lightnessF() > 0.5 else "dark"
        self.set_appearance(self.preferences.value("appearance", "desktop"))

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(18, 14, 18, 12)
        layout.setSpacing(12)
        header = QHBoxLayout()
        layout.addLayout(header)
        header.addWidget(heading("OmaDialbox", "title"), 1)
        self.appearance_choice = QComboBox(accessibleName=self.tr("App appearance"))
        self.appearance_choice.setToolTip(self.tr("Change app theme"))
        for key, (title, _, _) in APPEARANCE_PRESETS.items():
            self.appearance_choice.addItem(self.tr(title), key)
        self.appearance_choice.setCurrentIndex(max(0, self.appearance_choice.findData(self.preferences.value("appearance", "desktop"))))
        self.appearance_choice.currentIndexChanged.connect(lambda: self.set_appearance(self.appearance_choice.currentData()))
        self.reduce_motion = QCheckBox(self.tr("Reduce motion"))
        self.reduce_motion.setChecked(not self.motion)
        header.addWidget(self.reduce_motion)
        self.system = label()
        self.system.setProperty("role", "quiet")
        layout.addWidget(self.system)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        body.setSpacing(24)
        sidebar = QWidget(objectName="settingsSidebar")
        sidebar.setFixedWidth(176)
        body.addWidget(sidebar)
        navigation = QVBoxLayout(sidebar)
        navigation.setContentsMargins(10, 10, 10, 10)
        search = QLineEdit(placeholderText=self.tr("Find a setting"))
        search.setClearButtonEnabled(True)
        navigation.addWidget(search)
        self.navigation = QListWidget()
        self.navigation.setObjectName("settingsNavigation")
        self.navigation.addItems([CATALOG[0].label, CATALOG[1].label, self.tr("Default Apps"),
                                  CATALOG[2].label] + [
            self.tr("Bar & dock"), self.tr("Desktop"), self.tr("Themes"), self.tr("Plugins"),
            self.tr("Snapshots"), self.tr("Health"),
        ])
        for index, icon in enumerate(("preferences-desktop-wallpaper", "input-keyboard",
                                      "preferences-desktop-default-applications", "chronometer", "preferences-desktop-panel", "video-display",
                                      "preferences-desktop-theme", "system-software-install",
                                      "document-open-recent", "utilities-system-monitor")):
            self.navigation.item(index).setIcon(QIcon.fromTheme(icon))
        navigation.addWidget(self.navigation, 1)
        search.textChanged.connect(self.filter_settings)
        self.pages = SlidingPages()
        self.pages.motion = self.motion
        body.addWidget(self.pages, 1)
        self.navigation.currentRowChanged.connect(self.pages.navigate)

        wallpaper = self.make_page(self.tr("Wallpaper"))
        self.path = label()
        self.path.setProperty("role", "quiet")
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.image = WallpaperView()
        self.image.motion = self.motion
        wallpaper_controls = QHBoxLayout()
        wallpaper.addLayout(wallpaper_controls)
        self.path.setWordWrap(True)
        wallpaper_controls.addWidget(self.path, 1)
        self.choose = QPushButton(self.tr("Choose wallpaper…"))
        self.choose.setProperty("role", "primary")
        self.choose.clicked.connect(self.choose_wallpaper)
        wallpaper_controls.addWidget(self.choose)
        wallpaper.addWidget(self.image, 1)
        command_bar = QWidget(objectName="commandBar")
        layout.addWidget(command_bar)
        english = QHBoxLayout(command_bar)
        english.setContentsMargins(10, 8, 10, 8)
        self.request = QLineEdit(placeholderText=self.tr("Set my wallpaper to mountains.jpg or lock after five minutes"))
        english.addWidget(self.request, 1)
        self.interpret = QPushButton(self.tr("Review request"))
        english.addWidget(self.interpret)
        self.interpret.clicked.connect(self.interpret_request)
        self.request.returnPressed.connect(self.interpret_request)

        shortcuts = self.make_page(self.tr("Shortcuts"))
        self.shortcuts = ShortcutEditor()
        self.shortcuts.review_requested.connect(self.preview_shortcut)
        self.shortcuts.remove_requested.connect(self.remove_shortcut)
        self.shortcuts.edit_requested.connect(self.edit_shortcut)
        shortcuts.addWidget(self.shortcuts, 1)
        default_apps_index = self.pages.count()
        defaults_page = self.make_page(self.tr("Default Apps"))
        defaults_page.addWidget(label(self.tr("Choose which installed app opens links, folders, or files.")))
        self.default_app_role = QComboBox(accessibleName=self.tr("Default app category"))
        for title, value in (
            ("Web browser", "browser"), ("Email links", "x-scheme-handler/mailto"),
            ("Folders", "inode/directory"), ("PDF documents", "application/pdf"),
            ("Text files", "text/plain"), ("Images", "image/jpeg image/png image/webp image/gif"),
            ("Audio", "audio/mpeg audio/flac audio/ogg"), ("Video", "video/mp4 video/webm video/x-matroska"),
        ):
            self.default_app_role.addItem(self.tr(title), value)
        category_label = heading(self.tr("Category"), "quiet")
        category_label.setBuddy(self.default_app_role)
        defaults_page.addWidget(category_label)
        defaults_page.addWidget(self.default_app_role)
        default_card = QWidget(objectName="defaultAppCard")
        card_layout = QVBoxLayout(default_card)
        card_layout.setContentsMargins(20, 18, 20, 18)
        card_layout.setSpacing(8)
        card_layout.addWidget(heading(self.tr("Current default"), "quiet"))
        self.current_default_app = heading("", "heading")
        card_layout.addWidget(self.current_default_app)
        self.default_app_formats = heading("", "quiet")
        card_layout.addWidget(self.default_app_formats)
        self.default_app_opacity = QGraphicsOpacityEffect(self.current_default_app)
        self.default_app_opacity.setOpacity(1)
        self.current_default_app.setGraphicsEffect(self.default_app_opacity)
        self.default_app_animation = QPropertyAnimation(self.default_app_opacity, b"opacity", self)
        self.default_app_animation.setDuration(180)
        self.default_app_animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        defaults_page.addWidget(default_card)
        self.default_app_role.currentIndexChanged.connect(self.refresh_default_app)
        self.navigation.currentRowChanged.connect(
            lambda row: self.refresh_default_app() if row == default_apps_index else None
        )
        choose_default = QPushButton(self.tr("Change Default App…"))
        choose_default.setProperty("role", "primary")
        choose_default.clicked.connect(self.choose_default_app)
        defaults_page.addWidget(choose_default, alignment=Qt.AlignmentFlag.AlignRight)
        defaults_page.addStretch(1)
        idle_page = self.make_page(self.tr("Idle timers"))
        self.idle = label()
        idle_page.addWidget(self.idle)
        row = QHBoxLayout()
        idle_page.addLayout(row)
        self.timer_key = QComboBox()
        self.timer_key.addItem(self.tr("Auto-lock"), "lock")
        self.timer_key.addItem(self.tr("Screensaver"), "screensaver")
        row.addWidget(self.timer_key)
        self.seconds = QSpinBox(minimum=0, maximum=MAX_IDLE_SECONDS, suffix=self.tr(" seconds"))
        self.seconds.setSpecialValueText(self.tr("Disabled"))
        row.addWidget(self.seconds)
        self.review_timer = QPushButton(self.tr("Review timer"))
        self.review_timer.setProperty("role", "primary")
        self.review_timer.clicked.connect(self.preview_timer)
        row.addWidget(self.review_timer)
        self.idle_values = {}
        self.timer_key.currentIndexChanged.connect(self.select_timer)
        idle_page.addStretch(1)
        self.layout_page = self.pages.count()
        dock = self.make_page(self.tr("Bar & dock"))
        grid = QGridLayout()
        dock.addLayout(grid)
        self.layout_controls = {}
        for index, (section, key, name, choices) in enumerate((
            ("bar", "position", self.tr("Bar position"), POSITIONS),
            ("dock", "position", self.tr("Dock position"), POSITIONS),
            ("dock", "autohide", self.tr("Dock visibility"), (False, True)),
        )):
            selector = QComboBox()
            for choice in choices:
                title = (self.tr("Auto-hide") if choice else self.tr("Always visible")) if isinstance(choice, bool) else choice.capitalize()
                selector.addItem(title, choice)
            caption = label(name)
            caption.setBuddy(selector)
            grid.addWidget(caption, index, 0)
            grid.addWidget(selector, index, 1)
            button = QPushButton(self.tr("Review change"))
            button.clicked.connect(lambda checked=False, s=section, k=key, w=selector:
                                   self.preview_layout(s, k, w.currentData()))
            grid.addWidget(button, index, 2)
            self.layout_controls[section, key] = selector, button
        grid.setColumnStretch(1, 1)
        self.placement = LayoutView(accent if isinstance(accent, str) else "")
        self.placement.motion = self.motion
        dock.addWidget(self.placement, 1)
        for selector, _ in self.layout_controls.values():
            selector.currentIndexChanged.connect(self.update_placement)
        self.layout_note = label(self.tr("Dock settings apply to the dock on floating workspaces."))
        self.layout_note.setProperty("role", "quiet")
        dock.addWidget(self.layout_note)
        desktop = self.make_page(self.tr("Desktop configuration"))
        self.appearance_tabs = QTabWidget()
        desktop.addWidget(self.appearance_tabs, 3)
        login_page = QWidget()
        self.appearance_tabs.addTab(login_page, self.tr("Login screen"))
        login_layout = QVBoxLayout(login_page)
        self.sddm_theme = QComboBox(accessibleName=self.tr("SDDM login theme"))
        login_layout.addWidget(self.sddm_theme)
        self.sddm_preview = ScreenPreview(self.tr("Sign in"))
        login_layout.addWidget(self.sddm_preview, 1)
        self.sddm_caption = label()
        login_layout.addWidget(self.sddm_caption)
        self.login_note = label()
        self.login_note.setProperty("role", "quiet")
        login_layout.addWidget(self.login_note)
        self.sddm_theme.currentTextChanged.connect(self.update_sddm_preview)
        lock_page = QWidget()
        self.appearance_tabs.addTab(lock_page, self.tr("Lock screen"))
        lock_layout = QVBoxLayout(lock_page)
        controls = QHBoxLayout()
        lock_layout.addLayout(controls)
        self.lock_preset = QComboBox(accessibleName=self.tr("Lock screen preset"))
        self.lock_preset.addItem(self.tr("Custom"))
        self.lock_preset.addItems(list(LOCK_PRESETS))
        self.lock_preset.activated.connect(self.choose_lock_preset)
        controls.addWidget(self.lock_preset)
        self.lock_background = QPushButton()
        self.lock_text = QPushButton()
        self.lock_background.setAccessibleName(self.tr("Lock screen background color"))
        self.lock_text.setAccessibleName(self.tr("Lock screen text color"))
        self.lock_background.clicked.connect(lambda: self.pick_lock_color(self.lock_background))
        self.lock_text.clicked.connect(lambda: self.pick_lock_color(self.lock_text))
        controls.addWidget(self.lock_background)
        controls.addWidget(self.lock_text)
        controls.addWidget(label(self.tr("Opacity")))
        self.lock_opacity = QSpinBox(minimum=0, maximum=100, suffix="%")
        self.lock_opacity.setAccessibleName(self.tr("Lock screen background opacity"))
        controls.addWidget(self.lock_opacity)
        self.lock_preview = ScreenPreview(self.tr("Unlock"))
        lock_layout.addWidget(self.lock_preview, 1)
        self.lock_contrast = label()
        self.lock_contrast.setProperty("role", "quiet")
        lock_layout.addWidget(self.lock_contrast)
        lock_layout.addWidget(label(self.tr("Preview over your current wallpaper")))
        self.lock_opacity.valueChanged.connect(self.update_lock_preview)
        customize = QWidget()
        self.appearance_tabs.addTab(customize, self.tr("Customize desktop"))
        customize_layout = QVBoxLayout(customize)
        text_controls = QHBoxLayout()
        customize_layout.addLayout(text_controls)
        text_controls.addWidget(label(self.tr("Shell text size")))
        self.shell_text_size = QSpinBox(minimum=9, maximum=20, suffix=" px")
        self.shell_text_size.setAccessibleName(self.tr("Omarchy shell text size"))
        text_controls.addWidget(self.shell_text_size)
        text_controls.addStretch()
        wallpaper_link = QPushButton(self.tr("Wallpaper"))
        wallpaper_link.clicked.connect(lambda: self.navigation.setCurrentRow(0))
        text_controls.addWidget(wallpaper_link)
        layout_link = QPushButton(self.tr("Bar & dock"))
        layout_link.clicked.connect(lambda: self.navigation.setCurrentRow(self.layout_page))
        text_controls.addWidget(layout_link)
        self.shell_text_preview = ScreenPreview(self.tr("Application launcher"))
        self.shell_text_preview.field_text = self.tr("Search apps and actions")
        customize_layout.addWidget(self.shell_text_preview, 1)
        customize_layout.addWidget(label(self.tr("Text preview for the Omarchy shell, including the launcher and menus.")))
        self.shell_text_size.valueChanged.connect(self.update_shell_text_preview)
        saver = QWidget()
        self.appearance_tabs.addTab(saver, self.tr("Screensaver"))
        saver_layout = QVBoxLayout(saver)
        self.saver_art = QTextEdit(acceptRichText=False, accessibleName=self.tr("Screensaver text art"))
        self.saver_art.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        self.saver_art.setStyleSheet("font-family: monospace")
        name_row = QHBoxLayout()
        saver_layout.addLayout(name_row)
        self.saved_saver_art = ""
        self.saver_name = QLineEdit(placeholderText=self.tr("Enter your name or message"),
                                    accessibleName=self.tr("Screensaver name"), maxLength=128)
        name_row.addWidget(self.saver_name, 1)
        self.saver_style = QComboBox(accessibleName=self.tr("Name design"))
        self.saver_style.addItems([self.tr("Plain"), self.tr("Framed"), self.tr("Banner"), self.tr("Minimal")])
        name_row.addWidget(self.saver_style)
        self.saver_preview = ScreensaverPreview()
        saver_layout.addWidget(self.saver_preview, 1)
        raw_edit = QCheckBox(self.tr("Edit text art directly"))
        saver_layout.addWidget(raw_edit)
        saver_layout.addWidget(self.saver_art)
        self.saver_art.hide()
        raw_edit.toggled.connect(self.saver_art.setVisible)
        self.saver_name.textEdited.connect(self.compose_saver_name)
        self.saver_style.activated.connect(self.compose_saver_name)
        self.saver_art.textChanged.connect(lambda: self.saver_preview.set_art(self.saver_art.toPlainText()))
        self.desktop_motion = QCheckBox(self.tr("Enable desktop animations, blur and shadows"))
        saver_layout.addWidget(self.desktop_motion)
        self.appearance_apply = QPushButton(self.tr("Apply changes"))
        self.appearance_apply.setProperty("role", "primary")
        self.appearance_apply.clicked.connect(self.apply_appearance_selection)
        self.appearance_tabs.currentChanged.connect(self.update_appearance_apply)
        desktop.addWidget(self.appearance_apply, alignment=Qt.AlignmentFlag.AlignRight)
        self.desktop = QTextEdit(readOnly=True)
        desktop.addWidget(self.desktop, 1)
        self.themes_page = self.pages.count()
        themes_page = self.make_page(self.tr("Themes"))
        self.theme_browser = ThemeBrowser()
        themes_page.addWidget(self.theme_browser, 1)
        self.theme_browser.refresh_requested.connect(self.load_installed_themes)
        self.theme_browser.community_requested.connect(lambda: self.submit(
            community_themes, self.show_theme_collection, self.tr("Loading the official theme catalogue…")))
        self.theme_browser.download_requested.connect(self.review_theme_download)
        self.theme_browser.palette_requested.connect(self.use_theme_palette)
        self.theme_browser.picker_requested.connect(self.open_theme_picker)
        self.pages.currentChanged.connect(lambda index: self.load_installed_themes() if index == self.themes_page else None)

        self.plugins_page = self.pages.count()
        plugins_page = self.make_page(self.tr("Plugins"))
        self.plugin_browser = PluginBrowser(self.backend.home, self.submit_plugin_job)
        plugins_page.addWidget(self.plugin_browser, 1)
        self.pages.currentChanged.connect(self.check_plugins_on_open)

        snapshots = self.make_page(self.tr("Snapshots"))
        self.history = QComboBox()
        snapshots.addWidget(self.history)
        self.snapshot_info = label()
        snapshots.addWidget(self.snapshot_info)
        snapshot_actions = QHBoxLayout()
        snapshots.addLayout(snapshot_actions)
        self.restore = QPushButton(self.tr("Review restore"))
        self.restore.clicked.connect(self.restore_snapshot)
        snapshot_actions.addWidget(self.restore)
        self.delete = QPushButton(self.tr("Review deletion…"))
        self.delete.clicked.connect(self.review_delete)
        snapshot_actions.addWidget(self.delete)
        self.save = QPushButton(self.tr("Save named snapshot…"))
        self.save.clicked.connect(self.save_snapshot)
        snapshot_actions.addStretch(1)
        snapshot_actions.addWidget(self.save)
        snapshots.addStretch(1)
        self.history.currentIndexChanged.connect(self.select_snapshot)
        self.snapshot_rows = {}
        health = self.make_page(self.tr("Desktop health"))
        self.health_page = self.pages.count() - 1
        self.health_report = QTextEdit(readOnly=True)
        self.health_report.setAccessibleName(self.tr("Desktop health report"))
        health.addWidget(self.health_report, 1)
        health_actions = QHBoxLayout()
        health.addLayout(health_actions)
        check = QPushButton(self.tr("Run checks"))
        check.clicked.connect(self.check_health)
        health_actions.addWidget(check)
        self.health_copy = QPushButton(self.tr("Copy report"))
        self.health_copy.setEnabled(False)
        self.health_copy.clicked.connect(self.copy_health)
        health_actions.addWidget(self.health_copy)
        health_actions.addStretch(1)
        self.health_restart = QPushButton(self.tr("Review shell restart…"))
        self.health_restart.setEnabled(False)
        self.health_restart.clicked.connect(self.review_shell_restart)
        health_actions.addWidget(self.health_restart)
        self.pages.currentChanged.connect(self.check_health_on_open)

        footer = QHBoxLayout()
        layout.addLayout(footer)
        self.status = label()
        self.status.setProperty("role", "status")
        footer.addWidget(self.status, 1)
        self.undo = QPushButton(self.tr("Undo last change…"))
        self.undo.clicked.connect(self.undo_change)
        self.undo.setEnabled(False)
        footer.addWidget(self.undo)
        refresh = QPushButton(self.tr("Refresh"))
        refresh.clicked.connect(self.refresh)
        self.bar_shortcut_button = QPushButton("⚙")
        self.bar_shortcut_button.setObjectName("barShortcutButton")
        self.bar_shortcut_button.setAccessibleName(self.tr("Bar shortcut settings"))
        self.bar_shortcut_button.setToolTip(self.tr("Bar shortcut settings"))
        self.bar_shortcut_button.setFixedSize(28, 28)
        self.bar_shortcut_button.setEnabled(False)
        self.bar_shortcut_button.clicked.connect(self.choose_bar_shortcut)
        footer.addWidget(refresh)
        footer.addWidget(self.appearance_choice, alignment=Qt.AlignmentFlag.AlignBottom)
        footer.addWidget(self.bar_shortcut_button, alignment=Qt.AlignmentFlag.AlignBottom)
        version_row = QHBoxLayout()
        version_row.addStretch()
        self.version_label = label(f"OmaDialbox {__version__}")
        self.version_label.setProperty("role", "quiet")
        self.version_label.setAccessibleName(self.tr("Application version") + f" {__version__}")
        self.version_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        version_row.addWidget(self.version_label)
        layout.addLayout(version_row)
        self.progress = QProgressBar(minimum=0, maximum=0, textVisible=False)
        self.progress.setAccessibleName(self.tr("Working"))
        self.progress.setFixedHeight(3)
        layout.addWidget(self.progress)
        self.progress.hide()
        self.reduce_motion.toggled.connect(self.set_motion)
        self.undo_id = None
        self.navigation.setCurrentRow(0)
        QShortcut(QKeySequence("Ctrl+Z"), self).activated.connect(self.undo_change)
        QShortcut(QKeySequence("Ctrl+Q"), self).activated.connect(self.close)
        self.submit(self.startup, self.render, self.tr("Reading desktop configuration…"))

    def set_appearance(self, mode):
        mode = mode if mode in APPEARANCE_PRESETS else "desktop"
        _, effective, accent = APPEARANCE_PRESETS[mode]
        if mode == "imported":
            effective = "light" if self.preferences.value("importedMode", "dark") == "light" else "dark"
            accent = self.preferences.value("importedAccent", self.accent)
            accent = accent if isinstance(accent, str) else self.accent
        effective = self.desktop_appearance if effective == "desktop" else effective
        accent = self.accent if accent is None else accent
        if getattr(self, "theme_cover", None) is not None:
            self.theme_cover.hide()
            self.theme_cover.deleteLater()
            self.theme_cover = None
        outgoing = self.grab() if self.isVisible() and self.motion else None
        app = QApplication.instance()
        app.setPalette(application_palette(accent, effective))
        app.setStyleSheet(stylesheet(accent, effective))
        self.preferences.setValue("appearance", mode)
        if outgoing is not None:
            self.theme_cover = QLabel(self)
            self.theme_cover.setPixmap(outgoing)
            self.theme_cover.resize(self.size())
            self.theme_cover.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            effect = QGraphicsOpacityEffect(self.theme_cover)
            self.theme_cover.setGraphicsEffect(effect)
            animation = QPropertyAnimation(effect, b"opacity", self.theme_cover)
            animation.setDuration(180)
            animation.setStartValue(1.0)
            animation.setEndValue(0.0)
            animation.setEasingCurve(QEasingCurve.Type.OutCubic)
            cover = self.theme_cover
            animation.finished.connect(cover.hide)
            self.theme_animation = animation
            cover.show()
            animation.start()

    def load_installed_themes(self):
        self.submit(lambda: installed_themes(self.backend), self.show_theme_collection,
                    self.tr("Reading installed themes…"))

    def show_theme_collection(self, themes):
        self.theme_browser.load(themes)
        self.status.setText(self.tr("%1 themes available. Downloads happen only when requested.").replace("%1", str(len(themes))))

    def review_theme_download(self, url):
        try:
            url, slug = repository(url)
        except ValueError as error:
            self.status.setText(str(error))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("Download desktop theme"))
        layout = QVBoxLayout(dialog)
        layout.addWidget(label(self.tr("Download theme files from:") + "\n" + url))
        layout.addWidget(label(self.tr("Destination:") + "\n" + str(self.backend.config / "omarchy/themes" / slug)))
        layout.addWidget(label(self.tr("This adds a new theme without applying it. Existing theme directories are preserved. Internet is required; repository content is not executed.")))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        install = buttons.addButton(self.tr("Download theme"), QDialogButtonBox.ButtonRole.AcceptRole)
        install.setProperty("role", "primary")
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            def downloaded(theme):
                self.status.setText(self.tr("Theme downloaded. Use its palette here or open Omarchy’s theme picker."))
                self.load_installed_themes()
            self.submit(lambda: download_theme(self.backend, url), downloaded,
                        self.tr("Downloading theme assets…"))

    def use_theme_palette(self, theme):
        self.preferences.setValue("importedMode", "light" if QColor(theme.background).lightnessF() > 0.5 else "dark")
        self.preferences.setValue("importedAccent", theme.accent)
        if self.appearance_choice.currentData() == "imported":
            self.set_appearance("imported")
        else:
            self.appearance_choice.setCurrentIndex(self.appearance_choice.findData("imported"))
        self.status.setText(self.tr("Palette applied to OmaDialbox. Desktop settings are unchanged."))

    def open_theme_picker(self):
        from .core import command
        self.submit(lambda: command("omarchy", "menu", "summon", "appearance.theme"),
                    lambda result: self.status.setText(self.tr("Choose a desktop theme in Omarchy’s picker. Desktop theme switches are managed by Omarchy, outside this app’s snapshots.")),
                    self.tr("Opening Omarchy theme picker…"))

    def set_motion(self, reduced):
        self.motion = not reduced
        self.pages.motion = self.image.motion = self.motion
        self.placement.motion = self.motion
        self.theme_browser.preview.motion = self.motion
        self.preferences.setValue("reduceMotion", reduced)
        if reduced:
            if getattr(self, "theme_animation", None) is not None:
                self.theme_animation.stop()
            if getattr(self, "theme_cover", None) is not None:
                self.theme_cover.hide()
            self.pages.clear_transition()
            self.image.animation.stop()
            self.image.update_opacity(1.0)
            self.placement.animation.stop()
            self.placement.set_progress(1.0)
        self.progress.setVisible(self.motion and self.job is not None)

    def make_page(self, title):
        page = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.pages.addWidget(scroll)
        contents = QVBoxLayout(page)
        contents.setContentsMargins(16, 0, 0, 0)
        contents.addWidget(heading(title))
        return contents

    def read_only_page(self, title):
        contents = self.make_page(title)
        value = QTextEdit(readOnly=True)
        contents.addWidget(value, 1)
        return value

    def filter_settings(self, query):
        query = query.casefold().strip()
        visible = []
        for index in range(self.navigation.count()):
            item = self.navigation.item(index)
            terms = (item.text(),)
            if index < len(CATALOG):
                terms += CATALOG[index].aliases + (CATALOG[index].id,)
            elif item.text() == self.tr("Bar & dock"):
                terms += ("position", "autohide", "visibility")
            elif item.text() == self.tr("Health"):
                terms += ("diagnostics", "errors", "troubleshoot", "restart", "inhibitor")
            elif item.text() == self.tr("Plugins"):
                terms += ("widgets", "extensions", "uninstall", "rescan", "marketplace")
            elif item.text() == self.tr("Desktop"):
                terms += ("sddm", "greetd", "lock screen", "login", "appearance", "greeter")
            matches = any(query in term.casefold() for term in terms)
            item.setHidden(not matches)
            if matches:
                visible.append(index)
        if visible and self.navigation.currentRow() not in visible:
            motion = self.pages.motion
            self.pages.motion = False
            self.navigation.setCurrentRow(visible[0])
            self.pages.motion = motion

    def startup(self):
        problem = ""
        try:
            self.engine.initialize()
        except (ConfigError, OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
            problem = str(exc)
        return (*self.load(), problem)

    def load(self):
        return self.backend.inspect(), self.engine.snapshots()

    def refresh(self):
        if self.pages.currentIndex() == self.plugins_page:
            self.plugin_browser.refresh()
            return
        if self.pages.currentIndex() == self.health_page:
            self.check_health()
            return
        self.submit(self.load, self.render, self.tr("Reading desktop configuration…"))

    def check_plugins_on_open(self, index):
        if index != self.plugins_page:
            return
        if self.job is None:
            self.plugin_browser.refresh()
        else:
            QTimer.singleShot(200, lambda: self.check_plugins_on_open(self.pages.currentIndex()))

    def submit_plugin_job(self, work, receive, message):
        def complete(*result):
            receive(*result)
            self.status.clear()

        self.submit(work, complete, message)

    def check_health_on_open(self, index):
        if index == self.health_page:
            self.check_health()

    def check_health(self):
        self.submit(lambda: inspect_health(self.backend, self.engine), self.render_health,
                    self.tr("Checking the desktop…"))

    def render_health(self, checks, can_restart, message=""):
        self.health_report.setPlainText(format_report(self.backend, checks))
        self.health_copy.setEnabled(True)
        self.health_restart.setEnabled(can_restart)
        self.status.setText(message or self.tr("Health checks complete."))

    def copy_health(self):
        QApplication.clipboard().setText(self.health_report.toPlainText())
        self.status.setText(self.tr("Health report copied."))

    def review_shell_restart(self):
        dialog = QDialog(self)
        title = self.tr("Restart the Omarchy shell?")
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        layout.addWidget(heading(title))
        layout.addWidget(label(self.tr("The bar, notifications and wallpaper may disappear briefly. "
                                       "OmaDialbox will check that the shell answers again.")))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton(self.tr("Restart shell"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(480, 195)
        if self.animate_dialog(dialog) == QDialog.DialogCode.Accepted:
            self.submit(self.restart_and_check, self.render_health, self.tr("Restarting the Omarchy shell…"))

    def restart_and_check(self):
        restart_shell(self.backend)
        return (*inspect_health(self.backend, self.engine), self.tr("The shell restarted and answered."))

    def render(self, info, snapshots, message=""):
        self.system.setText(self.tr("Omarchy %1 · %2 · Hyprland %3 · %4").replace(
            "%1", info["omarchy"]).replace("%2", info["architecture"]).replace(
            "%3", info["config_format"] or self.tr("config unavailable")).replace(
            "%4", self.tr("Shell connected") if info["shell_running"] else self.tr("Shell unavailable")))
        wallpaper_path = info["wallpaper"]
        self.path.setText(self.tr("Current wallpaper") if wallpaper_path else self.tr("No wallpaper selected"))
        self.path.setToolTip(wallpaper_path or "")
        self.image.show_media(info["wallpaper"])
        self.shortcuts.load(info["shortcuts"], info["managed_shortcuts"], info["shortcuts_writable"],
                            info["shortcut_commands"])
        idle = info["idle"] or {}
        self.idle_values = idle
        self.select_timer()
        timers = "\n".join(f"{name.capitalize()}   {value} seconds" for name, value in idle.items())
        state = self.tr("Stay Awake is active") if info["stay_awake"] else ""
        self.idle.setText("\n".join(filter(None, (timers, info["idle_source"], state, info["idle_error"]))))
        desktop = [
            self.tr("Omarchy source") + "\n" + info["omarchy_source"],
            self.tr("Login manager") + "\n" + (info["login_manager"] or self.tr("Unavailable")),
        ]
        monitors = info["monitors"]
        screens = [
            f"{monitor['name']}   {monitor['width']}×{monitor['height']}   "
            f"{monitor['refreshRate']:.0f} Hz   {monitor['scale']}×"
            for monitor in monitors
        ] if isinstance(monitors, list) else []
        desktop.append(self.tr("Monitors") + "\n" + ("\n".join(screens) or self.tr("Hyprland is unreachable.")))
        self.desktop.setPlainText("\n\n".join(desktop))
        self.render_appearance(info)
        for (section, key), (selector, button) in self.layout_controls.items():
            values = info[section] if isinstance(info[section], dict) else {}
            default = False if key == "autohide" else "top" if section == "bar" else "bottom"
            index = selector.findData(values.get(key, default))
            selector.setCurrentIndex(index if index >= 0 else 0)
            selector.setEnabled(info["layout_writable"][section])
            button.setEnabled(selector.isEnabled())
        layout_ready = any(info["layout_writable"].values())
        selected_snapshot = self.history.currentData()
        self.snapshot_rows = {row[0]: row for row in snapshots}
        if self.undo_id not in self.snapshot_rows:
            self.undo_id = None
        self.history.clear()
        for ident, name, created, version, theme in snapshots:
            self.history.addItem(f"#{ident}  {name}", ident)
        if selected_snapshot in self.snapshot_rows:
            self.history.setCurrentIndex(self.history.findData(selected_snapshot))
        self.select_snapshot()
        supported = info["wallpaper_writable"]
        self.choose.setEnabled(supported)
        self.choose.setToolTip("" if supported else self.tr("A supported Omarchy version and current wallpaper are required."))
        self.request.setEnabled(supported or info["idle_writable"] or layout_ready)
        self.interpret.setEnabled(self.request.isEnabled())
        self.review_timer.setEnabled(info["idle_writable"])
        self.review_timer.setToolTip("" if info["idle_writable"] else self.tr("A valid user shell.json and idle service are required."))
        self.timer_key.setEnabled(info["idle_writable"])
        self.seconds.setEnabled(info["idle_writable"])
        self.save.setEnabled(supported)
        self.undo.setEnabled(self.backend.supported_version() and self.undo_id is not None)
        if message:
            self.status.setText(message)
        elif not self.backend.supported_version():
            self.status.setText(self.tr("Editing requires Omarchy 4.x on x86-64 and the relevant desktop service."))
        elif not info["shell_running"]:
            self.status.setText(self.tr("Shell offline. Saved changes take effect at its next start."))
        else:
            self.status.clear()

        bar_ready = (self.backend.supported_version() and info["shell_running"]
                     and (self.backend.defaults / "bin/omarchy-plugin-enable").is_file())
        self.bar_shortcut_button.setEnabled(bar_ready)
        if not self.preferences.value("firstLaunchComplete", False, type=bool):
            QTimer.singleShot(0, self.first_launch_setup)

    def first_launch_setup(self):
        if self.preferences.value("firstLaunchComplete", False, type=bool):
            return
        if self.job is not None:
            QTimer.singleShot(200, self.first_launch_setup)
            return

        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("Set up OmaDialbox"))
        dialog.setMinimumWidth(560)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(heading(self.tr("Set up OmaDialbox")))
        body = QHBoxLayout()
        body.setSpacing(20)
        layout.addLayout(body)
        controls = QVBoxLayout()
        body.addLayout(controls, 1)
        preview = AppearancePreview(self.motion, dialog)
        body.addWidget(preview, 2)
        themes = QComboBox()
        themes.setAccessibleName(self.tr("App theme"))
        themes.addItem(self.tr("Choose an app theme…"))
        for key, (title, _, _) in APPEARANCE_PRESETS.items():
            if key != "imported":
                themes.addItem(self.tr(title), key)
        controls.addWidget(label(self.tr("App theme")))
        controls.addWidget(themes)

        placement = QComboBox()
        placement.setAccessibleName(self.tr("Bar shortcut placement"))
        placement.addItem(self.tr("Choose a bar shortcut…"))
        bar_ready = self.bar_shortcut_button.isEnabled()
        if bar_ready:
            for caption, position in ((self.tr("Left edge"), "left"), (self.tr("Center"), "center"),
                                      (self.tr("Right edge"), "right")):
                placement.addItem(caption, position)
        placement.addItem(self.tr("No shortcut"), "none")
        controls.addSpacing(8)
        controls.addWidget(label(self.tr("Bar shortcut")))
        controls.addWidget(placement)
        if not bar_ready:
            controls.addWidget(label(self.tr("The Omarchy bar is unavailable. You can add a shortcut later when it reconnects.")))
        controls.addStretch(1)

        actions = QDialogButtonBox()
        finish = actions.addButton(self.tr("Finish setup"), QDialogButtonBox.ButtonRole.AcceptRole)
        quit_button = actions.addButton(self.tr("Quit"), QDialogButtonBox.ButtonRole.RejectRole)
        finish.setProperty("role", "primary")
        finish.setEnabled(False)
        finish.clicked.connect(dialog.accept)
        quit_button.clicked.connect(dialog.reject)
        layout.addWidget(actions)

        def update_finish():
            finish.setEnabled(themes.currentIndex() > 0 and placement.currentIndex() > 0)

        def update_preview():
            _, mode, accent = APPEARANCE_PRESETS[themes.currentData() or "desktop"]
            preview.show_theme(self.accent if accent is None else accent,
                               self.desktop_appearance if mode == "desktop" else mode)
            update_finish()

        themes.currentIndexChanged.connect(update_preview)
        placement.currentIndexChanged.connect(update_finish)
        update_preview()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            self.close()
            return

        mode, position = themes.currentData(), placement.currentData()

        def complete(error=""):
            if error:
                problem = QDialog(self)
                problem.setWindowTitle(self.tr("Bar shortcut could not be saved"))
                contents = QVBoxLayout(problem)
                contents.addWidget(label(error))
                retry = QPushButton(self.tr("Back to setup"))
                retry.clicked.connect(problem.accept)
                contents.addWidget(retry)
                problem.exec()
                QTimer.singleShot(0, self.first_launch_setup)
                return
            self.appearance_choice.setCurrentIndex(self.appearance_choice.findData(mode))
            self.preferences.setValue("barShortcut", position)
            self.preferences.setValue("firstLaunchComplete", True)
            self.preferences.sync()
            self.status.clear()

        if not bar_ready:
            complete()
            return

        def apply_placement():
            try:
                bar_shortcut.configure(self.backend, position)
            except (ConfigError, OSError, subprocess.TimeoutExpired) as exc:
                return str(exc)
            return ""

        self.submit(apply_placement, complete, self.tr("Saving first-launch preferences…"))

    def choose_bar_shortcut(self):
        if self.job is not None:
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(self.tr("Bar shortcut"))
        dialog.setMinimumWidth(520)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        title = heading(self.tr("Bar shortcut"))
        title.setStyleSheet("font-size: 22px; font-weight: 650")
        layout.addWidget(title)
        description = label(self.tr("Choose where to place the OmaDialbox gear on your bar."))
        description.setProperty("role", "quiet")
        layout.addWidget(description)

        positions = QButtonGroup(dialog)
        strip = QWidget()
        strip.setStyleSheet("""
            QWidget#barPlacementStrip { background: #1c1b18; border: 1px solid #464238; }
            QPushButton { background: transparent; border: 1px solid transparent; padding: 7px; }
            QPushButton:hover, QPushButton:focus { border-color: #827a66; }
            QPushButton:checked { background: #474131; border-color: #b4a689; color: #fff5db; }
        """)
        strip.setObjectName("barPlacementStrip")
        slots = QHBoxLayout(strip)
        slots.setContentsMargins(6, 6, 6, 6)
        labels = (self.tr("Left edge"), self.tr("Center"), self.tr("Right edge"), self.tr("No shortcut"))
        values = ("left", "center", "right", "none")
        for index, caption in enumerate(labels):
            button = QPushButton(caption, checkable=True)
            positions.addButton(button, index)
            slots.addWidget(button, 1)
        layout.addWidget(strip)

        saved_position = self.preferences.value("barShortcut", "none")
        positions.button(values.index(saved_position) if saved_position in values else 3).setChecked(True)

        def update_positions():
            for index, caption in enumerate(labels):
                button = positions.button(index)
                button.setText(f"⚙  {caption}" if index < 3 and button.isChecked() else caption)
        positions.idToggled.connect(update_positions)
        update_positions()

        actions = QHBoxLayout()
        actions.addStretch()
        cancel = QPushButton(self.tr("Cancel"))
        cancel.clicked.connect(dialog.reject)
        save = QPushButton(self.tr("Save placement"))
        save.setProperty("role", "primary")
        save.setDefault(True)
        save.clicked.connect(dialog.accept)
        actions.addWidget(cancel)
        actions.addWidget(save)
        layout.addLayout(actions)
        position = values[positions.checkedId()] if dialog.exec() == QDialog.DialogCode.Accepted else None
        if position is not None:
            def saved(_result):
                self.preferences.setValue("barShortcut", position)
                self.status.setText(self.tr("Bar shortcut preference saved."))
            self.submit(lambda: bar_shortcut.configure(self.backend, position), saved,
                        self.tr("Updating the Omarchy bar…"))

    def submit(self, work, received, message):
        if self.job is not None:
            return
        self.status.setText(message)
        self.progress.setVisible(self.motion)
        self.job = (self.pool.submit(work), received)
        self.timer.start()

    def finish_job(self):
        future, received = self.job
        if not future.done():
            return
        self.timer.stop()
        self.progress.hide()
        self.job = None
        try:
            result = future.result()
        except AmbiguousWallpaper as exc:
            choices = [str(path) for path in exc.matches]
            choice, ok = QInputDialog.getItem(self, self.tr("Choose wallpaper"),
                                               self.tr("Matching files"), choices, editable=False)
            if ok:
                self.preview_wallpaper(Path(choice))
        except Exception as exc:
            self.status.setText(str(exc))
            if self.pages.currentIndex() == 1:
                self.shortcuts.note.setText(str(exc))
        else:
            received(*result if isinstance(result, tuple) else (result,))

    def choose_wallpaper(self):
        filters = "Wallpaper (" + " ".join("*" + ext for ext in sorted(MEDIA)) + ")"
        file, _ = QFileDialog.getOpenFileName(self, self.tr("Choose wallpaper"),
                                             str(self.backend.home / "Pictures"), filters,
                                             options=QFileDialog.Option.DontUseNativeDialog)
        if file:
            self.preview_wallpaper(Path(file))

    def preview_wallpaper(self, path):
        self.submit(lambda: self.engine.preview(path), self.review, self.tr("Checking wallpaper…"))

    def interpret_request(self):
        request = self.request.text()

        def preview():
            timer = parse_timer(request)
            if timer is not None:
                return self.engine.preview_idle(*timer)
            position = re.fullmatch(r"(?:move|set) (?:the )?(bar|dock)(?: position)? to (?:the )?(top|bottom|left|right)",
                                    request.strip().lower())
            if position:
                return self.engine.preview_layout(position[1], "position", position[2])
            autohide = re.fullmatch(r"(?:turn |set )?(?:the )?dock auto[- ]?hide (on|off)", request.strip().lower())
            if autohide:
                return self.engine.preview_layout("dock", "autohide", autohide[1] == "on")
            return self.engine.preview(parse(request, self.backend.folders()))

        self.submit(preview, self.review, self.tr("Checking your request…"))

    def select_timer(self):
        self.seconds.setValue(self.idle_values.get(self.timer_key.currentData(), 0))

    def preview_timer(self):
        key, seconds = self.timer_key.currentData(), self.seconds.value()
        self.submit(lambda: self.engine.preview_idle(key, seconds), self.review,
                    self.tr("Checking idle settings…"))

    def preview_layout(self, section, key, value):
        self.submit(lambda: self.engine.preview_layout(section, key, value), self.review,
                    self.tr("Checking layout…"))

    def refresh_default_app(self):
        from .core import attempt

        role = self.default_app_role.currentData()
        apps = {entry.rsplit(" (", 1)[-1].removesuffix(")"): entry.rsplit(" (", 1)[0]
                for entry in installed_applications()}
        by_app = {}
        if role == "browser":
            current = attempt("env", "-u", "BROWSER", "XDG_CURRENT_DESKTOP=",
                              "xdg-settings", "get", "default-web-browser")
            by_app[apps.get(current, current) or self.tr("No default found")] = []
        else:
            formats = {"audio/mpeg": "MP3", "audio/flac": "FLAC", "audio/ogg": "OGG",
                       "video/mp4": "MP4", "video/webm": "WebM", "video/x-matroska": "MKV",
                       "image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WebP", "image/gif": "GIF"}
            for mime_type in role.split():
                current = attempt("xdg-mime", "query", "default", mime_type)
                name = apps.get(current, current) or self.tr("No default found")
                by_app.setdefault(name, [])
                if mime_type in formats:
                    by_app[name].append(formats[mime_type])
        if len(by_app) == 1:
            name, formats = next(iter(by_app.items()))
            details = ", ".join(formats)
        else:
            name = self.tr("Varies by file type")
            details = "\n".join(f'{", ".join(formats)} — {app}' for app, formats in by_app.items())
        self.current_default_app.setText(name)
        self.default_app_formats.setText(details)
        self.default_app_formats.setVisible(bool(details))
        self.default_app_animation.stop()
        if self.motion:
            self.default_app_animation.setStartValue(0.35)
            self.default_app_animation.setEndValue(1.0)
            self.default_app_animation.start()
        else:
            self.default_app_opacity.setOpacity(1.0)

    def choose_default_app(self):
        from .core import command

        role = self.default_app_role.currentData()
        mime_types = ("x-scheme-handler/http", "x-scheme-handler/https") if role == "browser" else role.split()
        apps = installed_applications(mime_types)
        if not apps:
            self.status.setText(self.tr("No installed apps are registered for this category."))
            return
        choice, accepted = QInputDialog.getItem(
            self, self.tr("Choose Default App"), self.default_app_role.currentText(),
            list(apps), editable=False,
        )
        if not accepted or choice not in apps:
            return
        desktop_id = choice.rsplit(" (", 1)[-1].removesuffix(")")

        def apply_default():
            config_home = Path(os.environ.get("XDG_CONFIG_HOME") or self.backend.home / ".config")
            config_home.mkdir(parents=True, exist_ok=True)
            if role == "browser":
                settings = ("env", "-u", "BROWSER", "XDG_CURRENT_DESKTOP=", "xdg-settings")
                command(*settings, "set", "default-web-browser", desktop_id)
                if command(*settings, "get", "default-web-browser") != desktop_id:
                    raise ConfigError(self.tr("Could not verify the default browser."))
            else:
                for mime_type in role.split():
                    command("xdg-mime", "default", desktop_id, mime_type)
                    if command("xdg-mime", "query", "default", mime_type) != desktop_id:
                        raise ConfigError(f"Could not verify the default for {mime_type}.")

        def saved(_):
            self.refresh_default_app()
            self.status.setText(self.tr("Default app saved."))

        self.submit(apply_default, saved,
                    self.tr("Setting default app…"))

    def preview_shortcut(self, combo, description, command, keycode):
        self.submit(lambda: self.engine.preview_binding(combo, description, command, keycode),
                    self.review, self.tr("Checking for shortcut conflicts…"))

    def remove_shortcut(self, combo):
        self.submit(lambda: self.engine.preview_binding(combo), self.review,
                    self.tr("Checking the shortcut override…"))

    def edit_shortcut(self, old, new, name, command, keycode, source):
        self.submit(lambda: self.engine.preview_binding(new, name, command, keycode,
                                                        move_from=old, expected_source=source),
                    self.review, self.tr("Checking the old and new shortcuts…"))

    def render_appearance(self, info):
        self.sddm_theme.clear()
        for theme in info["sddm_themes"]:
            if theme not in PALETTES:
                self.sddm_theme.addItem(theme, theme)
        if info["sddm_writable"]:
            for theme, (name, *_) in PALETTES.items():
                self.sddm_theme.addItem(name + " · OmaDialbox", theme)
        selected = (info["sddm_theme"] or "").rstrip("/")
        index = self.sddm_theme.findData(selected)
        self.sddm_theme.setCurrentIndex(index)
        self.sddm_theme.setEnabled(info["sddm_writable"] and self.sddm_theme.count() > 0)
        self.update_sddm_preview(self.sddm_theme.currentText())
        if info["login_manager"] == "sddm":
            if self.sddm_theme.isEnabled():
                login_note = self.tr("Bundled themes install on Apply. The selection takes effect the next time the greeter starts.")
            else:
                login_note = self.tr("SDDM theme editing requires the standard theme directory and polkit.")
        else:
            login_note = self.tr("The SDDM theme selector is only available on desktops that use SDDM.")
        self.login_note.setText(info["appearance_error"] or login_note)
        self.saved_saver_art = info["screensaver_text"]
        self.saver_name.clear()
        self.saver_name.setEnabled(info["screensaver_writable"])
        self.saver_style.setEnabled(info["screensaver_writable"])
        self.saver_art.setPlainText(self.saved_saver_art)
        self.saver_art.setEnabled(info["screensaver_writable"])
        self.desktop_motion.setEnabled(info["animations_enabled"] is not None)
        self.desktop_motion.setChecked(bool(info["animations_enabled"]))
        style = info["lock_style"]
        for button, name, default in ((self.lock_background, "background", "#202428"),
                                      (self.lock_text, "text", "#f2f5f7")):
            value = QColor(str(style.get(name, default)))
            self.set_lock_color(button, value.name() if value.isValid() else default)
        opacity = style.get("background-alpha", 0.8)
        self.lock_preset.setCurrentIndex(0)
        self.lock_opacity.setValue(round(opacity * 100) if isinstance(opacity, (int, float)) else 80)
        for widget in (self.lock_preset, self.lock_background, self.lock_text, self.lock_opacity):
            widget.setEnabled(info["lock_writable"])
        self.lock_preview.motion = self.motion
        self.lock_preview.show_media(info["wallpaper"])
        self.shell_text_size.setValue(info["shell_text_size"])
        self.shell_text_size.setEnabled(info["lock_writable"])
        self.shell_text_preview.motion = self.motion
        self.shell_text_preview.show_media(info["wallpaper"])
        self.update_shell_text_preview(self.shell_text_size.value())
        self.update_lock_preview()
        self.update_appearance_apply()

    def choose_lock_preset(self):
        preset = LOCK_PRESETS.get(self.lock_preset.currentText())
        if preset:
            background, text, opacity = preset
            self.set_lock_color(self.lock_background, background)
            self.set_lock_color(self.lock_text, text)
            self.lock_opacity.setValue(opacity)
            self.update_lock_preview()

    def pick_lock_color(self, button):
        selected = QColorDialog.getColor(QColor(button.property("selectedColor")), self, button.accessibleName(),
                                        options=QColorDialog.ColorDialogOption.DontUseNativeDialog)
        if selected.isValid():
            self.set_lock_color(button, selected.name())
            self.update_lock_preview()

    def set_lock_color(self, button, color):
        button.setProperty("selectedColor", color)
        name = self.tr("Background") if button is self.lock_background else self.tr("Text")
        button.setText(f"{name}  {color}")

    def update_lock_preview(self):
        background = QColor(self.lock_background.property("selectedColor") or "")
        foreground = QColor(self.lock_text.property("selectedColor") or "")
        if background.isValid() and foreground.isValid():
            background.setAlphaF(self.lock_opacity.value() / 100)
            self.lock_preview.panel = background
            self.lock_preview.ink = foreground
            self.lock_preview.update()
            from .motion import contrast_ratio
            ratio = contrast_ratio(background, foreground)
            self.lock_contrast.setText(self.tr("Text contrast: %1:1 — %2. Transparency also depends on the wallpaper.").replace(
                "%1", f"{ratio:.1f}").replace("%2", self.tr("Good") if ratio >= 4.5 else self.tr("Choose more distinct colors")))

    def update_sddm_preview(self, theme):
        theme = self.sddm_theme.currentData() or ""
        palette = PALETTES.get(theme)
        if palette:
            _, background, panel, ink, _ = palette
            self.sddm_preview.show_media(None)
            self.sddm_preview.canvas_color = QColor(background)
            self.sddm_preview.panel = QColor(panel)
            self.sddm_preview.ink = QColor(ink)
            self.sddm_preview.filename = ""
            self.sddm_preview.draw_panel = True
            self.sddm_preview.update()
            self.sddm_caption.setText(self.tr("Bundled theme preview"))
            self.update_appearance_apply()
            return
        self.sddm_preview.canvas_color = QColor("#101718")
        self.sddm_preview.panel = QColor("#243032")
        self.sddm_preview.ink = QColor("#f2f5f7")
        path, screenshot = sddm_preview_asset(self.backend.sddm_themes, theme)
        self.sddm_preview.motion = self.motion
        self.sddm_preview.draw_panel = path is not None and not screenshot
        self.sddm_preview.show_media(path)
        if path is None:
            self.sddm_preview.filename = self.tr("No still preview is available for this theme.")
        self.sddm_preview.update()
        self.sddm_caption.setText(self.tr("Installed theme screenshot") if screenshot else
                                  self.tr("Theme background with illustrative sign-in panel") if path else "")
        self.update_appearance_apply()

    def update_appearance_apply(self):
        if not hasattr(self, "appearance_apply"):
            return
        enabled = (self.sddm_theme.isEnabled() and bool(self.sddm_theme.currentText())
                   if self.appearance_tabs.currentIndex() == 0 else self.lock_background.isEnabled())
        if self.appearance_tabs.currentIndex() == 2:
            enabled = self.shell_text_size.isEnabled()
        if self.appearance_tabs.currentIndex() == 3:
            enabled = self.saver_art.isEnabled()
        self.appearance_apply.setEnabled(enabled)

    def update_shell_text_preview(self, size):
        self.shell_text_preview.text_size = size
        self.shell_text_preview.update()

    def compose_saver_name(self, *_):
        import unicodedata
        name = self.saver_name.text()
        if not name:
            self.saver_art.setPlainText(self.saved_saver_art)
            return
        columns = sum(0 if unicodedata.combining(ch) else
                      2 if unicodedata.east_asian_width(ch) in ("F", "W") else 1 for ch in name)
        border = "─" * (columns + 4)
        designs = (name, f"╭{border}╮\n│  {name}  │\n╰{border}╯", f"═══ {name} ═══", f"·  {name}  ·")
        self.saver_art.setPlainText(designs[self.saver_style.currentIndex()])

    def apply_appearance_selection(self):
        if self.appearance_tabs.currentIndex() == 0:
            self.preview_sddm()
        elif self.appearance_tabs.currentIndex() == 1:
            self.preview_lock()
        elif self.appearance_tabs.currentIndex() == 3:
            art = self.saver_art.toPlainText()
            motion = self.desktop_motion.isChecked() if self.desktop_motion.isEnabled() else None
            self.submit(lambda: self.engine.preview_screensaver(art, motion), self.review,
                        self.tr("Checking screensaver settings…"))
        else:
            size = self.shell_text_size.value()
            self.submit(lambda: self.engine.preview_shell_text_size(size), self.review,
                        self.tr("Checking desktop appearance…"))

    def preview_sddm(self):
        theme = self.sddm_theme.currentData()
        self.submit(lambda: self.engine.preview_sddm(theme), self.review, self.tr("Checking the SDDM theme…"))

    def preview_lock(self):
        background = self.lock_background.property("selectedColor")
        text = self.lock_text.property("selectedColor")
        opacity = self.lock_opacity.value()
        self.submit(lambda: self.engine.preview_lock_style(background, text, opacity),
                    self.review, self.tr("Checking lock appearance…"))

    def update_placement(self):
        bar, dock, autohide = (selector.currentData() for selector, _ in self.layout_controls.values())
        self.placement.show_layout(bar, dock, autohide)

    def save_snapshot(self):
        name, ok = QInputDialog.getText(self, self.tr("Save snapshot"), self.tr("Name"))
        if ok:
            self.submit(lambda: self.save_and_load(name), self.render, self.tr("Archiving wallpaper…"))

    def save_and_load(self, name):
        ident = self.engine.save(name)
        return (*self.load(), self.tr("Saved snapshot %1.").replace("%1", str(ident)))

    def restore_snapshot(self):
        ident = self.history.currentData()
        if ident is not None:
            self.preview_restore(ident)

    def select_snapshot(self):
        selected = self.snapshot_rows.get(self.history.currentData())
        self.delete.setEnabled(selected is not None)
        self.restore.setEnabled(selected is not None and self.backend.supported_version())
        if selected is None:
            self.snapshot_info.setText(self.tr("No saved snapshots. Choose Apply with snapshot when reviewing a change."))
            return
        _, _, created, version, scope = selected
        self.snapshot_info.setText(f"{scope}\nOmarchy {version}   ·   {created} UTC")

    def review_delete(self):
        selected = self.snapshot_rows.get(self.history.currentData())
        if selected is None:
            return
        ident, name, created, version, scope = selected
        dialog = QDialog(self)
        title = self.tr("Delete snapshot?")
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        layout.addWidget(heading(title))
        layout.addWidget(label(f"#{ident}  {name}\n{scope}   ·   Omarchy {version}\n{created} UTC"))
        layout.addWidget(label(self.tr("This removes the restore point. Your desktop stays as it is.")))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        remove = buttons.addButton(self.tr("Delete snapshot"), QDialogButtonBox.ButtonRole.DestructiveRole)
        remove.setProperty("role", "danger")
        remove.clicked.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(450, 220)
        if self.animate_dialog(dialog) == QDialog.DialogCode.Accepted:
            self.submit(lambda: self.delete_and_load(ident), self.render, self.tr("Deleting snapshot…"))

    def delete_and_load(self, ident):
        self.engine.delete_snapshot(ident)
        return (*self.load(), self.tr("Deleted snapshot %1.").replace("%1", str(ident)))

    def undo_change(self):
        if self.undo_id is not None and self.job is None:
            self.preview_restore(self.undo_id)

    def preview_restore(self, ident):
        self.submit(lambda: self.engine.restore_preview(ident), self.review,
                    self.tr("Comparing snapshot with the desktop…"))

    def review(self, plan):
        dialog = QDialog(self)
        if isinstance(plan, BindingPlan):
            title = self.tr("Review shortcut") if plan.operation == "Apply" else self.tr("Review shortcut restore")
        elif isinstance(plan, IdlePlan):
            title = self.tr("Review %1").replace("%1", plan.setting.lower())
        elif isinstance(plan, AppearancePlan):
            title = {"screensaver": self.tr("Review screensaver"), "sddm": self.tr("Review login theme"), "lock": self.tr("Review lock style"),
                     "desktop": self.tr("Review shell text size")}[plan.before.appearance]
        else:
            title = self.tr("Review wallpaper change")
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        layout.addWidget(heading(title))
        if not isinstance(plan, (IdlePlan, BindingPlan, AppearancePlan)):
            image = WallpaperView()
            image.motion = self.motion
            image.show_media(plan.source or plan.after.link)
            layout.addWidget(image)
        details = describe(plan)
        diff = plan.diff if isinstance(plan, (IdlePlan, BindingPlan, AppearancePlan)) else ""
        summary = label(details.removesuffix(diff).strip() if diff else details)
        summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(summary)
        if diff:
            disclosure = QCheckBox(self.tr("Show file changes"))
            disclosure.setChecked(plan.operation == "Restore")
            layout.addWidget(disclosure)
            changes = QTextEdit(readOnly=True, plainText=diff)
            changes.setMinimumHeight(0)
            changes.setMaximumHeight(220 if disclosure.isChecked() else 0)
            changes.setFrameStyle(0)
            layout.addWidget(changes)
            expand = QPropertyAnimation(changes, b"maximumHeight", dialog)
            expand.setDuration(220)
            expand.setEasingCurve(QEasingCurve.Type.OutCubic)

            def show_diff(visible):
                height = 220 if visible else 0
                expand.stop()
                if self.motion:
                    expand.setStartValue(changes.maximumHeight())
                    expand.setEndValue(height)
                    expand.start()
                else:
                    changes.setMaximumHeight(height)

            disclosure.toggled.connect(show_diff)
        layout.addStretch(1)
        layout.addWidget(label(self.tr("Save a snapshot to keep an undo point in your history.")))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        apply_button = buttons.addButton(
            self.tr("Apply with snapshot") if plan.operation == "Apply" else self.tr("Restore with snapshot"),
            QDialogButtonBox.ButtonRole.AcceptRole,
        )
        no_snapshot = buttons.addButton(
            self.tr("Apply without snapshot") if plan.operation == "Apply" else self.tr("Restore without snapshot"),
            QDialogButtonBox.ButtonRole.ActionRole,
        )
        apply_button.setProperty("role", "primary")
        apply_button.setDefault(True)
        buttons.accepted.connect(dialog.accept)
        no_snapshot.clicked.connect(lambda: dialog.done(2))
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.resize(740, 510)
        self.status.clear()
        choice = self.animate_dialog(dialog)
        if choice in (QDialog.DialogCode.Accepted, 2):
            keep_snapshot = choice == QDialog.DialogCode.Accepted
            self.submit(lambda: self.apply_and_load(plan, keep_snapshot), self.applied,
                        self.tr("Applying and verifying changes…"))

    def animate_dialog(self, dialog):
        if self.motion:
            fade = QGraphicsOpacityEffect(dialog)
            dialog.setGraphicsEffect(fade)
            reveal = QPropertyAnimation(fade, b"opacity", dialog)
            reveal.setDuration(190)
            reveal.setStartValue(0.0)
            reveal.setEndValue(1.0)
            reveal.setEasingCurve(QEasingCurve.Type.OutCubic)
            reveal.finished.connect(lambda: dialog.setGraphicsEffect(None))
            QTimer.singleShot(0, reveal.start)
        return dialog.exec()

    def apply_and_load(self, plan, keep_snapshot):
        ident = self.engine.apply(plan, keep_snapshot)
        timing = plan.before.appearance if isinstance(plan, AppearancePlan) else ("live" if plan.live else "offline")
        return ident, timing, *self.load()

    def applied(self, ident, timing, info, snapshots):
        self.shortcuts.finish_move()
        if ident:
            self.undo_id = ident
        elif ident == 0:
            self.undo_id = None
        confirmation = {
            "screensaver": self.tr("Screensaver settings saved."),
            "live": self.tr("Change verified."),
            "offline": self.tr("Saved for the next shell start."),
            "sddm": self.tr("Saved for the next SDDM greeter start."),
            "lock": self.tr("Lock style saved. Check it the next time you lock."),
            "desktop": self.tr("Omarchy shell text size saved."),
        }[timing]
        if ident is None:
            message = self.tr("Configuration already matches.")
        elif ident == 0:
            message = confirmation + " " + self.tr("No undo snapshot saved.")
        else:
            message = confirmation + " " + self.tr("Undo snapshot %1.").replace("%1", str(ident))
        self.render(info, snapshots, message)

    def closeEvent(self, event):
        if self.job is not None:
            event.ignore()
        else:
            self.pool.shutdown()
            super().closeEvent(event)


def run(backend, engine):
    QGuiApplication.setDesktopFileName("omarchy-configurator")
    QGuiApplication.setApplicationName("OmaDialbox")
    app = QApplication([])
    window = Window(backend, engine)
    interrupted = False
    def request_close(signum, frame):
        nonlocal interrupted
        interrupted = True
    previous_signal = signal.signal(signal.SIGINT, request_close)
    interrupt_timer = QTimer(app, interval=100)
    def close_when_idle():
        if interrupted and window.job is None:
            active = app.activeModalWidget()
            if active is not None:
                active.close()
            window.close()
    interrupt_timer.timeout.connect(close_when_idle)
    interrupt_timer.start()
    window.show()
    try:
        return app.exec()
    finally:
        signal.signal(signal.SIGINT, previous_signal)
