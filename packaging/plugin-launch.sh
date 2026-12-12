#!/usr/bin/env bash
# The graphical shell may have a different PATH from an interactive terminal.
set -euo pipefail
minimum=1.0.1

launch_if_current() {
    local candidate="$1" reported installed oldest
    shift
    [[ -f "$candidate" && -x "$candidate" ]] || return 1
    reported=$("$candidate" --version 2>/dev/null) || return 1
    [[ "$reported" =~ ^OmaDialbox\ ([0-9]+\.[0-9]+\.[0-9]+)$ ]] || return 1
    installed="${BASH_REMATCH[1]}"
    oldest=$(printf '%s\n%s\n' "$minimum" "$installed" | sort -V | head -n 1)
    [[ "$oldest" == "$minimum" ]] || return 1
    exec "$candidate" "$@"
}

# mise supplies Node/npm on Omarchy, even when its bins aren't in the bar's PATH.
if command -v mise >/dev/null; then
    candidate=$(mise which OmaDialbox 2>/dev/null || true)
    if [[ -n "$candidate" ]]; then launch_if_current "$candidate" || true; fi
    npm_path=$(mise which npm 2>/dev/null || true)
    if [[ -n "$npm_path" ]]; then
        launch_if_current "$(dirname -- "$npm_path")/OmaDialbox" || true
    fi
fi
if command -v npm >/dev/null; then
    prefix=$(npm prefix -g 2>/dev/null || true)
    if [[ -n "$prefix" ]]; then launch_if_current "$prefix/bin/OmaDialbox" || true; fi
fi
candidate=$(command -v OmaDialbox || true)
if [[ -n "$candidate" ]]; then launch_if_current "$candidate" || true; fi
message="Install OmaDialbox $minimum or newer from https://github.com/santhoshdodo2721/OmaDialbox/releases"
printf '%s\n' "$message" >&2
if command -v omarchy-notification-send >/dev/null; then
    omarchy-notification-send "OmaDialbox" "$message"
fi
exit 1
