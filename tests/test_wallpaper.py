import json
import os
import base64
import shutil
import struct
import subprocess

import pytest

from omarchy_configurator import cli, core
from omarchy_configurator.core import AmbiguousWallpaper, ConfigError, Omarchy, Recovery, parse


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path / "runtime"))
    monkeypatch.setenv("OMARCHY_PATH", str(tmp_path / "installed"))
    monkeypatch.setattr(core.platform, "machine", lambda: "x86_64")
    (tmp_path / "runtime").mkdir()
    command_path = tmp_path / "installed/bin/omarchy-theme-bg-set"
    command_path.parent.mkdir(parents=True)
    command_path.touch()
    (command_path.parent / "omarchy-bar").touch()
    (command_path.parent / "omarchy-dock").touch()
    service_path = tmp_path / "installed/shell/plugins/services/idle/Service.qml"
    service_path.parent.mkdir(parents=True)
    service_path.touch()
    settings = {"live": True, "selected": "", "version": "4.6.0-1", "idle": None}

    def command(*args):
        match args:
            case ("omarchy", "version"):
                return settings["version"]
            case ("omarchy", "shell", "shell", "ping"):
                return "ok" if settings["live"] else ""
            case ("omarchy", "theme", "bg", "set", path):
                backend.replace_link(path)
                settings["selected"] = path
                return ""
            case ("omarchy", "shell", "shell", "selectedBackground"):
                return settings["selected"]
            case ("omarchy", "shell", "shell", "themeIntroBusy"):
                return "ready"
            case ("omarchy", "shell", "idle", "status"):
                return json.dumps(settings["idle"]) if settings["live"] else ""
            case ("omarchy", "shell", "shell", "reloadConfig"):
                if settings["idle"] is not None:
                    file = json.loads(backend.shell_config.read_text())
                    settings["idle"] = core.idle_values(file)
                return "ok"
            case ("omarchy", "shell", "shell", "listShellConfig"):
                return backend.shell_config.read_text() if backend.shell_config.is_file() else ""
            case ("omarchy", "shell", "background", "set", path):
                settings["selected"] = path
                return ""
            case ("hyprctl", "-j", "binds"):
                return '[{"key":"Return","modmask":64}]'
            case ("hyprctl", "version"):
                return "Hyprland 0.57"
            case ("ffmpeg", *_):
                return ""
            case ("hyprctl", "-j", "monitors") | ("systemctl", "is-active", _):
                return ""
        raise AssertionError(args)

    monkeypatch.setattr(core, "command", command)
    backend = Omarchy()
    backend.current.mkdir(parents=True)
    (backend.current / "theme.name").write_text("test")
    pictures = tmp_path / "Pictures"
    pictures.mkdir()
    first = pictures / "first.png"
    second = pictures / "mountain range.png"
    first.write_bytes(b"previous wallpaper")
    second.write_bytes(b"next wallpaper")
    backend.link.symlink_to(os.path.relpath(first, backend.link.parent))
    return backend, Recovery(backend), first, second, settings


def test_inspect_is_read_only(desktop):
    backend, engine, first, _, _ = desktop
    shell = backend.shell_config
    shell.parent.mkdir(parents=True)
    shell.write_text(json.dumps({"version": 1, "idle": {"lock": 300}}))
    before = backend.link.lstat().st_ino
    info = backend.inspect()
    assert info["wallpaper"] == str(first)
    assert info["idle"]["lock"] == 300
    assert info["shortcuts"][0]["key"] == "Return"
    assert backend.link.lstat().st_ino == before
    assert not engine.state.exists()


def test_visual_and_english_share_plan(desktop):
    backend, engine, first, second, _ = desktop
    visual_plan = engine.preview(second)
    text_plan = engine.preview(parse('Set my wallpaper to "mountain range.png"', backend.folders()))
    assert visual_plan == text_plan
    assert visual_plan.before == backend.read()
    assert backend.link.resolve() == first
    assert not engine.state.exists()


def test_gif_and_bmp_wallpapers_match_omarchy_picker(desktop, monkeypatch, tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is required for media validation")
    backend, engine, _, _, _ = desktop
    gif = tmp_path / "sample.gif"
    gif.write_bytes(base64.b64decode("R0lGODlhAQABAAD/ACwAAAAAAQABAAACADs="))
    bmp = tmp_path / "sample.bmp"
    bmp.write_bytes(b"BM" + struct.pack("<IHHI", 58, 0, 0, 54)
                    + struct.pack("<IiiHHIIiiII", 40, 1, 1, 1, 24, 0, 4, 0, 0, 0, 0)
                    + b"\xff\x00\x00\x00")
    fake_command = core.command

    def with_real_probe(*args):
        if args[0] == "ffmpeg":
            result = subprocess.run(args, capture_output=True, text=True, check=False)
            if result.returncode:
                raise ConfigError(result.stderr.strip())
            return result.stdout.strip()
        return fake_command(*args)

    monkeypatch.setattr(core, "command", with_real_probe)
    for media in (gif, bmp):
        assert engine.preview(media).source == media
    assert backend.link.is_symlink()


def test_jpeg_image2_demuxer_is_accepted(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is required for media validation")
    jpg = tmp_path / "wallpaper.jpg"
    jpg.write_bytes(base64.b64decode(
        "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/2wBDAQMDAwQDBAgEBAgQCwkLEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBD/wAARCAAMAAwDAREAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAj/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QAFgEBAQEAAAAAAAAAAAAAAAAAAAcJ/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8AnRDGqYAAD//Z"
    ))
    result = subprocess.run([
        "ffmpeg", "-v", "error", "-nostdin", "-protocol_whitelist", "file",
        "-format_whitelist", core.MEDIA_DEMUXERS, "-f", "image2", "-i", str(jpg),
        "-map", "0:v:0", "-frames:v", "1", "-f", "null", "-",
    ], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr


def test_corrupt_jpeg_is_rejected(desktop, tmp_path, monkeypatch):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg is required for media validation")
    _, engine, _, _, _ = desktop
    corrupt = tmp_path / "damaged.jpg"
    corrupt.write_text("not an image")
    original = core.command

    def with_real_decoder(*args):
        if args[0] == "ffmpeg":
            result = subprocess.run(args, capture_output=True, text=True, check=False)
            if result.returncode:
                raise ConfigError(result.stderr.strip())
            return result.stdout.strip()
        return original(*args)

    monkeypatch.setattr(core, "command", with_real_decoder)
    with pytest.raises(ConfigError, match="Could not decode wallpaper media"):
        engine.preview(corrupt)


def test_empty_wallpaper_request_reports_error():
    with pytest.raises(ConfigError, match="Enter a wallpaper filename"):
        parse("Set my wallpaper to   ", ())


def test_restore_from_tty_after_originals_move(desktop, capsys):
    backend, engine, first, second, settings = desktop
    engine.initialize()
    assert engine.snapshots()[0][1] == "First run"
    ident = engine.apply(engine.preview(second))
    assert backend.link.resolve().read_bytes() == second.read_bytes()
    second.rename(second.with_suffix(".moved"))
    first.rename(first.with_suffix(".moved"))
    settings["live"] = False
    assert cli.main(["snapshots", "list"]) == 0
    assert "Before apply" in capsys.readouterr().out
    assert cli.main(["restore", str(ident), "--yes"]) == 0
    assert backend.link.resolve().read_bytes() == b"previous wallpaper"
    assert engine.snapshots()[0][1] == "Before restore"


def test_restore_preserves_existing_relative_link(desktop):
    backend, engine, _, second, _ = desktop
    previous = os.readlink(backend.link)
    ident = engine.apply(engine.preview(second))
    engine.apply(engine.restore_preview(ident))
    assert os.readlink(backend.link) == previous


def test_detect_external_edits_before_writing(desktop):
    backend, engine, first, second, _ = desktop
    plan = engine.preview(second)
    first.write_bytes(b"external change")
    with pytest.raises(ConfigError, match="since review"):
        engine.apply(plan)
    assert backend.link.resolve() == first
    assert engine.snapshots() == []


def test_detect_import_edited_since_preview(desktop):
    backend, engine, first, second, _ = desktop
    plan = engine.preview(second)
    second.write_bytes(b"edited import")
    with pytest.raises(ConfigError, match="since review"):
        engine.apply(plan)
    assert backend.link.resolve() == first


@pytest.mark.parametrize("interrupted", [False, True])
def test_rollback_after_link_changed(desktop, monkeypatch, interrupted):
    backend, engine, first, second, _ = desktop
    real_switch = backend.switch
    error = KeyboardInterrupt() if interrupted else ConfigError("failed verification")

    def fail_after_write(expected, target, desired, live, theme):
        if target == first:
            return real_switch(expected, target, desired, live, theme)
        backend.replace_link(desired.link)
        raise error

    monkeypatch.setattr(backend, "switch", fail_after_write)
    plan = engine.preview(second)
    if interrupted:
        with pytest.raises(KeyboardInterrupt):
            engine.apply(plan)
        assert backend.link.resolve() != first
        Recovery(backend).initialize()
    else:
        with pytest.raises(ConfigError, match="Previous wallpaper restored"):
            engine.apply(plan)
    assert backend.link.resolve() == first
    with engine.database() as db:
        assert db.execute("SELECT count(*) FROM journal").fetchone() == (0,)


def test_cross_version_restore_reports_setting_unavailable(desktop):
    backend, engine, _, second, _ = desktop
    ident = engine.apply(engine.preview(second))
    backend.version = "4.6.1-1"
    with pytest.raises(ConfigError, match="snapshot requires Omarchy 4.6.0-1"):
        engine.restore_preview(ident)


def test_unavailable_platform_is_read_only(desktop):
    backend, engine, first, second, _ = desktop
    backend.version = "3.9.0-3"
    engine.initialize()
    with pytest.raises(ConfigError, match="Omarchy 4.x"):
        engine.preview(second)
    assert backend.link.resolve() == first
    assert not engine.state.exists()


@pytest.mark.parametrize("version", ["4.0.0", "4.1.0", "4.2.0", "4.3.0", "4.4.0-3", "4.5.0", "4.6.0", "4.10.0", "v4.0.0"])
def test_four_series_versions_use_detected_backends(desktop, version):
    backend, engine, _, second, _ = desktop
    backend.version = version
    assert backend.supported_version()
    assert engine.preview(second).version == version
    backend.bindings_file.unlink(missing_ok=True)
    assert not backend.bindings_writable()


def test_parser_reports_ambiguity(desktop):
    backend, _, _, second, _ = desktop
    duplicate = backend.home / "Pictures/second" / second.name
    duplicate.parent.mkdir()
    duplicate.touch()
    with pytest.raises(AmbiguousWallpaper) as result:
        parse("change the background to mountain range.png", backend.folders())
    assert set(result.value.matches) == {second, duplicate}


def test_parser_rejects_unimplemented_intents(desktop):
    backend, _, _, _, _ = desktop
    with pytest.raises(ConfigError):
        parse("Lock after five minutes", backend.folders())


@pytest.fixture
def idle_desktop(desktop):
    backend, engine, _, _, settings = desktop
    backend.shell_config.parent.mkdir(parents=True)
    backend.shell_config.write_text(
        '{\n  "version": 1,\n  "idle": { "lock": 300, "screensaver": 150 },\n'
        '  "bar": { "position": "left", "example": "lock" }\n}\n'
    )
    backend.shell_config.chmod(0o640)
    settings["idle"] = {"lock": 300, "screensaver": 150, "stayAwake": True}
    return backend, engine, settings


@pytest.mark.parametrize("version", ["4.0.0", "4.1.0", "4.2.0", "4.3.0", "4.4.0", "4.5.0", "4.6.0"])
def test_idle_reads_live_status_and_rolls_back_through_tty(idle_desktop, version):
    from omarchy_configurator.shell_config import parse_timer

    backend, engine, settings = idle_desktop
    backend.version = version
    settings["version"] = version
    assert backend.inspect()["stay_awake"] is True
    original = backend.shell_config.read_bytes()
    plan = engine.preview_idle(*parse_timer("Lock after five minutes"))
    assert plan.after.lock == 300
    plan = engine.preview_idle(*parse_timer("Lock after ten minutes"))
    assert plan.data == original.replace(b'"lock": 300', b'"lock": 600')
    ident = engine.apply(plan)
    assert settings["idle"]["lock"] == 600
    assert backend.shell_config.stat().st_mode & 0o777 == 0o640
    settings["live"] = False
    assert cli.main(["restore", str(ident), "--yes"]) == 0
    assert backend.shell_config.read_bytes() == original


def test_idle_stale_preview_preserves_external_shell_edit(idle_desktop):
    backend, engine, _ = idle_desktop
    plan = engine.preview_idle("screensaver", 0)
    contents = backend.shell_config.read_bytes().replace(b'"left"', b'"right"')
    backend.shell_config.write_bytes(contents)
    with pytest.raises(ConfigError, match="since review"):
        engine.apply(plan)
    assert backend.shell_config.read_bytes() == contents
    assert engine.snapshots() == []


def test_idle_failed_reload_is_rolled_back(idle_desktop, monkeypatch):
    backend, engine, settings = idle_desktop
    original = backend.shell_config.read_bytes()
    command = core.command

    def fail_first_reload(*args):
        if args == ("omarchy", "shell", "shell", "reloadConfig") and b'"lock": 600' in backend.shell_config.read_bytes():
            raise ConfigError("reload failed")
        return command(*args)

    monkeypatch.setattr(core, "command", fail_first_reload)
    with pytest.raises(ConfigError, match="Previous shell config restored"):
        engine.apply(engine.preview_idle("lock", 600))
    assert backend.shell_config.read_bytes() == original
    assert settings["idle"]["lock"] == 300


def test_inactive_shell_uses_user_document_instead_of_deep_merge(idle_desktop):
    backend, _, settings = idle_desktop
    settings["live"] = False
    backend.shell_config.write_text('{"version":1,"idle":{"lock":800}}')
    defaults = backend.defaults / "config/omarchy/shell.json"
    defaults.parent.mkdir(parents=True)
    defaults.write_text('{"version":1,"idle":{"lock":900,"screensaver":42}}')
    info = backend.inspect()
    assert info["idle"] == {"lock": 800, "screensaver": 150}
    assert info["idle_writable"]


@pytest.mark.parametrize("version", ["4.0.0", "4.1.0", "4.2.0", "4.3.0", "4.4.0", "4.5.0", "4.6.0"])
def test_local_version_edits_wallpaper_and_dock_offline(idle_desktop, version):
    backend, engine, settings = idle_desktop
    backend.version = version
    settings["live"] = False
    candidate = backend.home / "Pictures" / "mountain range.png"
    wallpaper = engine.preview(candidate)
    assert not wallpaper.live
    assert engine.apply(wallpaper)
    assert backend.link.resolve().read_bytes() == candidate.read_bytes()
    layout = engine.preview_layout("dock", "autohide", True)
    assert not layout.live
    ident = engine.apply(layout)
    assert json.loads(backend.shell_config.read_text())["dock"]["autohide"] is True
    engine.apply(engine.restore_preview(ident))
    assert "dock" not in json.loads(backend.shell_config.read_text())


@pytest.mark.parametrize("version", ["4.0.0", "4.1.0", "4.2.0", "4.3.0", "4.4.0", "4.5.0", "4.6.0"])
def test_local_version_verifies_background_ipc(desktop, version):
    backend, engine, _, second, settings = desktop
    backend.version = version
    engine.apply(engine.preview(second))
    assert settings["selected"] == str(backend.link.resolve())


@pytest.fixture
def shortcut_desktop(desktop, monkeypatch):
    backend, engine, _, _, _ = desktop
    path = backend.bindings_file
    path.parent.mkdir(parents=True)
    path.with_name("hyprland.lua").write_text('require("hypr.bindings")\n')
    path.write_text('-- Manual shortcut config\nlocal retained = true\n')
    path.chmod(0o640)
    original = {"key": "K", "modmask": 64, "description": "Existing window action"}
    active = {"bindings": [original], "live": True, "reject": False}
    command = core.command

    def hyprland(*args):
        if args == ("hyprctl", "-j", "binds"):
            return json.dumps(active["bindings"]) if active["live"] else ""
        if args == ("hyprctl", "configerrors"):
            return ""
        if args == ("hyprctl", "reload"):
            source = path.read_text()
            if active["reject"] and "Open browser" in source:
                return "invalid bindings"
            active["bindings"] = [original]
            if "Open browser" in source:
                active["bindings"] = [{"key": "K", "modmask": 64, "description": "Open browser"}]
            return "ok"
        return command(*args)

    monkeypatch.setattr(core, "command", hyprland)
    return backend, engine, active


@pytest.mark.parametrize("version", ["4.0.0", "4.1.0", "4.2.0", "4.3.0", "4.4.0", "4.5.0", "4.6.0"])
def test_shortcut_conflict_apply_remove_and_tty_restore(shortcut_desktop, version, monkeypatch):
    backend, engine, active = shortcut_desktop
    backend.version = version
    # Recovery CLI constructs its own backend through the patched command.
    previous_command = core.command
    def versioned_command(*args):
        return version if args == ("omarchy", "version") else previous_command(*args)
    monkeypatch.setattr(core, "command", versioned_command)
    original = backend.bindings_file.read_bytes()
    plan = engine.preview_binding("SUPER + k", "Open browser", "omarchy launch browser")
    assert plan.conflicts[0]["description"] == "Existing window action"
    assert plan.data.startswith(original)
    assert b'o.rebind("SUPER + K", "Open browser", "omarchy launch browser")' in plan.data
    ident = engine.apply(plan)
    assert backend.bindings_file.stat().st_mode & 0o777 == 0o640
    assert active["bindings"][0]["description"] == "Open browser"
    remove = engine.preview_binding("SUPER + K")
    assert remove.data == original
    assert engine.apply(remove, keep_snapshot=False) == 0
    assert [row[0] for row in engine.snapshots()] == [ident]
    assert active["bindings"][0]["description"] == "Existing window action"
    retained = engine.apply(engine.preview_binding("SUPER + K", "Open browser", "omarchy launch browser"))
    active["live"] = False
    assert cli.main(["restore", str(retained), "--yes", "--without-snapshot"]) == 0
    assert backend.bindings_file.read_bytes() == original
    assert [row[0] for row in engine.snapshots()] == [retained, ident]


def test_shortcut_conflicts_rechecked_after_review(shortcut_desktop):
    backend, engine, active = shortcut_desktop
    original = backend.bindings_file.read_bytes()
    plan = engine.preview_binding("SUPER + K", "Open browser", "omarchy launch browser")
    active["bindings"][0]["description"] = "Changed externally"
    with pytest.raises(ConfigError, match="Shortcuts changed since review"):
        engine.apply(plan)
    assert backend.bindings_file.read_bytes() == original
    assert engine.snapshots() == []


def test_shortcut_apply_failure_without_snapshot_rolls_back(shortcut_desktop):
    backend, engine, active = shortcut_desktop
    original = backend.bindings_file.read_bytes()
    plan = engine.preview_binding("SUPER + K", "Open browser", "omarchy launch browser")
    active["reject"] = True
    with pytest.raises(ConfigError, match="Previous shortcut file restored"):
        engine.apply(plan, keep_snapshot=False)
    assert backend.bindings_file.read_bytes() == original
    assert engine.snapshots() == []
    assert not list(engine.objects.glob("*.lua"))
    with engine.database() as db:
        assert db.execute("SELECT count(*) FROM snapshots").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM journal").fetchone() == (0,)


def test_snapshot_deletion_has_review_and_ids_do_not_reuse(desktop, capsys):
    backend, engine, _, second, _ = desktop
    ident = engine.apply(engine.preview(second))
    current = backend.link.readlink()
    assert cli.main(["snapshots", "delete", str(ident)]) == 1
    assert any(row[0] == ident for row in engine.snapshots())
    assert "Delete snapshot" in capsys.readouterr().out
    assert cli.main(["snapshots", "delete", str(ident), "--yes"]) == 0
    assert engine.snapshots() == []
    assert backend.link.readlink() == current
    assert engine.save("Later") > ident


def test_interrupted_temporary_snapshot_remains_available_for_recovery(desktop, monkeypatch):
    backend, engine, first, second, _ = desktop
    switch = backend.switch

    def interrupt(expected, target, value, live, theme):
        backend.replace_link(value.link)
        raise KeyboardInterrupt

    monkeypatch.setattr(backend, "switch", interrupt)
    with pytest.raises(KeyboardInterrupt):
        engine.apply(engine.preview(second), keep_snapshot=False)
    assert engine.snapshots() == []
    with engine.database() as db:
        assert db.execute("SELECT retained FROM snapshots").fetchall() == [(0,)]
    monkeypatch.setattr(backend, "switch", switch)
    engine.recover_pending()
    assert backend.link.resolve() == first
    with engine.database() as db:
        assert db.execute("SELECT count(*) FROM snapshots").fetchone() == (0,)


def test_managed_lua_escapes_quotes_and_preserves_surrounding_bytes():
    from omarchy_configurator.shortcuts import patch_binding

    source = b"-- user's first line\r\n-- original tail\r\n"
    updated = patch_binding(source, "SUPER + K", 'Open "work"', r'printf "%s" "a\b"')
    assert updated.startswith(source)
    assert b'Open \\"work\\"' in updated
    assert patch_binding(updated, "SUPER + K") == source


def test_doctor_reports_live_idle_config_errors_and_unloaded_workspace_rules(idle_desktop, monkeypatch, capsys):
    backend, engine, settings = idle_desktop
    original = backend.shell_config.read_bytes()
    settings["idle"] = {
        "lock": 60, "screensaver": 30, "stayAwake": True,
        "lastEvent": "wake", "appInhibitors": [{"app": "Browser"}],
    }
    folder = backend.bindings_file.parent
    folder.mkdir(parents=True)
    (folder / "hyprland.lua").write_text('require("hypr.monitors")\n-- require("hypr.workspaces")\n')
    (folder / "workspaces.lua").write_text('hl.workspace_rule({workspace = "2", monitor = "DP-1"})')
    command = core.command

    def fake(*args):
        if args == ("hyprctl", "configerrors"):
            return "bindings.lua:42: syntax error"
        return command(*args)

    monkeypatch.setattr(core, "command", fake)
    assert cli.main(["doctor", "--json"]) == 0
    checks = {item["title"]: item for item in json.loads(capsys.readouterr().out)}
    assert "bindings.lua:42" in checks["Hyprland configuration"]["detail"]
    assert "On disk" in checks["Idle service"]["detail"]
    assert "Stay Awake" in checks["Idle service"]["detail"]
    assert "Browser" in checks["Idle service"]["detail"]
    assert "no direct import" in checks["Workspace rules"]["detail"]
    assert backend.shell_config.read_bytes() == original
    assert not engine.state.exists()


def test_doctor_only_offers_supported_restart(desktop, monkeypatch):
    from omarchy_configurator import health

    backend, _, _, _, _ = desktop
    command = core.command
    native = backend.defaults / "bin/omarchy-restart-shell"
    native.touch()

    def fake(*args):
        if args == ("hyprctl", "configerrors"):
            return ""
        return command(*args)

    monkeypatch.setattr(core, "command", fake)
    calls = []
    monkeypatch.setattr(health, "command", lambda *args, **kwargs: calls.append((args, kwargs)))
    assert health.inspect_health(backend)[1]
    health.restart_shell(backend)
    assert calls == [(("omarchy", "restart", "shell"), {"timeout": 125})]
    backend.version = "3.9.0"
    with pytest.raises(ConfigError, match="Restart requires"):
        health.restart_shell(backend)
    assert len(calls) == 1


def test_move_existing_shortcut_checks_old_and_new_bindings(shortcut_desktop, monkeypatch):
    backend, engine, active = shortcut_desktop
    old = {"key": "SUPER + K", "modmask": 64, "description": "Open notes",
           "dispatcher": "exec", "arg": "notes --open"}
    active["bindings"] = [old]
    command = core.command

    def move_reload(*args):
        result = command(*args)
        if args == ("hyprctl", "reload"):
            data = backend.bindings_file.read_text()
            if 'hl.unbind("SUPER + K")' in data:
                active["bindings"] = [{"key": "SUPER + M", "modmask": 64, "description": "Open notes"}]
            else:
                active["bindings"] = [old]
        return result

    monkeypatch.setattr(core, "command", move_reload)
    plan = engine.preview_binding("SUPER + M", move_from="SUPER + K")
    assert plan.description == "Open notes"
    assert 'o.rebind("SUPER + M", "Open notes", "notes --open"); hl.unbind("SUPER + K")' in plan.data.decode()
    ident = engine.apply(plan)
    assert backend.shortcuts()[0]["key"] == "SUPER + M"
    assert engine.apply(engine.restore_preview(ident))
    assert backend.shortcuts() == [old]


def test_lock_appearance_preserves_preferences_and_restores_missing_file(desktop):
    backend, engine, _, _, _ = desktop
    color = backend.defaults / "shell/Commons/Color.qml"
    color.parent.mkdir(parents=True)
    color.write_text("function loadUserShell() {}")
    backend.lock_style.parent.mkdir(parents=True)
    plan = engine.preview_lock_style("#123456", "#ffffff", 75)
    ident = engine.apply(plan)
    assert '[lock]\nbackground = "#123456"' in backend.lock_style.read_text()
    engine.apply(engine.restore_preview(ident), keep_snapshot=False)
    assert not backend.lock_style.exists()
    backend.lock_style.write_text('[font]\nbase-size = 12\n[lock]\ntext = "#222222" # keep\n')
    plan = engine.preview_lock_style("#123456", "#ffffff", 75)
    assert b'[font]\nbase-size = 12\n' in plan.data
    assert b'text = "#ffffff" # keep' in plan.data


def test_sddm_theme_preserves_other_settings_and_restores_previous_theme(desktop, monkeypatch):
    import subprocess
    import sys
    from pathlib import Path

    backend, engine, _, _, _ = desktop
    sandbox = backend.home / "system"
    backend.system = sandbox
    backend.sddm_file = sandbox / "etc/sddm.conf"
    backend.sddm_themes = sandbox / "usr/share/sddm/themes"
    backend.sddm_file.parent.mkdir(parents=True)
    backend.sddm_file.write_text("[Autologin]\nUser=dodo\n[Theme]\nCurrent=original\n")
    (sandbox / "usr/bin").mkdir(parents=True)
    (sandbox / "usr/bin/pkexec").touch()
    lock = sandbox / "run/lock/omadialbox-sddm.lock"
    lock.parent.mkdir(parents=True)
    for name in ("original", "new"):
        path = backend.sddm_themes / name / "metadata.desktop"
        path.parent.mkdir(parents=True)
        path.touch()
    monkeypatch.setattr(backend, "login_manager", lambda: "sddm")
    original = core.command
    calls = []

    def privileged(*args, **kwargs):
        if args[0] != "/usr/bin/pkexec":
            return original(*args)
        calls.append(args[-1])
        # Exercise the actual helper with a synthetic /etc and installed themes.
        script = args[4]
        for src, dest in (("/etc/sddm.conf", backend.sddm_file),
                          ("/usr/share/sddm/themes", backend.sddm_themes),
                          ("/run/lock/omadialbox-sddm.lock", lock)):
            script = script.replace(f'Path("{src}")', f'Path({str(dest)!r})')
            script = script.replace(f'os.open("{src}",', f'os.open({str(dest)!r},')
        subprocess.run([sys.executable, "-I", "-c", script, *args[5:]], check=True, capture_output=True)
        return ""

    monkeypatch.setattr(core, "command", privileged)
    with pytest.raises(ConfigError, match="installed SDDM theme"):
        engine.preview_sddm("../new")
    plan = engine.preview_sddm("new")
    assert plan.before_label == "original"
    ident = engine.apply(plan)
    assert "[Autologin]\nUser=dodo\n" in backend.sddm_file.read_text()
    assert "Current = new" in backend.sddm_file.read_text()
    assert engine.apply(engine.restore_preview(ident))
    assert "Current = original" in backend.sddm_file.read_text()
    assert calls == ["new", "original"]
    bundled = engine.preview_sddm("omadialbox-forest")
    ident = engine.apply(bundled)
    assert "Current = omadialbox-forest" in backend.sddm_file.read_text()
    theme = backend.sddm_themes / "omadialbox-forest"
    assert 'color: "#0e211b"' in (theme / "Main.qml").read_text()
    assert (theme / "metadata.desktop").is_file()
    engine.apply(engine.restore_preview(ident))
    assert "Current = original" in backend.sddm_file.read_text()



def test_browser_shortcut_prefills_and_can_edit_action_without_moving(shortcut_desktop):
    backend, engine, active = shortcut_desktop
    stock = backend.defaults / "default/hypr/bindings"
    stock.mkdir(parents=True)
    (stock / "applications.lua").write_text(
        'o.bind("SUPER + SHIFT + B", "Browser", { omarchy = "browser" })\n'
        'o.bind("SUPER + SHIFT + ALT + B", "Browser (private)", { omarchy = "browser --private" })\n'
    )
    (backend.defaults / "bin/omarchy-launch-browser").touch()
    original = {"key": "SHIFT + SUPER + B", "modmask": 65, "description": "Browser", "dispatcher": "__lua"}
    private = {"key": "SHIFT + ALT + SUPER + B", "modmask": 73, "description": "Browser (private)", "dispatcher": "__lua"}
    active["bindings"] = [original, private]
    info = backend.inspect()
    assert info["shortcut_commands"] == ("omarchy-launch-browser", "omarchy-launch-browser --private")
    plan = engine.preview_binding("SHIFT + SUPER + B", "Work browser", "firefox --new-window",
                                  move_from="SHIFT + SUPER + B", expected_source=original)
    assert b'o.rebind("SUPER + SHIFT + B", "Work browser", "firefox --new-window")' in plan.data
    assert b"hl.unbind" not in plan.data
    assert plan.source_bind == original
    unchanged = engine.preview_binding("SHIFT + SUPER + B", "Browser", "omarchy-launch-browser",
                                       move_from="SHIFT + SUPER + B", expected_source=original)
    assert engine.apply(unchanged) is None


def test_browser_move_unbinds_the_exact_stock_modifier_order(shortcut_desktop, monkeypatch):
    backend, engine, active = shortcut_desktop
    stock = backend.defaults / "default/hypr/bindings"
    stock.mkdir(parents=True)
    (stock / "applications.lua").write_text('o.bind("SUPER + SHIFT + B", "Browser", { omarchy = "browser" })\n')
    (backend.defaults / "bin/omarchy-launch-browser").touch()
    row = {"key": "SHIFT + SUPER + B", "modmask": 65, "description": "Browser", "dispatcher": "__lua"}
    active["bindings"] = [row]
    plan = engine.preview_binding("SUPER + B", "Browser", "omarchy-launch-browser", move_from="SHIFT + SUPER + B")
    assert b'o.rebind("SUPER + B", "Browser", "omarchy-launch-browser"); hl.unbind("SUPER + SHIFT + B")' in plan.data

    command = core.command

    def reload(*args):
        if args == ("hyprctl", "reload"):
            data = backend.bindings_file.read_bytes()
            active["bindings"] = [] if b'hl.unbind("SUPER + SHIFT + B")' in data else [row]
            if b'o.rebind("SUPER + B"' in data:
                active["bindings"].append({**row, "key": "SUPER + B", "modmask": 64})
            return "ok"
        return command(*args)

    monkeypatch.setattr(core, "command", reload)
    assert engine.apply(plan)
    assert [item["key"] for item in backend.shortcuts()] == ["SUPER + B"]


def test_desktop_text_size_keeps_lock_style_and_can_restore(desktop):
    backend, engine, _, _, _ = desktop
    support = backend.defaults / "shell/Commons/Color.qml"
    support.parent.mkdir(parents=True)
    support.write_text("function loadUserShell() {}")
    backend.lock_style.parent.mkdir(parents=True)
    original = b'[lock]\ntext = "#ffffff"\n[font]\nbase-size = 12\n'
    backend.lock_style.write_bytes(original)
    snapshot = engine.apply(engine.preview_shell_text_size(17))
    assert backend.lock_style.read_bytes() == original.replace(b"12", b"17")
    assert engine.snapshots()[0][-1] == "Desktop appearance"
    engine.apply(engine.restore_preview(snapshot), keep_snapshot=False)
    assert backend.lock_style.read_bytes() == original


def test_stock_window_actions_can_be_prefilled(shortcut_desktop):
    backend, _, _ = shortcut_desktop
    stock = backend.defaults / "default/hypr/bindings"
    stock.mkdir(parents=True)
    (stock / "tiling.lua").write_text(
        'o.bind("SUPER + T", "Toggle floating", hl.dsp.window.float({ action = "toggle" }))\n'
        'o.bind("SUPER + LEFT", "Focus left", hl.dsp.focus({ direction = "l" }))\n'
    )
    rows = [
        {"key": "T", "modmask": 64, "description": "Toggle floating"},
        {"key": "LEFT", "modmask": 64, "description": "Focus left"},
    ]
    assert backend.shortcut_commands(rows) == (
        """hyprctl dispatch 'hl.dsp.window.float({ action = "toggle" })'""",
        """hyprctl dispatch 'hl.dsp.focus({ direction = "l" })'""",
    )


def test_function_keys_and_voice_filter():
    from omarchy_configurator.shortcuts import parse_combination, voice_binding

    assert parse_combination("F9") == (0, "f9")
    assert parse_combination("XF86Calculator") == (0, "xf86calculator")
    assert voice_binding({"description": "Start dictation (push-to-talk)"})
    assert voice_binding({}, "omarchy-dictation toggle")
    assert not voice_binding({"description": "Toggle microphone mute"})
    with pytest.raises(ValueError):
        parse_combination("A")


def test_media_and_workspace_commands_are_editable(shortcut_desktop):
    backend, engine, active = shortcut_desktop
    stock = backend.defaults / "default/hypr/bindings"
    stock.mkdir(parents=True)
    (stock / "media.lua").write_text(
        'o.bind("XF86AudioRaiseVolume", "Volume up", { audio = "raise" }, { locked = true, repeating = true })\n'
    )
    (stock / "tiling.lua").write_text('o.bind("SUPER + " .. key, "Switch to workspace " .. workspace, o.workspaces.focus(workspace))\n')
    volume = {"key": "XF86AudioRaiseVolume", "modmask": 0, "description": "Volume up",
              "dispatcher": "__lua", "locked": True, "repeat": True}
    workspace = {"key": "SUPER + code:10", "modmask": 64, "description": "Switch to workspace 1", "dispatcher": "__lua"}
    active["bindings"] = [volume, workspace]
    assert backend.shortcut_commands([volume, workspace]) == (
        "omarchy-audio-output-volume raise", "hyprctl eval 'o.workspaces.focus(1)()'"
    )
    plan = engine.preview_binding("F8", move_from="XF86AudioRaiseVolume")
    assert b"{ locked = true, repeating = true }" in plan.data
    from omarchy_configurator.shortcuts import managed_entries
    assert (0, "f8") in managed_entries(plan.data)[2]


def test_snapshot_index_rejects_symlinks_and_uses_private_permissions(desktop):
    _, engine, _, _, _ = desktop
    engine.state.mkdir(parents=True, mode=0o700)
    target = engine.state / "unrelated"
    target.write_text("leave this alone")
    index = engine.state / "snapshots.sqlite3"
    index.symlink_to(target)
    with pytest.raises(OSError):
        with engine.database():
            pass
    assert target.read_text() == "leave this alone"
    index.unlink()
    with engine.database():
        assert index.stat().st_mode & 0o777 == 0o600


def test_sddm_rejects_untrusted_theme_files(tmp_path):
    from omarchy_configurator.appearance import trusted_sddm_theme

    path = tmp_path / "sample"
    path.mkdir()
    qml = path / "Main.qml"
    qml.write_text("Rectangle {}")
    qml.chmod(0o666)
    with pytest.raises(ValueError, match="untrusted system path"):
        trusted_sddm_theme(tmp_path, "sample")
    qml.chmod(0o644)
    trusted_sddm_theme(tmp_path, "sample")
    qml.unlink()
    qml.symlink_to("/etc/passwd")
    with pytest.raises(ValueError, match="untrusted system path"):
        trusted_sddm_theme(tmp_path, "sample")
