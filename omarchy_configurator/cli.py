import argparse
from dataclasses import asdict
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from . import __version__
from .appearance import AppearancePlan
from .core import BindingPlan, ConfigError, IdlePlan, Omarchy, Recovery
from .health import format_report, inspect_health
from .shortcuts import action_name, parse_combination


def describe(plan):
    if isinstance(plan, AppearancePlan):
        if plan.before.appearance == "screensaver":
            states = {True: "on", False: "off", None: "unavailable"}
            return (f"Screensaver text · {plan.path}\nDesktop animations, blur and shadows: "
                    f"{states[plan.before.animations]} → {states[plan.after.animations]}\n\n{plan.diff}")
        sddm = plan.before.appearance == "sddm"
        title = "SDDM login theme" if sddm else "Lock screen appearance"
        effect = ("Administrator approval is required. The new theme appears the next time the SDDM greeter starts."
                  if sddm else "The preview updates the lock styling. Check the result the next time you lock.")
        if plan.before.appearance == "desktop":
            title = "Omarchy shell text size"
            effect = "This changes text in the Omarchy shell."
        return f"{title}\n{plan.before_label} → {plan.after_label}\n{plan.path}\n{effect}\n\n{plan.diff}"
    if isinstance(plan, BindingPlan):
        if plan.operation == "Restore":
            offline = "\nThe shortcut file will take effect the next time Hyprland starts." if not plan.live else ""
            return f"Restore bindings.lua\n{plan.path}{offline}\n\n{plan.diff}"
        previous = "\n".join(f"  • {action_name(bind)}" for bind in plan.conflicts)
        previous = previous or "  No active shortcut uses this combination."
        next_action = f"{plan.description}\nCommand: {plan.command}" if plan.description else (
            "Remove the OmaDialbox override. Other bindings for this key will load again."
        )
        keys = plan.combo
        if plan.move_from and parse_combination(plan.move_from) != parse_combination(plan.combo):
            keys = f"Move from {plan.move_from} to {plan.combo}"
        return f"{keys}\n\nCurrent actions at the destination\n{previous}\n\nAfter applying\n{next_action}\n\n{plan.diff}"
    status = "" if plan.live else "\nThe shell is offline. This change is saved for the next shell start."
    if isinstance(plan, IdlePlan):
        scope = "\nRestore replaces the captured shell.json. Review other changes below." if plan.operation == "Restore" else ""
        timers = (
            f"Auto-lock: {plan.before.lock} → {plan.after.lock} seconds\n"
            f"Screensaver: {plan.before.screensaver} → {plan.after.screensaver} seconds\n"
            "0 disables a timer."
        ) if plan.setting == "Idle timers" else ""
        return (
            f"{plan.setting} · {plan.path}\n{timers}{scope}{status}\n\n{plan.diff}"
        )
    return (
        f"Wallpaper\nBefore: {plan.before.link}\n"
        f"After:  {plan.after.link}\n"
        + (f"From:   {plan.source}\n" if plan.source else "")
        + f"Theme:  {plan.theme}{status}"
    )


def main(argv=None):
    name = Path(sys.argv[0]).name
    parser = argparse.ArgumentParser(prog=name if name == "OmaDialbox" else "omarchy-configurator")
    parser.add_argument("--version", action="version", version=f"OmaDialbox {__version__}")
    sub = parser.add_subparsers(dest="action")
    sub.add_parser("open", help="Open the desktop app")
    sub.add_parser("inspect", help="Report configuration without writing")
    doctor = sub.add_parser("doctor", help="Check shell, idle, and Hyprland health without writing")
    doctor.add_argument("--json", action="store_true")
    sub.add_parser("recover", help="Roll back an unfinished operation")
    snapshots = sub.add_parser("snapshots").add_subparsers(dest="snapshot_action", required=True)
    snapshots.add_parser("list")
    snapshots.add_parser("save").add_argument("name")
    delete = snapshots.add_parser("delete")
    delete.add_argument("id", type=int)
    delete.add_argument("--yes", action="store_true")
    restore = sub.add_parser("restore")
    restore.add_argument("id", type=int)
    restore.add_argument("--yes", action="store_true", help="Approve the displayed restore")
    restore.add_argument("--without-snapshot", action="store_true", help="Restore without retaining an undo snapshot")
    args = parser.parse_args(argv)
    backend = Omarchy()
    engine = Recovery(backend)
    try:
        if args.action == "inspect":
            print(json.dumps(backend.inspect(), indent=2))
        elif args.action == "doctor":
            checks, _ = inspect_health(backend, engine)
            print(json.dumps([asdict(check) for check in checks], indent=2)
                  if args.json else format_report(backend, checks))
        elif args.action == "snapshots":
            if args.snapshot_action == "save":
                print(f"Saved snapshot {engine.save(args.name)}.")
            elif args.snapshot_action == "delete":
                row = next((row for row in engine.snapshots() if row[0] == args.id), None)
                if row is None:
                    raise ConfigError(f"Snapshot {args.id} is no longer available.")
                print(f"Delete snapshot {row[0]} · {row[1]} · {row[2]} UTC · {row[4]}", flush=True)
                if not args.yes and (not sys.stdin.isatty() or input("Delete this snapshot? [y/N] ").lower() != "y"):
                    return 1
                engine.delete_snapshot(args.id)
                print(f"Deleted snapshot {args.id}.")
            else:
                for row in engine.snapshots():
                    print("\t".join(map(str, row)))
        elif args.action == "recover":
            engine.recover_pending()
            print("No unfinished operation remains.")
        elif args.action == "restore":
            plan = engine.restore_preview(args.id)
            print(describe(plan), flush=True)
            if not args.yes and (not sys.stdin.isatty() or input("Restore this snapshot? [y/N] ").lower() != "y"):
                return 1
            receipt = engine.apply(plan, keep_snapshot=not args.without_snapshot)
            if receipt is None:
                print("Configuration already matches.")
            elif receipt == 0:
                print("Restored. No undo snapshot was saved.")
            else:
                print(f"Restored snapshot. Undo snapshot {receipt}.")
        else:
            try:
                from .gui import run
            except ModuleNotFoundError as exc:
                if exc.name != "PySide6":
                    raise
                raise ConfigError("The desktop app requires PySide6. Install the gui extra.") from exc
            return run(backend, engine)
    except (ConfigError, OSError, sqlite3.Error, subprocess.SubprocessError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
