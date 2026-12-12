from types import SimpleNamespace
import io
import stat
import zipfile
import pytest
from omarchy_configurator import themes

COLORS = 'background = "#101820"\nforeground = "#eeeeee"\naccent = "#88bbff"\n'


@pytest.mark.parametrize("url", ["file:///tmp/theme", "https://github.com/a/b/tree/main", "https://evil.test/a/b", "https://github.com/a/..", "git@github.com:a/b"])
def test_theme_repository_rejects_unsafe_or_ambiguous_urls(url):
    with pytest.raises(ValueError):
        themes.repository(url)


def test_download_installs_only_new_assets_and_preserves_existing(tmp_path, monkeypatch):
    backend = SimpleNamespace(config=tmp_path / "config", defaults=tmp_path / "defaults")
    calls = []
    def fetch(url, destination):
        calls.append(url)
        with zipfile.ZipFile(destination, "w") as archive:
            archive.writestr("ocean-HEAD/colors.toml", COLORS)
        return destination.stat().st_size
    monkeypatch.setattr(themes, "fetch_archive", fetch)
    theme = themes.download_theme(backend, "https://github.com/example/omarchy-ocean-theme")
    assert theme.slug == "ocean"
    assert (theme.path / ".git").is_dir()
    original = (theme.path / "colors.toml").read_bytes()
    with pytest.raises(ValueError, match="already installed"):
        themes.download_theme(backend, "https://github.com/example/omarchy-ocean-theme")
    assert len(calls) == 1
    assert calls[0] == "https://codeload.github.com/example/omarchy-ocean-theme/zip/HEAD"
    assert list((theme.path / ".git").iterdir()) == []
    assert (theme.path / "colors.toml").read_bytes() == original
    assert themes.installed_themes(backend)[0].accent == "#88bbff"


def test_download_stops_before_writing_over_budget(tmp_path, monkeypatch):
    response = io.BytesIO(b"x" * 13)
    monkeypatch.setattr(themes, "MAX_DOWNLOAD_BYTES", 12)
    monkeypatch.setattr(themes, "CHUNK_SIZE", 4)
    monkeypatch.setattr(themes.urllib.request, "build_opener", lambda *args: SimpleNamespace(open=lambda *a, **kw: response))
    target = tmp_path / "theme.zip"
    with pytest.raises(ValueError, match="download limit"):
        themes.fetch_archive("https://codeload.github.com/example/theme/zip/HEAD", target)
    assert target.stat().st_size == 12


@pytest.mark.parametrize(("member", "mode", "limit", "message"), [
    ("ocean-HEAD/large.bin", 0, 4096, "combined download and extraction limit"),
    ("ocean-HEAD/../escape", 0, 1024 * 1024, "unsafe path"),
    ("ocean-HEAD/.git/config", 0, 1024 * 1024, "unsafe path"),
    ("ocean-HEAD/symlink", stat.S_IFLNK, 1024 * 1024, "unsupported entry"),
])
def test_rejected_theme_never_installs_or_leaves_staging(tmp_path, monkeypatch, member, mode, limit, message):
    backend = SimpleNamespace(config=tmp_path)
    monkeypatch.setattr(themes, "MAX_THEME_BYTES", limit)

    def fetch(url, destination):
        with zipfile.ZipFile(destination, "w") as archive:
            archive.writestr("ocean-HEAD/colors.toml", COLORS)
            entry = zipfile.ZipInfo(member)
            entry.create_system = 3
            entry.external_attr = mode << 16
            archive.writestr(entry, b"x" * 8192, compress_type=zipfile.ZIP_DEFLATED)
        return destination.stat().st_size

    monkeypatch.setattr(themes, "fetch_archive", fetch)
    with pytest.raises(ValueError, match=message):
        themes.download_theme(backend, "https://github.com/example/omarchy-ocean-theme")
    assert not list((tmp_path / "omarchy/themes").iterdir())
    assert not list(tmp_path.rglob("escape"))


def test_catalog_only_uses_github_repository_links_inside_list():
    parser = themes.CatalogParser()
    parser.feed('<a href="https://github.com/a/unrelated">Footer</a><ul><li><a href="https://github.com/a/omarchy-ocean-theme">Ocean</a></li><li><a href="javascript:alert(1)">No</a></li></ul>')
    assert len(parser.themes) == 1
    assert next(iter(parser.themes.values())).name == "Ocean"
