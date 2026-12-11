"""Prepare the Linux x64 npm runtime from unpacked, pinned wheels in uv's cache."""
import base64
import csv
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

root = Path(__file__).resolve().parent
cache = Path(os.environ.get("UV_CACHE_DIR", Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "uv"))
with tempfile.TemporaryDirectory(dir=root) as stage:
    target = Path(stage) / "runtime"
    for distribution in ("pyside6_essentials", "shiboken6"):
        name = distribution + "-6.12.1.dist-info"
        record = next(cache.glob("archive-*/" + "*/" + name + "/RECORD"), None)
        if record is None:
            raise SystemExit(f"Cache {distribution} 6.12.1 with uv before packing.")
        source = record.parent.parent
        if "x86_64" not in (record.parent / "WHEEL").read_text():
            raise SystemExit("The npm runtime requires Linux x86-64 wheels.")
        for filename, checksum, _ in csv.reader(record.read_text().splitlines()):
            rel = Path(filename)
            if rel.is_absolute() or ".." in rel.parts:
                raise ValueError("Unexpected wheel path")
            path = source / rel
            if checksum:
                actual = base64.urlsafe_b64encode(hashlib.sha256(path.read_bytes()).digest()).decode().rstrip("=")
                if checksum != "sha256=" + actual:
                    raise ValueError(f"Wheel checksum mismatch for {rel}")
            dest = target / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest)
    shutil.rmtree(root / "runtime", ignore_errors=True)
    target.rename(root / "runtime")
