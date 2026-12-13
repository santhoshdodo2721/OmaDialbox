import hashlib
import difflib
import json
import os
import platform
import re
import shlex
import sqlite3
import stat
import subprocess
import tempfile
import time
import tomllib
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path

import fcntl

from .greeter import PALETTES
from .appearance import (
    AppearanceFile, AppearancePlan, admin_program, installed_theme, lock_patch, patch_section,
    read_appearance, replace_regular, sddm_setting, sha,
)

from .shell_config import ShellFile, idle_values, patch_idle, patch_property, read_file, shell_document
from .shortcuts import (
    ENTRY, BindingFile, action_name, edit_restriction, file_state, find_conflicts,
    managed_action, managed_entries, parse_combination, patch_binding, read_bindings, recorded_combination,
)


@dataclass(frozen=True)
class Setting:
    id: str
    label: str
    aliases: tuple[str, ...]
    values: str
    backend: str
    support: str
    verification: str
    administrator: bool = False
    reload: bool = False
    new_login: bool = False


CATALOG = (
    Setting("appearance.wallpaper", "Wallpaper", ("background", "desktop image", "video"),
            "JPEG, PNG, WebP, and Omarchy video formats", "Omarchy shell",
            "Omarchy 4.x on x86-64 with the supported wallpaper backend", "Shipped commands and persisted background link"),
    Setting("keyboard.shortcuts", "Shortcuts", ("bindings", "keys"), "Effective bindings",
            "Hyprland", "Omarchy 4.x Lua config on x86-64",
            "hyprctl configerrors and effective bindings", reload=True),
    Setting("lock.idle", "Idle timers", ("lock", "screensaver"), "Seconds; 0 disables a timer",
            "Omarchy shell", "Omarchy 4.x on x86-64 with shell.json v1",
            "Shell idle status and on-disk readback", reload=True),
)
IMAGES = frozenset(".jpg .jpeg .png .gif .bmp .webp".split())
VIDEOS = frozenset(".mp4 .m4v .mov .webm .mkv .avi".split())
MEDIA = IMAGES | VIDEOS
MEDIA_DEMUXERS = "image2,jpeg_pipe,png_pipe,gif,bmp_pipe,webp_pipe,mov,matroska,webm,avi"
WALLPAPER = CATALOG[0].id
POSITIONS = ("top", "bottom", "left", "right")


class ConfigError(Exception):
    pass


class AmbiguousWallpaper(ConfigError):
    def __init__(self, matches):
        super().__init__("Several wallpapers match. Choose a file.")
        self.matches = matches


def command(*args, timeout=12):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, check=False)
    if result.returncode:
        raise ConfigError(result.stderr.strip() or f"{args[0]} exited with {result.returncode}")
    return result.stdout.strip()


def attempt(*args):
    try:
        return command(*args)
    except (OSError, ConfigError, subprocess.TimeoutExpired):
        return None


def json_command(*args):
    try:
        return json.loads(attempt(*args) or "null")
    except ValueError:
        return None


def parse(text, folders):
    match = re.fullmatch(
        r"(?:set|change)\s+(?:my\s+|the\s+)?(?:wallpaper|background)\s+to\s*(.*)",
        text.strip(), re.IGNORECASE,
    )
    if not match:
        raise ConfigError('Try “Set my wallpaper to mountains.jpg”.')
    name = match[1].strip()
    if name and (name[0] in "\"'`") and name[-1] == name[0]:
        name = name[1:-1]
    if not name or "\x00" in name:
        raise ConfigError("Enter a wallpaper filename.")
    path = Path(name).expanduser()
    if path.is_file() and path.suffix.lower() in MEDIA:
        return path
    if path.name != name or path.suffix.lower() not in MEDIA:
        raise ConfigError(f"Wallpaper file unavailable: {path}")
    matches = sorted({
        candidate.resolve() for folder in folders if folder.is_dir()
        for candidate in folder.rglob("*")
        if candidate.name.casefold() == name.casefold() and candidate.is_file()
    })
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise AmbiguousWallpaper(matches)
    raise ConfigError(f"No wallpaper named {name} found in Pictures or Omarchy backgrounds.")


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def locked(path):
    flags = os.O_CREAT | os.O_RDWR | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_NONBLOCK
    fd = os.open(path, flags, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise ConfigError(f"Invalid lock file: {path}")
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


@dataclass(frozen=True)
class Wallpaper:
    link: str
    digest: str
    suffix: str


@dataclass(frozen=True)
class Plan:
    before: Wallpaper
    after: Wallpaper
    theme: str
    version: str
    operation: str
    source: Path | None = None
    live: bool = True


@dataclass(frozen=True)
class IdlePlan:
    before: ShellFile
    after: ShellFile
    path: Path
    version: str
    operation: str
    data: bytes
    diff: str
    live: bool = True
    setting: str = "Idle timers"


@dataclass(frozen=True)
class BindingPlan:
    before: BindingFile
    after: BindingFile
    path: Path
    version: str
    operation: str
    data: bytes
    diff: str
    live: bool
    combo: str = ""
    description: str | None = None
    command: str = ""
    conflicts: tuple = ()
    keycode: int = 0
    move_from: str = ""
    source_bind: dict | None = None


def digest(path, output=None):
    checksum = hashlib.sha256()
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ConfigError(f"Expected a regular media file: {path}")
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
            if output is not None:
                output.write(chunk)
    return checksum.hexdigest()


class Omarchy:
    def __init__(self):
        self.home = Path.home()
        self.config = Path(os.environ.get("XDG_CONFIG_HOME") or self.home / ".config")
        self.shell_config = self.home / ".config/omarchy/shell.json"
        self.bindings_file = self.home / ".config/hypr/bindings.lua"
        self.lock_style = self.home / ".config/omarchy/shell.toml"
        self.screensaver_text = self.home / ".config/omarchy/branding/screensaver.txt"
        self.system = Path("/")
        self.sddm_file = self.system / "etc/sddm.conf"
        self.sddm_themes = self.system / "usr/share/sddm/themes"
        self.current = self.home / ".local/state/omarchy/current"
        self.link = self.current / "background"
        self.defaults = Path(os.environ.get("OMARCHY_PATH") or "/usr/share/omarchy")
        self.version = attempt("omarchy", "version") or "Unavailable"
        self.architecture = platform.machine()
        self.runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")

    def supported_version(self):
        return (
            self.architecture == "x86_64"
            and re.fullmatch(r"v?4\.\d+\.\d+(?:-\d+)?", self.version.strip()) is not None
        )

    def writable(self):
        return (
            self.supported_version() and (self.defaults / "bin/omarchy-theme-bg-set").is_file()
            and self.link.is_symlink() and self.link.is_file()
        )

    def idle_status(self):
        status = json_command("omarchy", "shell", "idle", "status")
        if isinstance(status, dict) and all(type(status.get(key)) is int for key in ("lock", "screensaver")):
            return status

    def shell_writable(self):
        return self.supported_version() and self.shell_config.is_file() and not self.shell_config.is_symlink()

    def idle_writable(self):
        return (
            self.shell_writable()
            and (self.defaults / "shell/plugins/services/idle/Service.qml").is_file()
        )

    def layout_writable(self, section):
        return self.shell_writable() and (self.defaults / f"bin/omarchy-{section}").is_file()

    def bindings_writable(self):
        if not self.supported_version() or not self.bindings_file.is_file() or self.bindings_file.is_symlink():
            return False
        try:
            config = self.bindings_file.with_name("hyprland.lua").read_text()
            return re.search(r"""^\s*require\(\s*["']hypr\.bindings["']\s*\)""", config, re.MULTILINE) is not None
        except (OSError, UnicodeError):
            return False

    def shortcuts(self):
        result = json_command("hyprctl", "-j", "binds")
        if isinstance(result, list) and all(isinstance(item, dict) for item in result):
            return result

    def managed_shortcuts(self):
        if self.bindings_writable():
            try:
                raw, _ = read_bindings(self.bindings_file)
                return tuple(managed_entries(raw)[2])
            except (OSError, ValueError):
                pass
        return ()

    def shortcut_commands(self, bindings):
        if not bindings:
            return ()
        try:
            raw, _ = read_bindings(self.bindings_file)
            entries = managed_entries(raw)[2]
        except (OSError, ValueError):
            entries = {}
        stock = self.stock_binding_commands()
        return tuple(self.binding_action(bind, entries, stock)[1] for bind in bindings)

    def binding_action(self, bind, entries, stock):
        name = action_name(bind)
        if bind.get("dispatcher") == "exec" and isinstance(bind.get("arg"), str) and bind["arg"]:
            return name, bind["arg"]
        try:
            combo = recorded_combination(bind)
            own = managed_action(entries, combo)
            if own:
                return own
            return name, stock.get((parse_combination(combo), name), ("", ""))[1]
        except ValueError:
            return name, ""

    def theme(self):
        return (self.current / "theme.name").read_text().strip()

    def login_manager(self):
        for name in ("greetd", "sddm"):
            if attempt("systemctl", "is-active", f"{name}.service") == "active":
                return name
        unit = self.system / "etc/systemd/system/display-manager.service"
        if unit.is_symlink() and unit.resolve().name in {"greetd.service", "sddm.service"}:
            return unit.resolve().stem

    def sddm_writable(self):
        return (self.login_manager() == "sddm" and (self.system / "usr/bin/pkexec").is_file()
                and (sddm_setting(self.system, "ThemeDir") or "/usr/share/sddm/themes").rstrip("/")
                == "/usr/share/sddm/themes")

    def lock_writable(self):
        source = self.defaults / "shell/Commons/Color.qml"
        try:
            return self.supported_version() and "loadUserShell" in source.read_text() and not self.lock_style.is_symlink()
        except (OSError, UnicodeError):
            return False

    def screensaver_writable(self):
        if not self.supported_version():
            return False
        path = self.screensaver_text
        try:
            for parent in (path.parent.parent, path.parent):
                if parent.exists() and (parent.is_symlink() or not parent.is_dir()):
                    return False
            if path.is_symlink():
                return False
            return True
        except OSError:
            return False

    @staticmethod
    def animations_enabled():
        try:
            result = subprocess.run(("omarchy-hyprland-toggle-enabled", "no-animations"), capture_output=True,
                                    text=True, timeout=5, check=False)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if result.returncode in (0, 1):
            return result.returncode == 1
        return None

    @staticmethod
    def set_animations_enabled(enabled):
        if type(enabled) is not bool:
            raise ConfigError("Choose whether Omarchy animations should be on or off.")
        command("omarchy", "toggle", "animations", "on" if enabled else "off")
        if Omarchy.animations_enabled() is not enabled:
            raise ConfigError("Omarchy did not confirm the requested animation setting.")

    def appearance_status(self, login):
        result = {"sddm_theme": None, "sddm_themes": (), "lock_style": {}, "lock_writable": self.lock_writable(), "shell_text_size": 12,
                  "screensaver_text": "", "screensaver_writable": self.screensaver_writable(),
                  "animations_enabled": self.animations_enabled(),
                  "sddm_writable": False, "appearance_error": ""}
        try:
            if login == "sddm":
                result["sddm_theme"] = sddm_setting(self.system, "Current")
                result["sddm_themes"] = tuple(
                    sorted(path.name for path in self.sddm_themes.glob("*")
                           if installed_theme(self.sddm_themes, path.name))
                )
                result["sddm_writable"] = self.sddm_writable()
            if result["lock_writable"]:
                for path in (self.current / "theme/shell.toml", self.lock_style):
                    if path.is_file():
                        style = tomllib.loads(path.read_text())
                        result["lock_style"].update(style.get("lock", {}))
                        size = style.get("font", {}).get("base-size")
                        if type(size) is int:
                            result["shell_text_size"] = size
            raw, _ = read_appearance(self.screensaver_text, "screensaver")
            if raw is not None:
                result["screensaver_text"] = raw.decode("utf-8")
        except (OSError, ValueError, TypeError) as exc:
            result["appearance_error"] = str(exc)
        return result

    def appearance_state(self, path, kind):
        raw, state = read_appearance(path, kind)
        if kind == "screensaver":
            state = replace(state, animations=self.animations_enabled())
        return raw, state

    def switch_appearance(self, plan):
        kind = plan.before.appearance
        if self.appearance_state(plan.path, kind)[1] != plan.before:
            raise ConfigError(f"{plan.path.name} changed since review.")
        if kind == "sddm":
            if not self.sddm_writable():
                raise ConfigError("SDDM theme editing is unavailable for this login setup.")
            command("/usr/bin/pkexec", "/usr/bin/python", "-I", "-c", admin_program(),
                    plan.before.sha256 or "-", plan.after.override if plan.after.override is not None else "-",
                    timeout=125)
        else:
            if kind == "screensaver":
                if not self.screensaver_writable():
                    raise ConfigError("Screensaver branding is unavailable on this Omarchy setup.")
                plan.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                replace_regular(plan.path, plan.data if plan.after.sha256 is not None else None,
                                plan.after.mode)
            elif not self.lock_writable():
                raise ConfigError("The lock appearance override is unavailable.")
            else:
                plan.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                replace_regular(plan.path, plan.data if plan.after.sha256 is not None else None,
                                plan.after.mode)
            if plan.after.animations is not None and plan.before.animations != plan.after.animations:
                self.set_animations_enabled(plan.after.animations)
        observed = self.appearance_state(plan.path, kind)[1]
        if plan.after.animations is None:
            observed = replace(observed, animations=None)
        if observed != plan.after:
            raise ConfigError(f"{plan.path.name} on disk does not match the review.")

    def live(self):
        return attempt("omarchy", "shell", "shell", "ping") == "ok"

    def inspect(self):
        binds = self.shortcuts()
        shell_running = self.live()
        status = self.idle_status() if shell_running else None
        document = json_command("omarchy", "shell", "shell", "listShellConfig") if shell_running else None
        idle_error = ""
        if not isinstance(document, dict):
            document = {}
            for path in (self.shell_config, self.defaults / "config/omarchy/shell.json"):
                try:
                    document = shell_document(path.read_bytes())
                    break
                except FileNotFoundError:
                    continue
                except (ValueError, OSError) as exc:
                    idle_error = str(exc)
        if self.shell_config.is_file():
            try:
                shell_document(self.shell_config.read_bytes())
            except (OSError, ValueError) as exc:
                idle_error = str(exc)
        idle = {key: status[key] for key in ("lock", "screensaver")} if status else idle_values(document)
        login = self.login_manager()
        lua_locations = (self.home / ".config/hypr", self.config / "hypr")
        config_format = next((ext for ext in ("lua", "conf") if
                              any((folder / f"hyprland.{ext}").is_file() for folder in lua_locations)), None)
        return {
            "omarchy": self.version, "architecture": self.architecture,
            "hyprland": attempt("hyprctl", "version"),
            "config_format": config_format, "login_manager": login,
            "shell_running": shell_running, "omarchy_source": str(self.defaults),
            "wallpaper": str(self.link.resolve()) if self.link.is_symlink() else None,
            "wallpaper_writable": self.writable(),
            "shortcuts": binds, "shortcuts_writable": binds is not None and self.bindings_writable(),
            "managed_shortcuts": self.managed_shortcuts(),
            "shortcut_commands": self.shortcut_commands(binds),
            "idle": idle, "idle_error": idle_error,
            "idle_source": "live shell" if status else "configured",
            "idle_writable": not idle_error and self.idle_writable(),
            "layout_writable": {section: not idle_error and self.layout_writable(section)
                                for section in ("bar", "dock")},
            "stay_awake": status.get("stayAwake") if status else None,
            "bar": document.get("bar"), "dock": document.get("dock"),
            "monitors": json_command("hyprctl", "-j", "monitors"),
            **self.appearance_status(login),
        }

    def write_config(self, plan, reader):
        if reader(plan.path)[1] != plan.before:
            raise ConfigError(f"{plan.path.name} changed since review.")
        with tempfile.NamedTemporaryFile(dir=plan.path.parent, delete=False) as staged:
            path = Path(staged.name)
            try:
                staged.write(plan.data)
                staged.flush()
                os.fchmod(staged.fileno(), plan.after.mode)
                os.fsync(staged.fileno())
                if reader(plan.path)[1] != plan.before:
                    raise ConfigError(f"{plan.path.name} changed before writing.")
                os.replace(path, plan.path)
                sync_dir(plan.path.parent)
            finally:
                path.unlink(missing_ok=True)
        if reader(plan.path)[1] != plan.after:
            raise ConfigError(f"{plan.path.name} on disk does not match the review.")

    def switch_idle(self, plan, live):
        self.write_config(plan, read_file)
        if live:
            command("omarchy", "shell", "shell", "reloadConfig")
            document = shell_document(plan.data)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                status = self.idle_status()
                timers_match = status and (status["lock"], status["screensaver"]) == (
                    plan.after.lock, plan.after.screensaver
                )
                config_matches = json_command("omarchy", "shell", "shell", "listShellConfig") == document
                if config_matches and (plan.setting != "Idle timers" or timers_match):
                    return
                time.sleep(0.15)
            raise ConfigError("The shell did not report the reviewed configuration.")

    def check_hyprland_errors(self):
        errors = command("hyprctl", "configerrors")
        if errors:
            raise ConfigError(f"Hyprland reported config errors.\n{errors}")

    def switch_bindings(self, plan):
        self.write_config(plan, read_bindings)
        if not plan.live:
            return
        result = command("hyprctl", "reload")
        if result != "ok":
            raise ConfigError(f"Hyprland could not reload its configuration. {result}")
        self.check_hyprland_errors()
        active = self.shortcuts()
        if active is None:
            raise ConfigError("Hyprland did not report its active shortcuts.")
        if plan.combo and plan.description is not None:
            matches = find_conflicts(active, plan.combo, plan.keycode)
            if len(matches) != 1 or matches[0].get("description") != plan.description:
                raise ConfigError("Hyprland did not register exactly one matching shortcut.")
            if (plan.move_from and parse_combination(plan.move_from) != parse_combination(plan.combo)
                    and any(action_name(item) == action_name(plan.source_bind)
                            for item in find_conflicts(active, plan.move_from))):
                raise ConfigError("Hyprland still reports this action at its old shortcut.")

    def stock_binding_commands(self):
        commands = {}
        for path in (self.defaults / "default/hypr/bindings").glob("*.lua"):
            try:
                source = path.read_text()
            except (OSError, UnicodeError):
                continue
            for match in re.finditer(r'^\s*o\.bind\("([^"]+)", "([^"]+)", (.+?)\)\s*$', source, re.MULTILINE):
                try:
                    key = parse_combination(match[1]), match[2]
                except ValueError:
                    continue
                dispatcher = re.sub(r", {\s*(?:(?:locked|release|repeating)\s*=\s*true\s*,?\s*)+\}$", "", match[3])
                helper = re.fullmatch(r'\{\s*(menu|panel|audio|brightness|launch)\s*=\s*"([A-Za-z0-9_. -]+)"\s*\}', dispatcher)
                if helper:
                    kind, value = helper.groups()
                    args = {
                        "menu": ("omarchy-menu", "toggle", value),
                        "panel": ("omarchy-shell", "shell", "toggle", value),
                        "audio": ("omarchy-audio-output-volume", value),
                        "brightness": ("omarchy-brightness-display", "+5%" if value == "raise" else "5%-"),
                        "launch": ("uwsm-app", "--", *value.split()),
                    }[kind]
                    commands[key] = match[1], shlex.join(args)
                    continue
                route = re.fullmatch(r'\{\s*omarchy\s*=\s*"([a-z0-9-]+(?: [a-z0-9-]+)*)"\s*\}', dispatcher)
                if route:
                    binary, *args = route[1].split()
                    if (self.defaults / f"bin/omarchy-launch-{binary}").is_file():
                        commands[key] = match[1], shlex.join([f"omarchy-launch-{binary}", *args])
                elif dispatcher == "o.launch_terminal()":
                    commands[key] = match[1], "omarchy-launch-terminal"
                elif re.fullmatch(
                    r'hl\.dsp(?:\.[a-z_]+)+\((?:\s*(?:"[A-Za-z0-9_:+ -]+"|'
                    r'\{\s*[a-z_]+\s*=\s*(?:"[A-Za-z0-9_:+ -]+"|true|false)'
                    r'(?:\s*,\s*[a-z_]+\s*=\s*(?:"[A-Za-z0-9_:+ -]+"|true|false))*\s*\}))?\s*\)',
                    dispatcher,
                ):
                    commands[key] = match[1], shlex.join(("hyprctl", "dispatch", dispatcher))
                elif re.fullmatch(r'"[^"\\]+"', dispatcher):
                    commands[key] = match[1], dispatcher[1:-1]
            if path.name == "tiling.lua":
                for modifiers, title, expression, template in (
                    ("SUPER", "Switch to workspace", "focus({})", 'o.workspaces.focus(workspace)'),
                    ("SUPER + SHIFT", "Move window to workspace", "move_window({})", 'o.workspaces.move_window(workspace)'),
                    ("SUPER + SHIFT + ALT", "Move window silently to workspace", "move_window({}, false)",
                     'o.workspaces.move_window(workspace, false)'),
                ):
                    if template not in source:
                        continue
                    for slot in range(1, 11):
                        combo = f"{modifiers} + code:{slot + 9}"
                        commands[parse_combination(combo), f"{title} {slot}"] = (
                            combo, shlex.join(("hyprctl", "eval", f"o.workspaces.{expression.format(slot)}()"))
                        )
        return commands

    def read(self):
        raw = os.readlink(self.link)
        target = self.link.resolve(strict=True)
        if not target.is_file():
            raise ConfigError(f"Wallpaper target is unavailable: {target}")
        return Wallpaper(raw, digest(target), target.suffix.lower())

    def replace_link(self, raw):
        with tempfile.TemporaryDirectory(dir=self.current) as directory:
            staged = Path(directory) / "background"
            staged.symlink_to(raw)
            os.replace(staged, self.link)
            sync_dir(self.current)

    def switch(self, expected, target, value, live, theme):
        if self.read_if_present() != expected or self.theme() != theme:
            raise ConfigError("Wallpaper changed since review. Review it again.")
        if live:
            command("omarchy", "theme", "bg", "set", str(target))
        minor = int(self.version.strip().lstrip("v").split(".")[1])
        if live and minor < 6:
            # Omarchy 4.0–4.5 dispatches background IPC in quiet mode.
            # A second, checked set is a no-op when the same path is selected.
            command("omarchy", "shell", "background", "set", str(target))
        elif live:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                selected = attempt("omarchy", "shell", "shell", "selectedBackground")
                ready = attempt("omarchy", "shell", "shell", "themeIntroBusy")
                if selected == str(target) and ready == "ready" and self.link.resolve() == target:
                    break
                time.sleep(0.2)
            else:
                raise ConfigError("The Omarchy shell did not confirm the wallpaper selection.")
        with locked((self.runtime if self.runtime.is_dir() else Path("/tmp")) /
                    "omarchy-theme-set.lock"):
            if self.theme() != theme:
                raise ConfigError("The active theme changed during the operation.")
            if live:
                if self.link.resolve() != target:
                    raise ConfigError("Wallpaper changed during verification.")
            elif self.read_if_present() != expected:
                raise ConfigError("Wallpaper changed before the offline write.")
            if os.readlink(self.link) != value.link:
                self.replace_link(value.link)
            if self.read() != value:
                raise ConfigError("Wallpaper on disk does not match the reviewed value.")
            sync_dir(self.current)

    def read_if_present(self):
        try:
            return self.read()
        except FileNotFoundError:
            return None

    def folders(self):
        return (self.home / "Pictures", self.config / "omarchy/backgrounds",
                self.current / "theme/backgrounds")


class Recovery:
    def __init__(self, backend, state=None):
        self.backend = backend
        self.state = state or Path(
            os.environ.get("XDG_STATE_HOME") or backend.home / ".local/state"
        ) / "omarchy-configurator"
        self.objects = self.state / "objects"

    @staticmethod
    def private_directory(path):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = path.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ConfigError(f"Snapshot storage must be a private directory owned by you: {path}")

    @contextmanager
    def database(self):
        self.private_directory(self.state)
        self.private_directory(self.objects)
        with locked(self.state / "operation.lock"):
            index = self.state / "snapshots.sqlite3"
            fd = os.open(index, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            try:
                info = os.fstat(fd)
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
                    raise ConfigError("Refusing an untrusted snapshot index.")
                if stat.S_IMODE(info.st_mode) != 0o600:
                    os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
            with closing(sqlite3.connect(index)) as db:
                db.executescript("""
                    CREATE TABLE IF NOT EXISTS snapshots (
                        id INTEGER PRIMARY KEY, name TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP,
                        version TEXT, theme TEXT, metadata TEXT, wallpaper TEXT, retained INTEGER NOT NULL DEFAULT 1
                    );
                    CREATE TABLE IF NOT EXISTS journal (
                        slot INTEGER PRIMARY KEY CHECK(slot = 1), snapshot INTEGER, desired TEXT,
                        target TEXT
                    );
                    CREATE TABLE IF NOT EXISTS state (
                        key TEXT PRIMARY KEY, value INTEGER NOT NULL
                    );
                    INSERT OR IGNORE INTO state SELECT 'next_snapshot', coalesce(max(id), 0) + 1 FROM snapshots;
                """)
                if "retained" not in {column[1] for column in db.execute("PRAGMA table_info(snapshots)")}:
                    with db:
                        db.execute("ALTER TABLE snapshots ADD COLUMN retained INTEGER NOT NULL DEFAULT 1")
                with db:
                    db.execute("DELETE FROM snapshots WHERE retained = 0 AND id NOT IN (SELECT snapshot FROM journal)")
                yield db

    def media(self, value):
        if not re.fullmatch(r"[a-f0-9]{64}", value.digest) or value.suffix not in MEDIA:
            raise ConfigError("Unsupported wallpaper asset in snapshot.")
        return self.objects / (value.digest + value.suffix)

    def archive(self, source, value):
        destination = self.media(value)
        if destination.is_file() and digest(destination) == value.digest:
            return destination
        with tempfile.NamedTemporaryFile(dir=self.objects, delete=False) as staged:
            staging = Path(staged.name)
            try:
                if digest(source, staged) != value.digest:
                    raise ConfigError("Wallpaper file changed since review.")
                staged.flush()
                os.fsync(staged.fileno())
                os.replace(staging, destination)
                sync_dir(self.objects)
            finally:
                staging.unlink(missing_ok=True)
        return destination

    def snapshot(self, db, name, value, theme, retained=True):
        self.archive(self.backend.link.resolve(strict=True), value)
        if self.backend.read() != value or self.backend.theme() != theme:
            raise ConfigError("The desktop changed while taking the snapshot.")
        info = self.backend.link.lstat()
        metadata = {
            "setting": WALLPAPER, "link_mode": stat.S_IMODE(info.st_mode),
            "uid": info.st_uid, "gid": info.st_gid,
            "architecture": self.backend.architecture,
            "hyprland": attempt("hyprctl", "version"),
        }
        return self.record_snapshot(db, name, value, theme, metadata, retained)

    def record_snapshot(self, db, name, value, theme, metadata, retained):
        with db:
            ident = db.execute("SELECT value FROM state WHERE key = 'next_snapshot'").fetchone()[0]
            db.execute("UPDATE state SET value = ? WHERE key = 'next_snapshot'", (ident + 1,))
            db.execute(
                """INSERT INTO snapshots(id, name, version, theme, metadata, wallpaper, retained)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (ident, name, self.backend.version, theme, json.dumps(metadata), json.dumps(asdict(value)), retained),
            )
            return ident

    def shell_object(self, value):
        if not re.fullmatch(r"[a-f0-9]{64}", value.sha256):
            raise ConfigError("Invalid configuration snapshot.")
        suffix = ".lua" if isinstance(value, BindingFile) else ".toml" if isinstance(value, AppearanceFile) else ".json"
        return self.objects / (value.sha256 + suffix)

    def snapshot_config(self, db, name, raw, value, retained):
        if isinstance(value, AppearanceFile):
            area = "Screensaver" if value.appearance == "screensaver" else "SDDM theme" if value.appearance == "sddm" else "Desktop appearance" if value.appearance == "desktop" else "Lock appearance"
            if value.appearance == "sddm" or value.sha256 is None:
                return self.record_snapshot(db, name, value, area, {"setting": value.appearance}, retained)
        destination = self.shell_object(value)
        if not destination.is_file() or digest(destination) != value.sha256:
            with tempfile.NamedTemporaryFile(dir=self.objects, delete=False) as staged:
                path = Path(staged.name)
                try:
                    staged.write(raw)
                    staged.flush()
                    os.fsync(staged.fileno())
                    os.replace(path, destination)
                    sync_dir(self.objects)
                finally:
                    path.unlink(missing_ok=True)
        if isinstance(value, BindingFile):
            return self.record_snapshot(db, name, value, "Shortcuts", {"setting": "keyboard.shortcuts"}, retained)
        if isinstance(value, AppearanceFile):
            return self.record_snapshot(db, name, value, area, {"setting": value.appearance}, retained)
        return self.record_snapshot(db, name, value, "Shell config", {"setting": "lock.idle"}, retained)

    def first_snapshot(self, db, value, theme):
        if not db.execute("SELECT 1 FROM state WHERE key = 'first_snapshot'").fetchone():
            if not db.execute("SELECT 1 FROM snapshots WHERE name = 'First run'").fetchone():
                self.snapshot(db, "First run", value, theme)
            with db:
                db.execute("INSERT INTO state VALUES ('first_snapshot', 1)")

    def initialize(self):
        if self.backend.writable() or (self.state / "snapshots.sqlite3").is_file():
            with self.database() as db:
                self.recover(db)
                if self.backend.writable():
                    self.first_snapshot(db, self.backend.read(), self.backend.theme())

    def save(self, name):
        self.require_writes()
        if not name.strip():
            raise ConfigError("Enter a snapshot name.")
        with self.database() as db:
            self.recover(db)
            return self.snapshot(db, name.strip(), self.backend.read(), self.backend.theme())

    def snapshots(self):
        if not (self.state / "snapshots.sqlite3").is_file():
            return []
        with self.database() as db:
            return list(db.execute(
                "SELECT id, name, created, version, theme FROM snapshots WHERE retained = 1 ORDER BY id DESC"
            ))

    def pending_snapshot(self):
        index = self.state / "snapshots.sqlite3"
        if not index.is_file():
            return None
        with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT snapshot FROM journal").fetchone()
        return row[0] if row else None

    def delete_snapshot(self, ident):
        with self.database() as db:
            if db.execute("SELECT 1 FROM journal WHERE snapshot = ?", (ident,)).fetchone():
                raise ConfigError("This snapshot is needed for an unfinished operation. Run recovery first.")
            value, _, _ = self.get(db, ident)
            with db:
                db.execute("DELETE FROM snapshots WHERE id = ?", (ident,))
            self.discard_config_copy(db, value)

    def discard_config_copy(self, db, value):
        if isinstance(value, AppearanceFile) and value.appearance != "sddm" and value.sha256:
            if not db.execute(
                """SELECT 1 FROM snapshots WHERE json_extract(wallpaper, '$.appearance') IN ('lock', 'desktop', 'screensaver')
                   AND json_extract(wallpaper, '$.sha256') = ? LIMIT 1""", (value.sha256,)
            ).fetchone():
                try:
                    self.shell_object(value).unlink(missing_ok=True)
                except OSError:
                    pass
            return
        if isinstance(value, (ShellFile, BindingFile)) and not db.execute(
            """SELECT 1 FROM snapshots WHERE json_extract(wallpaper, '$.sha256') = ?
               AND (json_type(wallpaper, '$.lock') IS NOT NULL) = ? LIMIT 1""",
            (value.sha256, isinstance(value, ShellFile)),
        ).fetchone():
            try:
                self.shell_object(value).unlink(missing_ok=True)
            except OSError:
                # The deleted restore point is gone. A cache cleanup failure
                # does not change the committed desktop or re-create the point.
                pass

    def original_or_copy(self, value):
        original = (self.backend.link.parent / value.link).resolve()
        if original.is_file() and digest(original) == value.digest:
            return original, value
        asset = self.media(value)
        if not asset.is_file() or digest(asset) != value.digest:
            raise ConfigError("The wallpaper asset in this snapshot is missing or damaged.")
        return asset, Wallpaper(str(asset), value.digest, value.suffix)

    def get(self, db, ident, include_temporary=False):
        row = db.execute(
            "SELECT wallpaper, version, theme FROM snapshots WHERE id = ? AND (retained = 1 OR ?)",
            (ident, include_temporary),
        ).fetchone()
        if row is None:
            raise ConfigError(f"Snapshot {ident} does not exist.")
        value, version, theme = row
        data = json.loads(value)
        cls = (AppearanceFile if "appearance" in data else ShellFile if "lock" in data
               else BindingFile if "sha256" in data else Wallpaper)
        return cls(**data), version, theme

    def require_writes(self):
        if not self.backend.writable():
            raise ConfigError("Wallpaper editing requires Omarchy 4.x on x86-64, the supported wallpaper backend, and a readable current wallpaper.")

    def preview(self, source):
        self.require_writes()
        source = source.expanduser().resolve(strict=True)
        if source.suffix.lower() not in MEDIA or not source.is_file():
            raise ConfigError("Choose a supported image or video file.")
        value = Wallpaper("", digest(source), source.suffix.lower())
        try:
            command("ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
                    "-format_whitelist", MEDIA_DEMUXERS, "-i", str(source),
                    "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-")
        except (OSError, subprocess.TimeoutExpired, ConfigError) as exc:
            reason = str(exc).splitlines()[0] if str(exc).strip() else "No readable image or video frame."
            raise ConfigError(f"Could not decode wallpaper media: {reason}") from exc
        after = Wallpaper(str(self.media(value)), value.digest, value.suffix)
        return Plan(self.backend.read(), after, self.backend.theme(), self.backend.version, "Apply",
                    source, self.backend.live())

    def preview_idle(self, key, seconds):
        if not self.backend.idle_writable():
            raise ConfigError("Timer editing requires a supported Omarchy setup and a user shell.json.")
        raw, before = read_file(self.backend.shell_config)
        changed = patch_idle(raw, key, seconds)
        return self.preview_shell(raw, before, changed, "Idle timers")

    def preview_layout(self, section, key, value):
        allowed = {("bar", "position"): POSITIONS, ("dock", "position"): POSITIONS,
                   ("dock", "autohide"): (True, False)}
        if (section, key) not in allowed or value not in allowed[section, key]:
            raise ConfigError("Choose a supported bar or dock setting.")
        if not self.backend.layout_writable(section):
            raise ConfigError(f"Could not find the {section} command or an editable shell.json.")
        raw, before = read_file(self.backend.shell_config)
        return self.preview_shell(raw, before, patch_property(raw, section, key, value),
                                  f"{section.capitalize()} {key}")

    def preview_shell(self, raw, before, changed, setting):
        after = ShellFile(hashlib.sha256(changed).hexdigest(), before.mode,
                          **idle_values(shell_document(changed)))
        return self.idle_plan(raw, before, changed, after, "Apply", setting)

    def idle_plan(self, raw, before, data, after, operation, setting="Shell config"):
        diff = "".join(difflib.unified_diff(
            raw.decode().splitlines(keepends=True), data.decode().splitlines(keepends=True),
            fromfile="current shell.json", tofile="reviewed shell.json", n=2,
        ))
        return IdlePlan(before, after, self.backend.shell_config, self.backend.version, operation,
                        data, diff, self.backend.live(), setting)

    def binding_plan(self, raw, before, data, after, operation, live, **change):
        diff = "".join(difflib.unified_diff(
            raw.decode().splitlines(keepends=True), data.decode().splitlines(keepends=True),
            fromfile="current bindings.lua", tofile="reviewed bindings.lua", n=2,
        ))
        return BindingPlan(before, after, self.backend.bindings_file, self.backend.version,
                           operation, data, diff, live, **change)

    def preview_binding(self, combo, description=None, shell_command="", keycode=0, move_from="",
                        expected_source=None):
        if not self.backend.bindings_writable():
            raise ConfigError("A supported Omarchy Lua setup that loads hypr.bindings is required.")
        original = self.backend.shortcuts()
        if original is None:
            raise ConfigError("Open OmaDialbox from the active Hyprland session to check for shortcut conflicts.")
        self.backend.check_hyprland_errors()
        raw, before = read_bindings(self.backend.bindings_file)
        conflicts = find_conflicts(original, combo, keycode)
        source_bind = None
        entries = managed_entries(raw)[2]
        stock = self.backend.stock_binding_commands() if move_from or conflicts else {}

        def registered_keys(bind):
            reported = recorded_combination(bind)
            signature = parse_combination(reported)
            if signature in entries:
                return ENTRY.fullmatch(entries[signature])[1].decode()
            if bind.get("dispatcher") in {"__lua", "lua"}:
                return stock.get((signature, action_name(bind)), (reported, ""))[0]
            return reported

        if move_from:
            sources = find_conflicts(original, move_from)
            if len(sources) != 1:
                raise ConfigError("Only a single global action can be moved. The selected shortcut has changed or is shared.")
            source_bind = sources[0]
            if expected_source is not None and source_bind != expected_source:
                raise ConfigError("The shortcut changed while it was open. Refresh and edit it again.")
            if restriction := edit_restriction(source_bind):
                raise ConfigError(restriction)
            move_from = recorded_combination(source_bind)
            previous_label, previous_command = self.backend.binding_action(
                source_bind, entries, stock
            )
            if description is None:
                description, shell_command = previous_label, previous_command
            if not shell_command:
                raise ConfigError("Enter a replacement command for this custom Hyprland action.")
        lua_combo = combo
        if description is not None and conflicts:
            forms = {registered_keys(bind) for bind in conflicts}
            if len(forms) != 1:
                raise ConfigError("This combination matches several key names. Select an exact shortcut from the list.")
            lua_combo = forms.pop()
        if description is not None:
            description, shell_command = description.strip(), shell_command.strip()
        moved = move_from and parse_combination(move_from) != parse_combination(combo)
        options = []
        if source_bind:
            if source_bind.get("locked") and shell_command == previous_command:
                options.append("locked")
            if source_bind.get("release"):
                options.append("release")
            if source_bind.get("repeat") or source_bind.get("repeating"):
                options.append("repeating")
        data = patch_binding(raw, lua_combo, description, shell_command, registered_keys(source_bind) if moved else "",
                             options)
        if (move_from and not moved and description == previous_label and shell_command == previous_command):
            data = raw
        return self.binding_plan(raw, before, data, file_state(data, before.mode), "Apply", True,
                                 combo=combo, description=description, command=shell_command,
                                 conflicts=conflicts, keycode=keycode, move_from=move_from, source_bind=source_bind)

    def binding_restore(self, saved, raw, before):
        data = self.shell_object(saved).read_bytes()
        if file_state(data, saved.mode) != saved:
            raise ConfigError("The archived shortcut file is damaged.")
        return self.binding_plan(raw, before, data, saved, "Restore", self.backend.shortcuts() is not None)

    def preview_sddm(self, theme):
        if not self.backend.sddm_writable() or not (installed_theme(self.backend.sddm_themes, theme) or theme in PALETTES):
            raise ConfigError("Select an installed SDDM theme on a machine configured to use SDDM.")
        path = self.backend.sddm_file
        raw, before = read_appearance(path, "sddm")
        return self.sddm_plan(raw, before, theme, "Apply")

    def sddm_plan(self, raw, before, theme, operation):
        backend = self.backend
        inherited = sddm_setting(backend.system, "Current", include_primary=False)
        if theme not in (None, "") and not (installed_theme(backend.sddm_themes, theme.rstrip("/")) or theme in PALETTES):
            raise ConfigError("The SDDM theme in this snapshot is no longer installed.")
        data = patch_section(raw or b"", "Theme", {"Current": theme})
        after = AppearanceFile("sddm", sha(data) if data or raw is not None else None, before.mode, theme)
        label = lambda name: (name if name is not None else inherited) or "Default greeter"
        return self.appearance_plan(backend.sddm_file, raw, before, data, after, operation,
                                    label(before.override), label(theme))

    def preview_shell_text_size(self, size):
        if not self.backend.lock_writable():
            raise ConfigError("This Omarchy shell does not support user appearance overrides.")
        if type(size) is not int or not 9 <= size <= 20:
            raise ConfigError("Choose a shell text size from 9 to 20 pixels.")
        path = self.backend.lock_style
        raw, before = read_appearance(path, "desktop")
        document = tomllib.loads((raw or b"").decode())
        data = patch_section(raw or b"", "font", {"base-size": str(size)})
        if tomllib.loads(data.decode()).get("font", {}).get("base-size") != size:
            raise ConfigError("The override needs a standard [font] TOML section.")
        previous = document.get("font", {}).get("base-size", "Theme default")
        return self.appearance_plan(path, raw, before, data, AppearanceFile("desktop", sha(data), before.mode),
                                    "Apply", str(previous), f"{size} px")

    def preview_lock_style(self, background, text, opacity):
        if not self.backend.lock_writable():
            raise ConfigError("This Omarchy shell does not support the user lock appearance override.")
        path = self.backend.lock_style
        raw, before = read_appearance(path, "lock")
        data = lock_patch(raw, background, text, opacity)
        after = AppearanceFile("lock", sha(data), before.mode)
        return self.appearance_plan(path, raw, before, data, after, "Apply",
                                    "Current lock style", f"{background} background, {text} text, {opacity}% opacity")

    def preview_screensaver(self, text, animations_enabled):
        if not self.backend.screensaver_writable():
            raise ConfigError("Screensaver branding is unavailable on this Omarchy setup.")
        if not isinstance(text, str) or "\x00" in text or len(text.encode("utf-8")) > 100_000:
            raise ConfigError("Screensaver text must be valid UTF-8 and no larger than 100 KB.")
        current_animations = self.backend.animations_enabled()
        if animations_enabled is not None and current_animations is None:
            raise ConfigError("Omarchy cannot report whether desktop animations are enabled.")
        if animations_enabled is not None and type(animations_enabled) is not bool:
            raise ConfigError("Choose whether Omarchy animations should be on or off.")
        path = self.backend.screensaver_text
        raw, before = read_appearance(path, "screensaver")
        before = AppearanceFile("screensaver", before.sha256, before.mode,
                                animations=current_animations)
        data = text.encode("utf-8")
        after = AppearanceFile("screensaver", sha(data), before.mode,
                               animations=animations_enabled)
        return self.appearance_plan(path, raw, before, data, after, "Apply",
                                    "Current screensaver", "Updated screensaver and animation setting")

    def appearance_plan(self, path, raw, before, data, after, operation, before_label, after_label):
        diff = "".join(difflib.unified_diff((raw or b"").decode().splitlines(keepends=True),
                                            data.decode().splitlines(keepends=True),
                                            fromfile=f"current {path.name}", tofile=f"reviewed {path.name}", n=2))
        return AppearancePlan(before, after, path, self.backend.version, operation, data,
                              diff, before_label, after_label)

    def appearance_restore(self, saved, raw, before):
        if saved.appearance == "sddm":
            return self.sddm_plan(raw, before, saved.override, "Restore")
        data = self.shell_object(saved).read_bytes() if saved.sha256 is not None else b""
        if saved.sha256 is not None and sha(data) != saved.sha256:
            raise ConfigError("The archived lock appearance file is damaged.")
        path = self.backend.screensaver_text if saved.appearance == "screensaver" else self.backend.lock_style
        if saved.appearance == "screensaver":
            animations = self.backend.animations_enabled()
            if saved.animations is not None and animations is None:
                raise ConfigError("Omarchy cannot report whether desktop animations are enabled.")
            before = AppearanceFile("screensaver", before.sha256, before.mode, animations=animations)
        return self.appearance_plan(path, raw, before, data, saved,
                                    "Restore", "Current shell appearance", "Snapshot shell appearance")

    def restore_preview(self, ident):
        with self.database() as db:
            saved, version, theme = self.get(db, ident)
        if version != self.backend.version:
            raise ConfigError(f"This snapshot requires Omarchy {version}.")
        if isinstance(saved, AppearanceFile):
            path = (self.backend.sddm_file if saved.appearance == "sddm" else
                    self.backend.screensaver_text if saved.appearance == "screensaver" else
                    self.backend.lock_style)
            raw, before = read_appearance(path, saved.appearance)
            return self.appearance_restore(saved, raw, before)
        if isinstance(saved, BindingFile):
            if not self.backend.bindings_writable():
                raise ConfigError("This shortcut snapshot requires its original Omarchy Lua adapter.")
            raw, before = read_bindings(self.backend.bindings_file)
            return self.binding_restore(saved, raw, before)
        if isinstance(saved, ShellFile):
            if not self.backend.supported_version():
                raise ConfigError("Shell config restore requires Omarchy 4.x on x86-64.")
            raw, before = read_file(self.backend.shell_config)
            data = self.shell_object(saved).read_bytes()
            if hashlib.sha256(data).hexdigest() != saved.sha256:
                raise ConfigError("The archived shell config is damaged.")
            return self.idle_plan(raw, before, data, saved, "Restore")
        self.require_writes()
        if theme != self.backend.theme():
            raise ConfigError(f"Switch to the snapshot’s theme ({theme}) before restoring.")
        _, after = self.original_or_copy(saved)
        return Plan(self.backend.read(), after, theme, version, "Restore", live=self.backend.live())

    def recover(self, db):
        pending = db.execute("SELECT snapshot, desired, target FROM journal").fetchone()
        if pending is None:
            return
        ident, desired_json, target = pending
        previous, version, theme = self.get(db, ident, include_temporary=True)
        if isinstance(previous, AppearanceFile):
            if version != self.backend.version:
                raise ConfigError(f"Interrupted appearance change. Snapshot {ident} requires Omarchy {version}.")
            path = (self.backend.screensaver_text if previous.appearance == "screensaver" else
                    self.backend.sddm_file if previous.appearance == "sddm" else self.backend.lock_style)
            raw, current = self.backend.appearance_state(path, previous.appearance)
            desired = AppearanceFile(**json.loads(desired_json))
            if current not in (previous, desired) and not (previous.appearance == "screensaver"
                    and replace(current, animations=desired.animations) == desired
                    and current.animations == previous.animations):
                raise ConfigError(f"{path.name} changed externally. Review snapshot {ident} before recovering.")
            if current != previous:
                self.backend.switch_appearance(self.appearance_restore(previous, raw, current))
            self.finish_transaction(db, ident)
            return
        if isinstance(previous, BindingFile):
            if version != self.backend.version or not self.backend.bindings_writable():
                raise ConfigError(f"Interrupted shortcut operation. Snapshot {ident} requires Omarchy {version}.")
            raw, current = read_bindings(self.backend.bindings_file)
            desired = BindingFile(**json.loads(desired_json))
            if current not in (previous, desired):
                raise ConfigError(f"bindings.lua changed externally. Review snapshot {ident} before recovering.")
            self.backend.switch_bindings(self.binding_restore(previous, raw, current))
            self.finish_transaction(db, ident)
            return
        if isinstance(previous, ShellFile):
            if version != self.backend.version or not self.backend.supported_version():
                raise ConfigError(f"Interrupted operation. Snapshot {ident} requires Omarchy {version}.")
            raw, current = read_file(self.backend.shell_config)
            desired = ShellFile(**json.loads(desired_json))
            if current not in (previous, desired):
                raise ConfigError(f"Shell config changed externally. Review snapshot {ident} before recovering.")
            data = self.shell_object(previous).read_bytes()
            if hashlib.sha256(data).hexdigest() != previous.sha256:
                raise ConfigError("The recovery shell config is damaged.")
            plan = self.idle_plan(raw, current, data, previous, "Restore")
            self.backend.switch_idle(plan, plan.live)
            self.finish_transaction(db, ident)
            return
        self.require_writes()
        if version != self.backend.version or theme != self.backend.theme():
            raise ConfigError(f"Interrupted operation. Snapshot {ident} requires Omarchy {version} and theme {theme}.")
        current = self.backend.read_if_present()
        desired = Wallpaper(**json.loads(desired_json))
        if current != previous:
            intermediate = Wallpaper(target, desired.digest, desired.suffix)
            if current not in (desired, intermediate):
                raise ConfigError(f"Wallpaper changed externally. Review snapshot {ident} before recovering.")
        # Reassert the previous selection even if the link still matches. A live
        # shell can have accepted an asynchronous change before the link moved.
        before_target, before_value = self.original_or_copy(previous)
        self.backend.switch(current, before_target, before_value, self.backend.live(), theme)
        self.finish_transaction(db, ident)

    def recover_pending(self):
        with self.database() as db:
            self.recover(db)

    def apply(self, plan, keep_snapshot=True):
        if isinstance(plan, AppearancePlan):
            return self.apply_appearance(plan, keep_snapshot)
        if isinstance(plan, BindingPlan):
            return self.apply_bindings(plan, keep_snapshot)
        if isinstance(plan, IdlePlan):
            return self.apply_idle(plan, keep_snapshot)
        self.require_writes()
        with self.database() as db:
            self.recover(db)
            if (self.backend.read(), self.backend.theme(), self.backend.version) != (
                plan.before, plan.theme, plan.version
            ):
                raise ConfigError("The desktop changed since review. Review the current value again.")
            live = self.backend.live()
            if live != plan.live:
                raise ConfigError("The Omarchy shell connection changed. Review the change again.")
            if plan.source:
                target = self.archive(plan.source, plan.after)
            else:
                target, resolved = self.original_or_copy(plan.after)
                if resolved != plan.after:
                    raise ConfigError("The restore asset changed since review. Review it again.")
            if plan.before == plan.after:
                return None
            ident = self.snapshot(db, f"Before {plan.operation.lower()}", plan.before, plan.theme, keep_snapshot)
            self.transact(db, ident, plan.after, target, "wallpaper",
                          lambda: self.backend.switch(plan.before, target, plan.after, live, plan.theme))
            return ident if keep_snapshot else 0

    def apply_idle(self, plan, keep_snapshot):
        if not self.backend.supported_version() or plan.version != self.backend.version:
            raise ConfigError("The shell configuration adapter changed since review.")
        with self.database() as db:
            self.recover(db)
            raw, current = read_file(self.backend.shell_config)
            if current != plan.before:
                raise ConfigError("Shell config changed since review.")
            if plan.before == plan.after:
                return None
            live = self.backend.live()
            if live != plan.live:
                raise ConfigError("The Omarchy shell connection changed. Review the change again.")
            if live and plan.setting == "Idle timers" and self.backend.idle_status() is None:
                raise ConfigError("The Omarchy shell is running, but the idle service did not answer.")
            ident = self.snapshot_config(db, f"Before {plan.operation.lower()} · {plan.setting}",
                                         raw, current, keep_snapshot)
            self.transact(db, ident, plan.after, plan.path, "shell config",
                          lambda: self.backend.switch_idle(plan, live))
            return ident if keep_snapshot else 0

    def apply_bindings(self, plan, keep_snapshot):
        if plan.version != self.backend.version or not self.backend.bindings_writable():
            raise ConfigError("The Omarchy shortcut adapter changed since review.")
        with self.database() as db:
            self.recover(db)
            raw, current = read_bindings(self.backend.bindings_file)
            if current != plan.before:
                raise ConfigError("bindings.lua changed since review.")
            active = self.backend.shortcuts()
            if plan.live != (active is not None):
                raise ConfigError("The Hyprland connection changed. Review the shortcut again.")
            if plan.combo:
                if find_conflicts(active, plan.combo, plan.keycode) != plan.conflicts:
                    raise ConfigError("Shortcuts changed since review. Check the conflicts again.")
                if plan.move_from and find_conflicts(active, plan.move_from) != (plan.source_bind,):
                    raise ConfigError("The original shortcut changed since review.")
                self.backend.check_hyprland_errors()
            if plan.before == plan.after:
                return None
            ident = self.snapshot_config(db, f"Before {plan.operation.lower()} · Shortcuts",
                                         raw, current, keep_snapshot)
            self.transact(db, ident, plan.after, plan.path, "shortcut file",
                          lambda: self.backend.switch_bindings(plan))
            return ident if keep_snapshot else 0

    def apply_appearance(self, plan, keep_snapshot):
        if plan.version != self.backend.version:
            raise ConfigError("The appearance adapter changed since review.")
        with self.database() as db:
            self.recover(db)
            raw, current = self.backend.appearance_state(plan.path, plan.before.appearance)
            if current != plan.before:
                raise ConfigError(f"{plan.path.name} changed since review.")
            if plan.before == plan.after:
                return None
            area = {"screensaver": "Screensaver", "sddm": "SDDM theme", "desktop": "Desktop appearance", "lock": "Lock appearance"}[current.appearance]
            ident = self.snapshot_config(db, f"Before {plan.operation.lower()} · {area}", raw, current, keep_snapshot)
            self.transact(db, ident, plan.after, plan.path, area.lower(),
                          lambda: self.backend.switch_appearance(plan))
            return ident if keep_snapshot else 0

    def transact(self, db, ident, desired, target, label, apply):
        with db:
            db.execute("INSERT INTO journal VALUES (1, ?, ?, ?)",
                       (ident, json.dumps(asdict(desired)), str(target)))
        try:
            apply()
        except (ConfigError, OSError, ValueError, subprocess.SubprocessError) as failure:
            try:
                self.recover(db)
            except (ConfigError, OSError, ValueError, subprocess.SubprocessError) as recovery:
                raise ConfigError(f"{failure} Recovery pending for snapshot {ident}. {recovery}") from failure
            raise ConfigError(f"{failure} Previous {label} restored.") from failure
        self.finish_transaction(db, ident)

    def finish_transaction(self, db, ident):
        temporary = db.execute("SELECT 1 FROM snapshots WHERE id = ? AND retained = 0", (ident,)).fetchone()
        if temporary:
            value, _, _ = self.get(db, ident, include_temporary=True)
        with db:
            db.execute("DELETE FROM journal")
            db.execute("DELETE FROM snapshots WHERE id = ? AND retained = 0", (ident,))
        if temporary:
            self.discard_config_copy(db, value)
