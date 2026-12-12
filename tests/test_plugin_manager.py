import json

import pytest

from omarchy_configurator.core import ConfigError
from omarchy_configurator.plugins import PluginManager


def test_inventory_merges_disk_with_live_shell(tmp_path, monkeypatch):
    manager = PluginManager(tmp_path)
    custom = manager.directory / "local.weather"
    (custom / ".git").mkdir(parents=True)
    (manager.directory / "local.pending").mkdir()
    monkeypatch.setattr("omarchy_configurator.plugins.shutil.which", lambda _: "/bin/omarchy")
    rows = [
        {"id": "omarchy.bar", "name": "Bar", "kinds": ["bar"], "enabled": True, "firstParty": True},
        {"id": "local.weather", "kinds": ["bar-widget"], "enabled": False},
    ]
    monkeypatch.setattr(manager, "run", lambda *args: json.dumps(rows))
    plugins, connected, note = manager.inspect()
    assert connected and not note
    builtin, weather, pending = plugins
    assert not builtin.can_disable and builtin.path is None
    assert weather.path == custom and weather.git and weather.enabled is False
    assert pending.enabled is None and pending.source == "On disk"
    with pytest.raises(ConfigError, match="user-installed"):
        manager.change("remove", builtin)

    def dirty_checkout(*args):
        if args[:1] == ("git",):
            return " M BarWidget.qml"
        assert args == ("omarchy", "plugin", "list", "--json")
        return json.dumps(rows)

    monkeypatch.setattr(manager, "run", dirty_checkout)
    with pytest.raises(ConfigError, match="local changes"):
        manager.change("update", weather)


def test_installed_plugin_survives_list_failure(tmp_path, monkeypatch):
    manager = PluginManager(tmp_path)
    (manager.directory / "local.pending").mkdir(parents=True)
    monkeypatch.setattr("omarchy_configurator.plugins.shutil.which", lambda _: "/bin/omarchy")

    def disconnected(*args):
        raise ConfigError("Shell is not responding")

    monkeypatch.setattr(manager, "run", disconnected)
    plugins, connected, note = manager.inspect()
    assert not connected
    assert [p.id for p in plugins] == ["local.pending"]
    assert "Shell is not responding" in note
    with pytest.raises(ConfigError, match="disconnected"):
        manager.change("remove", plugins[0])


def test_install_and_place_widget_through_native_commands(tmp_path, monkeypatch):
    manager = PluginManager(tmp_path)
    args_seen = []
    monkeypatch.setattr("omarchy_configurator.plugins.shutil.which", lambda _: "/bin/omarchy")

    def run(*args, **kwargs):
        args_seen.append(args)
        return '[{"id":"local.clock","enabled":false,"kinds":["bar-widget"]}]'

    monkeypatch.setattr(manager, "run", run)
    with pytest.raises(ConfigError, match="public GitHub"):
        manager.change("add", value="file:///tmp/plugin")
    assert not args_seen
    manager.change("add", value="https://github.com/example/plugin")
    assert args_seen[-1] == ("omarchy", "plugin", "add", "https://github.com/example/plugin", "--yes")
    plugins, _, _ = manager.inspect()
    manager.change("enable", plugins[0], "left")
    assert args_seen[-1] == ("omarchy", "plugin", "enable", "local.clock", "--section", "left")
