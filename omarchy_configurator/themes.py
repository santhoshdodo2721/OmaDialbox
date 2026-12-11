"""Read palettes and download new community theme assets without applying them."""
from dataclasses import dataclass
from html.parser import HTMLParser
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
import urllib.request

CATALOG_URL = "https://omarchy.org/themes/"
REPOSITORY = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?\Z")
COLOR = re.compile(r"#[a-fA-F0-9]{6}\Z")


@dataclass(frozen=True)
class Theme:
    name: str
    slug: str
    source: str = ""
    path: Path | None = None
    background: str = "#171d2b"
    foreground: str = "#eff4ff"
    accent: str = "#9dbbff"


def repository(url):
    match = REPOSITORY.fullmatch(url.strip())
    if not match or any(part.startswith(".") for part in match.groups()):
        raise ValueError("Use a public HTTPS GitHub repository URL, without branches or extra paths.")
    owner, repo = match.groups()
    slug = repo.lower().removeprefix("omarchy-").removesuffix("-theme")
    if not re.fullmatch(r"[a-z0-9_][a-z0-9._+-]{0,100}", slug) or ".." in slug:
        raise ValueError("This repository does not have a usable theme name.")
    return f"https://github.com/{owner}/{repo}.git", slug


def palette(path):
    data = tomllib.loads((path / "colors.toml").read_text())
    result = {}
    for key in ("background", "foreground", "accent"):
        value = data.get(key, data.get("color4") if key == "accent" else None)
        if not isinstance(value, str) or not COLOR.fullmatch(value):
            raise ValueError(f"The theme needs a valid {key} color in colors.toml.")
        result[key] = value
    return result


class CatalogParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_item = 0
        self.url = None
        self.text = []
        self.themes = {}

    def handle_starttag(self, tag, attrs):
        if tag == "li":
            self.in_item += 1
        if tag == "a" and self.in_item:
            url = dict(attrs).get("href", "")
            try:
                url, slug = repository(url)
            except ValueError:
                return
            self.url = (url, slug)
            self.text = []

    def handle_data(self, data):
        if self.url and sum(map(len, self.text)) < 200:
            self.text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.url:
            url, slug = self.url
            name = " ".join("".join(self.text).split())[:100]
            if name:
                self.themes[url] = Theme(name, slug, url)
            self.url = None
        if tag == "li":
            self.in_item = max(0, self.in_item - 1)


def community_themes():
    request = urllib.request.Request(CATALOG_URL, headers={"User-Agent": "OmaDialbox theme browser"})
    with urllib.request.urlopen(request, timeout=20) as response:
        if response.geturl() != CATALOG_URL:
            raise ValueError("The theme catalogue redirected to an unexpected address.")
        raw = response.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("The theme catalogue is too large.")
    parser = CatalogParser()
    parser.feed(raw.decode("utf-8"))
    if not parser.themes:
        raise ValueError("No themes were found. Open the official catalogue or try again later.")
    return sorted(parser.themes.values(), key=lambda item: item.name.casefold())[:2000]


def installed_themes(backend):
    found = {}
    for directory in (backend.defaults / "themes", backend.config / "omarchy/themes"):
        if not directory.is_dir():
            continue
        for path in sorted(directory.iterdir()):
            if path.name.startswith(".") or not path.is_dir():
                continue
            try:
                colors = palette(path)
            except (OSError, ValueError):
                continue
            found[path.name] = Theme(path.name.replace("-", " ").title(), path.name,
                                     path=path, **colors)
    return sorted(found.values(), key=lambda item: item.name.casefold())


def download_theme(backend, url):
    url, slug = repository(url)
    directory = backend.config / "omarchy/themes"
    # Only new directories are added; no installed theme or active config is replaced.
    for parent in (backend.config, directory.parent, directory):
        if parent.is_symlink():
            raise ValueError(f"Cannot download through a symbolic link: {parent}")
    target = directory / slug
    if target.exists() or target.is_symlink():
        raise ValueError(f"{slug} is already installed. Existing theme files will not be overwritten.")
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".omadialbox-download-", dir=directory) as stage:
        source = Path(stage) / "theme"
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
        subprocess.run(["git", "-c", "core.hooksPath=/dev/null", "-c", "protocol.file.allow=never",
                        "clone", "--depth", "1", "--", url, str(source)],
                       env=env, check=True, capture_output=True, text=True, timeout=180)
        total = 0
        count = 0
        for path in source.rglob("*"):
            count += 1
            if count > 20000 or path.is_symlink():
                raise ValueError("The downloaded theme contains too many files or symbolic links.")
            if path.is_file():
                total += path.stat().st_size
            if total > 256 * 1024 * 1024:
                raise ValueError("The downloaded theme exceeds the 256 MB asset limit.")
        colors = palette(source)
        # Reserve a new name exclusively, then replace only that empty directory.
        # Keep .git so Omarchy recognizes this as a community theme and filters code.
        target.mkdir()
        try:
            source.rename(target)
        except OSError:
            try:
                target.rmdir()  # Only remove the empty reservation, never its contents.
            except OSError:
                pass
            raise
    return Theme(slug.replace("-", " ").title(), slug, url, target, **colors)
