"""Prepare the Linux x64 npm runtime from unpacked, pinned wheels in uv's cache."""
import base64
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

def slim_runtime(target):
    """Keep the Qt Widgets bindings, desktop plugins, and their ELF libraries."""
    pyside = target / "PySide6"
    qt = pyside / "Qt"
    plugins = {"platforms", "platformthemes", "platforminputcontexts", "imageformats",
               "iconengines", "wayland-decoration-client",
               "wayland-graphics-integration-client", "wayland-shell-integration",
               "xcbglintegrations", "egldeviceintegrations"}
    bindings = {"QtCore", "QtGui", "QtWidgets"}
    # Widgets uses the ordinary image and input plugins, not Qt Quick or PDF.
    for unused in (qt / "plugins/platforminputcontexts/libqtvirtualkeyboardplugin.so",
                   qt / "plugins/imageformats/libqpdf.so"):
        unused.unlink(missing_ok=True)
    roots = []
    for binding in pyside.glob("Qt*.abi3.so"):
        if binding.name.split(".")[0] in bindings:
            roots.append(binding)
        else:
            binding.unlink()
    for folder in (qt / "plugins").iterdir():
        if folder.name in plugins:
            roots.extend(folder.glob("*.so"))
        else:
            shutil.rmtree(folder)

    library_dir = qt / "lib"
    libraries = {path.name: path for path in library_dir.glob("*.so*") if path.is_file()}
    needed = set()
    while roots:
        path = roots.pop()
        dynamic = subprocess.check_output(["readelf", "-d", path], text=True)
        for name in re.findall(r"\(NEEDED\).*?\[([^]]+)\]", dynamic):
            if name in libraries and name not in needed:
                needed.add(name)
                roots.append(libraries[name])
    for name, path in libraries.items():
        if name not in needed:
            path.unlink()

    for package in (pyside, target / "shiboken6"):
        for folder in ("include", "scripts", "typesystems", "glue", "doc"):
            shutil.rmtree(package / folder, ignore_errors=True)
        shutil.rmtree(package / "lib/cmake", ignore_errors=True)
        for stub in package.glob("*.pyi"):
            stub.unlink()
    for folder in ("qml", "metatypes", "libexec"):
        shutil.rmtree(qt / folder, ignore_errors=True)
    for name in ("assistant", "designer", "linguist", "lrelease", "lupdate",
                 "qmlformat", "qmllint", "qmlls", "svgtoqml"):
        (pyside / name).unlink(missing_ok=True)
    for prefix in ("assistant_", "designer_", "linguist_", "qtdeclarative_", "qt_help_"):
        for translation in (qt / "translations").glob(prefix + "*.qm"):
            translation.unlink()


root = Path(__file__).resolve().parent
manifest = json.loads((root.parents[1] / "package.json").read_text())
for group in ("dependencies", "devDependencies", "optionalDependencies"):
    if "omadialbox" in manifest.get(group, {}):
        raise SystemExit("Remove the omadialbox self-dependency before packing. Install the app outside its source directory.")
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
    slim_runtime(target)
    shutil.rmtree(root / "runtime", ignore_errors=True)
    target.rename(root / "runtime")
