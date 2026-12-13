"""DCButton — parity Qt con source/dcbutton.cpp/h (owner-draw button wx -> QPushButton)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QPushButton

UPSTREAM = "source/dcbutton.h"


class DCButton(QPushButton):
    """Boton con estado checked/textura, espejo minimo de DCButton."""

    def __init__(self, label: str = "", parent=None) -> None:
        super().__init__(label, parent)
        self.setCheckable(True)

    def set_active(self, active: bool) -> None:
        self.setChecked(bool(active))

    def is_active(self) -> bool:
        return self.isChecked()
