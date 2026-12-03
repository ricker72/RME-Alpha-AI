from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QFormLayout, QGroupBox, QLabel, QPushButton,
    QVBoxLayout, QDockWidget, QWidget,
)


class SelectionExportDock(QDockWidget):
    """Dedicated RME Alpha AI panel for exporting the current map selection."""

    export_requested = Signal(str)
    tool_requested = Signal()

    def __init__(self, services, parent: QWidget | None = None) -> None:
        super().__init__("Exportar selección", parent)
        self.setObjectName("dock_selection_export")
        self.setAllowedAreas(Qt.RightDockWidgetArea)
        self.setMinimumWidth(300)
        self.setMaximumWidth(420)
        self._services = services
        self._count = QLabel("0 tiles seleccionados")
        self._format = QComboBox()
        self._format.addItem("ZIP: JSON + PNG + manifiesto", "zip")
        self._format.addItem("Solo JSON", "json")
        self._format.addItem("Solo PNG", "png")

        root = QWidget()
        layout = QVBoxLayout(root)
        title = QLabel("EXPORTAR ÁREA")
        title.setObjectName("selection_export_title")
        layout.addWidget(title)
        layout.addWidget(QLabel("La selección usa verde lima translúcido para distinguirse de la selección normal."))
        info = QGroupBox("Selección actual")
        form = QFormLayout(info)
        form.addRow("Tiles:", self._count)
        form.addRow("Formato:", self._format)
        layout.addWidget(info)
        button = QPushButton("Exportar selección…")
        button.setObjectName("selection_export_button")
        button.clicked.connect(self._choose_destination)
        layout.addWidget(button)
        lasso = QPushButton("Activar lazo poligonal")
        lasso.setObjectName("selection_lasso_button")
        lasso.clicked.connect(self.tool_requested.emit)
        layout.insertWidget(layout.count() - 1, lasso)
        layout.addStretch(1)
        self.setWidget(root)

    def refresh(self, state=None) -> None:
        if state is None:
            state = self._services.editor.selection_controller.get_selection_state()
        self._count.setText(f"{state.tile_count} tiles seleccionados")

    def _choose_destination(self) -> None:
        state = self._services.editor.selection_controller.get_selection_state()
        if not state.selected_tiles:
            self._count.setText("Selecciona un área antes de exportar")
            return
        suffix = str(self._format.currentData())
        path, _ = QFileDialog.getSaveFileName(self, "Exportar selección", "seleccion." + suffix, "Todos los archivos (*)")
        if path:
            self.export_requested.emit(path)
