from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QTextEdit, QWidget

from workspace_core.interfaces import ICoreEngine


class DiagnosticsConsoleDock(QDockWidget):
    CATEGORIES = ("INFO", "SUCCESS", "WARNING", "ERROR", "DEBUG")

    def __init__(self, engine: ICoreEngine, parent: QWidget | None = None) -> None:
        super().__init__("Diagnostics", parent)
        self.setObjectName("dock_diagnostics_console")
        self.setAllowedAreas(Qt.BottomDockWidgetArea | Qt.TopDockWidgetArea)
        self.setFeatures(
            QDockWidget.DockWidgetClosable
            | QDockWidget.DockWidgetMovable
            | QDockWidget.DockWidgetFloatable
        )
        self.setMinimumHeight(40)
        self.setMaximumHeight(160)
        self._engine = engine
        self.text = QTextEdit(self)
        self.text.setReadOnly(True)
        self.text.setMinimumHeight(40)
        self.text.setMaximumHeight(160)
        self.setWidget(self.text)
        self.refresh()

    def refresh(self) -> None:
        self.text.setPlainText("\n".join(self._engine.get_diagnostics()))
