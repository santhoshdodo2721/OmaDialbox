import os
from pathlib import Path
import subprocess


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
