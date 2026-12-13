from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from i18n import tr

_NO_DESCRIPTION = "No map description available."
_DEFAULT_VERSION = "1.0.0"




_EXTERNAL_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("External house file", "house", "external_house_file"),
    ("External zone file", "zones", "external_zone_file"),
    ("External monster file", "monster", "external_monster_file"),
    ("External npc file", "npc", "external_npc_file"),
)


class MapPropertiesPanelDock(QDockWidget):
    def __init__(self, services, parent: QWidget | None = None) -> None:
        super().__init__("Map Properties", parent)
        self.setObjectName("dock_map_properties")
        self.setAllowedAreas(Qt.RightDockWidgetArea | Qt.LeftDockWidgetArea)
        self._services = services
        self.text = QTextEdit(self)
        self.text.setReadOnly(True)
        self.setWidget(self.text)
        self.refresh()

    def refresh(self) -> None:
        metadata = self._services.get_world_metadata()
        if not metadata.get("source_path"):
            self.text.setPlainText(tr("no_map_loaded"))
            return
        self.text.setPlainText(
            "\n".join(
                [
                    f"{tr('source')}: {metadata.get('source_path')}",
                    f"{tr('size')}: {metadata.get('width')} x {metadata.get('height')}",
                    f"{tr('floors')}: {metadata.get('floor_min')} - {metadata.get('floor_max')}",
                    f"{tr('current_floor')}: {metadata.get('current_floor')}",
                    f"{tr('validation')}: {metadata.get('validation_state')}",
                ]
            )
        )


class MapPropertiesDialog(QDialog):
    """Propiedades del mapa con el layout de RME (Map > Properties...).

    Muestra los valores reales del motor (dimensiones) y los
    predeterminados de la convencion RME ``<mapa>-house/-zones/-monster/
    -npc.xml``. OK solo persiste lo que el stack expone via setters
    (sondeo duck-typed); lo cambiado sin setter avisa y no cierra
    (fail-closed, sin no-ops silenciosos).
    """

    title = "Map Properties"

    def __init__(self, services: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.title)
        self.resize(540, 560)
        self._services = services
        metadata = services.get_world_metadata()
        self._has_map = bool(metadata.get("source_path"))
        self._initial = self._snapshot(metadata)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)

        desc_row = QHBoxLayout()
        desc_row.addWidget(QLabel("Map Description", self))
        self.description = QTextEdit(self)
        self.description.setPlaceholderText(_NO_DESCRIPTION)
        self.description.setPlainText(self._initial["description"])
        self.description.setMinimumHeight(150)
        desc_row.addWidget(self.description, 1)
        layout.addLayout(desc_row, 1)

        version_row = QHBoxLayout()
        version_row.addWidget(QLabel("Map Version", self))
        self.version = QComboBox(self)
        self.version.setEditable(True)
        self.version.addItem(self._initial["version"])
        version_row.addWidget(self.version, 1)
        layout.addLayout(version_row)

        dims_row = QHBoxLayout()
        dims_row.addWidget(QLabel("Map Dimensions", self))
        self.width_spin = QSpinBox(self)
        self.width_spin.setRange(0, 65535)
        self.width_spin.setValue(self._initial["width"])
        self.height_spin = QSpinBox(self)
        self.height_spin.setRange(0, 65535)
        self.height_spin.setValue(self._initial["height"])
        dims_row.addWidget(self.width_spin, 1)
        dims_row.addWidget(self.height_spin, 1)
        layout.addLayout(dims_row)

        self._external_edits: dict[str, QLineEdit] = {}
        for label, key, _metadata_key in _EXTERNAL_FIELDS:
            row = QHBoxLayout()
            row.addWidget(QLabel(label, self))
            edit = QLineEdit(self)
            edit.setText(self._initial["externals"].get(key, ""))
            edit.setPlaceholderText(f"<map>-{key}.xml")
            row.addWidget(edit, 1)
            layout.addLayout(row)
            self._external_edits[key] = edit

        buttons_row = QHBoxLayout()
        buttons_row.addStretch(1)
        ok_button = QPushButton("OK", self)
        ok_button.setDefault(True)
        ok_button.clicked.connect(self._on_accept)
        cancel_button = QPushButton("Cancel", self)
        cancel_button.clicked.connect(self.reject)
        buttons_row.addWidget(ok_button)
        buttons_row.addWidget(cancel_button)
        buttons_row.addStretch(1)
        layout.addLayout(buttons_row)

    @staticmethod
    def _snapshot(metadata: dict[str, Any]) -> dict[str, Any]:
        source = str(metadata.get("source_path") or "")
        stem = Path(source).stem if source else ""
        return {
            "description": str(metadata.get("description") or ""),
            "version": str(metadata.get("version") or _DEFAULT_VERSION),
            "width": int(metadata.get("width") or 0),
            "height": int(metadata.get("height") or 0),
            "externals": {
                key: str(metadata.get(metadata_key)
                         or (f"{stem}-{key}.xml" if stem else ""))
                for _, key, metadata_key in _EXTERNAL_FIELDS
            },
        }

    def values(self) -> dict[str, Any]:
        return {
            "description": self.description.toPlainText(),
            "version": self.version.currentText().strip(),
            "width": int(self.width_spin.value()),
            "height": int(self.height_spin.value()),
            "externals": {key: edit.text().strip()
                          for key, edit in self._external_edits.items()},
        }

    def _try_setter(self, names: tuple[str, ...], *args: Any) -> tuple[bool, bool, str]:
        """(encontrado, ok, mensaje) probando setters en editor y servicios."""
        for holder in (getattr(self._services, "editor", None), self._services):
            for name in names:
                setter = getattr(holder, name, None)
                if not callable(setter):
                    continue
                try:
                    result = setter(*args)
                except Exception as exc:
                    return True, False, str(exc)
                message = getattr(result, "message", "")
                ok = bool(getattr(result, "ok", True))
                return True, ok, str(message or "")
        return False, False, ""

    def _on_accept(self) -> None:
        current = self.values()
        pending: list[tuple[str, tuple[str, ...], tuple[Any, ...]]] = []
        if current["description"] != self._initial["description"]:
            pending.append(("Map Description", ("set_map_description",), (current["description"],)))
        if current["version"] != self._initial["version"]:
            pending.append(("Map Version", ("set_map_version",), (current["version"],)))
        if (current["width"], current["height"]) != (self._initial["width"], self._initial["height"]):
            pending.append(("Map Dimensions",
                            ("set_map_dimensions", "resize_map"),
                            (current["width"], current["height"])))
        changed_externals = {key: value for key, value in current["externals"].items()
                             if value != self._initial["externals"].get(key, "")}
        if changed_externals:
            pending.append(("External files",
                            ("set_map_external_files",),
                            (changed_externals,)))
        if not self._has_map and pending:
            QMessageBox.warning(self, self.title, tr("no_map_loaded"))
            return
        unsupported: list[str] = []
        failed: list[str] = []
        for label, names, args in pending:
            found, ok, message = self._try_setter(names, *args)
            if not found:
                unsupported.append(label)
            elif not ok:
                failed.append(f"{label}: {message}" if message else label)
        if failed:
            QMessageBox.warning(self, self.title, "\n".join(failed))
            return
        if unsupported:
            QMessageBox.warning(
                self, self.title,
                "El motor no expone edicion de: " + ", ".join(unsupported)
                + ". Sin persistencia disponible, el dialogo no se cierra.")
            return
        self.accept()
