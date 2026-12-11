"""Read-only desktop diagnostics and the supported shell recovery action."""

from dataclasses import dataclass
import re

from .core import ConfigError, attempt, command, json_command
from .shell_config import idle_values, shell_document


@dataclass(frozen=True)
class HealthCheck:
    title: str
    state: str
    detail: str


def workspace_rule_check(backend):
    folder = backend.bindings_file.parent
    path = folder / "workspaces.lua"
    try:
        rules = path.read_text()
    except (OSError, UnicodeError):
        return None
    if not any(line.strip() and not line.lstrip().startswith("--") for line in rules.splitlines()):
        return None
    for name in ("hyprland.lua", "monitors.lua"):
        try:
            source = (folder / name).read_text()
        except (OSError, UnicodeError):
            continue
        if re.search(r"""^\s*(?:require\s*\(?\s*["']hypr\.workspaces["']|dofile[^\n]*workspaces\.lua)""",
                     source, re.MULTILINE):
            return None
    return HealthCheck(
        "Workspace rules", "Check",
        "workspaces.lua contains rules, but no direct import was found in hyprland.lua or monitors.lua. "
        "If monitor assignments are ignored, check how that file loads.",
    )


def configured_idle(backend):
    try:
        raw = backend.shell_config.read_bytes()
    except FileNotFoundError:
        try:
            raw = (backend.defaults / "config/omarchy/shell.json").read_bytes()
        except FileNotFoundError:
            return None
    return idle_values(shell_document(raw))


def inspect_health(backend, recovery=None):
    checks = []
    if recovery is not None and (pending := recovery.pending_snapshot()) is not None:
        checks.append(HealthCheck(
            "Interrupted change", "Needs attention",
            f"Recovery point #{pending} is pending. Run OmaDialbox recover from a terminal or TTY.",
        ))
    hyprland_errors = attempt("hyprctl", "configerrors")
    hyprland = hyprland_errors is not None
    if not hyprland:
        checks.append(HealthCheck("Hyprland configuration", "Unavailable",
                                  "Open OmaDialbox in the Hyprland session to read configuration errors."))
    elif hyprland_errors:
        checks.append(HealthCheck("Hyprland configuration", "Needs attention", hyprland_errors))
    else:
        checks.append(HealthCheck("Hyprland configuration", "OK", "Hyprland reports no configuration errors."))

    shell = backend.live()
    checks.append(HealthCheck("Omarchy shell", "OK" if shell else "Unavailable",
                              "The shell answered." if shell else "The shell did not answer."))
    try:
        configured = configured_idle(backend)
    except (OSError, ValueError) as exc:
        configured = None
        checks.append(HealthCheck("Shell configuration", "Needs attention", str(exc)))

    status = backend.idle_status() if shell else None
    if status is None:
        checks.append(HealthCheck("Idle service", "Unavailable",
                                  "Could not read live idle timing or whether locking is armed."))
    else:
        effective = {name: status[name] for name in ("screensaver", "lock")}
        display = lambda values: f"screensaver {values['screensaver']}s, auto-lock {values['lock']}s"
        detail = "Running settings: " + display(effective) + "."
        state = "OK"
        if configured and configured != effective:
            state = "Needs attention"
            detail += " On disk: " + display(configured) + ". The shell has not picked up the configured timers."
        if status.get("stayAwake") is True:
            state = "Check"
            detail += " Stay Awake is on. Automatic locking and the screensaver are paused."
        elif status.get("enabled") is False:
            state = "Check"
            detail += " The service reports that idle handling is disabled."
        elif effective["lock"] == 0:
            state = "Check"
            detail += " Auto-lock is disabled."
        if status.get("lastEvent"):
            detail += "\nLast event: " + str(status["lastEvent"])
            if status.get("lastEventAt"):
                detail += " (" + str(status["lastEventAt"]) + ")"
        inhibitors = status.get("appInhibitors")
        if isinstance(inhibitors, list) and inhibitors:
            apps = [item["app"] for item in inhibitors if isinstance(item, dict) and isinstance(item.get("app"), str)]
            detail += "\nApp inhibitors: " + (", ".join(apps) if apps else str(len(inhibitors)))
        checks.append(HealthCheck("Idle service", state, detail))

    workspace = workspace_rule_check(backend)
    if workspace:
        checks.append(workspace)

    toggle = backend.home / ".local/state/omarchy/toggles/hypr/internal-monitor-disable.lua"
    if toggle.is_file():
        outputs = json_command("hyprctl", "-j", "monitors")
        if isinstance(outputs, list) and not any(
            isinstance(output, dict) and not str(output.get("name", "")).startswith(("FALLBACK", "eDP-", "LVDS-", "DSI-"))
            and output.get("name") for output in outputs
        ):
            checks.append(HealthCheck(
                "Laptop display", "Needs attention",
                "The laptop panel is disabled and Hyprland reports no active external display. "
                "From a TTY, Omarchy’s recovery command is: omarchy hyprland monitor internal on",
            ))
        else:
            checks.append(HealthCheck("Laptop display", "Check", "Omarchy’s internal display disable toggle is set."))

    return checks, hyprland and restart_available(backend)


def restart_available(backend):
    return backend.supported_version() and (backend.defaults / "bin/omarchy-restart-shell").is_file()


def restart_shell(backend):
    if not restart_available(backend) or attempt("hyprctl", "configerrors") is None:
        raise ConfigError("Restart requires a supported Omarchy install and a reachable Hyprland session.")
    command("omarchy", "restart", "shell", timeout=125)
    if not backend.live():
        raise ConfigError("The restart command finished, but the Omarchy shell did not answer.")


def format_report(backend, checks):
    title = f"Omarchy {backend.version} · {backend.architecture}"
    entries = [f"{check.title} · {check.state}\n{check.detail}" for check in checks]
    return "\n\n".join([title, *entries])
