# OmaDialbox

![OmaDialbox showing the Wallpaper page with sample artwork](docs/screenshot.png)

Type `OmaDialbox` to open the desktop app after installing it. You can also open **OmaDialbox** from the application launcher.

OmaDialbox lets you review, apply, and verify wallpaper, idle timer, shortcut, and bar and dock layout changes. Use the visual controls or enter a request such as `Set my wallpaper to "mountains.jpg"`, `Lock after five minutes`, or `Move the dock to the left`. The layout preview animates before you commit. Use **Reduce motion** to turn off transitions.

## Install and launch

### npm

Install locally and launch from the same directory:

```sh
npm install omadialbox
npm exec -- OmaDialbox
```

For a system-wide command, install globally and launch with either supported spelling:

```sh
npm install -g omadialbox
OmaDialbox
# or: omadialbox
```

Version 0.6.24 and newer includes the Linux x86-64 Qt and PySide6 runtime inside the npm package. Installing the package installs that runtime along with the app; there is no separate PySide download or `pip install`. The app uses Omarchy's system Python and FFmpeg. Version 0.6.21 did not bundle Qt; upgrade to 0.6.24 or newer to avoid a separate PySide installation.

To install without registry access, copy the npm tarball to the machine and run:

```sh
npm install --offline ./dist/omadialbox-0.6.24.tgz
npm exec -- OmaDialbox
```

Open **Desktop → Screensaver** to preview your current art, enter your name or message, choose its design, and review the desktop animation toggle. Omarchy uses random effects for the screensaver itself. The desktop toggle controls animations, blur and shadows.

To upgrade, run `npm update -g omadialbox`. Run `OmaDialbox --version` to check the installed version.

If an older Arch package takes precedence, launch the npm build with `"$(npm prefix -g)/bin/OmaDialbox"`. Add `--version` to check which build is running.

### Arch package

On Arch, install the built package and launch the app.

```sh
sudo pacman -U dist/omarchy-configurator-0.6.24-1-any.pkg.tar.zst
OmaDialbox
```

Build the Arch package from source with `makepkg`. For Python development, install with `python -m pip install '.[gui,test]'` in a virtual environment and install FFmpeg for wallpaper validation. Run the tests with `python -m pytest -q`.

## Quick start

1. Open `OmaDialbox` from your Omarchy session. Use **Find a setting** to navigate.
2. In **Wallpaper**, choose a local image or video. In **Idle timers**, select the lock or screensaver timer and enter seconds. Use **Bar & dock** to review placement and dock visibility.
3. To enter a plain English request, type it in the bottom field and click **Review request**. Try `Lock after five minutes` or `Move the dock to the left`.
4. Review the proposed values and affected settings. Choose **Apply with snapshot** for an undo point or **Apply without snapshot** to skip retaining one.
5. Use **Undo last change** or open **Snapshots** to review and restore a saved change.

In **Desktop → Screensaver**, enter your own name or message, choose a design, and review the live layout before applying. Use **Edit text art directly** to paste your own design. **Reduce motion** controls transitions in OmaDialbox. The Desktop animation setting controls Omarchy animations, blur and shadows.

If the global command is missing, check that `$(npm prefix -g)/bin` is on your PATH. For a local install, use `npm exec -- OmaDialbox` from the project directory. If the desktop is inaccessible, run the recovery CLI from a TTY. To remove a global install, use `npm uninstall -g omadialbox`.

## Omarchy bar shortcut

After npm installation, the first launch with a supported Omarchy shell connected shows a one-time setup prompt. In that prompt, choose **Left**, **Center**, **Right**, or **No shortcut**. Click the gear icon on the bar to open OmaDialbox. Use the **Bar shortcut settings** gear in the bottom-right corner of the app to move or disable it later. This also works with the npm installation and uses the installed launcher path.

## Compatibility

| Environment | Coverage | Verification |
| --- | --- | --- |
| Omarchy 4.6, x86-64 | Wallpaper, idle, shortcuts, bar/dock, and recovery | Tagged sources reviewed. Transaction tests use isolated desktop fixtures. Live 4.6 and relogin checks are pending. |
| Omarchy 4.5, x86-64 | Wallpaper, idle, shortcuts, bar/dock, and recovery | Local sources inspected. Edits and the UI were exercised against isolated fixtures. Live IPC was unavailable in the build sandbox. |
| Other versions and architectures | Read-only inspection when files and IPC are available | Untested |

Omarchy 4.0.0 and later 4.x releases now pass the version check. Controls remain dependent on detected backend files: shortcut editing requires loaded Lua bindings; idle and bar/dock editing require the compatible Omarchy shell. Legacy Hyprland `.conf`, hypridle, and Waybar editing are not implemented yet. These older installations can open the app and inspect their desktop, but do not yet have full editing coverage. Tests cover version detection from 4.0 through 4.6; real sessions on the older releases remain unverified.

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

## GitHub Packages

The **Publish GitHub npm package** workflow reads the version from `package.json`, bundles Qt and PySide6, publishes the GitHub package, and creates a GitHub Release named `v<version>` with the npm tarball attached. It also publishes the unscoped `omadialbox` package to npmjs.com when the repository has an `NPM_TOKEN` Actions secret. The tag and Release are generated from the package version; you do not create or push a tag yourself.

1. Update the version in `package.json`, `pyproject.toml`, `PKGBUILD`, and `omarchy_configurator/__init__.py`, then push the changes to `main`.
2. Open **Actions → Publish GitHub npm package → Run workflow** and select `main`.
3. When the run succeeds, open **Packages** in the repository and check the published version.

Each package version can be published once. No Git tag is required. To install from GitHub Packages, [configure npm authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-npm-registry), then run:

```sh
npm install @santhoshdodo2721/omadialbox --registry https://npm.pkg.github.com
npm exec -- OmaDialbox
```

## License

OmaDialbox is available under the [MIT License](LICENSE). Bundled third-party components retain their own licenses.
