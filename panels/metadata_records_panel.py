from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QDockWidget, QFormLayout, QHBoxLayout,
    QLineEdit, QMessageBox, QPushButton, QSpinBox, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from i18n import tr


SCHEMAS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "houses": (("id", "ID", "int"), ("name", "Name", "text"), ("house_id", "House ID", "int"),
               ("town_id", "Town ID", "int"), ("rent", "Rent", "int"),
               ("x", "Exit X", "int"), ("y", "Exit Y", "int"), ("z", "Exit Z", "int")),
    "spawns": (("id", "ID", "int"), ("name", "Monster", "text"), ("x", "X", "int"),
               ("y", "Y", "int"), ("z", "Z", "int"), ("radius", "Radius", "int"),
               ("spawntime", "Spawn time", "int"), ("direction", "Direction", "int")),
    "npcs": (("id", "ID", "int"), ("name", "NPC", "text"), ("x", "X", "int"),
             ("y", "Y", "int"), ("z", "Z", "int"), ("radius", "Radius", "int"),
             ("spawntime", "Spawn time", "int"), ("direction", "Direction", "int")),
    "towns": (("id", "ID", "int"), ("name", "Town", "text"), ("town_id", "Town ID", "int"),
              ("x", "Temple X", "int"), ("y", "Temple Y", "int"), ("z", "Temple Z", "int")),
    "zones": (("id", "ID", "int"), ("name", "Zone", "text"), ("zone_type", "Type", "text"),
              ("flags", "Flags", "int"), ("x", "X", "int"), ("y", "Y", "int"), ("z", "Z", "int")),
}


class _RecordDialog(QDialog):
    def __init__(self, kind: str, value: dict[str, Any] | None, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{kind[:-1].title()} Properties")
        self._fields: dict[str, QWidget] = {}
        layout = QFormLayout(self)
        for key, label, field_type in SCHEMAS[kind]:
            if field_type == "int":
                widget = QSpinBox(self)
                widget.setRange(0, 2_147_483_647)
                widget.setValue(int((value or {}).get(key, 0) or 0))
                if key == "id":
                    widget.setReadOnly(True)
            else:
                widget = QLineEdit(str((value or {}).get(key, "") or ""), self)
            self._fields[key] = widget
            layout.addRow(label, widget)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addRow(buttons)

    def value(self) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, widget in self._fields.items():
            result[key] = widget.value() if isinstance(widget, QSpinBox) else widget.text()
        return result


class MetadataRecordDock(QDockWidget):
    metadata_changed = Signal(object)
    position_requested = Signal(int, int, int)

    def __init__(self, title: str, kind: str, services, parent=None) -> None:
        super().__init__(title, parent)
        self.kind = kind
        self.services = services
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        schema = SCHEMAS[kind]
        self.table = QTableWidget(0, len(schema), container)
        self.table.setHorizontalHeaderLabels([label for _key, label, _type in schema])
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.doubleClicked.connect(self.edit_selected)
        layout.addWidget(self.table, 1)
        controls = QHBoxLayout()
        add_button = QPushButton(tr("add"), container)
        edit_button = QPushButton(tr("edit_action"), container)
        delete_button = QPushButton(tr("delete"), container)
        add_button.clicked.connect(self.add_record)
        edit_button.clicked.connect(self.edit_selected)
        delete_button.clicked.connect(self.delete_selected)
        controls.addWidget(add_button)
        controls.addWidget(edit_button)
        if self.kind == "towns":
            go_to_button = QPushButton(tr("go_to_action"), container)
            go_to_button.setToolTip("Center the map on the selected town temple")
            go_to_button.clicked.connect(self.go_to_selected)
            controls.addWidget(go_to_button)
        controls.addWidget(delete_button)
        layout.addLayout(controls)
        self.setWidget(container)
        self.refresh()

    def refresh(self) -> None:
        records = self.services.metadata.list_records(self.kind)
        self.table.setRowCount(len(records))
        for row, record in enumerate(records):
            for column, (key, _label, _type) in enumerate(SCHEMAS[self.kind]):
                item = QTableWidgetItem(str(record.get(key, "")))
                if column == 0:
                    item.setData(Qt.UserRole, int(record.get("id", 0)))
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()

    def add_record(self) -> None:
        self._edit(None)

    def edit_selected(self, *_args) -> None:
        record_id = self._selected_id()
        if record_id is None:
            return
        value = next((item for item in self.services.metadata.list_records(self.kind) if item["id"] == record_id), None)
        self._edit(value)

    def delete_selected(self) -> None:
        record_id = self._selected_id()
        if record_id is None:
            return
        result = self.services.metadata.delete_record(self.kind, record_id)
        if not result.ok:
            QMessageBox.warning(self, "Metadata", result.message)
            return
        self.refresh()
        self.metadata_changed.emit(result)

    def go_to_selected(self) -> None:
        """Request navigation to the selected town's certified temple position."""
        if self.kind != "towns":
            return
        record_id = self._selected_id()
        if record_id is None:
            return
        record = next(
            (item for item in self.services.metadata.list_records(self.kind) if item["id"] == record_id),
            None,
        )
        if record is None:
            return
        try:
            self.position_requested.emit(int(record["x"]), int(record["y"]), int(record["z"]))
        except (KeyError, TypeError, ValueError):
            QMessageBox.warning(self, "Towns", "The selected town has no valid temple position.")

    def _edit(self, value: dict[str, Any] | None) -> None:
        dialog = _RecordDialog(self.kind, value, self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            result = self.services.metadata.upsert_record(self.kind, dialog.value())
        except ValueError as exc:
            QMessageBox.warning(self, "Metadata", str(exc))
            return
        if not result.ok:
            QMessageBox.warning(self, "Metadata", result.message)
            return
        self.refresh()
        self.metadata_changed.emit(result)

    def _selected_id(self) -> int | None:
        row = self.table.currentRow()
        if row < 0 or self.table.item(row, 0) is None:
            return None
        return int(self.table.item(row, 0).data(Qt.UserRole) or 0)
