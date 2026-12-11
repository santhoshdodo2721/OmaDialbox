"""Build scoped Lua overrides for Omarchy's global keyboard bindings."""

import hashlib
import json
import re
import stat
from dataclasses import dataclass


MODIFIERS = (
    ("SHIFT", "Shift", 1), ("CTRL", "Ctrl", 4),
    ("ALT", "Alt", 8), ("SUPER", "Super", 64),
)
BEGIN = b"-- OmaDialbox shortcuts begin"
END = b"-- OmaDialbox shortcuts end"
COMBINATION = re.compile(r"(?:[A-Z]+ \+ )*(?:[A-Za-z0-9_]+|code:[0-9]+)")
ENTRY = re.compile(
    rb'o\.rebind\("([A-Za-z0-9_:+ ]+)", ("(?:[^"\\]|\\.)*"), ("(?:[^"\\]|\\.)*")(?:, \{ (?:(?:locked|release|repeating) = true(?:, )?)+ \})?\)'
    rb'(?:; hl\.unbind\("([A-Za-z0-9_:+ ]+)"\))?'
)


@dataclass(frozen=True)
class BindingFile:
    sha256: str
    mode: int


def file_state(data, mode):
    return BindingFile(hashlib.sha256(data).hexdigest(), mode)


def read_bindings(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Expected a regular Lua bindings file: {path}")
    data = path.read_bytes()
    return data, file_state(data, stat.S_IMODE(info.st_mode))


def parse_combination(combo):
    if not COMBINATION.fullmatch(combo):
        raise ValueError("Record a key with Super, Ctrl, or Alt.")
    parts = combo.split(" + ")
    modifiers = set(parts[:-1])
    standalone = not modifiers and re.fullmatch(r"(?:F(?:[1-9]|[12][0-9]|3[0-5])|XF86[A-Za-z0-9_]+|Print|Pause)", parts[-1], re.I)
    if len(modifiers) != len(parts) - 1 or (not standalone and not modifiers.intersection({"SUPER", "CTRL", "ALT"})):
        raise ValueError("Record a key with Super, Ctrl, or Alt.")
    if not modifiers.issubset({name for name, _, _ in MODIFIERS}):
        raise ValueError("That modifier is unavailable in the shortcut editor.")
    mask = sum(bit for name, _, bit in MODIFIERS if name in modifiers)
    return mask, parts[-1].casefold()


def binding_key(bind):
    key = bind.get("key")
    if isinstance(key, str) and key:
        key = key.rsplit(" + ", 1)[-1]
    if not key and bind.get("keycode"):
        key = f"code:{bind['keycode']}"
    return key or ""


def find_conflicts(binds, combo, keycode=0):
    mask, key = parse_combination(combo)
    alternatives = {key}
    if keycode:
        alternatives.add(f"code:{keycode}")
    return tuple(bind for bind in binds if bind.get("modmask") == mask
                 and not bind.get("submap") and binding_key(bind).casefold() in alternatives)


def action_name(bind):
    return bind.get("description") or " ".join(filter(None, (bind.get("dispatcher"), bind.get("arg")))) or "Unknown action"


def display_combination(bind):
    mask = bind.get("modmask", 0)
    names = [label for _, label, bit in MODIFIERS if mask & bit]
    names.extend(label for label, bit in (("Caps Lock", 2), ("Mod2", 16), ("Mod3", 32), ("Mod5", 128))
                 if mask & bit)
    return " + ".join([*names, binding_key(bind) or "Unknown key"])


def recorded_combination(bind):
    mask = bind.get("modmask", 0)
    if mask & ~sum(bit for _, _, bit in MODIFIERS) or bind.get("submap"):
        raise ValueError("Record a global key combination to edit this shortcut.")
    combo = " + ".join([*(name for name, _, bit in MODIFIERS if mask & bit), binding_key(bind)])
    full = bind.get("key") or ""
    if " + " in full and COMBINATION.fullmatch(full) and parse_combination(full) == parse_combination(combo):
        combo = full
    parse_combination(combo)
    return combo


def lua_string(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def managed_entries(raw):
    lines = raw.splitlines(keepends=True)
    starts = [index for index, line in enumerate(lines) if line.rstrip(b"\r\n") == BEGIN]
    stops = [index for index, line in enumerate(lines) if line.rstrip(b"\r\n") == END]
    if not starts and not stops:
        return len(lines), len(lines), {}
    if len(starts) != 1 or len(stops) != 1 or starts[0] >= stops[0]:
        raise ValueError("The OmaDialbox shortcut section has invalid markers.")
    start, end = starts[0], stops[0]
    entries = {}
    for line in lines[start + 1:end]:
        match = ENTRY.fullmatch(line.rstrip(b"\r\n"))
        if not match:
            raise ValueError("The OmaDialbox shortcut section contains a manual edit. Review bindings.lua.")
        signature = parse_combination(match[1].decode())
        if signature in entries:
            raise ValueError("The OmaDialbox shortcut section contains duplicate keys.")
        entries[signature] = line.rstrip(b"\r\n")
    return start, end + 1, entries


def managed_action(entries, combo):
    entry = entries.get(parse_combination(combo))
    if entry:
        match = ENTRY.fullmatch(entry)
        return json.loads(match[2]), json.loads(match[3])
    return None


def patch_binding(raw, combo, description=None, shell_command=None, move_from="", options=()):
    signature = parse_combination(combo)
    start, stop, entries = managed_entries(raw)
    if description is None:
        if signature not in entries:
            raise ValueError("Only shortcuts created in OmaDialbox have a removable override.")
        del entries[signature]
    else:
        fields = (description, shell_command)
        if any(not value or len(value) > 2048 or any(ord(c) < 32 or ord(c) == 127 for c in value)
               for value in fields):
            raise ValueError("Enter a name and a single-line command.")
        origin = ""
        if move_from:
            old_signature = parse_combination(move_from)
            if old_signature == signature:
                raise ValueError("Choose a different key combination.")
            previous = entries.pop(old_signature, None)
            if previous is None:
                origin = move_from
            else:
                old_origin = ENTRY.fullmatch(previous)[4]
                origin = old_origin.decode() if old_origin else ""
        elif signature in entries:
            old_origin = ENTRY.fullmatch(entries[signature])[4]
            origin = old_origin.decode() if old_origin else ""
        if origin and parse_combination(origin) == signature:
            origin = ""
        flags = ", ".join(f"{flag} = true" for flag in ("locked", "release", "repeating") if flag in options)
        entries[signature] = (
            "o.rebind(" + ", ".join(lua_string(value) for value in (combo, *fields)) + (", { " + flags + " }" if flags else "") + ")"
            + ("; hl.unbind(" + lua_string(origin) + ")" if origin else "")
        ).encode()
    lines = raw.splitlines(keepends=True)
    before = b"".join(lines[:start])
    after = b"".join(lines[stop:])
    if not entries:
        return before + after
    newline = b"\r\n" if b"\r\n" in raw else b"\n"
    separator = newline if before and not before.endswith(b"\n") else b""
    return before + separator + newline.join([BEGIN, *entries.values(), END, b""]) + after


def voice_binding(bind, command=""):
    values = " ".join(str(bind.get(key) or "") for key in ("description", "arg")) + " " + command
    return re.search(r"\b(?:dictation|voxtype|push[- ]to[- ]talk|voice (?:input|typing|dictation))\b", values, re.I) is not None


def edit_restriction(bind):
    if bind.get("submap"):
        return "This shortcut belongs to a Hyprland submap."
    if any(bind.get(flag) for flag in ("longPress", "mouse", "non_consuming", "catch_all", "transparent")):
        return "This shortcut uses special Hyprland behavior the editor cannot preserve."
    try:
        recorded_combination(bind)
    except ValueError as exc:
        return str(exc)
    return ""
