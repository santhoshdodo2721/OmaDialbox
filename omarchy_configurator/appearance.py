"""Theme values for the SDDM greeter and the Omarchy lock screen."""

import hashlib
import inspect
import os
import re
import stat
import tempfile
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .greeter import bundled_themes


@dataclass(frozen=True)
class AppearanceFile:
    appearance: str
    sha256: str | None
    mode: int
    override: str | None = None
    animations: bool | None = None


@dataclass(frozen=True)
class AppearancePlan:
    before: AppearanceFile
    after: AppearanceFile
    path: Path
    version: str
    operation: str
    data: bytes
    diff: str
    before_label: str
    after_label: str
    live: bool = False


def section_value(raw, section, key):
    current = ""
    value = None
    for line in raw.decode("utf-8").splitlines():
        header = re.fullmatch(r"\s*\[([^]]+)\]\s*(?:[#;].*)?", line)
        if header:
            current = header[1]
        elif current == section:
            match = re.match(rf"\s*{re.escape(key)}\s*=\s*(.*)", line)
            if match:
                value = match[1].strip()
    return value


def patch_section(raw, section, values):
    text = raw.decode("utf-8")
    lines = text.splitlines(keepends=True)
    newline = "\r\n" if "\r\n" in text else "\n"
    headers = [(index, match[1]) for index, line in enumerate(lines)
               if (match := re.match(r"\s*\[([^]]+)\]\s*(?:[#;].*)?$", line.rstrip("\r\n")))]
    matches = [(index, start) for index, (start, name) in enumerate(headers) if name == section]
    if len(matches) > 1:
        raise ValueError(f"Multiple [{section}] sections. Consolidate them before editing.")
    if not matches:
        updates = [f"{key} = {value}{newline}" for key, value in values.items() if value is not None]
        if not updates:
            return raw
        separator = "" if not text or text.endswith("\n") else newline
        return (text + separator + f"[{section}]{newline}" + "".join(updates)).encode()
    index, start = matches[0]
    end = headers[index + 1][0] if index + 1 < len(headers) else len(lines)
    updated = []
    remaining = dict(values)
    for line in lines[start + 1:end]:
        key = line.split("=", 1)[0].strip() if "=" in line else ""
        if key not in values:
            updated.append(line)
        elif key in remaining:
            value = remaining.pop(key)
            if value is not None:
                # Preserve the old line verbatim if it already has this value.
                existing = line.split("=", 1)[1].strip()
                if existing == value:
                    updated.append(line)
                else:
                    indent = re.match(r"[ \t]*", line)[0]
                    trailing = ""
                    if section == "lock":
                        comment = re.fullmatch(r'\s*(?:"[^"]*"|\'[^\']*\'|[^#]+?)(\s+#.*)', line.split("=", 1)[1].rstrip("\r\n"))
                        trailing = comment[1] if comment else ""
                    updated.append(f"{indent}{key} = {value}{trailing}{newline}")
    additions = [f"{key} = {value}{newline}" for key, value in remaining.items() if value is not None]
    if additions:
        if updated and not updated[-1].endswith("\n"):
            updated[-1] += newline
        elif not updated and not lines[start].endswith("\n"):
            lines[start] += newline
        updated.extend(additions)
    return "".join([*lines[:start + 1], *updated, *lines[end:]]).encode()


def read_regular(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None, None
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"Expected a regular configuration file: {path}")
        return stream.read(), stat.S_IMODE(info.st_mode)


def sha(raw):
    return hashlib.sha256(raw).hexdigest() if raw is not None else None


def read_appearance(path, kind):
    raw, mode = read_regular(path)
    override = section_value(raw, "Theme", "Current") if raw is not None and kind == "sddm" else None
    return raw, AppearanceFile(kind, sha(raw), mode if mode is not None else (0o644 if kind == "sddm" else 0o600),
                               override)


def replace_regular(path, data, mode):
    if data is None:
        path.unlink(missing_ok=True)
    else:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            staged = Path(stream.name)
            try:
                stream.write(data)
                stream.flush()
                os.fchmod(stream.fileno(), mode)
                os.fsync(stream.fileno())
                os.replace(staged, path)
            finally:
                staged.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def installed_theme(root, value):
    return bool(value and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value)
                and ((root / value / "metadata.desktop").is_file() or (root / value / "metadata.json").is_file()))


def trusted_system_path(path, directory=False):
    info = path.lstat()
    expected = stat.S_ISDIR if directory else stat.S_ISREG
    if not expected(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise ValueError(f"Refusing an untrusted system path: {path}")


def trusted_sddm_theme(root, theme):
    directory = root / theme
    trusted_system_path(root, directory=True)
    trusted_system_path(directory, directory=True)
    for entry in directory.rglob("*"):
        trusted_system_path(entry, directory=entry.is_dir())


def admin_sddm():
    import fcntl
    import sys

    expected, chosen = sys.argv[1:]
    path = Path("/etc/sddm.conf")
    theme = None if chosen == "-" else chosen
    root = Path("/usr/share/sddm/themes")
    trusted_system_path(path.parent, directory=True)
    with os.fdopen(os.open("/run/lock/omadialbox-sddm.lock",
                           os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600), "rb") as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077 or info.st_nlink != 1:
            raise ValueError("Refusing an untrusted SDDM operation lock.")
        fcntl.flock(lock, fcntl.LOCK_EX)
        if os.path.lexists(path):
            trusted_system_path(path)
        raw, mode = read_regular(path)
        if (sha(raw) or "-") != expected:
            raise ValueError("The SDDM configuration changed since review.")
        if theme:
            clean = theme.rstrip("/")
            trusted_system_path(root, directory=True)
            if not installed_theme(root, clean):
                if clean not in BUILTIN_THEMES:
                    raise ValueError("Choose an installed or bundled SDDM theme.")
                with tempfile.TemporaryDirectory(dir=root, prefix=".omadialbox-") as staging:
                    directory = Path(staging) / clean
                    directory.mkdir(mode=0o755)
                    for name, contents in BUILTIN_THEMES[clean].items():
                        replace_regular(directory / name, contents.encode("utf-8"), 0o644)
                    destination = root / clean
                    if os.path.lexists(destination):
                        raise ValueError("A directory with the theme name already exists.")
                    directory.rename(destination)
                    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(fd)
                    finally:
                        os.close(fd)
            trusted_sddm_theme(root, clean)
        data = patch_section(raw or b"", "Theme", {"Current": theme})
        if data != (raw or b""):
            replace_regular(path, data, mode if mode is not None else 0o644)


def admin_program():
    functions = (sha, read_regular, replace_regular, installed_theme, patch_section,
                 trusted_system_path, trusted_sddm_theme, admin_sddm)
    return ("import hashlib, os, re, stat, tempfile\nfrom pathlib import Path\n"
            + f"BUILTIN_THEMES = {bundled_themes()!r}\n"
            + "\n".join(inspect.getsource(function) for function in functions) + "\nadmin_sddm()\n")


def lock_patch(raw, background, text, opacity):
    if not all(re.fullmatch(r"#[0-9A-Fa-f]{6}", value) for value in (background, text)):
        raise ValueError("Choose a background and text color in #RRGGBB format.")
    if type(opacity) is not int or not 0 <= opacity <= 100:
        raise ValueError("Enter opacity between 0 and 100 percent.")
    base = raw or b""
    tomllib.loads(base.decode())
    result = patch_section(base, "lock", {
        "background": f'"{background}"', "text": f'"{text}"',
        "background-alpha": format(opacity / 100, ".2f"),
    })
    actual = tomllib.loads(result.decode()).get("lock", {})
    if actual.get("background") != background or actual.get("text") != text or actual.get("background-alpha") != opacity / 100:
        raise ValueError("The lock settings need a standard [lock] TOML section before editing.")
    return result


def sddm_setting(config, key, include_primary=True):
    paths = [*sorted((config / "usr/lib/sddm/sddm.conf.d").glob("*.conf")),
             *sorted((config / "etc/sddm.conf.d").glob("*.conf"))]
    if include_primary:
        paths.append(config / "etc/sddm.conf")
    value = None
    for path in paths:
        try:
            override = section_value(path.read_bytes(), "Theme", key)
        except FileNotFoundError:
            continue
        if override is not None:
            value = override
    return value


def sddm_preview_asset(root, theme):
    """Return an installed screenshot or still background without loading theme code."""
    if not installed_theme(root, theme):
        return None, False
    folder = (root / theme).resolve()
    for name, section, key, screenshot in (
        ("metadata.desktop", "SddmGreeterTheme", "Screenshot", True),
        ("theme.conf.user", "General", "background", False),
        ("theme.conf", "General", "background", False),
    ):
        try:
            value = section_value((folder / name).read_bytes(), section, key)
        except (OSError, ValueError):
            continue
        if value:
            path = (folder / value.strip('"')).resolve()
            if path.is_relative_to(folder) and path.is_file() and path.suffix.lower() in {
                ".jpg", ".jpeg", ".png", ".webp", ".bmp"
            }:
                if screenshot:
                    try:
                        configured = section_value((folder / "theme.conf").read_bytes(), "General", "background")
                        if configured and (folder / configured.strip('"')).resolve() == path:
                            screenshot = False
                    except (OSError, ValueError):
                        pass
                return path, screenshot
    return None, False
