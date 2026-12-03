from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QDockWidget, QVBoxLayout, QWidget

from workspace_core.interfaces import ICoreEngine


class LayerPanelDock(QDockWidget):
    layer_visibility_changed = Signal(str, bool)

    def __init__(self, engine: ICoreEngine, parent: QWidget | None = None) -> None:
        super().__init__("Layers", parent)
        self.setObjectName("dock_layer_panel")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self._engine = engine
        container = QWidget(self)
        self.layout = QVBoxLayout(container)
        self.layout.setContentsMargins(4, 4, 4, 4)
        self._checks: dict[str, QCheckBox] = {}
        self.setWidget(container)
        self.refresh()

    def refresh(self) -> None:
        for layer in self._engine.get_layers():
            if layer.name in self._checks:
                self._checks[layer.name].setChecked(layer.visible)
                continue
            check = QCheckBox(layer.name, self)
            check.setChecked(layer.visible)
            check.toggled.connect(
                lambda checked, name=layer.name: self.layer_visibility_changed.emit(name, checked)
            )
            self.layout.addWidget(check)
            self._checks[layer.name] = check
        self.layout.addStretch(1)
