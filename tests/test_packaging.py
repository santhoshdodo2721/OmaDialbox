import os
from pathlib import Path
import shutil
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which("node"), reason="Node is required for npm packaging")
@pytest.mark.parametrize("view_code,error,publishes", [(0, "", False), (1, "E404", True), (1, "E401", False)])
def test_publish_skips_existing_and_rejects_auth_failures(tmp_path, view_code, error, publishes):
    package = tmp_path / "package"
    package.mkdir()
    (package / "package.json").write_text('{"name":"example","version":"1.0.0"}')
    archive = tmp_path / "example.tgz"
    subprocess.run(["tar", "-czf", str(archive), "-C", str(tmp_path), "package"], check=True)
    npm = tmp_path / "npm"
    marker = tmp_path / "published"
    npm.write_text('#!/bin/sh\nif [ "$1" = view ]; then\n'
                   f'  echo \'"1.0.0"\'\n  echo "{error}" >&2\n  exit {view_code}\n'
                   'fi\n: > "$PUBLISH_MARKER"\n')
    npm.chmod(0o755)
    env = dict(os.environ, PATH=str(tmp_path) + os.pathsep + os.environ["PATH"], PUBLISH_MARKER=str(marker))
    result = subprocess.run(["node", str(ROOT / "packaging/npm/publish.cjs"), str(archive)],
                            env=env, capture_output=True, text=True)
    assert marker.exists() == publishes
    assert result.returncode == (1 if error == "E401" else 0)
