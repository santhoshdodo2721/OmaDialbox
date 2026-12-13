"""Motion and visual styling for the desktop window."""

from pathlib import Path
import shutil
import tempfile

from PySide6.QtCore import QEasingCurve, QPoint, QProcess, QPropertyAnimation, QRectF, QTimer, QVariantAnimation, Qt
from PySide6.QtGui import QColor, QFontDatabase, QFontMetricsF, QImageReader, QPainter, QPen, QPixmap, QPalette
from PySide6.QtWidgets import QLabel, QStackedWidget, QWidget

from .core import VIDEOS


def relative_luminance(value):
    color = QColor(value)
    channels = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
                for c in (color.redF(), color.greenF(), color.blueF())]
    return sum(a * b for a, b in zip(channels, (0.2126, 0.7152, 0.0722)))


def contrast_ratio(first, second):
    low, high = sorted((relative_luminance(first), relative_luminance(second)))
    return (high + 0.05) / (low + 0.05)


def accent_colors(accent):
    color = QColor(accent)
    if not color.isValid():
        color = QColor("#bde395")
    color.setAlpha(255)
    luminance = relative_luminance(color)
    ink = "#000000" if (luminance + 0.05) / 0.05 >= 1.05 / (luminance + 0.05) else "#ffffff"
    return color, ink


LIGHT_COLORS = {
    "#24231f": "#f0f2f5", "#f1eee5": "#202733", "#2d2b25": "#ffffff",
    "#353229": "#e5e9f0", "#37342b": "#e5e9f0", "#bdb8aa": "#526070",
    "#b4d2ff": "#174e9c", "#dbbcff": "#623e91", "#aaa599": "#667080",
    "#464238": "#8995a5", "#514c40": "#8995a5", "#c9d6cb": "#315c47",
    "#484337": "#d5dde9", "#202a2b": "#c7d3e3", "#e5f1e5": "#202733",
    "#ffd4cf": "#8e2525", "#a9564d": "#a33434", "#472f2c": "#ffe8e8",
    "#2a2823": "#e8ebef", "#394040": "#b5beca", "#929db6": "#667080",
    "#1c1b18": "#e7ebf1", "#ffffff": "#202733", "#2b3736": "#d5dde9",
    "#273131": "#f0f3f7",
}

# label, surface palette, accent; None inherits the desktop accent.
APPEARANCE_PRESETS = {
    "desktop": ("Desktop theme", "desktop", None),
    "light": ("Light", "light", "#245da9"),
    "dark": ("Dark", "dark", "#a9c5ef"),
    "midnight": ("Midnight", "midnight", "#9dbbff"),
    "forest": ("Forest", "forest", "#a5d2ab"),
    "plum": ("Plum", "plum", "#deb2f3"),
    "amber": ("Amber", "amber", "#f1c476"),
    "paper": ("Paper", "paper", "#875322"),
    "arctic": ("Arctic", "arctic", "#145f8c"),
    "contrast": ("High contrast", "contrast", "#ffff00"),
    "imported": ("Imported desktop palette", "dark", None),
}
SURFACES = {
    # window, input, raised, ink, muted, edge, sidebar
    "dark": ("#171b20", "#20262e", "#2c3540", "#f1f5f9", "#b5c1ce", "#718299", "#11151a"),
    "midnight": ("#171d2b", "#20293a", "#29354a", "#eff4ff", "#b9c6db", "#7287a8", "#111723"),
    "forest": ("#17251f", "#20342a", "#2d4838", "#eff8ef", "#bed0bf", "#779980", "#101c16"),
    "plum": ("#28202e", "#352a3e", "#463650", "#fbf1ff", "#d5c1de", "#a28aad", "#1e1724"),
    "amber": ("#29221b", "#362c21", "#493a2a", "#fff4e3", "#d5c3a8", "#a78a62", "#1e1913"),
    "paper": ("#f2ede3", "#fffcf5", "#e6ddcd", "#352b20", "#675b4a", "#9b8d79", "#e8e0d2"),
    "arctic": ("#edf4f7", "#ffffff", "#dce9ef", "#193444", "#476270", "#819ca9", "#dfeaf0"),
    "contrast": ("#000000", "#000000", "#202020", "#ffffff", "#dddddd", "#ffffff", "#000000"),
}


def light_appearance(mode):
    return mode in ("light", "paper", "arctic")


def surface_colors(mode):
    mapping = dict(LIGHT_COLORS) if light_appearance(mode) else {}
    if mode in SURFACES:
        window, base, raised, ink, muted, edge, sidebar = SURFACES[mode]
        mapping.update({"#24231f": window, "#2d2b25": base, "#353229": raised,
                        "#37342b": raised, "#f1eee5": ink, "#bdb8aa": muted,
                        "#aaa599": muted, "#929db6": muted, "#464238": edge,
                        "#514c40": edge, "#394040": edge, "#1c1b18": sidebar,
                        "#2a2823": raised, "#273131": raised, "#484337": raised,
                        "#202a2b": base, "#2b3736": raised})
        if light_appearance(mode):
            mapping["#ffffff"] = ink
        if mode == "contrast":
            mapping.update({"#c9d6cb": "#ffffff", "#b4d2ff": "#9dd9ff", "#dbbcff": "#edbbff"})
    return mapping


def application_palette(accent="", mode="dark"):
    color, ink = accent_colors(accent)
    palette = QPalette()
    roles = {"Window": "#24231f", "WindowText": "#f1eee5", "Base": "#2d2b25",
             "AlternateBase": "#353229", "Text": "#f1eee5", "Button": "#37342b",
             "ButtonText": "#f1eee5", "ToolTipBase": "#24231f", "ToolTipText": "#f1eee5",
             "Highlight": color.name(), "HighlightedText": ink, "PlaceholderText": "#bdb8aa",
             "Link": "#b4d2ff", "LinkVisited": "#dbbcff"}
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
        for role, value in roles.items():
            if role not in ("Highlight", "HighlightedText"):
                value = surface_colors(mode).get(value, value)
            palette.setColor(group, getattr(QPalette.ColorRole, role), QColor(value))
    for role in ("Text", "WindowText", "ButtonText"):
        palette.setColor(QPalette.ColorGroup.Disabled, getattr(QPalette.ColorRole, role), QColor(surface_colors(mode).get("#aaa599", "#aaa599")))
    return palette


class AppearancePreview(QWidget):
    """A miniature settings window using the selected application's palette."""

    def __init__(self, motion, parent=None):
        super().__init__(parent)
        self.setMinimumSize(290, 226)
        self.setAccessibleName(self.tr("App theme preview"))
        self.colors = application_palette()
        self.previous = QPixmap()
        self.motion = motion
        self.transition = QVariantAnimation(self, duration=180, startValue=1.0, endValue=0.0)
        self.transition.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.transition.valueChanged.connect(lambda _value: self.update())
        self.transition.finished.connect(self.clear_previous)

    def clear_previous(self):
        self.previous = QPixmap()
        self.update()

    def show_theme(self, accent, mode):
        previous = self.grab() if self.motion and self.isVisible() else QPixmap()
        self.transition.stop()
        self.previous = previous
        self.colors = application_palette(accent, mode)
        self.update()
        if not previous.isNull():
            self.transition.start()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.translate(self.width() / 2, self.height() / 2)
        scale = min((self.width() - 8) / 300, (self.height() - 8) / 220)
        painter.scale(scale, scale)
        painter.translate(-150, -110)
        colors = self.colors.color

        def panel(x, y, width, height, role, radius=6, border=False):
            painter.setPen(QPen(colors(QPalette.ColorRole.PlaceholderText), 1) if border else Qt.PenStyle.NoPen)
            painter.setBrush(colors(role))
            painter.drawRoundedRect(QRectF(x, y, width, height), radius, radius)

        def caption(x, y, width, height, text, role, size, bold=False, center=False):
            font = self.font()
            font.setPixelSize(size)
            font.setBold(bold)
            painter.setFont(font)
            painter.setPen(colors(role))
            alignment = Qt.AlignmentFlag.AlignCenter if center else Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            painter.drawText(QRectF(x, y, width, height), alignment,
                             painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, width))

        role = QPalette.ColorRole
        panel(1, 1, 298, 218, role.Window, 11, border=True)
        panel(12, 44, 99, 159, role.Base)
        caption(15, 9, 270, 28, "OmaDialbox", role.WindowText, 16, bold=True)
        panel(18, 53, 87, 28, role.Highlight)
        caption(24, 53, 75, 28, self.tr("Wallpaper"), role.HighlightedText, 11, bold=True)
        caption(24, 89, 75, 20, self.tr("Themes"), role.Text, 11)
        caption(24, 115, 75, 20, self.tr("Plugins"), role.Text, 11)
        caption(125, 44, 161, 25, self.tr("Wallpaper"), role.WindowText, 17, bold=True)
        panel(125, 77, 161, 75, role.AlternateBase)
        caption(135, 84, 141, 55, self.tr("Current wallpaper"), role.WindowText, 11, center=True)
        panel(125, 164, 161, 30, role.Highlight)
        caption(131, 164, 149, 30, self.tr("Choose wallpaper"), role.HighlightedText, 11, bold=True, center=True)
        painter.resetTransform()
        if not self.previous.isNull():
            painter.setOpacity(self.transition.currentValue())
            painter.drawPixmap(0, 0, self.previous)


def stylesheet(accent, mode="dark"):
    color, ink = accent_colors(accent)
    # Map surface tokens before inserting accent colors, including white accents.
    text = """
    QMainWindow, QDialog {{ background: #24231f; }}
    QWidget {{ color: #f1eee5; font-size: 14px; }}
    QAbstractItemView {{ background: #2d2b25; alternate-background-color: #353229;
        color: #f1eee5; selection-background-color: {color.name()}; selection-color: {ink}; }}
    QAbstractItemView::item:selected {{ background: {color.name()}; color: {ink}; }}
    QAbstractItemView::item:disabled {{ color: #aaa599; }}
    QMenu, QToolTip {{ background: #24231f; color: #f1eee5; border: 1px solid #514c40; }}
    QMenu::item:selected {{ background: {color.name()}; color: {ink}; }}
    QPlainTextEdit {{ background: #2d2b25; color: #f1eee5; }}
    QLabel[role="title"] {{ font-size: 18px; font-weight: 700; }}
    QLabel[role="heading"] {{ font-size: 26px; font-weight: 600; }}
    QLabel[role="quiet"] {{ color: #bdb8aa; }}
    QLabel[role="status"] {{ color: #c9d6cb; }}
    QLineEdit, QTextEdit, QComboBox, QSpinBox, QListWidget {{
        background: #2d2b25; border: 1px solid #464238; padding: 8px; border-radius: 5px;
        selection-background-color: {color.name()}; selection-color: {ink};
    }}
    QLineEdit, QTextEdit, QPlainTextEdit {{ placeholder-text-color: #bdb8aa; }}
    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{ width: 14px; height: 14px; background: #2d2b25; border: 1px solid #bdb8aa; }}
    QCheckBox::indicator:checked {{ background: {color.name()}; border: 3px solid #bdb8aa; }}
    QCheckBox::indicator:focus {{ border-color: {focus}; }}
    QLineEdit:focus, QTextEdit:focus, QListWidget:focus, QComboBox:focus, QSpinBox:focus {{
        border: 2px solid {focus};
    }}
    QListWidget {{ padding: 5px; outline: 0; }}
    QListWidget::item {{ padding: 12px 10px; border-radius: 0; }}
    QListWidget::item:hover {{ background: #353229; }}
    QListWidget::item:selected {{ background: {color.name()}; color: {ink}; }}
    QPushButton {{
        background: #37342b; border: 1px solid #514c40; border-radius: 7px; padding: 9px 14px;
    }}
    QPushButton#barShortcutButton {{ padding: 0; font-size: 13px; }}
    QPushButton:hover {{ background: #484337; border-color: {color.name()}; }}
    QPushButton:focus {{ border: 2px solid {focus}; }}
    QPushButton:pressed {{ background: #202a2b; }}
    QPushButton[role="primary"] {{ background: {color.name()}; color: {ink}; font-weight: 600; }}
    QPushButton[role="primary"]:hover {{ border-color: #e5f1e5; }}
    QPushButton[role="danger"] {{ color: #ffd4cf; border-color: #a9564d; }}
    QPushButton[role="danger"]:hover {{ background: #472f2c; }}
    QPushButton:disabled, QComboBox:disabled, QSpinBox:disabled, QLineEdit:disabled {{
        background: #2a2823; border-color: #394040; color: #929db6;
    }}
    QWidget#settingsSidebar {{
        background: #1c1b18; border: 1px solid #464238; border-radius: 10px;
    }}
    QWidget#defaultAppCard {{ background: #2d2b25; border: 1px solid #464238; border-radius: 10px; }}
    QWidget#commandBar {{ border-top: 1px solid #464238; }}
    QListWidget#settingsNavigation {{ background: transparent; border: 0; padding: 0; }}
    QListWidget#settingsNavigation::item {{ border: 1px solid transparent; border-radius: 0; padding: 9px; }}
    QListWidget#settingsNavigation::item:selected {{
        background: #37342b; color: #ffffff; border-left: 3px solid {color.name()};
    }}
    QTabWidget::pane {{ background: #1c1b18; border: 1px solid #464238; border-radius: 0; }}
    QTabBar::tab {{ background: #2d2b25; color: #bdb8aa; padding: 8px 13px; margin-right: 3px;
                   border-bottom: 2px solid transparent; }}
    QTabBar::tab:selected, QTabBar::tab:focus {{ color: #ffffff; border-bottom-color: {color.name()}; }}
    QProgressBar {{ background: #2b3736; border: 0; max-height: 3px; }}
    QProgressBar::chunk {{ background: {color.name()}; }}
    QTableWidget {{ background: #2d2b25; alternate-background-color: #273131; border: 1px solid #464238; gridline-color: #464238; }}
    QTableWidget::item {{ padding: 4px 8px; }}
    QTableWidget::item:selected {{ background: {color.name()}; color: {ink}; }}
    QHeaderView::section {{ background: #353229; color: #f1eee5; padding: 7px; border: 0; }}
    QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: 0; }}
    QToolButton {{ background: #37342b; color: #f1eee5; border: 1px solid #514c40; padding: 5px; }}
    QToolButton:focus {{ border: 2px solid {focus}; }}
    QComboBox QAbstractItemView {{ background: #2d2b25; color: #f1eee5; }}
    """
    if surface_colors(mode):
        import re
        text = re.sub(r"#[0-9a-f]{6}", lambda match: surface_colors(mode).get(match[0], match[0]), text)
    return text.replace("{color.name()}", color.name()).replace("{ink}", ink).replace(
        "{focus}", "#245da9" if light_appearance(mode) else "#ffff00" if mode == "contrast" else "#9dc1ff").replace("{{", "{").replace("}}", "}")


class SlidingPages(QStackedWidget):
    def __init__(self):
        super().__init__()
        self.motion = True
        self.overlay = None
        self.animation = QPropertyAnimation(self, b"pos", self)
        self.animation.setDuration(240)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.finished.connect(self.clear_transition)

    def clear_transition(self):
        self.animation.stop()
        if self.overlay is not None:
            self.overlay.hide()
            self.overlay.deleteLater()
            self.overlay = None

    def navigate(self, index):
        previous = self.currentIndex()
        if index < 0 or previous == index:
            return
        self.clear_transition()
        if not self.motion or not self.isVisible() or not self.size().isValid():
            self.setCurrentIndex(index)
            return
        outgoing = self.currentWidget().grab()
        self.setCurrentIndex(index)
        self.overlay = QLabel(self)
        self.overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.overlay.setPixmap(outgoing)
        self.overlay.resize(self.size())
        self.overlay.show()
        self.overlay.raise_()
        self.animation.setTargetObject(self.overlay)
        self.animation.setStartValue(QPoint(0, 0))
        self.animation.setEndValue(QPoint(-self.width() if index > previous else self.width(), 0))
        self.animation.start()


class WallpaperView(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumHeight(170)
        self.setAccessibleName("Wallpaper preview")
        self.motion = True
        self.canvas_color = QColor("#101718")
        self.filename = "Wallpaper unavailable"
        self.media_signature = None
        self.thumbnail_process = None
        self.thumbnail_dir = None
        self.thumbnail_path = None
        self.current = QPixmap()
        self.previous = QPixmap()
        self.opacity = 1.0
        self.animation = QVariantAnimation(self, duration=320, startValue=0.0, endValue=1.0)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self.update_opacity)

    def update_opacity(self, value):
        self.opacity = value
        self.update()

    def show_media(self, path):
        try:
            stat = Path(path).stat() if path else None
        except OSError:
            stat = None
        signature = (path, stat.st_mtime_ns, stat.st_size) if stat else (path, None)
        if signature == self.media_signature:
            return
        if self.thumbnail_process is not None:
            self.thumbnail_process.kill()
            self.thumbnail_process = None
        if self.thumbnail_dir is not None:
            self.thumbnail_dir.cleanup()
            self.thumbnail_dir = None
            self.thumbnail_path = None
        self.media_signature = signature
        self.animation.stop()
        self.previous = self.current
        self.current = QPixmap()
        if path and Path(path).suffix.lower() in VIDEOS:
            self.filename = "Loading video preview…"
            if shutil.which("ffmpegthumbnailer"):
                directory = tempfile.TemporaryDirectory(prefix="omadialbox-preview-")
                thumbnail = str(Path(directory.name) / "preview.jpg")
                self.thumbnail_dir = directory
                self.thumbnail_path = thumbnail
                process = QProcess(self)
                self.thumbnail_process = process
                process.finished.connect(lambda *_: self.finish_thumbnail(process, signature, directory, thumbnail))
                process.errorOccurred.connect(lambda *_: self.finish_thumbnail(process, signature, directory, thumbnail))
                timeout = QTimer(process)
                timeout.setSingleShot(True)
                timeout.timeout.connect(process.kill)
                process.start("ffmpegthumbnailer", ["-i", str(path), "-o", thumbnail, "-s", "1536", "-q", "8"])
                timeout.start(10000)
            else:
                self.filename = "Video preview unavailable"
        elif path:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid() and (size.width() > 1600 or size.height() > 1050):
                size.scale(1600, 1050, Qt.AspectRatioMode.KeepAspectRatio)
                reader.setScaledSize(size)
            image = reader.read()
            if not image.isNull():
                self.current = QPixmap.fromImage(image)
            self.filename = "Preview unavailable"
        else:
            self.filename = "Wallpaper unavailable"
        if self.motion:
            self.animation.start()
        else:
            self.update_opacity(1.0)

    def finish_thumbnail(self, process, signature, directory, thumbnail):
        if process is not self.thumbnail_process or signature != self.media_signature:
            directory.cleanup()
            process.deleteLater()
            return
        self.thumbnail_process = None
        self.thumbnail_dir = None
        self.thumbnail_path = None
        reader = QImageReader(thumbnail)
        image = reader.read()
        directory.cleanup()
        process.deleteLater()
        if not image.isNull():
            self.current = QPixmap.fromImage(image)
            self.filename = ""
        else:
            self.filename = "Video preview unavailable"
        self.update()

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), self.canvas_color)
        outgoing = 1 - self.opacity if self.current.isNull() else 1.0
        for pixmap, opacity in ((self.previous, outgoing), (self.current, self.opacity)):
            if pixmap.isNull() or opacity <= 0:
                continue
            # Crop to fill the preview frame without stretching the image.
            target = QRectF(self.rect())
            source = QRectF(pixmap.rect())
            scale = max(target.width() / source.width(), target.height() / source.height())
            if scale > 0:
                width, height = target.width() / scale, target.height() / scale
                source.adjust((source.width() - width) / 2, (source.height() - height) / 2,
                              -(source.width() - width) / 2, -(source.height() - height) / 2)
                painter.setOpacity(opacity)
                painter.drawPixmap(target, pixmap, source)
        if self.current.isNull():
            painter.setOpacity(self.opacity)
            painter.setPen(QColor("#c9d6cb"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.filename)


class LayoutView(QWidget):
    def __init__(self, accent):
        super().__init__()
        self.setMinimumHeight(180)
        self.setAccessibleName("Bar and dock position preview")
        self.motion = True
        self.accent = QColor(accent)
        if not self.accent.isValid():
            self.accent = QColor("#bde395")
        self.start = self.end = (self.edge("top", 0.97, 0.055), self.edge("bottom", 0.42, 0.08))
        self.progress = 1.0
        self.animation = QVariantAnimation(self, duration=340, startValue=0.0, endValue=1.0)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self.set_progress)

    @staticmethod
    def edge(position, length, thickness):
        center = (1.0 - length) / 2
        right = 1.0 - thickness
        return {
            "top": QRectF(center, 0, length, thickness),
            "bottom": QRectF(center, right, length, thickness),
            "left": QRectF(0, center, thickness, length),
            "right": QRectF(right, center, thickness, length),
        }[position]

    def geometry_at_progress(self):
        result = []
        for start, end in zip(self.start, self.end):
            a = start.getRect()
            b = end.getRect()
            result.append(QRectF(*(left + (right - left) * self.progress for left, right in zip(a, b))))
        return tuple(result)

    def show_layout(self, bar, dock, autohide):
        targets = (self.edge(bar, 0.97, 0.055), self.edge(dock, 0.42, 0.025 if autohide else 0.08))
        if targets == self.end:
            return
        self.start = self.geometry_at_progress()
        self.end = targets
        self.animation.stop()
        if self.motion:
            self.animation.start()
        else:
            self.set_progress(1.0)

    def set_progress(self, progress):
        self.progress = progress
        self.update()

    def paintEvent(self, event):
        del event
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = QRectF(self.rect()).adjusted(2, 12, -2, -12)
        width = min(bounds.width(), bounds.height() * 1.75)
        height = width / 1.75
        screen = QRectF(bounds.center().x() - width / 2, bounds.center().y() - height / 2, width, height)
        painter.setPen(QPen(QColor("#41514e"), 1))
        painter.setBrush(QColor("#101718"))
        painter.drawRoundedRect(screen.adjusted(-4, -4, 4, 4), 7, 7)
        painter.setPen(Qt.PenStyle.NoPen)
        for shape, color in zip(self.geometry_at_progress(), (self.accent, QColor("#a8b7b1"))):
            box = QRectF(screen.x() + shape.x() * width, screen.y() + shape.y() * height,
                         shape.width() * width, shape.height() * height)
            painter.setBrush(color)
            painter.drawRoundedRect(box, 3, 3)


class ScreenPreview(WallpaperView):
    def __init__(self, title):
        super().__init__()
        self.title = title
        self.panel = QColor("#243032")
        self.ink = QColor("#f2f5f7")
        self.draw_panel = True
        self.text_size = None
        self.field_text = "••••••••"

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.draw_panel:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = min(310, self.width() - 24)
        card = QRectF((self.width() - width) / 2, (self.height() - 116) / 2, width, 116)
        painter.setBrush(self.panel)
        painter.setPen(QPen(self.ink, 1))
        painter.drawRoundedRect(card, 6, 6)
        font = painter.font()
        font.setBold(True)
        if self.text_size is not None:
            font.setPixelSize(self.text_size)
        painter.setFont(font)
        painter.drawText(card.adjusted(10, 10, -10, -60), Qt.AlignmentFlag.AlignCenter, self.title)
        field = card.adjusted(25, 62, -25, -20)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(field, 4, 4)
        painter.drawText(field, Qt.AlignmentFlag.AlignCenter, self.field_text)


class ScreensaverPreview(QWidget):
    """Fit the user's plain text art into a miniature screensaver."""

    def __init__(self):
        super().__init__()
        self.art = ""
        self.setMinimumHeight(110)
        self.setAccessibleName(self.tr("Screensaver preview"))
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        font.setPixelSize(18)
        self.setFont(font)

    def set_art(self, art):
        self.art = art.expandtabs(8).rstrip("\n")
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#070a09"))
        if not self.art:
            return
        lines = self.art.split("\n")
        metrics = QFontMetricsF(self.font())
        width = max(1, max(metrics.horizontalAdvance(line) for line in lines))
        height = metrics.lineSpacing() * len(lines)
        scale = min(2, max(1, self.width() - 24) / width, max(1, self.height() - 16) / height)
        painter.translate((self.width() - width * scale) / 2, (self.height() - height * scale) / 2)
        painter.scale(scale, scale)
        painter.setPen(QColor("#ecf1ed"))
        for row, line in enumerate(lines):
            painter.drawText(QPoint(0, round(metrics.ascent() + row * metrics.lineSpacing())), line)
