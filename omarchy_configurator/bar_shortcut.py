"""Install the local Omarchy widget that launches OmaDialbox."""
import json
import os
from pathlib import Path
import shlex
import shutil

from .appearance import read_regular, replace_regular
from .core import ConfigError, command

PLUGIN_ID = "local.omadialbox"
POSITIONS = ("left", "center", "right")
MANIFEST = {
    "schemaVersion": 1,
    "id": PLUGIN_ID,
    "name": "OmaDialbox",
    "author": "OmaDialbox",
    "version": "1.0.0",
    "description": "Open OmaDialbox settings",
    "kinds": ["bar-widget"],
    "entryPoints": {"barWidget": "Shortcut.qml"},
    "barWidget": {"displayName": "OmaDialbox", "category": "Utilities"},
}


def configure(backend, placement):
    directory = backend.home / ".config/omarchy/plugins" / PLUGIN_ID
    if placement == "none" and not directory.exists():
        return
    for parent in (directory.parent.parent, directory.parent, directory):
        if parent.is_symlink():
            raise ConfigError(f"Cannot install through a symbolic link: {parent}")
    manifest = (json.dumps(MANIFEST, indent=2) + "\n").encode()
    existing, _ = read_regular(directory / "manifest.json")
    if existing is not None and existing != manifest:
        raise ConfigError("A different plugin already uses the OmaDialbox plugin ID.")
    if placement == "none":
        if existing is not None:
            command("omarchy", "plugin", "disable", PLUGIN_ID)
        return
    if placement not in POSITIONS:
        raise ConfigError("Choose a valid bar position.")
    launcher = os.environ.get("OMADIALBOX_NPM_ENTRY") or shutil.which("OmaDialbox")
    if not launcher or not Path(launcher).is_file() or not os.access(launcher, os.X_OK):
        raise ConfigError("Could not find the installed OmaDialbox launcher.")
    qml = """import QtQuick
import qs.Ui as Ui

Ui.BarWidget {
    id: root
    moduleName: "local.omadialbox"
    implicitWidth: root.vertical ? root.barSize : button.implicitWidth
    implicitHeight: root.vertical ? button.implicitHeight : root.barSize

    Ui.WidgetButton {
        id: button
        anchors.fill: parent
        bar: root.bar
        text: "⚙"
        horizontalMargin: 4
        tooltipText: "Open OmaDialbox"
        onPressed: function(mouseButton) {
            if (mouseButton !== Qt.LeftButton || !root.bar) return
            // qmllint disable missing-property
            root.bar.run(LAUNCHER_COMMAND)
            // qmllint enable missing-property
        }
    }
}
""".replace("LAUNCHER_COMMAND", json.dumps(shlex.quote(launcher)))
    directory.mkdir(parents=True, exist_ok=True)
    replace_regular(directory / "Shortcut.qml", qml.encode(), 0o644)
    replace_regular(directory / "manifest.json", manifest, 0o644)
    command("omarchy-shell", "shell", "rescanPlugins")
    # Omarchy clamps the index to the section length, beyond its default anchor.
    edge_index = {"left": "0", "right": "2147483647"}.get(placement)
    edge = ("--index", edge_index) if edge_index is not None else ()
    command("omarchy", "plugin", "enable", PLUGIN_ID, "--section", placement, *edge)
