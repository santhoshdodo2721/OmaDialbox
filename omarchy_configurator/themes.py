"""Read palettes and download new community theme assets without applying them."""
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
import re
import stat
import tempfile
import time
import tomllib
import urllib.request
import zipfile

CATALOG_URL = "https://omarchy.org/themes/"
REPOSITORY = re.compile(r"https://github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?\Z")
COLOR = re.compile(r"#[a-fA-F0-9]{6}\Z")
MAX_THEME_BYTES = 256 * 1024 * 1024
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024
MAX_THEME_ENTRIES = 20000
CHUNK_SIZE = 128 * 1024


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


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_archive(url, path):
    request = urllib.request.Request(url, headers={"User-Agent": "OmaDialbox theme browser"})
    deadline = time.monotonic() + 180
    total = 0
    opener = urllib.request.build_opener(NoRedirect())
    with opener.open(request, timeout=15) as response, path.open("xb") as output:
        while True:
            if time.monotonic() >= deadline:
                raise ValueError("The theme download timed out.")
            chunk = response.read1(min(CHUNK_SIZE, MAX_DOWNLOAD_BYTES - total + 1))
            if not chunk:
                return total
            total += len(chunk)
            if total > MAX_DOWNLOAD_BYTES:
                raise ValueError("The theme archive exceeds the download limit.")
            output.write(chunk)


def unpack_theme(archive, source, budget):
    source.mkdir()
    folders = set()
    root = None
    file_count = 0
    with zipfile.ZipFile(archive) as snapshot:
        entries = snapshot.infolist()
        if len(entries) > MAX_THEME_ENTRIES:
            raise ValueError("The theme contains too many files or directories.")
        for entry in entries:
            parts = entry.filename.rstrip("/").split("/")
            if (entry.orig_filename != entry.filename or len(parts) > 32
                    or any(part in {"", ".", ".."} or part.casefold() == ".git" or "\\" in part
                                      for part in parts)):
                raise ValueError("The theme archive contains an unsafe path.")
            if root is None:
                root = parts[0]
            mode = stat.S_IFMT(entry.external_attr >> 16)
            expected = stat.S_IFDIR if entry.is_dir() else stat.S_IFREG
            if parts[0] != root or mode not in (0, expected) or (len(parts) == 1 and not entry.is_dir()):
                raise ValueError("The theme archive contains an unsupported entry.")
            relative = parts[1:]
            parents = relative if entry.is_dir() else relative[:-1]
            for depth in range(1, len(parents) + 1):
                folder = tuple(parents[:depth])
                if folder not in folders:
                    if len(folders) + file_count >= MAX_THEME_ENTRIES:
                        raise ValueError("The theme contains too many files or directories.")
                    source.joinpath(*folder).mkdir()
                    folders.add(folder)
            if entry.is_dir():
                continue
            file_count += 1
            if len(folders) + file_count > MAX_THEME_ENTRIES:
                raise ValueError("The theme contains too many files or directories.")
            if entry.file_size > budget:
                raise ValueError("The theme exceeds the combined download and extraction limit.")
            with snapshot.open(entry) as incoming, source.joinpath(*relative).open("xb") as output:
                while chunk := incoming.read(min(CHUNK_SIZE, budget + 1)):
                    budget -= len(chunk)
                    if budget < 0:
                        raise ValueError("The theme exceeds the combined download and extraction limit.")
                    output.write(chunk)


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
        staging = Path(stage)
        source = staging / "theme"
        archive = staging / "theme.zip"
        repo = url.removeprefix("https://github.com/").removesuffix(".git")
        downloaded = fetch_archive(f"https://codeload.github.com/{repo}/zip/HEAD", archive)
        try:
            unpack_theme(archive, source, MAX_THEME_BYTES - downloaded)
        except zipfile.BadZipFile as exc:
            raise ValueError("GitHub did not return a valid theme archive.") from exc
        colors = palette(source)
        # Omarchy uses this directory as the marker for its installed-theme filter.
        # The archive carries a source snapshot, so there are no Git objects to store.
        (source / ".git").mkdir()
        # Reserve a new name exclusively, then replace only that empty directory.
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
