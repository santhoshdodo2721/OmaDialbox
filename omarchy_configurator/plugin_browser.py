"""Desktop controls for Omarchy's installed plugin inventory."""

from subprocess import TimeoutExpired

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QGridLayout, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from .core import ConfigError
from .plugins import PluginManager


class PluginBrowser(QWidget):
    def __init__(self, home, submit):
        super().__init__()
        self.manager = PluginManager(home)
        self.submit = submit
        self.plugins = []
        self.connected = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        filters = QHBoxLayout()
        layout.addLayout(filters)
        self.search = QLineEdit(placeholderText=self.tr("Search installed plugins"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.filter)
        filters.addWidget(self.search, 1)
        self.scope = QComboBox()
        for title, scope in ((self.tr("All plugins"), "all"), (self.tr("Default plugins"), "default"),
                             (self.tr("Installed plugins"), "installed"),
                             (self.tr("Enabled"), "enabled"), (self.tr("Disabled"), "disabled")):
            self.scope.addItem(title, scope)
        self.scope.currentIndexChanged.connect(self.filter)
        filters.addWidget(self.scope)
        self.list = QListWidget()
        self.list.setAccessibleName(self.tr("Installed plugins"))
        self.list.currentItemChanged.connect(self.selection_changed)
        layout.addWidget(self.list, 1)
        self.details = self.text_label()
        layout.addWidget(self.details)
        actions = QGridLayout()
        layout.addLayout(actions)
        self.buttons = {}
        labels = (
            ("enable", self.tr("Enable…")), ("disable", self.tr("Disable")),
            ("validate", self.tr("Validate")), ("update", self.tr("Update…")),
            ("folder", self.tr("Open folder")), ("remove", self.tr("Uninstall…")),
            ("add", self.tr("Add from GitHub…")), ("rescan", self.tr("Rescan shell")),
        )
        for index, (action, title) in enumerate(labels):
            button = QPushButton(title)
            button.clicked.connect(lambda checked=False, action=action: self.perform(action))
            actions.addWidget(button, index // 3, index % 3)
            self.buttons[action] = button
        marketplace = QPushButton(self.tr("Browse marketplace"))
        marketplace.clicked.connect(lambda: QDesktopServices.openUrl(QUrl("https://plugins.omarchy.org/")))
        actions.addWidget(marketplace, 2, 2)
        self.note = self.text_label()
        self.note.setText(self.tr("Select Plugins or click Refresh to load the inventory."))
        layout.addWidget(self.note)
        self.selection_changed()

    def text_label(self):
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        label.setWordWrap(True)
        return label

    def refresh(self):
        self.submit(self.manager.inspect, self.load, self.tr("Reading installed plugins…"))

    def load(self, plugins, connected, problem):
        self.plugins = plugins
        self.connected = connected
        self.filter()
        self.note.setText(problem or self.tr("Select a plugin to manage it. Rescan if a recently added plugin is missing."))

    def selected(self):
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def filter(self):
        previous = self.selected()
        query = self.search.text().strip().casefold()
        scope = self.scope.currentData()
        self.list.blockSignals(True)
        self.list.clear()
        for plugin in self.plugins:
            if ((scope == "default" and plugin.source != "Built-in") or
                    (scope == "installed" and plugin.source == "Built-in") or
                    (scope == "enabled" and plugin.enabled is not True) or
                    (scope == "disabled" and plugin.enabled is not False)):
                continue
            if query not in " ".join((plugin.name, plugin.id, *plugin.kinds)).casefold():
                continue
            state = self.tr("Enabled") if plugin.enabled is True else self.tr("Disabled") if plugin.enabled is False else self.tr("Status unknown")
            item = QListWidgetItem(f"{plugin.name}  ·  {state}")
            item.setData(Qt.ItemDataRole.UserRole, plugin)
            self.list.addItem(item)
            if previous and previous.id == plugin.id:
                self.list.setCurrentItem(item)
        if not self.selected() and self.list.count():
            self.list.setCurrentRow(0)
        self.list.blockSignals(False)
        self.selection_changed()

    def selection_changed(self):
        plugin = self.selected()
        discovered = self.connected and plugin is not None
        allowed = {
            "enable": discovered and plugin.enabled is False,
            "disable": discovered and plugin.enabled is True and plugin.can_disable,
            "update": discovered and plugin.git,
            "validate": discovered and plugin.path is not None,
            "remove": discovered and plugin.path is not None,
            "folder": bool(plugin and plugin.path),
            "add": self.connected,
            "rescan": True,
        }
        for action, button in self.buttons.items():
            button.setEnabled(allowed[action])
        self.details.setText(
            "  ·  ".join((plugin.id, self.tr(plugin.source), *plugin.kinds)) if plugin else self.tr("No matching plugins.")
        )

    def confirm(self, title, body):
        dialog = QMessageBox(QMessageBox.Icon.Question, title, body,
                              QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel, self)
        dialog.setTextFormat(Qt.TextFormat.PlainText)
        dialog.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return dialog.exec() == QMessageBox.StandardButton.Yes

    def perform(self, action):
        plugin = self.selected()
        value = None
        if action == "folder":
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(plugin.path)))
            return
        if action == "add":
            value, accepted = QInputDialog.getText(self, self.tr("Add a plugin"), self.tr("Public GitHub repository URL"))
            value = value.strip()
            if not accepted or not value or not self.confirm(self.tr("Download this plugin?"),
                    f"{value}\n\n" + self.tr("Review the repository before enabling it. Enabled plugins run with your account’s access.")):
                return
        if action == "enable":
            if not self.confirm(self.tr("Enable plugin?"), self.tr("Enable {0} in the Omarchy shell? Only enable plugins you trust.").format(plugin.name)):
                return
            if "bar-widget" in plugin.kinds:
                choices = [self.tr("Default"), self.tr("Left"), self.tr("Center"), self.tr("Right")]
                choice, accepted = QInputDialog.getItem(self, self.tr("Widget placement"), self.tr("Bar section"), choices, editable=False)
                if not accepted:
                    return
                value = ("", "left", "center", "right")[choices.index(choice)]
        if action == "remove" and not self.confirm(self.tr("Uninstall plugin?"),
                self.tr("Remove {0} from Omarchy? Git-managed plugins and local edits in their checkout may be deleted.").format(plugin.name)):
            return
        if action == "update" and not self.confirm(self.tr("Update plugin?"),
                self.tr("Fetch and apply the latest version of {0} from its configured Git remote?").format(plugin.name)):
            return
        self.submit(lambda: self.run_and_refresh(action, plugin, value), self.finished, self.tr("Working with Omarchy plugins…"))

    def run_and_refresh(self, action, plugin, value):
        try:
            message = self.manager.change(action, plugin, value)
        except (ConfigError, OSError, TimeoutExpired) as exc:
            message = str(exc)
        return self.manager.inspect(), message

    def finished(self, inventory, message):
        self.load(*inventory)
        if message:
            self.note.setText(f"{message}\n\n{self.note.text()}")
