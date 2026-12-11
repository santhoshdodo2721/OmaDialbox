"""Motion and visual styling for the desktop window."""

from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRectF, QVariantAnimation, Qt
from PySide6.QtGui import QColor, QImageReader, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QLabel, QStackedWidget, QWidget


def stylesheet(accent):
    color = QColor(accent)
    if not color.isValid():
        color = QColor("#bde395")
    ink = "#111812" if color.lightnessF() > 0.47 else "#ffffff"
    return f"""
    QMainWindow, QDialog {{ background: #1b2123; }}
    QWidget {{ color: #ecf1ed; font-size: 14px; }}
    QLabel[role="title"] {{ font-size: 30px; font-weight: 650; }}
    QLabel[role="heading"] {{ font-size: 25px; font-weight: 600; }}
    QLabel[role="quiet"] {{ color: #a8b7b1; }}
    QLabel[role="status"] {{ color: #c9d6cb; }}
    QLineEdit, QTextEdit, QComboBox, QSpinBox, QListWidget {{
        background: #232c2d; border: 1px solid #394645; padding: 8px; border-radius: 4px;
        selection-background-color: {color.name()}; selection-color: {ink};
    }}
    QLineEdit:focus, QTextEdit:focus, QListWidget:focus, QComboBox:focus, QSpinBox:focus {{
        border-color: {color.name()};
    }}
    QListWidget {{ padding: 5px; outline: 0; }}
    QListWidget::item {{ padding: 12px 10px; border-radius: 3px; }}
    QListWidget::item:hover {{ background: #303d3d; }}
    QListWidget::item:selected {{ background: {color.name()}; color: {ink}; }}
    QPushButton {{
        background: #283333; border: 1px solid #41514e; border-radius: 4px; padding: 9px 14px;
    }}
    QPushButton:hover {{ background: #344444; border-color: {color.name()}; }}
    QPushButton:focus {{ border-color: {color.name()}; }}
    QPushButton:pressed {{ background: #202a2b; }}
    QPushButton[role="primary"] {{ background: {color.name()}; color: {ink}; font-weight: 600; }}
    QPushButton[role="primary"]:hover {{ border-color: #e5f1e5; }}
    QPushButton[role="danger"] {{ color: #ffd4cf; border-color: #a9564d; }}
    QPushButton[role="danger"]:hover {{ background: #472f2c; }}
    QPushButton:disabled, QComboBox:disabled, QSpinBox:disabled, QLineEdit:disabled {{
        background: #252b2c; border-color: #394040; color: #899692;
    }}
    QProgressBar {{ background: #2b3736; border: 0; max-height: 3px; }}
    QProgressBar::chunk {{ background: {color.name()}; }}
    QTableWidget {{ background: #232c2d; alternate-background-color: #273131; border: 1px solid #394645; gridline-color: #394645; }}
    QTableWidget::item {{ padding: 4px 8px; }}
    QTableWidget::item:selected {{ background: {color.name()}; color: {ink}; }}
    QHeaderView::section {{ background: #303d3d; color: #ecf1ed; padding: 7px; border: 0; }}
    """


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
        self.media_signature = signature
        self.animation.stop()
        self.previous = self.current
        self.current = QPixmap()
        if path:
            reader = QImageReader(str(path))
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                size.scale(1600, 1050, Qt.AspectRatioMode.KeepAspectRatio)
                reader.setScaledSize(size)
            image = reader.read()
            if not image.isNull():
                self.current = QPixmap.fromImage(image)
        self.filename = "Preview unavailable" if path else "Wallpaper unavailable"
        if self.motion:
            self.animation.start()
        else:
            self.update_opacity(1.0)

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
