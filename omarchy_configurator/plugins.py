"""Manage shell plugins through the installed Omarchy commands."""

from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from .core import ConfigError


def valid_id(value):
    return isinstance(value, str) and ".." not in value and bool(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", value))


@dataclass(frozen=True)
class Plugin:
    id: str
    name: str
    kinds: tuple
    enabled: bool | None
    can_disable: bool
    source: str
    path: Path | None
    git: bool = False


class PluginManager:
    def __init__(self, home):
        self.directory = home / ".config/omarchy/plugins"

    def run(self, *args, timeout=20):
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=timeout, env=dict(os.environ, OMARCHY_SHELL_IPC_TIMEOUT="10s"))
        if result.returncode:
            raise ConfigError("\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())
                              or f"{args[0]} exited with code {result.returncode}")
        return result.stdout.strip()

    def inspect(self):
        if not shutil.which("omarchy"):
            return self.on_disk(), False, "Omarchy’s plugin commands are unavailable."
        try:
            rows = json.loads(self.run("omarchy", "plugin", "list", "--json"))
            if not isinstance(rows, list):
                raise ValueError("Unexpected plugin list from Omarchy.")
        except (ConfigError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
            return self.on_disk(), False, f"{exc}\nShowing files on disk. Refresh or rescan to reconnect."

        plugins = []
        for row in rows:
            if not isinstance(row, dict) or not valid_id(row.get("id")):
                continue
            ident = row["id"]
            local = self.directory / ident
            path = local if not row.get("firstParty") and (local.exists() or local.is_symlink()) else None
            source = "Built-in" if row.get("firstParty") else "Linked" if path and path.is_symlink() else "Installed"
            raw_kinds = row.get("kinds")
            kinds = tuple(kind for kind in raw_kinds if isinstance(kind, str)) if isinstance(raw_kinds, list) else ()
            enabled = row.get("enabled")
            plugins.append(Plugin(ident, str(row.get("name") or ident), kinds,
                                  enabled if isinstance(enabled, bool) else None,
                                  row.get("canDisable", "bar" not in kinds) is True, source, path,
                                  bool(path and not path.is_symlink() and (path / ".git").is_dir())))
        known = {plugin.id for plugin in plugins}
        plugins.extend(plugin for plugin in self.on_disk() if plugin.id not in known)
        return plugins, True, ""

    def on_disk(self):
        plugins = []
        if not self.directory.is_dir():
            return plugins
        for path in sorted(self.directory.iterdir()):
            if valid_id(path.name) and (path.is_dir() or path.is_symlink()):
                plugins.append(Plugin(path.name, path.name, (), None, False, "On disk", path))
        return plugins

    def change(self, action, plugin=None, value=None):
        if action == "rescan":
            output = self.run("omarchy-shell", "shell", "rescanPlugins")
        elif action == "add":
            if not re.fullmatch(r"https://github\.com/[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9_.-]+", value or "") or ".." in value:
                raise ConfigError("Enter a public GitHub repository URL.")
            output = self.run("omarchy", "plugin", "add", value, "--yes", timeout=180)
        else:
            if action not in {"enable", "disable", "update", "remove", "validate"} or not plugin or not valid_id(plugin.id):
                raise ConfigError("Select a valid plugin action.")
            plugins, connected, _ = self.inspect()
            current = next((row for row in plugins if row.id == plugin.id), None)
            if not connected or current != plugin:
                raise ConfigError("The plugin changed or the shell disconnected. Refresh and try again.")
            if action in {"remove", "validate"} and not plugin.path:
                raise ConfigError("This action requires a user-installed plugin.")
            if action == "update" and not plugin.git:
                raise ConfigError("This plugin is not a managed Git checkout.")
            if action == "update" and self.run("git", "-C", str(plugin.path), "status", "--porcelain"):
                raise ConfigError("This plugin has local changes. Commit or back them up before updating.")
            if action == "disable" and (not plugin.can_disable or plugin.enabled is not True):
                raise ConfigError("This plugin cannot be disabled here.")
            if action == "enable" and plugin.enabled is not False:
                raise ConfigError("The plugin must be discovered and disabled before enabling.")
            if action == "validate":
                output = self.run("omarchy", "plugin", action, str(plugin.path))
            else:
                options = []
                if action in {"update", "remove"}:
                    options = ["--yes"]
                elif action == "enable" and value in {"left", "center", "right"} and "bar-widget" in plugin.kinds:
                    options = ["--section", value]
                output = self.run("omarchy", "plugin", action, plugin.id, *options, timeout=180)
        return output
