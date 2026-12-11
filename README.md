# OmaDialbox

Type `OmaDialbox` to open the desktop app after installing it. You can also open **OmaDialbox** from the application launcher.

OmaDialbox lets you review, apply, and verify wallpaper, idle timer, shortcut, and bar and dock layout changes. Use the visual controls or enter a request such as `Set my wallpaper to "mountains.jpg"`, `Lock after five minutes`, or `Move the dock to the left`. The layout preview animates before you commit. Use **Reduce motion** to turn off transitions.

## Install and launch

### npm test build

From this checkout, install the local npm package with one command. This does not change the system Python or install an Arch package.

```sh
npm install -g ./dist/omadialbox-0.6.9.tgz
OmaDialbox
```

The npm package targets x86-64 Linux and uses the Python, uv, and FFmpeg provided by Omarchy. It uses system PySide6 if available. Otherwise the first graphical start downloads PySide6 Essentials into uv's cache and needs internet access. Recovery commands such as `OmaDialbox snapshots list` use the system Python and work offline. Use an npm global prefix whose binary directory is already on your PATH.

After the beta is published, install from the registry with `npm install -g omadialbox@beta`. Launch it with `OmaDialbox`.

If an older Arch package takes precedence, launch the npm build with `"$(npm prefix -g)/bin/OmaDialbox"`. Add `--version` to check which build is running.

### Arch package

On Arch, install the built package and launch the app.

```sh
sudo pacman -U dist/omarchy-configurator-0.6.9-1-any.pkg.tar.zst
OmaDialbox
```

Build the Arch package from source with `makepkg`. For Python development, install with `python -m pip install '.[gui,test]'` in a virtual environment and install FFmpeg for wallpaper validation. Run the tests with `python -m pytest -q`.

## Compatibility

| Environment | Coverage | Verification |
| --- | --- | --- |
| Omarchy 4.6, x86-64 | Wallpaper, idle, shortcuts, bar/dock, and recovery | Tagged sources reviewed. Transaction tests use isolated desktop fixtures. Live 4.6 and relogin checks are pending. |
| Omarchy 4.5, x86-64 | Wallpaper, idle, shortcuts, bar/dock, and recovery | Local sources inspected. Edits and the UI were exercised against isolated fixtures. Live IPC was unavailable in the build sandbox. |
| Other versions and architectures | Read-only inspection when files and IPC are available | Untested |

See [Omarchy source notes](OMARCHY-SOURCES.md) for configuration ownership, runtime checks, and the boundaries of current coverage.

## Shortcuts

In **Shortcuts**, select an existing shortcut and click **Edit** below the list. The editor fills in its keys, name, and command for command bindings, OmaDialbox shortcuts, and recognized stock actions. You can update any field, including replacing an action while keeping its keys. If Hyprland exposes only a custom Lua action, choose a replacement action or provide a command. To add a shortcut, choose **Record keys**, press a combination with Super, Ctrl, or Alt, then select a preset action or enter a custom command. **Apply changes** opens conflict review. **Remove override** removes an OmaDialbox-managed shortcut and lets the prior binding load again. Editing requires the active Hyprland session so OmaDialbox can check conflicts and verify the reload. It writes a marked section in the user’s `bindings.lua`.

## Desktop configuration

Open **Desktop** to choose an installed SDDM theme and preview lock-screen colors and opacity. SDDM requests administrator approval at Apply and uses the new theme the next time its greeter starts. On greetd, the SDDM selector is unavailable. Lock styling uses Omarchy’s user appearance overrides and can be checked the next time you lock.

## Desktop health

Open **Health** or run `OmaDialbox doctor` to check Hyprland errors, shell connectivity, configured versus running idle timers, Stay Awake, and interrupted changes. The report also flags workspace rules without a direct import and a disabled laptop panel with no active external monitor when the relevant configuration is present. **Copy report** copies the result locally. **Review shell restart** runs Omarchy's own restart command after approval and checks that the shell answers again.

These checks address reports of missing shortcuts after configuration errors, idle monitoring that stopped after unlock, workspace rules that were saved but never loaded, and laptop displays left disabled after disconnecting a monitor. [Shortcuts](https://github.com/omacom/omarchy/issues/14061), [idle monitor](https://github.com/omacom/omarchy/issues/17581), [workspace rules](https://github.com/omacom/omarchy/issues/9422), [laptop display](https://github.com/omacom/omarchy/issues/7226)

## Snapshots and recovery

Choose **Apply with snapshot** to create an undo point or **Apply without snapshot** to keep history unchanged. Both options roll back on failure. The **Snapshots** page lets you review a snapshot before restoring or deleting it. Deleting a snapshot removes its restore point. Wallpaper files shared with the desktop or other restore points remain available.

The first run on a supported desktop archives the current wallpaper. Wallpaper snapshots include an archived media file, so the original can move. Timer and layout edits require an existing version-1 user `shell.json`. They preserve the surrounding JSON bytes. Restoring a shell or shortcut snapshot replaces the captured file. Review the diff before proceeding.

```sh
OmaDialbox inspect
OmaDialbox snapshots list
OmaDialbox snapshots save "Before changing wallpaper"
OmaDialbox restore 2
OmaDialbox restore 2 --without-snapshot
OmaDialbox snapshots delete 2
OmaDialbox recover
```

These commands also work under the original `omarchy-configurator` name. Restore is available from a TTY. When the shell is unavailable, the restored configuration takes effect when it next starts. State lives under `$XDG_STATE_HOME/omarchy-configurator` or `~/.local/state/omarchy-configurator`.

Monitor configuration is read-only. Bar and dock editing covers position and dock auto-hide. Profiles and greetd editing remain future work.
