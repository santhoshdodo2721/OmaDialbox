from types import SimpleNamespace
from pathlib import Path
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
    def clone(args, **kwargs):
        calls.append(args)
        destination = Path(args[-1])
        destination.mkdir()
        (destination / ".git").mkdir()
        (destination / "colors.toml").write_text(COLORS)
    monkeypatch.setattr(themes.subprocess, "run", clone)
    theme = themes.download_theme(backend, "https://github.com/example/omarchy-ocean-theme")
    assert theme.slug == "ocean"
    assert (theme.path / ".git").is_dir()
    original = (theme.path / "colors.toml").read_bytes()
    with pytest.raises(ValueError, match="already installed"):
        themes.download_theme(backend, "https://github.com/example/omarchy-ocean-theme")
    assert len(calls) == 1
    assert (theme.path / "colors.toml").read_bytes() == original
    assert themes.installed_themes(backend)[0].accent == "#88bbff"


def test_catalog_only_uses_github_repository_links_inside_list():
    parser = themes.CatalogParser()
    parser.feed('<a href="https://github.com/a/unrelated">Footer</a><ul><li><a href="https://github.com/a/omarchy-ocean-theme">Ocean</a></li><li><a href="javascript:alert(1)">No</a></li></ul>')
    assert len(parser.themes) == 1
    assert next(iter(parser.themes.values())).name == "Ocean"
