import os
import shutil
import time
from pathlib import Path
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")
from PySide6.QtGui import QImage, QPalette
from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton
from omarchy_configurator.greeter import LOCK_PRESETS, PALETTES
from omarchy_configurator.motion import APPEARANCE_PRESETS, application_palette, contrast_ratio, stylesheet


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("mode", ["light", "dark", "midnight", "forest", "plum", "amber", "paper", "arctic", "contrast"])
@pytest.mark.parametrize("accent", ["#ffffff", "#000000", "#ffff00", "#0050ff", "#ff0080", "invalid"])
def test_dialog_palette_remains_readable(app, mode, accent):
    app.setStyle("Fusion")
    app.setPalette(application_palette(accent, mode))
    app.setStyleSheet(stylesheet(accent, mode))
    dialog = QFileDialog()
    dialog.setOption(QFileDialog.Option.DontUseNativeDialog)
    palette = dialog.palette()
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
        for text, surface in ((QPalette.ColorRole.Text, QPalette.ColorRole.Base),
                              (QPalette.ColorRole.WindowText, QPalette.ColorRole.Window),
                              (QPalette.ColorRole.HighlightedText, QPalette.ColorRole.Highlight)):
            assert contrast_ratio(palette.color(group, text), palette.color(group, surface)) >= 4.5
    assert "{focus}" not in app.styleSheet()
    dialog.deleteLater()


def test_video_wallpaper_preview_and_switch(app, tmp_path):
    if not all(shutil.which(name) for name in ("ffmpeg", "ffmpegthumbnailer")):
        pytest.skip("Omarchy media thumbnail tools are required")
    from omarchy_configurator.motion import WallpaperView
    video = tmp_path / "wallpaper.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=blue:s=32x24:d=1", "-c:v", "mpeg4", "-y", str(video)], check=True)
    view = WallpaperView()
    view.show_media(str(video))
    deadline = time.monotonic() + 5
    while view.thumbnail_process is not None and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.02)
    assert view.thumbnail_process is None
    assert not view.current.isNull()
    assert view.thumbnail_path is None
    view.deleteLater()


def test_small_wallpaper_preview_keeps_source_size(app, tmp_path):
    from omarchy_configurator.motion import WallpaperView
    image = QImage(70, 35, QImage.Format.Format_RGB32)
    image.fill(0xff336699)
    path = tmp_path / "small.jpg"
    assert image.save(str(path))
    view = WallpaperView()
    view.show_media(str(path))
    assert (view.current.width(), view.current.height()) == (70, 35)
    view.deleteLater()


def test_new_shortcut_action_clears_edit_mode(app):
    from omarchy_configurator.shortcut_editor import ShortcutEditor
    editor = ShortcutEditor()
    editor.writable = True
    editor.update_buttons()
    assert editor.new_shortcut.isEnabled()
    assert all(button.text() != "Record keys" for button in editor.findChildren(QPushButton))
    editor.move_from = "SUPER + K"
    editor.key_field.setText("SUPER + J")
    editor.name.setText("Old action")
    editor.command.setText("old-command")
    editor.cancel_edit.show()
    editor.new_shortcut.click()
    assert editor.move_from == ""
    assert editor.key_field.text() == ""
    assert editor.name.text() == ""
    assert editor.command.text() == ""
    assert editor.review.text() == "Apply Shortcut"
    requests = []
    editor.review_requested.connect(lambda *args: requests.append(args))
    editor.key_field.setText("SUPER + J")
    editor.name.setText("Open notes")
    editor.command.setText("notes-app")
    editor.review.click()
    assert requests == [("SUPER + J", "Open notes", "notes-app", 0)]
    editor.deleteLater()


def test_lock_and_login_presets_have_readable_text():
    for panel, ink, _ in LOCK_PRESETS.values():
        assert contrast_ratio(panel, ink) >= 4.5


def test_window_exposes_theme_and_version_and_scrolls(app, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from omarchy_configurator import gui, __version__
    from PySide6.QtWidgets import QScrollArea
    class Preferences:
        def __init__(self):
            self.values = {}
        def value(self, key, fallback, **kwargs):
            return self.values.get(key, fallback)
        def setValue(self, key, value):
            self.values[key] = value
        def sync(self):
            pass
    monkeypatch.setattr(gui, "QSettings", lambda *args: Preferences())
    monkeypatch.setattr(gui.Window, "submit", lambda *args: None)
    window = gui.Window(SimpleNamespace(current=tmp_path, home=tmp_path), object())
    window.set_motion(True)  # Capture settled themes without transition overlays.
    window.resize(850, 650)
    for mode in ("light", "dark"):
        window.appearance_choice.setCurrentIndex(window.appearance_choice.findData(mode))
        window.show()
        app.processEvents()
        assert window.version_label.text() == f"OmaDialbox {__version__}"
        assert isinstance(window.pages.currentWidget(), QScrollArea)
        window.grab().save(f"/tmp/omadialbox-next-{mode}.png")
    from omarchy_configurator.themes import Theme
    window.theme_browser.load([Theme("Ocean", "ocean", path=tmp_path)])
    window.pages.setCurrentIndex(window.themes_page)
    window.theme_browser.use_palette.click()
    app.processEvents()
    assert window.appearance_choice.currentData() == "imported"
    window.grab().save("/tmp/omadialbox-next-themes.png")
    from omarchy_configurator.plugins import Plugin
    assert window.navigation.item(window.plugins_page - 1).text() == "Themes"
    assert window.navigation.item(window.plugins_page).text() == "Plugins"
    assert [window.navigation.item(i).text() for i in range(window.navigation.count() - 2, window.navigation.count())] == ["Snapshots", "Health"]
    assert window.health_page == window.navigation.count() - 1
    window.navigation.setCurrentRow(window.plugins_page)
    browser = window.plugin_browser
    browser.load([
        Plugin("omarchy.clock", "Default Clock", ("bar-widget",), True, True, "Built-in", None),
        Plugin("local.clock", "Clock", ("bar-widget",), False, True, "Installed", tmp_path),
    ], True, "")
    browser.scope.setCurrentIndex(browser.scope.findData("default"))
    assert browser.list.count() == 1
    assert browser.selected().id == "omarchy.clock"
    assert not browser.buttons["remove"].isEnabled()
    browser.scope.setCurrentIndex(browser.scope.findData("installed"))
    assert browser.list.count() == 1
    assert browser.selected().id == "local.clock"
    assert browser.buttons["enable"].isEnabled()
    assert browser.buttons["remove"].isEnabled()
    browser.search.setText("missing")
    assert browser.list.count() == 0
    assert not browser.buttons["remove"].isEnabled()
    from PySide6.QtWidgets import QComboBox, QDialog
    setup_calls = []

    def finish_setup(dialog):
        from omarchy_configurator.motion import AppearancePreview
        setup_calls.append(dialog.windowTitle())
        themes, placement = dialog.findChildren(QComboBox)
        preview = dialog.findChild(AppearancePreview)
        dialog.show()
        app.processEvents()
        themes.setCurrentIndex(themes.findData("forest"))
        placement.setCurrentIndex(placement.findData("none"))
        assert preview.colors.window().color().name() == "#17251f"
        assert preview.previous.isNull()
        preview.motion = True
        themes.setCurrentIndex(themes.findData("paper"))
        assert not preview.previous.isNull()
        assert preview.colors.window().color().name() == "#f2ede3"
        preview.motion = False
        themes.setCurrentIndex(themes.findData("forest"))
        dialog.grab().save("/tmp/omadialbox-setup-preview.png")
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(QDialog, "exec", finish_setup)
    window.first_launch_setup()
    window.first_launch_setup()
    assert setup_calls == ["Set up OmaDialbox"]
    assert window.appearance_choice.currentData() == "forest"
    assert window.preferences.value("barShortcut", "") == "none"
    window.close()
    for _, _, panel, ink, _ in PALETTES.values():
        assert contrast_ratio(panel, ink) >= 4.5


def test_terminal_interrupt_closes_without_traceback():
    code = '''
import os, signal
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QWidget
from omarchy_configurator import gui
class FakeWindow(QWidget):
    job = None
    def __init__(self, *args):
        super().__init__()
        QTimer.singleShot(80, lambda: os.kill(os.getpid(), signal.SIGINT))
gui.Window = FakeWindow
assert gui.run(None, None) == 0
'''
    result = subprocess.run([sys.executable, "-c", code], env=dict(os.environ, QT_QPA_PLATFORM="offscreen"),
                            capture_output=True, text=True, timeout=10,
                            cwd=Path(__file__).resolve().parents[1])
    assert result.returncode == 0, result.stderr
    assert "Traceback" not in result.stderr
