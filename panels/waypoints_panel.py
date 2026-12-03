from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QTextEdit, QWidget

from i18n import tr


class WaypointsPanelDock(QDockWidget):
    def __init__(self, services, parent: QWidget | None = None) -> None:
        super().__init__("Waypoints", parent)
        self.setObjectName("dock_waypoints")
        self.setAllowedAreas(Qt.RightDockWidgetArea | Qt.LeftDockWidgetArea)
        self._services = services
        self.text = QTextEdit(self)
        self.text.setReadOnly(True)
        self.setWidget(self.text)
        self.refresh()

    def refresh(self) -> None:
        waypoints = self._services.get_all_waypoints()
        if not waypoints:
            self.text.setPlainText(tr("no_map_loaded"))
            return
        self.text.setPlainText("\n".join(str(waypoint) for waypoint in waypoints))
