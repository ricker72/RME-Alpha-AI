"""Search/item/tileset dialogs — parity con find/replace/browse/add_item/tileset windows."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QLineEdit, QDialogButtonBox

from panels.rme_jump_dialogs import SearchItemDialog

UPSTREAM_SOURCES = (
    "source/find_item_window.cpp, source/replace_items_window.cpp, "
    "source/browse_tile_window.cpp, source/add_item_window.cpp, "
    "source/tileset_window.cpp, source/add_tileset_window.cpp"
)


class _BaseSearchDialog(QDialog):
    title = "RME dialog"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.title)
        layout = QVBoxLayout(self)
        self._query = QLineEdit(self)
        self._query.setPlaceholderText("server id o nombre…")
        layout.addWidget(QLabel(self.title, self))
        layout.addWidget(self._query)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def query(self) -> str:
        return self._query.text().strip()


class FindItemDialog(SearchItemDialog):
    """Search for Item standalone (sin servicios): candidatos del items.xml.

    Mantiene constructor sin argumentos y ``query()``; los nombres salen
    del items.xml empaquetado (ids discretos + rangos fromid/toid).
    """

    title = "Find item (RME parity)"

    def __init__(self, parent=None) -> None:
        from panels.rme_jump_dialogs import bundled_item_definitions

        definitions, names = bundled_item_definitions()
        super().__init__(definitions, names.get, parent)

    def query(self) -> str:
        if self._mode == "id":
            return str(self._id_spin.value())
        if self._mode == "name":
            return self._query.text().strip()
        return ""


class ReplaceItemsDialog(QDialog):
    title = "Replace Items"

    def __init__(
        self,
        raw_definitions=None,
        name_of=None,
        parent=None,
        item_attrs_of=None,
        icon_of=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.title)
        self.resize(560, 480)
        if raw_definitions is None or name_of is None:
            from panels.rme_jump_dialogs import bundled_item_definitions
            raw_definitions, bundled_names = bundled_item_definitions()
            if name_of is None:
                name_of = bundled_names.get
        self._raw = list(raw_definitions)
        self._name_of = name_of
        self._item_attrs_of = item_attrs_of
        self._icon_of = icon_of
        self._pairs: list[tuple[int, int]] = []
        self._from_id: int | None = None
        self._to_id: int | None = None
        self._build_ui()
        self._refresh_buttons()

    def _build_ui(self) -> None:
        from PySide6.QtWidgets import (
            QHBoxLayout,
            QLineEdit,
            QListWidget,
            QPushButton,
            QVBoxLayout,
        )

        root = QVBoxLayout(self)
        self._list = QListWidget(self)
        self._list.itemSelectionChanged.connect(self._refresh_buttons)
        root.addWidget(self._list, 1)
        pick_row = QHBoxLayout()
        self._from_box = QPushButton(self)
        self._to_box = QPushButton(self)
        for box in (self._from_box, self._to_box):
            box.setFixedSize(40, 40)
            box.setStyleSheet("background-color: #000000; border: 1px solid #555555;")
            box.setIconSize(box.size())
        self._from_box.clicked.connect(lambda: self._pick_item("from"))
        self._to_box.clicked.connect(lambda: self._pick_item("to"))
        arrow = QLabel("➔", self)
        arrow.setStyleSheet("color: #3ddc5f; font-size: 18px; font-weight: 800;")
        pick_row.addWidget(self._from_box)
        pick_row.addWidget(arrow)
        pick_row.addWidget(self._to_box)
        self._status = QLineEdit(self)
        self._status.setReadOnly(True)
        pick_row.addWidget(self._status, 1)
        root.addLayout(pick_row)
        buttons_row = QHBoxLayout()
        self._add_button = QPushButton("Add", self)
        self._remove_button = QPushButton("Remove", self)
        self._execute_button = QPushButton("Execute", self)
        self._close_button = QPushButton("Close", self)
        self._add_button.clicked.connect(self._add_pair)
        self._remove_button.clicked.connect(self._remove_pair)
        self._execute_button.clicked.connect(self._on_execute)
        self._close_button.clicked.connect(self.reject)
        buttons_row.addWidget(self._add_button)
        buttons_row.addWidget(self._remove_button)
        buttons_row.addStretch(1)
        buttons_row.addWidget(self._execute_button)
        buttons_row.addWidget(self._close_button)
        root.addLayout(buttons_row)

    def query(self) -> str:
        return ""

    def pairs(self) -> list[tuple[int, int]]:
        return list(self._pairs)

    def _label(self, item_id: int) -> str:
        try:
            name = self._name_of(int(item_id)) or ""
        except Exception:
            name = ""
        return f"{item_id} - {name}" if name else str(item_id)

    def _set_box(self, which: str, item_id: int | None) -> None:
        from PySide6.QtGui import QIcon, QPixmap
        box = self._from_box if which == "from" else self._to_box
        if which == "from":
            self._from_id = item_id
        else:
            self._to_id = item_id
        pixmap = None
        if item_id is not None and self._icon_of is not None:
            try:
                pixmap = self._icon_of(int(item_id))
            except Exception:
                pixmap = None
        if isinstance(pixmap, QPixmap) and not pixmap.isNull():
            box.setIcon(QIcon(pixmap))
        else:
            box.setIcon(QIcon())
        box.setToolTip(self._label(item_id) if item_id is not None else "")
        self._refresh_buttons()

    def _pick_item(self, which: str) -> None:
        from panels.rme_jump_dialogs import SearchItemDialog
        picker = SearchItemDialog(
            self._raw, self._name_of, self, self._item_attrs_of, self._icon_of)
        if not picker.exec():
            return
        item_id = picker.selected_item_id()
        if item_id is None:
            return
        self._set_box(which, int(item_id))

    def _add_pair(self) -> None:
        if self._from_id is None or self._to_id is None:
            return
        pair = (int(self._from_id), int(self._to_id))
        if pair in self._pairs:
            return
        self._pairs.append(pair)
        self._list.addItem(f"{self._label(pair[0])}  ➔  {self._label(pair[1])}")
        self._set_box("from", None)
        self._set_box("to", None)

    def _remove_pair(self) -> None:
        row = self._list.currentRow()
        if 0 <= row < len(self._pairs):
            self._pairs.pop(row)
            self._list.takeItem(row)
        self._refresh_buttons()

    def _on_execute(self) -> None:
        if self._pairs:
            self.accept()

    def _refresh_buttons(self) -> None:
        ready = self._from_id is not None and self._to_id is not None
        self._add_button.setEnabled(bool(ready))
        self._remove_button.setEnabled(self._list.currentRow() >= 0 and bool(self._pairs))
        self._execute_button.setEnabled(bool(self._pairs))
        count = len(self._pairs)
        self._status.setText("" if count == 0 else f"{count} pair{'s' if count != 1 else ''}")


class BrowseTileDialog(_BaseSearchDialog):
    title = "Browse tile (RME parity)"


class AddItemDialog(_BaseSearchDialog):
    title = "Add item (RME parity)"


class TilesetManagerDialog(_BaseSearchDialog):
    title = "Tilesets (RME parity)"
