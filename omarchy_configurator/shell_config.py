"""Omarchy shell configuration and source-specific timer semantics."""

import hashlib
import json
import math
import re
import stat
from dataclasses import dataclass


DEFAULT_IDLE = {"screensaver": 150, "lock": 300}
MAX_IDLE_SECONDS = (2**31 - 1) // 1000
_DECODER = json.JSONDecoder()
_WHITESPACE = re.compile(r"[ \r\n\t]*")


@dataclass(frozen=True)
class ShellFile:
    sha256: str
    mode: int
    lock: int
    screensaver: int


def shell_document(raw):
    parsed = json.loads(raw)
    if not isinstance(parsed, dict) or type(parsed.get("version")) is not int or parsed["version"] != 1:
        raise ValueError("Shell configuration must be a JSON object with version 1.")
    return parsed


def idle_values(document):
    idle = document.get("idle")
    idle = idle if isinstance(idle, dict) else {}
    effective = {}
    for key, fallback in DEFAULT_IDLE.items():
        value = idle.get(key, fallback)
        try:
            number = float(0 if value is None or (isinstance(value, str) and not value.strip()) else value)
            effective[key] = math.floor(number) if math.isfinite(number) and number >= 0 else fallback
        except (TypeError, ValueError, OverflowError):
            effective[key] = fallback
    return effective


def read_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise ValueError(f"Expected a regular shell configuration file: {path}")
    raw = path.read_bytes()
    return raw, ShellFile(hashlib.sha256(raw).hexdigest(), stat.S_IMODE(info.st_mode),
                          **idle_values(shell_document(raw)))


def members(text, start):
    """Return each immediate member's value span in an already validated object."""
    spans = {}
    index = _WHITESPACE.match(text, start + 1).end()
    while text[index] != "}":
        key, end = _DECODER.raw_decode(text, index)
        colon = _WHITESPACE.match(text, end).end()
        value_start = _WHITESPACE.match(text, colon + 1).end()
        _, value_end = _DECODER.raw_decode(text, value_start)
        if key in spans:
            raise ValueError(f"Duplicate JSON key: {key}")
        spans[key] = (value_start, value_end)
        index = _WHITESPACE.match(text, value_end).end()
        if text[index] == "}":
            break
        index = _WHITESPACE.match(text, index + 1).end()
    return spans, index


def patch_idle(raw, key, seconds):
    if key not in DEFAULT_IDLE or type(seconds) is not int or not 0 <= seconds <= MAX_IDLE_SECONDS:
        raise ValueError(f"Enter a timer between 0 and {MAX_IDLE_SECONDS} seconds.")
    return patch_property(raw, "idle", key, seconds)


def patch_property(raw, section, key, value):
    shell_document(raw)
    text = raw.decode("utf-8")
    root, root_end = members(text, _WHITESPACE.match(text).end())
    if section not in root:
        addition = json.dumps({section: {key: value}})[1:-1]
        return (text[:root_end] + ", " + addition + text[root_end:]).encode("utf-8")
    start, _ = root[section]
    if text[start] != "{":
        raise ValueError(f"The shell’s {section} setting must be a JSON object before editing.")
    properties, end = members(text, start)
    encoded = json.dumps(value)
    if key in properties:
        left, right = properties[key]
        return (text[:left] + encoded + text[right:]).encode("utf-8")
    addition = (", " if properties else "") + json.dumps(key) + ": " + encoded
    return (text[:end] + addition + text[end:]).encode("utf-8")


_NUMBERS = {
    name: number for number, name in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve".split()
    )
}


def parse_timer(request):
    match = re.fullmatch(
        r"(?:set\s+)?(?:my\s+|the\s+)?(auto[ -]?lock|lock|screensaver)"
        r"(?:\s+(?:timer|delay))?\s+(?:after|to)\s+([0-9]+|[a-z]+)\s+"
        r"(seconds?|minutes?|hours?)\.?\s*",
        request.strip(), re.IGNORECASE,
    )
    if not match:
        return None
    timer, count, unit = (part.lower() for part in match.groups())
    number = int(count) if count.isdecimal() else _NUMBERS.get(count)
    if number is None:
        raise ValueError(f"Unknown duration: {count}")
    multiplier = {"s": 1, "m": 60, "h": 3600}[unit[0]]
    return ("screensaver" if timer == "screensaver" else "lock", number * multiplier)
