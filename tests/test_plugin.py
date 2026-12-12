import json
import os
from pathlib import Path
import shlex
import subprocess
from types import SimpleNamespace

from omarchy_configurator import bar_shortcut


ROOT = Path(__file__).resolve().parents[1]


def test_plugin_uses_current_mise_app_before_old_path_command(tmp_path):
    tools = tmp_path / "tools"
    tools.mkdir()
    current = tmp_path / "current"
    current.mkdir()
    marker = tmp_path / "launched"
    scripts = {
        current / "OmaDialbox": '#!/bin/bash\nif [[ ${1:-} == --version ]]; then echo "OmaDialbox 0.6.25"; else touch "$LAUNCH_MARKER"; fi\n',
        tools / "OmaDialbox": '#!/bin/bash\necho "OmaDialbox 0.6.20"\n',
        tools / "mise": '#!/bin/bash\nif [[ "$*" == "which OmaDialbox" ]]; then echo "$CURRENT_APP"; else exit 1; fi\n',
    }
    for path, data in scripts.items():
        path.write_text(data)
        path.chmod(0o755)
    env = dict(os.environ, PATH=str(tools) + ":/usr/bin", CURRENT_APP=str(current / "OmaDialbox"), LAUNCH_MARKER=str(marker))
    result = subprocess.run(["bash", str(ROOT / "packaging/plugin-launch.sh")], env=env,
                            capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr
    assert marker.exists()


def test_app_shortcut_uses_bar_facade_and_preserves_launcher_path(tmp_path, monkeypatch):
    launcher = tmp_path / "Oma's Dialbox"
    launcher.write_text("#!/bin/sh\n")
    launcher.chmod(0o755)
    monkeypatch.setenv("OMADIALBOX_NPM_ENTRY", str(launcher))
    calls = []
    monkeypatch.setattr(bar_shortcut, "command", lambda *args: calls.append(args))
    bar_shortcut.configure(SimpleNamespace(home=tmp_path), "right")
    widget = (tmp_path / ".config/omarchy/plugins/local.omadialbox/Shortcut.qml").read_text()
    assert "root.vertical" in widget
    command = widget.split("root.bar.run(", 1)[1].split(")\n", 1)[0]
    assert shlex.split(json.loads(command)) == [str(launcher)]
    assert calls[0] == ("omarchy-shell", "shell", "rescanPlugins")
    assert calls[1][:6] == ("omarchy", "plugin", "enable", "local.omadialbox", "--section", "right")
