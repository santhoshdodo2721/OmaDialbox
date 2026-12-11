import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.argv[0] = "OmaDialbox"

from omarchy_configurator.cli import main


def install_desktop_entry(executable):
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    desktop = data_home / "applications/omarchy-configurator.desktop"
    if desktop.exists():
        return
    if "\n" in executable or "\r" in executable:
        return
    entry = executable.replace("%", "%%")
    entry = "".join("\\" + char if char in '\\"$`' else char for char in entry)
    template = Path(__file__).resolve().parent.parent / desktop.name
    try:
        text = template.read_text().replace("Exec=OmaDialbox\n", f'Exec="{entry}"\n')
        desktop.parent.mkdir(parents=True, exist_ok=True)
        with desktop.open("x", encoding="utf-8") as file:
            file.write(text)
    except OSError:
        # The desktop menu is optional when running directly from the terminal.
        pass


if entry := os.environ.get("OMADIALBOX_NPM_ENTRY"):
    runtime = Path(__file__).resolve().parent / "runtime"
    if runtime.is_dir():
        sys.path.insert(0, str(runtime))
    else:
        try:
            from PySide6 import QtWidgets
        except ImportError as error:
            print("OmaDialbox needs a working system PySide6 for the GUI.", file=sys.stderr)
            print(f"Qt import failed: {error}", file=sys.stderr)
            print("Install the Omarchy pyside6 package or use the standalone OmaDialbox tarball.", file=sys.stderr)
            raise SystemExit(1) from error
    try:
        package = runtime.parents[2] / "package.json"
        installed = package.stat()
        os.environ["OMADIALBOX_INSTALL_ID"] = f"{installed.st_dev}:{installed.st_ino}:{installed.st_ctime_ns}"
    except OSError:
        os.environ.pop("OMADIALBOX_INSTALL_ID", None)
    install_desktop_entry(entry)

raise SystemExit(main())
