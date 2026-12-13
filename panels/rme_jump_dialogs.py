"""Jump-to dialogs — RME OnJumpToBrush/OnJumpToItemBrush parity.

RME opens FindBrushDialog (live brush search) and FindItemDialog in
"Jump to Item" mode (search by ID or name over raw items), then selects
the brush in the palette. The previous QInputDialog prompts could not
search by name at all; these dialogs filter as you type and accept with
Enter or double-click.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Callable, Mapping

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QPushButton,
)

UPSTREAM_SOURCES = (
    "source/main_menubar.cpp (OnJumpToBrush/OnJumpToItemBrush), "
    "FindBrushDialog/FindItemDialog, source/find_item_window.cpp"
)

_MAX_ROWS = 300
_NO_MATCHES = "No matches for your search."





_ITEM_TYPES: tuple[tuple[str, str], ...] = (
    ("Depot", "depot"),
    ("Mailbox", "mailbox"),
    ("Trash Holder", "trashholder"),
    ("Container", "container"),
    ("Door", "door"),
    ("Magic Field", "magicfield"),
    ("Teleport", "teleport"),
    ("Bed", "bed"),
    ("Key", "key"),
)




_TILE_TYPES: tuple[str, ...] = ("PZ", "PVP", "No PVP", "No Logout")



_PROPERTY_MATCHERS: tuple[tuple[str, Any], ...] = (
    ("Unpassable", lambda attrs: attrs.get("blocking") == "1"),
    ("Unmovable", lambda attrs: attrs.get("movable") == "0"),
    ("Block Missiles", lambda attrs: attrs.get("blockprojectile") == "1"),
    ("Block Pathfinder", None),
    ("Readable", lambda attrs: attrs.get("readable") == "1" or attrs.get("allowdistread") == "1"),
    ("Writeable", lambda attrs: attrs.get("writeable") == "1"),
    ("Pickupable", lambda attrs: attrs.get("allowpickupable") == "1"),
    ("Stackable", None),
    ("Rotatable", lambda attrs: "rotateto" in attrs),
    ("Hangable", None),
    ("Hook East", None),
    ("Hook South", None),
    ("Has Elevation", None),
    ("Ignore Look", None),
    ("Floor Change", lambda attrs: "floorchange" in attrs),
)

def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _items_xml_candidates() -> tuple[Path, ...]:
    root = _repo_root()
    return (
        root / "resources" / "data-15.33" / "items.xml",
        root / "resources" / "data-15.30" / "items.xml",
        root / "resources" / "items" / "items.xml",
    )


_bundled_attrs_cache: dict[int, dict[str, str]] | None = None


def load_item_attributes(path: str | Path | None = None) -> dict[int, dict[str, str]]:
    """Atributos por id discreto desde items.xml (claves en minusculas).

    Solo <item id="..."> discretos; los rangos fromid/toid aportan nombre,
    no atributos. Sin archivo o con XML roto devuelve {} (fail-closed).
    """
    global _bundled_attrs_cache
    if path is None and _bundled_attrs_cache is not None:
        return _bundled_attrs_cache
    target = Path(path) if path is not None else next(
        (candidate for candidate in _items_xml_candidates() if candidate.is_file()), None)
    attrs: dict[int, dict[str, str]] = {}
    if target is not None:
        try:
            root = ET.parse(target).getroot()
        except ET.ParseError:
            root = None
        if root is not None:
            for element in root:
                raw_id = element.get("id")
                if raw_id is None:
                    continue
                try:
                    item_id = int(raw_id)
                except (TypeError, ValueError):
                    continue
                attrs[item_id] = {
                    str(child.get("key", "")).casefold(): str(child.get("value", ""))
                    for child in element
                    if child.tag == "attribute" and child.get("key")
                }
    if path is None:
        _bundled_attrs_cache = attrs
    return attrs


_bundled_names_cache: dict[int, str] | None = None


def load_item_names(path: str | Path | None = None) -> dict[int, str]:
    global _bundled_names_cache
    if path is None and _bundled_names_cache is not None:
        return _bundled_names_cache
    target = Path(path) if path is not None else next(
        (candidate for candidate in _items_xml_candidates() if candidate.is_file()), None)
    names: dict[int, str] = {}
    if target is not None:
        try:
            root = ET.parse(target).getroot()
        except ET.ParseError:
            root = None
        if root is not None:
            for element in root:
                if element.get("id") is not None:
                    try:
                        item_id = int(element.get("id"))
                    except (TypeError, ValueError):
                        continue
                    names.setdefault(item_id, str(element.get("name", "") or ""))
                elif element.get("fromid") is not None:
                    try:
                        start, end = int(element.get("fromid")), int(element.get("toid"))
                    except (TypeError, ValueError):
                        continue
                    label = str(element.get("name", "") or "")
                    for item_id in range(start, end + 1):
                        names.setdefault(item_id, label)
    if path is None:
        _bundled_names_cache = names
    return names


def bundled_item_definitions() -> tuple[list, dict[int, str]]:
    from types import SimpleNamespace
    names = load_item_names()
    load_item_attributes()
    definitions = [SimpleNamespace(item_ids=(item_id,), icon_item_id=item_id)
                   for item_id in sorted(names)]
    return definitions, names


class _BaseJumpDialog(QDialog):
    title = "Jump (RME parity)"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.title)
        self.resize(420, 380)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.title, self))
        self._query = QLineEdit(self)
        self._query.setPlaceholderText("Escribe para filtrar…")
        self._query.textChanged.connect(lambda _text: self.refresh())
        layout.addWidget(self._query)
        self._list = QListWidget(self)
        self._list.itemDoubleClicked.connect(lambda _item: self._accept_current())
        layout.addWidget(self._list, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self._accept_current)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def refresh(self) -> None:
        raise NotImplementedError

    def _accept_current(self) -> None:
        if self._list.currentRow() < 0 and self._list.count() == 1:
            self._list.setCurrentRow(0)
        if self._list.currentRow() >= 0:
            self.accept()

    def selected_payload(self) -> Any:
        row = self._list.currentRow()
        if 0 <= row < len(self._rows):
            return self._rows[row][1]
        return None


class JumpToBrushDialog(_BaseJumpDialog):
    """Live brush search over (name, id) — RME FindBrushDialog parity."""

    title = "Jump to Brush"

    def __init__(self, definitions: list, parent=None) -> None:
        self._definitions = list(definitions)
        self._rows: list[tuple[str, Any]] = []
        super().__init__(parent)
        self._query.setPlaceholderText("Nombre o ID del brush…")
        self.refresh()

    def refresh(self) -> None:
        needle = self._query.text().strip().casefold()
        self._rows = []
        for definition in self._definitions:
            name = str(getattr(definition, "name", "") or "")
            ident = str(getattr(definition, "id", "") or "")
            if needle and needle not in name.casefold() and needle != ident.casefold():
                continue
            self._rows.append((f"{name} ({ident})" if name else ident, definition))
            if len(self._rows) >= _MAX_ROWS:
                break
        self._list.clear()
        for label, _payload in self._rows:
            QListWidgetItem(label, self._list)
        if self._rows:
            self._list.setCurrentRow(0)


class JumpToItemDialog(QDialog):
    """Buscador de items con el layout de 4 columnas de RME FindItemDialog.

    Columna 1: modo (Item ID/Name/Types/Tile Types/Properties), spin de ID,
    campo Name y OK/Cancel. Columna 2: Types (+ Tile Types). Columna 3:
    Properties. Columna 4: Result. Solo el grupo del modo activo edita;
    Types/Properties filtran con atributos observados de items.xml
    (lo sin fuente se muestra deshabilitado y nunca coincide).

    ``raw_definitions`` son BrushDefinitions raw; ``name_of`` resuelve el
    nombre visible; ``item_attrs_of`` opcional devuelve atributos por id
    (sin el, se usa el items.xml empaquetado).
    """

    title = "Jump to Item"
    _MODES: tuple[tuple[str, str], ...] = (
        ("id", "Find by Item ID"),
        ("name", "Find by Name"),
        ("types", "Find by Types"),
        ("tiletypes", "Find by Tile Types"),
        ("properties", "Find by Properties"),
    )

    def __init__(
        self,
        raw_definitions: list,
        name_of: Callable[[int], str],
        parent=None,
        item_attrs_of: Callable[[int], Mapping[str, str] | None] | None = None,
        icon_of: Callable[[int], Any] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.title)
        self.resize(900, 560)
        self._raw = list(raw_definitions)
        self._name_of = name_of
        self._external_attrs = item_attrs_of
        self._icon_of = icon_of
        self._rows: list[tuple[str, Any, int]] = []
        self._mode = "name"
        self._id_to_defs: dict[int, list[Any]] = {}
        self._ordered_ids: list[int] = []
        _seen: set[int] = set()
        for definition in self._raw:
            for item_id in self._definition_item_ids(definition):
                self._id_to_defs.setdefault(item_id, []).append(definition)
                if item_id not in _seen:
                    _seen.add(item_id)
                    self._ordered_ids.append(item_id)
        self._build_ui()
        self._mode_radios["name"].setChecked(True)
        self._update_mode_ui()
        self.refresh()


    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setSpacing(8)

        left = QVBoxLayout()
        left.setSpacing(6)
        criteria = QGroupBox("", self)
        criteria_layout = QVBoxLayout(criteria)
        self._mode_radios: dict[str, QRadioButton] = {}
        for key, label in self._MODES:
            radio = QRadioButton(label, criteria)
            radio.toggled.connect(
                lambda checked, mode=key: checked and self._set_mode(mode))
            criteria_layout.addWidget(radio)
            self._mode_radios[key] = radio
        left.addWidget(criteria)

        left.addWidget(QLabel("Item ID", self))
        self._id_spin = QSpinBox(self)
        self._id_spin.setRange(1, 100000)
        self._id_spin.setValue(100)
        self._id_spin.valueChanged.connect(lambda _value: self.refresh())
        left.addWidget(self._id_spin)

        left.addWidget(QLabel("Name", self))
        self._query = QLineEdit(self)
        self._query.setPlaceholderText("Name")
        self._query.textChanged.connect(lambda _text: self.refresh())
        self._query.returnPressed.connect(self._accept_current)
        left.addWidget(self._query)

        left.addStretch(1)
        buttons_row = QHBoxLayout()
        self._ok_button = QPushButton("OK", self)
        self._ok_button.setDefault(True)
        self._ok_button.clicked.connect(self._accept_current)
        self._cancel_button = QPushButton("Cancel", self)
        self._cancel_button.clicked.connect(self.reject)
        buttons_row.addWidget(self._ok_button)
        buttons_row.addWidget(self._cancel_button)
        left.addLayout(buttons_row)
        root.addLayout(left, 0)

        self._types_box = QGroupBox("Types", self)
        types_layout = QVBoxLayout(self._types_box)
        self._type_radios: list[tuple[str, QRadioButton]] = []
        for index, (label, value) in enumerate(_ITEM_TYPES):
            radio = QRadioButton(label, self._types_box)
            radio.toggled.connect(lambda _checked: self.refresh())
            if index == 0:
                radio.setChecked(True)
            types_layout.addWidget(radio)
            self._type_radios.append((value, radio))
        tile_box = QGroupBox("", self._types_box)
        tile_layout = QVBoxLayout(tile_box)
        self._tile_radios: list[QRadioButton] = []
        for index, label in enumerate(_TILE_TYPES):
            radio = QRadioButton(label, tile_box)
            radio.setEnabled(False)
            radio.setToolTip("Sin fuente a nivel de item: las zonas PZ/PVP son del tile, no del item.")
            if index == 0:
                radio.setChecked(True)
            tile_layout.addWidget(radio)
            self._tile_radios.append(radio)
        types_layout.addWidget(tile_box)
        types_layout.addStretch(1)
        root.addWidget(self._types_box, 0)

        self._props_box = QGroupBox("Properties", self)
        props_layout = QVBoxLayout(self._props_box)
        self._prop_checks: list[tuple[Any, QCheckBox]] = []
        for label, matcher in _PROPERTY_MATCHERS:
            check = QCheckBox(label, self._props_box)
            if matcher is None:
                check.setEnabled(False)
                check.setToolTip("Sin fuente en items.xml: nunca filtra ni coincide.")
            else:
                check.toggled.connect(lambda _checked: self.refresh())
            props_layout.addWidget(check)
            self._prop_checks.append((matcher, check))
        props_layout.addStretch(1)
        root.addWidget(self._props_box, 0)

        result_box = QGroupBox("Result", self)
        result_layout = QVBoxLayout(result_box)
        self._list = QListWidget(result_box)
        self._list.setIconSize(QSize(32, 32))
        self._list.itemDoubleClicked.connect(lambda _item: self._accept_current())
        self._list.currentRowChanged.connect(lambda _row: self._update_ok_enabled())
        result_layout.addWidget(self._list)
        root.addWidget(result_box, 1)

        self._types_box.setMinimumWidth(170)
        self._props_box.setMinimumWidth(190)


    def _set_mode(self, mode: str) -> None:
        self._mode = mode
        self._update_mode_ui()
        self.refresh()

    def _update_mode_ui(self) -> None:
        mode = self._mode
        self._id_spin.setEnabled(mode == "id")
        self._query.setEnabled(mode == "name")
        self._types_box.setEnabled(mode in ("types", "tiletypes"))
        self._props_box.setEnabled(mode == "properties")

    def _update_ok_enabled(self) -> None:
        self._ok_button.setEnabled(self.selected_payload() is not None)


    @staticmethod
    def _definition_item_ids(definition: Any) -> list[int]:
        ids: list[int] = []
        for value in (
            *getattr(definition, "item_ids", ()),
            getattr(definition, "icon_item_id", None),
        ):
            try:
                number = int(value)  # type: ignore[arg-type]
            except (TypeError, ValueError):
                continue
            if number > 0 and number not in ids:
                ids.append(number)
        return ids

    def _attrs_of(self, item_id: int) -> dict[str, str]:
        if self._external_attrs is not None:
            try:
                data = self._external_attrs(int(item_id))
            except Exception:
                return {}
            if not data:
                return {}
            return {str(key).casefold(): str(value) for key, value in dict(data).items()}
        return load_item_attributes().get(int(item_id), {})

    def _append_rows(self, rows: list[tuple[str, Any, int]], item_id: int) -> bool:
        """Agrega las filas de un id; True si se alcanzo el tope."""
        name = str(self._name_of(item_id) or "")
        label = f"{item_id} - {name}" if name else str(item_id)
        for definition in self._id_to_defs.get(item_id, ()):
            rows.append((label, definition, int(item_id)))
            if len(rows) >= _MAX_ROWS:
                return True
        return False

    def _selected_item_type(self) -> str | None:
        for value, radio in self._type_radios:
            if radio.isChecked():
                return value
        return None

    def refresh(self) -> None:
        if not hasattr(self, "_list"):
            return
        rows: list[tuple[str, Any, int]] = []
        if self._mode == "id":
            self._append_rows(rows, int(self._id_spin.value()))
        elif self._mode == "name":
            needle = self._query.text().strip().casefold()
            for item_id in self._ordered_ids:
                name = str(self._name_of(item_id) or "")
                if needle and needle not in name.casefold():
                    continue
                if self._append_rows(rows, item_id):
                    break
        elif self._mode == "types":
            wanted = self._selected_item_type()
            if wanted is not None:
                for item_id in self._ordered_ids:
                    if self._attrs_of(item_id).get("type", "").casefold() != wanted:
                        continue
                    if self._append_rows(rows, item_id):
                        break
        elif self._mode == "properties":
            wanted_matchers = [matcher for matcher, check in self._prop_checks
                               if matcher is not None and check.isChecked()]
            for item_id in self._ordered_ids:
                if wanted_matchers:
                    attrs = self._attrs_of(item_id)
                    if not all(matcher(attrs) for matcher in wanted_matchers):
                        continue
                if self._append_rows(rows, item_id):
                    break

        self._rows = rows
        self._list.clear()
        if rows:
            for label, _payload, _item_id in rows:
                QListWidgetItem(label, self._list)
            self._list.setCurrentRow(0)
            self._apply_row_icons()
        else:
            placeholder = QListWidgetItem(_NO_MATCHES, self._list)
            placeholder.setFlags(Qt.NoItemFlags)
        self._update_ok_enabled()

        if self._mode == "name":
            self._query.setFocus(Qt.OtherFocusReason)

    def _apply_row_icons(self) -> None:
        if not self._rows or self._icon_of is None:
            return
        for index, (_label, _payload, item_id) in enumerate(self._rows):
            try:
                pixmap = self._icon_of(int(item_id))
            except Exception:
                pixmap = None
            if isinstance(pixmap, QPixmap) and not pixmap.isNull():
                item = self._list.item(index)
                if item is not None:
                    item.setIcon(QIcon(pixmap))

    def _accept_current(self) -> None:
        if self._list.currentRow() < 0 and self._list.count() == 1 and self._rows:
            self._list.setCurrentRow(0)
        if self.selected_payload() is not None:
            self.accept()

    def selected_payload(self) -> Any:
        row = self._list.currentRow()
        if 0 <= row < len(self._rows):
            return self._rows[row][1]
        return None

    def selected_item_id(self) -> int | None:
        """Server id de la fila actual (modo Search); None sin seleccion."""
        row = self._list.currentRow()
        if 0 <= row < len(self._rows):
            try:
                return int(self._rows[row][2])
            except (TypeError, ValueError, IndexError):
                return None
        return None


class SearchItemDialog(JumpToItemDialog):
    """Search for Item: mismo layout RME; elige el item y busca en el mapa.

    Agrega iconos de 32px por fila via ``icon_of`` (opcional, fail-soft a
    solo texto) y expone el id elegido con ``selected_item_id()`` para que
    el llamador busque ocurrencias en el mapa (controller.find_item).
    """

    title = "Search for Item"

    def __init__(
        self,
        raw_definitions: list,
        name_of: Callable[[int], str],
        parent=None,
        item_attrs_of: Callable[[int], Mapping[str, str] | None] | None = None,
        icon_of: Callable[[int], Any] | None = None,
    ) -> None:
        super().__init__(raw_definitions, name_of, parent, item_attrs_of, icon_of)
        self._list.setIconSize(QSize(32, 32))
        self.refresh()
