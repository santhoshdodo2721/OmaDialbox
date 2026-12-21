# OmaDialbox

[![Weekly npm downloads](https://img.shields.io/npm/dw/omadialbox?label=npm%20downloads%2Fweek)](https://www.npmjs.com/package/omadialbox?activeTab=versions)

![Animated walkthrough showing first-launch theme and bar placement, the default and installed plugin views, and a switch to the Paper theme](docs/walkthrough.gif)

[View the static setup screenshot](docs/images/first-launch.png) if you prefer not to watch the animation.

Type `OmaDialbox` to open the desktop app after installing it. You can also open **OmaDialbox** from the application launcher.

OmaDialbox lets you review, apply, and verify wallpaper, idle timer, shortcut, and bar and dock layout changes. Use the visual controls or enter a request such as `Set my wallpaper to "mountains.jpg"`, `Lock after five minutes`, or `Move the dock to the left`. The layout preview animates before you commit. Use **Reduce motion** to turn off transitions.

## What’s in 1.0.2

This update adds Default Apps and installed app shortcuts, and improves wallpaper validation and video previews.

This patch caps community theme downloads at 64 MiB and limits the archive and
extracted files to 256 MiB combined. It cleans up partial downloads on failure.

1. **Set up the app.** Choose a theme in the animated preview and a position for the optional bar shortcut. The controls beside the version label let you change those choices later.
2. **Manage plugins.** Open **Plugins**, then switch between **Default plugins** and **Installed plugins**. Select an installed plugin to validate, update, enable, disable, or uninstall it.
3. **Recover changes.** Use **Snapshots** to restore supported settings and **Health** to diagnose desktop services. Both are at the bottom of the sidebar.

The animation shows the actual app with a sample plugin inventory. **Reduce motion** switches themes and pages without animation. Lock and SDDM selectors include Arctic, Slate, Plum, and High contrast presets. The lock preview reports text contrast.

<details>
<summary>Setup and plugin screenshots</summary>

**First launch** shows a live preview of your selected theme beside bar shortcut placement.

![First-launch theme and bar shortcut setup](docs/images/first-launch.png)

**Default plugins** shows the built-in Omarchy widgets and services.

![Default plugins view showing Clock and Workspaces](docs/images/default-plugins.png)

**Installed plugins** shows additions and their available management actions.

![Installed plugins view showing Weather and OmaDialbox](docs/images/installed-plugins.png)

**Themes** previews installed palettes before you apply them to the app.

![Themes view showing a preview of an installed palette](docs/images/themes.png)

</details>

The appearance selector includes Midnight, Forest, Plum, Amber, Paper, Arctic,
and High contrast, plus Desktop/Light/Dark and an imported desktop palette.
Theme changes fade briefly when motion is enabled. These app themes are built
in and work offline.

Open **Themes** to inspect installed desktop palettes or explicitly load the
[official community catalogue](https://omarchy.org/themes/). Review a GitHub
repository before downloading it. OmaDialbox saves a source snapshot in a new
directory, with a 64 MiB download cap and a 256 MiB combined archive and
extraction budget. It discards partial downloads and keeps existing themes in
place. Use the palette within OmaDialbox, or open Omarchy's
native theme picker for a desktop-wide switch. Native desktop theme switching
is outside OmaDialbox's setting snapshots. The app does not fetch catalogues or
theme images automatically. Only public HTTPS GitHub repositories are supported
by the in-app downloader; other catalogue repositories can be opened externally.

## Install and launch

### npm

Install the bundled 1.0.2 archive with npm. [GitHub Release and SHA-256 checksum](https://github.com/santhoshdodo2721/OmaDialbox/releases/tag/v1.0.2)

Install locally and launch from the same directory:

Run these installation commands from a directory outside the OmaDialbox source
repository. Installing the published app inside its own source directory can add
a self-dependency; the package build rejects that configuration.

```sh
npm install https://github.com/santhoshdodo2721/OmaDialbox/releases/download/v1.0.2/omadialbox-1.0.2.tgz
npm exec -- OmaDialbox
```

For a system-wide command, install globally and launch with either supported spelling:

```sh
npm install -g https://github.com/santhoshdodo2721/OmaDialbox/releases/download/v1.0.2/omadialbox-1.0.2.tgz
OmaDialbox
# or: omadialbox
```

The npm package bundles Qt and PySide6. Installing the archive installs the GUI runtime with the app, with no separate GUI dependency download or install script required. Launches work offline after installation. Omarchy provides Python and FFmpeg. The 1.0.2 archive is approximately 40 MB; unused Qt development tools and QML/PDF plugins are excluded while Widgets, supported image formats, and desktop platform plugins remain bundled.

To install without registry access, copy the bundled npm tarball and run:

```sh
npm install --offline ./dist/omadialbox-1.0.2.tgz
npm exec -- OmaDialbox
```

Open **Desktop → Screensaver** to preview your current art, enter your name or message, choose its design, and review the desktop animation toggle. Omarchy uses random effects for the screensaver itself. The desktop toggle controls animations, blur and shadows.

To upgrade, run `npm install -g https://github.com/santhoshdodo2721/OmaDialbox/releases/download/v1.0.2/omadialbox-1.0.2.tgz`. Run `OmaDialbox --version` to check the installed version.

If an older Arch package takes precedence, launch the npm build with `"$(npm prefix -g)/bin/OmaDialbox"`. Add `--version` to check which build is running.

### Arch package

On Arch, install the built package and launch the app.

```sh
sudo pacman -U dist/omarchy-configurator-1.0.2-1-any.pkg.tar.zst
OmaDialbox
```

Build the Arch package from source with `makepkg`. For Python development, install with `python -m pip install '.[gui,test]'` in a virtual environment and install FFmpeg for wallpaper validation. Run the tests with `python -m pytest -q`.

## Quick start

For npm's available terminal progress and request status, install with `npm install --progress=true --loglevel=http https://github.com/santhoshdodo2721/OmaDialbox/releases/download/v1.0.2/omadialbox-1.0.2.tgz`. npm controls this display and does not provide a reliable live transfer-speed meter for package downloads.


1. Open `OmaDialbox` from your Omarchy session. Use **Find a setting** to navigate.
2. In **Wallpaper**, choose a local image or video. In **Idle timers**, select the lock or screensaver timer and enter seconds. Use **Bar & dock** to review placement and dock visibility.
3. To enter a plain English request, type it in the bottom field and click **Review request**. Try `Lock after five minutes` or `Move the dock to the left`.
4. Review the proposed values and affected settings. Choose **Apply with snapshot** for an undo point or **Apply without snapshot** to skip retaining one.
5. Use **Undo last change** or open **Snapshots** to review and restore a saved change.

In **Desktop → Screensaver**, enter your own name or message, choose a design, and review the live layout before applying. Use **Edit text art directly** to paste your own design. **Reduce motion** controls transitions in OmaDialbox. The Desktop animation setting controls Omarchy animations, blur and shadows.

If the global command is missing, check that `$(npm prefix -g)/bin` is on your PATH. For a local install, use `npm exec -- OmaDialbox` from the project directory. If the desktop is inaccessible, run the recovery CLI from a TTY. To remove a global install, use `npm uninstall -g omadialbox`.

## Omarchy bar shortcut

### Manage installed plugins

On first launch, choose an app theme and where to place the OmaDialbox bar shortcut, or select **No shortcut**. OmaDialbox remembers setup across later launches and updates. Change either choice from the controls in the bottom corner.

Open **Plugins** below **Themes** and choose **Default plugins** for Omarchy’s built-in plugins or **Installed plugins** for additions, including local and linked plugins. Search within either view. Enable or disable a plugin, choose a bar section when enabling a widget, update a Git-managed plugin, validate its files, open its folder, or uninstall it after reviewing the prompt.

**Browse marketplace** opens the official catalogue. **Add from GitHub** uses Omarchy’s installer with activation left for a separate review. If a plugin is on disk but the shell has yet to discover it, use **Rescan shell** and check its status again. When the shell is unavailable, the page shows user plugin folders with unknown status. Use **Health** to inspect the shell and review a restart. Plugin operations use Omarchy’s own tools and are separate from OmaDialbox snapshots.

### Install as an Omarchy plugin

The repository includes the `santhoshdodo2721.omadialbox` bar widget. It opens the installed desktop app and follows the bar's theme and horizontal or vertical layout. Install the app first, then add the plugin:

```sh
npm install -g https://github.com/santhoshdodo2721/OmaDialbox/releases/download/v1.0.2/omadialbox-1.0.2.tgz
omarchy plugin add https://github.com/santhoshdodo2721/OmaDialbox.git --enable
```

The plugin appears at the right edge by default; the Omarchy installer may ask for placement. Click its gear icon to open the desktop app.

### Update or move the plugin

If the plugin is already installed, update it instead of running `plugin add` again:

```sh
omarchy bar move santhoshdodo2721.omadialbox --section left
omarchy plugin update santhoshdodo2721.omadialbox
```

`omarchy plugin update` updates the bar widget, not the desktop app it opens. To update the app, use the instructions for your [npm](#npm) or [Arch package](#arch-package) installation. Check the app version with `OmaDialbox --version`, or `npm exec -- OmaDialbox --version` from the installation directory for a local npm install.

### Disable or remove the plugin

Disable the icon while keeping the plugin installed:

```sh
omarchy plugin disable santhoshdodo2721.omadialbox
```

Remove the installed plugin:

```sh
omarchy plugin remove santhoshdodo2721.omadialbox
```

If you previously enabled the older app-managed shortcut, remove that separately:

```sh
omarchy plugin remove local.omadialbox
```

Run the old-shortcut command only if that plugin is installed. Removing a plugin leaves the desktop app and its snapshots available. To uninstall the global npm app as well, run `npm uninstall -g omadialbox`.

The plugin requires Omarchy’s shell plugin API and OmaDialbox 1.0.1 or newer. Its launcher resolves mise/npm installations before PATH and checks the app version, so an old `/usr/bin/OmaDialbox` cannot silently open instead. It does not install npm or Qt, run install hooks, or change settings automatically. If no current build is found, the widget sends an update hint. Avoid enabling both this plugin and the app's existing `local.omadialbox` shortcut at the same time. Marketplace listing is a separate submission at [Omarchy Plugins](https://plugins.omarchy.org/publish.html); adding the repository does not automatically list it there.

### App-managed shortcut

For plugin validation, compatibility checks, and marketplace submission, see
[plugin publishing instructions](docs/plugin-publishing.md).

<details>
<summary>Marketplace update screenshots</summary>

The checker recognizes the existing OmaDialbox plugin ID.

![Marketplace check passes with a note that the OmaDialbox plugin ID already exists](docs/images/marketplace-check.png)

Use **Verify or update listing** to submit the new GitHub commit for review. [Marketplace update form](https://github.com/omacom/omarchy-plugin-marketplace/issues/new?template=verify-plugin.yml)

![Marketplace publishing guide with the Verify or update listing button](docs/images/marketplace-update.png)

</details>

After npm installation, the first launch with a supported Omarchy shell connected shows a one-time setup prompt. In that prompt, choose **Left**, **Center**, **Right**, or **No shortcut**. Click the gear icon on the bar to open OmaDialbox. Use the **Bar shortcut settings** gear in the bottom-right corner of the app to move or disable it later. This also works with the npm installation and uses the installed launcher path.

## Compatibility

| Environment | Coverage | Verification |
| --- | --- | --- |
| Omarchy 4.6, x86-64 | Wallpaper, idle, shortcuts, bar/dock, and recovery | Tagged sources reviewed. Transaction tests use isolated desktop fixtures. Live 4.6 and relogin checks are pending. |
| Omarchy 4.5, x86-64 | Wallpaper, idle, shortcuts, bar/dock, and recovery | Local sources inspected. Edits and the UI were exercised against isolated fixtures. Live IPC was unavailable in the build sandbox. |
| Other versions and architectures | Read-only inspection when files and IPC are available | Untested |

Omarchy 4.0.0 and later 4.x releases can edit the supported settings when their backend is installed. The official 4.0.0 sources already include Lua bindings, shell.json v1, idle service, bar controls, user shell appearance overrides, and background IPC. Wallpaper verification uses checked background IPC on 4.0–4.5 and theme-transition completion on 4.6+. Tests exercise wallpaper, shortcuts, timer and layout edits with snapshot restoration across 4.0–4.6 version identifiers. These are isolated backend tests; real sessions on older releases remain unverified. Controls for services absent from a release stay unavailable (for example, the stock 4.0.0 tag has no dock command). Modified installations using legacy `.conf`, hypridle, or Waybar require separate adapters. Support for future 4.x releases depends on compatible backend APIs.

See [Omarchy source notes](OMARCHY-SOURCES.md) for configuration ownership, runtime checks, and the boundaries of current coverage.

## Shortcuts

1. Open **Shortcuts → New shortcut** and type a combination such as `Super + K`.
2. Pick a preset, use **Choose Installed App…** to select an app from your desktop launcher, or enter a **Custom command**. In an empty key field, the Zen and Brave presets suggest `Super + Z` and `Super + B`.
3. Click **Apply Shortcut** to review conflicts and confirm the change.

Use **Edit** to change an existing shortcut or **Remove override** to remove a shortcut managed by OmaDialbox. Shortcut changes require a live Hyprland session to check conflicts and verify the reload.

## Default Apps

Open **Default Apps** below **Shortcuts**. Select a category to see which app currently handles it. When several file formats share one default, the card lists the app once. When defaults differ, it shows the app for each format.

Click **Change Default App…** to see installed apps registered for that category. For example, **Web browser** lists apps that open web links, and **Video** lists apps registered for MP4, WebM, or MKV. The page reads back the desktop setting after saving. **Reduce motion** turns off the card transition.

## Wallpaper

Choose a local JPEG, PNG, WebP, GIF, BMP, MP4, M4V, MOV, WebM, MKV, or AVI file. OmaDialbox uses FFmpeg to decode a frame before offering the change, so a damaged file can be rejected before it is applied. Video previews use a still thumbnail when `ffmpegthumbnailer` is available. Use the review screen to apply the change and optionally save a restore point.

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

The **Publish OmaDialbox packages** workflow reads the version from `package.json`, builds the bundled package, publishes the GitHub package, and creates a GitHub Release with the npm tarball attached. It also publishes the unscoped `omadialbox` package to npmjs.com when the repository has an `NPM_TOKEN` Actions secret. The tag and Release are generated from the package version; you do not create or push a tag yourself.

1. Update the version in `package.json`, `pyproject.toml`, `PKGBUILD`, and `omarchy_configurator/__init__.py`, then push the changes to `main`.
2. Open **Actions → Publish OmaDialbox packages → Run workflow** and select `main`.
3. When the run succeeds, open **Packages** in the repository and check the published version.

Each package version can be published once. Reruns skip versions already present in each registry. Network and authentication failures remain errors; npmjs publication can run even if GitHub Packages fails. The workflow reports when NPM_TOKEN is missing. No manually created Git tag is required. To install from GitHub Packages, [configure npm authentication](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-npm-registry), then run:

```sh
npm install @santhoshdodo2721/omadialbox@1.0.2 --registry https://npm.pkg.github.com
npm exec -- OmaDialbox
```

## License

OmaDialbox is available under the [MIT License](LICENSE). Bundled third-party components retain their own licenses.
