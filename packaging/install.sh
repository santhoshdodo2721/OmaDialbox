#!/usr/bin/env bash
# Download a full release with curl's percentage, transfer speed, and ETA display.
set -euo pipefail
version="${1:-0.6.25}"
if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo 'Usage: bash packaging/install.sh [version]' >&2
    exit 1
fi
for tool in curl npm sha256sum; do
    command -v "$tool" >/dev/null || { echo "Missing required command: $tool" >&2; exit 1; }
done
download_dir=$(mktemp -d -t omadialbox-download.XXXXXXXX)
archive="omadialbox-$version.tgz"
cleanup() {
    rm -f -- "$download_dir/$archive" "$download_dir/$archive.sha256"
    rmdir -- "$download_dir"
}
trap cleanup EXIT
url="https://github.com/santhoshdodo2721/OmaDialbox/releases/download/v$version"
echo "Downloading OmaDialbox $version (percentage, speed and time remaining below)"
curl --fail --location --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 900 \
    --output "$download_dir/$archive" "$url/$archive"
curl --fail --silent --show-error --location --proto '=https' --proto-redir '=https' \
    --connect-timeout 15 --max-time 60 --output "$download_dir/$archive.sha256" "$url/$archive.sha256"
expected=$(cut -d ' ' -f 1 "$download_dir/$archive.sha256")
if [[ ! "$expected" =~ ^[a-f0-9]{64}$ ]]; then
    echo 'Invalid release checksum.' >&2
    exit 1
fi
printf '%s  %s\n' "$expected" "$download_dir/$archive" | sha256sum --check -
npm install --global --progress=true --loglevel=http "$download_dir/$archive"
echo 'Installed. Run OmaDialbox to open the app.'
