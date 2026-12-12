# Publishing the OmaDialbox plugin

Reference: https://plugins.omarchy.org/publish.html

The public repository root is the plugin. Keep `manifest.json`, `BarWidget.qml`,
`i18n/en.json`, `packaging/plugin-launch.sh`, `README.md`, and `LICENSE` together.
Its permanent ID is `santhoshdodo2721.omadialbox`. The plugin version is 1.0.0.

The plugin uses Omarchy's `Ui.BarWidget` and `Ui.WidgetButton`, inherits theme,
transparent-bar and vertical-bar behavior, and launches through the scoped bar
API. It does not access other services or authentication internals or start
another shell process. Its application launcher checks the installed app version
and prefers mise/npm over a stale system command.

The external dependency is the installed OmaDialbox desktop application, version
0.6.25 or newer. Install it using npm before enabling the widget. Plugin updates
update the widget, not the separate desktop application.

## Validate before publishing

On an Omarchy development machine, validate a clean checkout without node_modules,
virtual environments, generated runtimes, or symlinks:

```sh
omarchy plugin validate ./OmaDialbox
qmllint -I "$OMARCHY_PATH/shell" ./OmaDialbox/BarWidget.qml
omarchy agent look plugin ./OmaDialbox
```

Some standalone qmllint installations cannot resolve Quickshell's special `qs`
import root. Supply an import directory containing `qs/Commons` and `qs/Ui`
pointing to the installed shell modules when needed. These development import
links must stay outside the submitted plugin directory.

After installing the pushed repository:

```sh
omarchy-shell shell rescanPlugins
omarchy plugin list --json
```

Check the widget on horizontal and vertical bars and with transparent backgrounds.
Click it and confirm that the desktop app is the current installed build. The
isolated preview does not prove that launch or placement works in a real session.

## Marketplace listing

First push the plugin to the public repository. Then use the **Check plugin**
form at https://plugins.omarchy.org/publish.html with:

```text
https://github.com/santhoshdodo2721/OmaDialbox
```

Submit through the page's **Submit a new plugin** link. Suggested metadata:

- Name: OmaDialbox
- Category: Desktop
- Tags: bar, launcher, hyprland
- Dependency notes: Requires the separately installed OmaDialbox desktop app
  0.6.25 or newer; npm package bundles Qt/PySide6.

Review the marketplace checklist yourself before submitting, including ownership
and permission for the code and preview image. Submission triggers static
compatibility checks and the security baseline; a marketplace maintainer must
approve the exact checked commit before listing. Pushing to GitHub or publishing
to npm does not submit or approve a marketplace listing.

For the existing listing, choose **Verify and publish a newer upstream commit**
in the [Marketplace update form](https://github.com/omacom/omarchy-plugin-marketplace/issues/new?template=verify-plugin.yml).
Enter the same plugin ID, repository root URL, and the full SHA of the current
public default-branch commit. A maintainer approves the update after the checks.
