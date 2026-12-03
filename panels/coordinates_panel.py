from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QTextEdit, QWidget

from i18n import tr


class CoordinatesPanelDock(QDockWidget):
    def __init__(self, services, parent: QWidget | None = None) -> None:
        super().__init__("Coordinates", parent)
        self.setObjectName("dock_coordinates")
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
                    f"{tr('current_floor')}: {metadata.get('current_floor')}",
                    f"{tr('map_size')}: {metadata.get('width')} x {metadata.get('height')}",
                    f"{tr('floors')}: {metadata.get('floor_min')} - {metadata.get('floor_max')}",
                ]
            )
        )
