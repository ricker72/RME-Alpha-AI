from __future__ import annotations

import json

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDockWidget,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
    QDialog,
    QDialogButtonBox,
)

from workspace_core.editor.metadata_editor import ComplexItem
from workspace_core.interfaces import TileCoord
from i18n import tr


class TilePropertiesDialog(QDialog):
    """RME-style modal editor: edit a copy and commit only on acceptance."""

    metadata_changed = Signal(object)

    def __init__(self, services, coord: TileCoord, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("item_properties"))
        self.setModal(True)
        # Compact by design: tabbed pages instead of one tall column, so the
        # dialog fits laptop screens without hiding under the taskbar.
        self.resize(520, 600)
        self.setMinimumSize(460, 480)
        self._services = services
        self._coord = coord
        self._selected_item_info: dict[str, object] = {}
        stack = services.map.get_tile_stack(coord.x, coord.y, coord.z)

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(
            f"{tr('position')}: {coord.x}, {coord.y}, {coord.z} | ground {stack.ground_id}", self
        ))
        tabs = QTabWidget(self)
        layout.addWidget(tabs, 1)

        tile_page = QWidget(tabs)
        tile_layout = QVBoxLayout(tile_page)
        tile_layout.setContentsMargins(2, 2, 2, 2)
        tile_group = QGroupBox(tr("tile_properties"), self)
        form = QFormLayout(tile_group)
        self.flags = QLineEdit(str(int(stack.flags)), tile_group)
        self.house_id = QSpinBox(tile_group)
        self.house_id.setRange(0, 65535)
        self.house_id.setSpecialValueText("None")
        self.house_id.setValue(int(stack.house_id or 0))
        self.zone = QLineEdit(str(stack.zone or ""), tile_group)
        self.walkable = QCheckBox(tr("walkable"), tile_group)
        self.walkable.setChecked(bool(stack.walkable))
        self.protection_zone = QCheckBox(tr("protection_zone"), tile_group)
        self.protection_zone.setChecked(bool(stack.protection_zone))
        self.no_pvp = QCheckBox(tr("no_pvp"), tile_group)
        self.no_pvp.setChecked(bool(stack.flags & 0x0004))
        self.no_logout = QCheckBox(tr("no_logout"), tile_group)
        self.no_logout.setChecked(bool(stack.flags & 0x0008))
        self.pvp_zone = QCheckBox(tr("pvp_zone"), tile_group)
        self.pvp_zone.setChecked(bool(stack.flags & 0x0010))
        form.addRow(tr("flags"), self.flags)
        form.addRow(tr("house_id"), self.house_id)
        form.addRow(tr("zone"), self.zone)
        for control in (
            self.walkable, self.protection_zone, self.no_pvp,
            self.no_logout, self.pvp_zone,
        ):
            form.addRow(control)
        tile_layout.addWidget(tile_group)
        tile_layout.addStretch(1)
        tabs.addTab(tile_page, tr("tile_properties"))

        self._encoded_items = [ComplexItem.from_value(item) for item in stack.items]
        item_page = QWidget(tabs)
        item_layout = QVBoxLayout(item_page)
        item_layout.setContentsMargins(2, 2, 2, 2)
        selected_group = QGroupBox(tr("selected_item"), self)
        selected_form = QFormLayout(selected_group)
        self.item_selector = QComboBox(selected_group)
        for index, item in enumerate(self._encoded_items):
            info = services.asset.get_item_type_info(item.item_id)
            name = str(info.get("name") or f"Item {item.item_id}")
            self.item_selector.addItem(f"{index + 1}: {item.item_id} - {name}", index)
        self.item_capabilities = QLabel(tr("no_item_selected"), selected_group)
        self.item_capabilities.setWordWrap(True)
        self.action_id = QSpinBox(selected_group)
        self.action_id.setRange(0, 65535)
        self.action_id.setSpecialValueText("None")
        self.unique_id = QSpinBox(selected_group)
        self.unique_id.setRange(0, 65535)
        self.unique_id.setSpecialValueText("None")
        self.item_text = QPlainTextEdit(selected_group)
        self.item_text.setMaximumHeight(82)
        self.item_description = QPlainTextEdit(selected_group)
        self.item_description.setMaximumHeight(72)
        # RME parity (PropertiesWindow::createDoorIdCtrl): Door ID for door
        # items, 0-0xFF like ComplexItem.house_door_id. Disabled unless the
        # tile belongs to a house, exactly like upstream.
        self.door_id = QSpinBox(selected_group)
        self.door_id.setRange(0, 0xFF)
        self.door_id.setSpecialValueText("None")
        selected_form.addRow(tr("item"), self.item_selector)
        selected_form.addRow(self.item_capabilities)
        selected_form.addRow(tr("action_id"), self.action_id)
        selected_form.addRow(tr("unique_id"), self.unique_id)
        selected_form.addRow(tr("text"), self.item_text)
        selected_form.addRow(tr("description"), self.item_description)
        selected_form.addRow("Door ID", self.door_id)
        item_layout.addWidget(selected_group)
        tabs.addTab(item_page, tr("selected_item"))
        self.item_selector.currentIndexChanged.connect(self._load_selected_item)
        self._load_selected_item(self.item_selector.currentIndex())

        json_page = QWidget(tabs)
        json_layout = QVBoxLayout(json_page)
        json_layout.setContentsMargins(2, 2, 2, 2)
        items_group = QGroupBox(tr("complex_stack"), self)
        items_layout = QVBoxLayout(items_group)
        self.items = QPlainTextEdit(items_group)
        encoded = [item.to_mapping() for item in self._encoded_items]
        self.items.setPlainText(json.dumps(encoded, indent=2, ensure_ascii=True))
        items_layout.addWidget(self.items)
        json_layout.addWidget(items_group)
        tabs.addTab(json_page, tr("complex_stack"))

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self._accept_properties)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _load_selected_item(self, index: int) -> None:
        has_item = 0 <= index < len(self._encoded_items)
        for control in (self.action_id, self.unique_id, self.item_text, self.item_description):
            control.setEnabled(has_item)
        if not has_item:
            self.item_capabilities.setText("No item selected")
            self.door_id.setEnabled(False)
            return
        item = self._encoded_items[index]
        info = self._services.asset.get_item_type_info(item.item_id)
        self._selected_item_info = info
        can_hold_text = bool(info.get("readable") or info.get("writeable"))
        can_hold_description = bool(info.get("allow_dist_read"))
        max_length = int(info.get("max_text_length") or 0)
        source = str(info.get("flag_source") or "unknown")
        capabilities = []
        if info.get("readable"):
            capabilities.append("readable")
        if info.get("writeable"):
            capabilities.append("writeable")
        if can_hold_description:
            capabilities.append("allowDistRead")
        detail = ", ".join(capabilities) if capabilities else "no text capability"
        if max_length:
            detail += f"; max {max_length} characters"
        self.item_capabilities.setText(f"Canary flags: {detail} ({source})")
        self.action_id.setValue(item.action_id)
        self.unique_id.setValue(item.unique_id)
        self.item_text.setPlainText(item.text)
        self.item_description.setPlainText(item.description)
        self.item_text.setEnabled(can_hold_text)
        self.item_description.setEnabled(can_hold_description)
        try:
            database = self._services.editor.brush_database
            is_door = bool(database.is_door_item(item.item_id))
        except AttributeError:
            is_door = False
        try:
            on_house_tile = int(getattr(self._coord, "house_id", 0) or 0) > 0
        except (TypeError, ValueError):
            on_house_tile = False
        if not on_house_tile:
            try:
                stack = self._services.map.get_tile_stack(
                    self._coord.x, self._coord.y, self._coord.z
                )
                on_house_tile = int(getattr(stack, "house_id", None) or 0) > 0
            except Exception:
                on_house_tile = False
        self.door_id.setEnabled(bool(is_door and on_house_tile))
        try:
            self.door_id.setValue(int(item.house_door_id or 0))
        except (TypeError, ValueError):
            self.door_id.setValue(0)

    def _apply_selected_item(self, values: list[object]) -> list[object]:
        index = self.item_selector.currentIndex()
        if not 0 <= index < len(values):
            return values
        item = ComplexItem.from_value(values[index])
        mapping = item.to_mapping()
        mapping["action_id"] = self._validate_optional_id(
            "Action ID", self.action_id.value(), 100
        )
        mapping["unique_id"] = self._validate_optional_id(
            "Unique ID", self.unique_id.value(), 1000
        )
        if self.item_text.isEnabled():
            text = self.item_text.toPlainText()
            max_length = int(self._selected_item_info.get("max_text_length") or 0)
            if max_length and len(text) > max_length:
                raise ValueError(f"Text exceeds the Canary limit of {max_length} characters")
            mapping["text"] = text
        if self.item_description.isEnabled():
            mapping["description"] = self.item_description.toPlainText()
        if self.door_id.isEnabled():
            mapping["house_door_id"] = int(self.door_id.value())
        values[index] = ComplexItem.from_value(mapping).to_mapping()
        return values

    @staticmethod
    def _validate_optional_id(name: str, value: int, minimum: int) -> int:
        value = int(value)
        if value != 0 and not minimum <= value <= 65535:
            raise ValueError(f"{name} must be 0 or between {minimum} and 65535")
        return value

    def _accept_properties(self) -> None:
        try:
            flags = int(self.flags.text().strip() or "0", 0)
            values = json.loads(self.items.toPlainText() or "[]")
            if not isinstance(values, list):
                raise ValueError("The complex item stack must be a JSON array")
            values = self._apply_selected_item(values)
        except (ValueError, json.JSONDecodeError) as exc:
            QMessageBox.warning(self, "Item Properties", str(exc))
            return
        flags = PropertiesPanelDock._set_flag(flags, 0x0004, self.no_pvp.isChecked())
        flags = PropertiesPanelDock._set_flag(flags, 0x0008, self.no_logout.isChecked())
        flags = PropertiesPanelDock._set_flag(flags, 0x0010, self.pvp_zone.isChecked())
        result = self._services.metadata.update_tile_and_items(
            self._coord,
            flags=flags,
            house_id=self.house_id.value(),
            zone=self.zone.text(),
            protection_zone=self.protection_zone.isChecked(),
            walkable=self.walkable.isChecked(),
            items=values,
        )
        if not result.ok:
            QMessageBox.warning(self, "Item Properties", result.message)
            return
        self.metadata_changed.emit(result)
        self.accept()


class PropertiesPanelDock(QDockWidget):
    metadata_changed = Signal(object)

    def __init__(self, services, parent: QWidget | None = None) -> None:
        super().__init__("Properties", parent)
        self.setObjectName("dock_properties_panel")
        self.setAllowedAreas(Qt.RightDockWidgetArea | Qt.LeftDockWidgetArea)
        self._services = services
        self._coords: tuple[TileCoord, ...] = ()

        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(6, 6, 6, 6)
        self.selection_label = QLabel("No tile selected", container)
        self.selection_label.setWordWrap(True)
        layout.addWidget(self.selection_label)

        tile_group = QGroupBox("Tile metadata", container)
        form = QFormLayout(tile_group)
        self.flags = QLineEdit("0", tile_group)
        self.flags.setPlaceholderText("Decimal or 0x hexadecimal")
        self.house_id = QSpinBox(tile_group)
        self.house_id.setRange(0, 65535)
        self.house_id.setSpecialValueText("None")
        self.zone = QLineEdit(tile_group)
        self.walkable = QCheckBox("Walkable", tile_group)
        self.protection_zone = QCheckBox("Protection zone", tile_group)
        self.no_pvp = QCheckBox("No PvP", tile_group)
        self.no_logout = QCheckBox("No logout", tile_group)
        self.pvp_zone = QCheckBox("PvP zone", tile_group)
        form.addRow("Flags", self.flags)
        form.addRow("House ID", self.house_id)
        form.addRow("Zone", self.zone)
        form.addRow(self.walkable)
        form.addRow(self.protection_zone)
        form.addRow(self.no_pvp)
        form.addRow(self.no_logout)
        form.addRow(self.pvp_zone)
        apply_tile = QPushButton("Apply tile metadata", tile_group)
        apply_tile.clicked.connect(self.apply_tile_metadata)
        form.addRow(apply_tile)
        layout.addWidget(tile_group)

        items_group = QGroupBox("Complex item stack", container)
        items_layout = QVBoxLayout(items_group)
        self.items = QPlainTextEdit(items_group)
        self.items.setPlaceholderText(
            '[{"id": 1387, "action_id": 1000, '
            '"teleport_destination": {"x": 100, "y": 100, "z": 7}}]'
        )
        self.items.setTabChangesFocus(True)
        items_layout.addWidget(self.items, 1)
        controls = QHBoxLayout()
        self.apply_items_button = QPushButton("Apply item stack", items_group)
        self.apply_items_button.clicked.connect(self.apply_complex_items)
        controls.addWidget(self.apply_items_button)
        items_layout.addLayout(controls)
        layout.addWidget(items_group, 1)
        self.setWidget(container)
        self._set_enabled(False)

    def load_selection(self, coords: tuple[TileCoord, ...]) -> None:
        self._coords = tuple(coords)
        if not self._coords:
            self.selection_label.setText("No tile selected")
            self.items.clear()
            self._set_enabled(False)
            return
        stack = self._services.map.get_tile_stack(
            self._coords[0].x, self._coords[0].y, self._coords[0].z
        )
        self.selection_label.setText(
            f"{len(self._coords)} tile(s), first: "
            f"{stack.coord.x}, {stack.coord.y}, {stack.coord.z} | ground {stack.ground_id}"
        )
        self.flags.setText(str(int(stack.flags)))
        self.house_id.setValue(int(stack.house_id or 0))
        self.zone.setText(str(stack.zone or ""))
        self.walkable.setChecked(bool(stack.walkable))
        self.protection_zone.setChecked(bool(stack.protection_zone))
        self.no_pvp.setChecked(bool(stack.flags & 0x0004))
        self.no_logout.setChecked(bool(stack.flags & 0x0008))
        self.pvp_zone.setChecked(bool(stack.flags & 0x0010))
        encoded = [ComplexItem.from_value(item).to_mapping() for item in stack.items]
        self.items.setPlainText(json.dumps(encoded, indent=2, ensure_ascii=True))
        self._set_enabled(True)
        self.apply_items_button.setEnabled(len(self._coords) == 1)
        self.items.setEnabled(len(self._coords) == 1)

    def load_selection_summary(self, state) -> None:
        self.load_selection(tuple(getattr(state, "selected_tiles", ()) or ()))

    def apply_tile_metadata(self) -> None:
        try:
            flags = int(self.flags.text().strip() or "0", 0)
            if not 0 <= flags <= 0xFFFFFFFF:
                raise ValueError("Flags must be between 0 and 0xFFFFFFFF")
        except ValueError as exc:
            QMessageBox.warning(self, "Tile metadata", str(exc))
            return
        flags = self._set_flag(flags, 0x0004, self.no_pvp.isChecked())
        flags = self._set_flag(flags, 0x0008, self.no_logout.isChecked())
        flags = self._set_flag(flags, 0x0010, self.pvp_zone.isChecked())
        result = self._services.metadata.update_tile(
            self._coords,
            flags=flags,
            house_id=self.house_id.value(),
            zone=self.zone.text(),
            walkable=self.walkable.isChecked(),
            protection_zone=self.protection_zone.isChecked(),
        )
        self._finish(result)

    def apply_complex_items(self) -> None:
        if len(self._coords) != 1:
            QMessageBox.warning(self, "Complex items", "Select exactly one tile")
            return
        try:
            values = json.loads(self.items.toPlainText() or "[]")
            if not isinstance(values, list):
                raise ValueError("The complex item stack must be a JSON array")
        except (json.JSONDecodeError, ValueError) as exc:
            QMessageBox.warning(self, "Complex items", str(exc))
            return
        result = self._services.metadata.set_complex_items(self._coords[0], values)
        self._finish(result)

    def _finish(self, result) -> None:
        if not result.ok:
            QMessageBox.warning(self, "Metadata", result.message)
            return
        self.load_selection(self._coords)
        self.metadata_changed.emit(result)

    def _set_enabled(self, enabled: bool) -> None:
        for widget in (
            self.flags, self.house_id, self.zone, self.walkable,
            self.protection_zone, self.no_pvp, self.no_logout, self.pvp_zone,
            self.items, self.apply_items_button,
        ):
            widget.setEnabled(enabled)

    @staticmethod
    def _set_flag(flags: int, mask: int, enabled: bool) -> int:
        return flags | mask if enabled else flags & ~mask
