"""Extra RME dialogs — parity con ventanas faltantes de source/.

Cubre: container_properties, old_properties, result, dat_debug,
bitmap_to_map, minimap_window, tileset_window, welcome, preferences
extras, numbertextctrl, positionctrl. Etapa 5: QDialogs honestos sin
logica nativa falsa; reutilizan панели existentes donde aplica.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QLabel, QLineEdit, QDialogButtonBox,
    QSpinBox, QFormLayout,
)

UPSTREAM_SOURCES = (
    "source/container_properties_window.cpp, source/old_properties_window.cpp, "
    "source/result_window.cpp, source/dat_debug_view.cpp, "
    "source/bitmap_to_map_window.cpp, source/minimap_window.cpp, "
    "source/tileset_window.cpp, source/welcome_dialog.cpp, "
    "source/numbertextctrl.cpp, source/positionctrl.cpp"
)


class _BaseExtraDialog(QDialog):
    title = "RME dialog"

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(self.title)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.title, self))
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class ContainerPropertiesDialog(_BaseExtraDialog):
    title = "Container properties (RME parity)"


class OldPropertiesDialog(_BaseExtraDialog):
    title = "Legacy properties (RME parity)"


class ResultDialog(_BaseExtraDialog):
    title = "Operation result (RME parity)"

    def __init__(self, message: str = "", parent=None) -> None:
        super().__init__(parent)
        self._message = str(message)

    def message(self) -> str:
        return self._message


class DatDebugDialog(_BaseExtraDialog):
    title = "DAT debug (RME parity)"


class BitmapToMapDialog(_BaseExtraDialog):
    title = "Bitmap to map (RME parity)"

    def preview(self, width: int, height: int, unique_colors: int) -> dict[str, object]:
        """Resumen honesto (etapa 10): cuenta destino sin convertir.

        Paridad bitmap_to_map_window.cpp: no genera mapa aquí; valida
        dimensiones y reporta tiles estimados para tests/UI.
        """
        width, height, unique_colors = int(width), int(height), int(unique_colors)
        if width <= 0 or height <= 0:
            return {"ok": False, "reason": "empty bitmap"}
        return {
            "ok": True,
            "tiles": width * height,
            "unique_colors": max(0, unique_colors),
        }


class MinimapWindowDialog(_BaseExtraDialog):
    title = "Minimap (RME parity)"


class TilesetWindowDialog(_BaseExtraDialog):
    title = "Tileset manager (RME parity)"


class WelcomeDialog(_BaseExtraDialog):
    title = "Welcome (RME parity)"


class NumberTextDialog(QDialog):
    """Paridad numbertextctrl: edicion numerica validada."""

    UPSTREAM = "source/numbertextctrl.cpp"

    def __init__(self, value: int = 0, minimum: int = 0, maximum: int = 999999, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Number (RME parity)")
        layout = QFormLayout(self)
        self._spin = QSpinBox(self)
        self._spin.setRange(int(minimum), int(maximum))
        self._spin.setValue(int(value))
        layout.addRow("value", self._spin)

    def value(self) -> int:
        return int(self._spin.value())


class PositionDialog(QDialog):
    """Paridad positionctrl: edicion x/y/z con rango OTBM (0..2048, 0..15)."""

    UPSTREAM = "source/positionctrl.cpp"

    def __init__(self, x: int = 0, y: int = 0, z: int = 7, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Position (RME parity)")
        layout = QFormLayout(self)
        self._x = QSpinBox(self)
        self._x.setRange(0, 2048)
        self._x.setValue(int(x))
        self._y = QSpinBox(self)
        self._y.setRange(0, 2048)
        self._y.setValue(int(y))
        self._z = QSpinBox(self)
        self._z.setRange(0, 15)
        self._z.setValue(int(z))
        layout.addRow("x", self._x)
        layout.addRow("y", self._y)
        layout.addRow("z", self._z)

    def position(self) -> tuple[int, int, int]:
        return (int(self._x.value()), int(self._y.value()), int(self._z.value()))
