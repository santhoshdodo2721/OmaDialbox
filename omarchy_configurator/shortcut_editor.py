"""The searchable shortcuts page and focused, single-combination capture."""

from configparser import ConfigParser, Error
from pathlib import Path
import os
import shlex

from PySide6.QtCore import QStandardPaths, QSignalBlocker, QTimer, Signal, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView, QComboBox, QFormLayout, QHeaderView, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .shortcuts import action_name, display_combination, edit_restriction, parse_combination, recorded_combination, voice_binding


def installed_applications(mime_types=()):
    apps = {}
    seen = set()
    directories = [Path(location) for location in
                   QStandardPaths.standardLocations(QStandardPaths.StandardLocation.ApplicationsLocation)]
    data_home = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    directories.extend((data_home / "flatpak/exports/share/applications",
                        Path("/var/lib/flatpak/exports/share/applications"),
                        Path("/var/lib/snapd/desktop/applications")))
    for directory in dict.fromkeys(directories):
        for path in sorted(directory.rglob("*.desktop")):
            desktop_id = "-".join(path.relative_to(directory).parts)
            if desktop_id in seen:
                continue
            seen.add(desktop_id)
            entry = ConfigParser(interpolation=None, strict=False)
            try:
                entry.read_string(path.read_text(encoding="utf-8"))
                app = entry["Desktop Entry"]
            except (OSError, UnicodeError, Error, KeyError):
                continue
            if (app.get("Type") != "Application" or not app.get("Name")
                    or app.get("Hidden", "").lower() == "true"
                    or app.get("NoDisplay", "").lower() == "true"):
                continue
            desktops = set(os.environ.get("XDG_CURRENT_DESKTOP", "").split(":")) - {""}
            only = set(app.get("OnlyShowIn", "").split(";")) - {""}
            excluded = set(app.get("NotShowIn", "").split(";")) - {""}
            if (only and not desktops.intersection(only)) or desktops.intersection(excluded):
                continue
            if mime_types and not set(mime_types).intersection(app.get("MimeType", "").split(";")):
                continue
            apps[f'{app["Name"]} ({desktop_id})'] = shlex.join(("gio", "launch", str(path)))
    return dict(sorted(apps.items(), key=lambda item: item[0].casefold()))


class KeyField(QLineEdit):
    def __init__(self):
        super().__init__(placeholderText="Super + K", accessibleName="Key combination")
        self.keycode = 0

    def combination(self):
        parts = [part.strip() for part in self.text().split("+")]
        aliases = {"CONTROL": "CTRL", "META": "SUPER", "WIN": "SUPER"}
        modifiers = [aliases.get(value.upper(), value.upper()) for value in parts[:-1]]
        key_aliases = {"enter": "Return", "pgup": "Page_Up", "pgdn": "Page_Down"}
        key = key_aliases.get(parts[-1].casefold(), parts[-1])
        combo = " + ".join([*modifiers, key])
        parse_combination(combo)
        return combo


class ShortcutEditor(QWidget):
    review_requested = Signal(str, str, str, int)
    remove_requested = Signal(str)
    edit_requested = Signal(str, str, str, str, int, object)

    def __init__(self):
        super().__init__()
        self.binds = []
        self.managed = set()
        self.writable = False
        self.move_from = ""
        self.original_binding = None
        self.commands = ()
        self.search_index = ()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self.search = QLineEdit(placeholderText=self.tr("Find a shortcut or action"))
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels([self.tr("Shortcut"), self.tr("Action"), self.tr("Source")])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().hide()
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.table, 1)
        self.table.cellDoubleClicked.connect(lambda row, column: self.edit_row(row))
        QShortcut(QKeySequence("Return"), self.table, context=Qt.ShortcutContext.WidgetShortcut,
                  activated=lambda: self.edit_row(self.table.currentRow()))
        self.search_timer = QTimer(self, interval=65, singleShot=True)
        self.search.textChanged.connect(lambda: self.search_timer.start())
        self.search_timer.timeout.connect(self.filter_rows)

        self.edit_context = QLabel()
        self.edit_context.setWordWrap(True)
        self.edit_context.hide()
        layout.addWidget(self.edit_context)
        form = QFormLayout()
        layout.addLayout(form)
        self.key_field = KeyField()
        key_label = QLabel(self.tr("Shortcut"))
        key_label.setBuddy(self.key_field)
        form.addRow(key_label, self.key_field)
        self.actions = QComboBox()
        for title, cmd in (
            (self.tr("Custom command"), ""),
            (self.tr("Open terminal"), "omarchy launch terminal"),
            (self.tr("Open default browser"), "omarchy launch browser"),
            (self.tr("Open Zen Browser"), "gtk-launch zen.desktop"),
            (self.tr("Open Brave Browser"), "gtk-launch brave-browser.desktop"),
            (self.tr("Open browser privately"), "omarchy-launch-browser --private"),
            (self.tr("Open file manager"), "omarchy-launch-nautilus"),
            (self.tr("Open home folder"), 'xdg-open "$HOME"'),
            (self.tr("Lock screen"), "omarchy system lock"),
        ):
            self.actions.addItem(title, cmd)
        action_row = QHBoxLayout()
        action_row.addWidget(self.actions, 1)
        self.app_picker = QPushButton(self.tr("Choose Installed App…"))
        self.app_picker.clicked.connect(self.choose_application)
        action_row.addWidget(self.app_picker)
        form.addRow(self.tr("Action"), action_row)
        self.name = QLineEdit(placeholderText=self.tr("Example: Open notes"))
        self.command = QLineEdit(placeholderText=self.tr("Example: omarchy launch terminal"))
        form.addRow(self.tr("Name"), self.name)
        form.addRow(self.tr("Command"), self.command)
        self.actions.currentIndexChanged.connect(self.select_action)

        buttons = QHBoxLayout()
        self.new_shortcut = QPushButton(self.tr("New shortcut"))
        self.new_shortcut.clicked.connect(self.start_new)
        buttons.addWidget(self.new_shortcut)
        self.change_key = QPushButton(self.tr("Edit"))
        self.change_key.clicked.connect(lambda: self.edit_row(self.table.currentRow()))
        buttons.addWidget(self.change_key)
        self.cancel_edit = QPushButton(self.tr("Cancel edit"))
        self.cancel_edit.clicked.connect(self.finish_move)
        buttons.addWidget(self.cancel_edit)
        self.cancel_edit.hide()
        self.remove = QPushButton(self.tr("Remove override…"))
        self.remove.clicked.connect(self.review_remove)
        buttons.addWidget(self.remove)
        buttons.addStretch(1)
        self.review = QPushButton(self.tr("Apply Shortcut"))
        self.review.setProperty("role", "primary")
        self.review.clicked.connect(self.review_save)
        buttons.addWidget(self.review)
        layout.addLayout(buttons)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setProperty("role", "quiet")
        layout.addWidget(self.note)
        self.key_field.textChanged.connect(self.update_buttons)
        self.table.itemSelectionChanged.connect(self.update_buttons)
        self.update_buttons()

    def load(self, bindings, managed, writable, commands=()):
        self.binds = bindings or []
        self.commands = commands
        self.managed = set(managed)
        self.writable = writable
        self.populate()
        if bindings is None:
            message = self.tr("Open OmaDialbox in Hyprland to see active shortcuts and check conflicts.")
        elif not writable:
            message = self.tr("This configuration does not load the supported Omarchy Lua bindings file.")
        else:
            message = self.tr("Create a new shortcut, or select an existing one to edit.")
        self.note.setText(message)

    def populate(self):
        rows = []
        for index, bind in enumerate(self.binds):
            command = self.commands[index] if index < len(self.commands) else ""
            if voice_binding(bind, command):
                continue
            shortcut, action = display_combination(bind), action_name(bind)
            try:
                managed = parse_combination(recorded_combination(bind)) in self.managed
            except ValueError:
                managed = False
            source = "OmaDialbox" if managed else bind.get("submap") or self.tr("Desktop")
            rows.append((shortcut, action, source, bind, command))
        self.search_index = tuple(f"{shortcut} {action} {source}".casefold()
                                  for shortcut, action, source, _, _ in rows)
        self.table.setUpdatesEnabled(False)
        self.table.setRowCount(len(rows))
        for row, (shortcut, action, source, bind, command) in enumerate(rows):
            for col, text in enumerate((shortcut, action, source)):
                item = QTableWidgetItem(text)
                item.setToolTip(edit_restriction(bind) or text)
                if col == 0:
                    item.setData(Qt.ItemDataRole.UserRole, bind)
                    item.setData(Qt.ItemDataRole.UserRole + 1, command)
                self.table.setItem(row, col, item)
        self.table.setUpdatesEnabled(True)
        self.filter_rows()

    def filter_rows(self):
        query = self.search.text().casefold().strip()
        self.table.setUpdatesEnabled(False)
        for row, search in enumerate(self.search_index):
            hidden = query not in search
            if self.table.isRowHidden(row) != hidden:
                self.table.setRowHidden(row, hidden)
        selected = self.table.currentRow()
        if selected >= 0 and self.table.isRowHidden(selected):
            self.table.clearSelection()
        self.table.setUpdatesEnabled(True)
        self.update_buttons()

    def update_buttons(self):
        self.review.setEnabled(self.writable)
        self.new_shortcut.setEnabled(self.writable)
        self.app_picker.setEnabled(self.writable)
        selected = bool(self.table.selectedItems()) and self.writable
        self.change_key.setEnabled(selected)
        try:
            managed = parse_combination(self.key_field.combination()) in self.managed
        except ValueError:
            managed = False
        self.remove.setEnabled(self.writable and managed and not self.move_from)

    def finish_move(self):
        if not self.move_from:
            return
        self.start_new()

    def start_new(self):
        self.move_from = ""
        self.original_binding = None
        self.table.clearSelection()
        self.cancel_edit.hide()
        self.edit_context.hide()
        self.key_field.clear()
        self.actions.setCurrentIndex(0)
        self.name.clear()
        self.command.clear()
        self.command.setPlaceholderText(self.tr("Example: omarchy launch terminal"))
        self.review.setText(self.tr("Apply Shortcut"))
        self.update_buttons()
        self.note.setText(self.tr("Type a combination such as Super + K, then choose an action."))
        self.key_field.setFocus()

    def edit_row(self, row):
        if not self.writable:
            return
        item = self.table.item(row, 0)
        if item is None:
            return
        bind = item.data(Qt.ItemDataRole.UserRole)
        if restriction := edit_restriction(bind):
            self.note.setText(self.tr(restriction))
            return
        try:
            origin = recorded_combination(bind)
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        if self.move_from == origin:
            return
        self.finish_move()
        self.move_from = origin
        self.original_binding = bind
        command = item.data(Qt.ItemDataRole.UserRole + 1) or (
            bind.get("arg", "") if bind.get("dispatcher") == "exec" else ""
        )
        preset = self.actions.findData(command) if command else 0
        if preset < 0 and command.startswith("omarchy-launch-"):
            preset = self.actions.findData(command.replace("omarchy-launch-", "omarchy launch ", 1))
        with QSignalBlocker(self.actions):
            self.actions.setCurrentIndex(max(preset, 0))
        self.name.setText(action_name(bind))
        self.command.setText(command)
        self.cancel_edit.show()
        self.review.setText(self.tr("Review changes"))
        self.edit_context.setText(self.tr("Editing %1  ·  Current keys %2")
                                  .replace("%1", action_name(bind)).replace("%2", origin))
        self.edit_context.show()
        self.key_field.setText(origin)
        self.key_field.setFocus()
        self.key_field.selectAll()
        if command:
            self.note.setText(self.tr("Change any field, then choose Review changes."))
        else:
            self.command.setPlaceholderText(self.tr("Enter a replacement command"))
            self.note.setText(self.tr("This action is defined in Hyprland Lua. Enter a command or choose an action to replace it."))
        self.update_buttons()

    def choose_application(self):
        apps = installed_applications()
        if not apps:
            self.note.setText(self.tr("No installed desktop apps were found."))
            return
        choice, accepted = QInputDialog.getItem(
            self, self.tr("Choose Installed App"), self.tr("Application"),
            list(apps), editable=False,
        )
        if accepted and choice in apps:
            desktop_id = choice.rsplit(" (", 1)[-1].removesuffix(")")
            preset = self.actions.findData(shlex.join(("gtk-launch", desktop_id)))
            if preset >= 0:
                self.actions.setCurrentIndex(preset)
                self.select_action(preset)
            else:
                self.actions.setCurrentIndex(0)
                self.name.setText(choice.rsplit(" (", 1)[0])
                self.command.setText(apps[choice])
            self.key_field.setFocus()

    def select_action(self, index):
        if index > 0:
            self.name.setText(self.actions.currentText())
            command = self.actions.currentData()
            self.command.setText(command)
            if not self.move_from and not self.key_field.text().strip():
                suggested = {"gtk-launch zen.desktop": "SUPER + Z",
                             "gtk-launch brave-browser.desktop": "SUPER + B"}.get(command)
                if suggested:
                    self.key_field.setText(suggested)

    def review_save(self):
        try:
            combo = self.key_field.combination()
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        name = self.name.text()
        command = self.command.text()
        if not name.strip() or not command.strip():
            self.note.setText(self.tr("Choose an action or enter a name and command."))
            return
        if self.move_from:
            self.edit_requested.emit(self.move_from, combo, name, command,
                                     self.key_field.keycode, self.original_binding)
        else:
            self.review_requested.emit(combo, name, command, self.key_field.keycode)

    def review_remove(self):
        try:
            combo = self.key_field.combination()
        except ValueError as exc:
            self.note.setText(str(exc))
            return
        self.remove_requested.emit(combo)
