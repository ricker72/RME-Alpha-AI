from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QMouseEvent, QPixmap
from PySide6.QtWidgets import QDockWidget, QLabel, QSpinBox, QVBoxLayout, QWidget

from workspace_core.editor.rme_minimap import RmeMinimapModel


class _MinimapCanvas(QLabel):
    position_requested = Signal(int, int, int)

    def __init__(self, model: RmeMinimapModel, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.model = model
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(110, 110)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        pixmap = self.pixmap()
        if event.button() == Qt.LeftButton and pixmap and not pixmap.isNull():
            self._request_position(event.position().x(), event.position().y())
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if event.buttons() & Qt.LeftButton:
            self._request_position(event.position().x(), event.position().y())
            return
        super().mouseMoveEvent(event)

    def _request_position(self, x: float, y: float) -> None:
        pixmap = self.pixmap()
        if not pixmap or pixmap.isNull():
            return
        offset_x = (self.width() - pixmap.width()) // 2
        offset_y = (self.height() - pixmap.height()) // 2
        px = int((x - offset_x) * self.model.image_size[0] / max(1, pixmap.width()))
        py = int((y - offset_y) * self.model.image_size[1] / max(1, pixmap.height()))
        coord = self.model.map_position(px, py)
        self.position_requested.emit(coord.x, coord.y, coord.z)


class MinimapDock(QDockWidget):
    position_requested = Signal(int, int, int)
    floor_requested = Signal(int)

    def __init__(self, services, parent: QWidget | None = None) -> None:
        super().__init__("Minimap", parent)
        self.services = services
        self.model = RmeMinimapModel(services)
        self.setObjectName("dock_minimap")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setMinimumWidth(140)
        self.setMaximumWidth(320)
        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        self.canvas = _MinimapCanvas(self.model, container)
        self.canvas.position_requested.connect(self.position_requested)
        layout.addWidget(self.canvas, 1)
        self.floor_spin = QSpinBox(container)
        self.floor_spin.setRange(0, 15)
        self.floor_spin.setPrefix("Floor ")
        self.floor_spin.setValue(7)
        self.floor_spin.valueChanged.connect(self._on_floor_spin_changed)
        layout.addWidget(self.floor_spin)
        self.setWidget(container)
        self._floor = 7
        self._viewport_bounds = (0, 0, 64, 64)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        # Paridad RME: MINIMAP_UPDATE_DELAY=333ms (source/minimap_window.cpp:63).
        self._timer.setInterval(333)
        self._timer.timeout.connect(self.refresh)
        self.visibilityChanged.connect(self._on_visibility_changed)

    def _on_floor_spin_changed(self, floor: int) -> None:




        self._floor = max(0, min(15, int(floor)))
        self.floor_requested.emit(self._floor)
        self.schedule_refresh()

    def schedule_refresh(
        self,
        floor: int | None = None,
        viewport_bounds: tuple[int, int, int, int] | None = None,
    ) -> None:
        if floor is not None:
            self._floor = int(floor)
            self.floor_spin.blockSignals(True)
            self.floor_spin.setValue(self._floor)
            self.floor_spin.blockSignals(False)
        if viewport_bounds is not None:
            self._viewport_bounds = viewport_bounds
        self._timer.start()

    def refresh(self) -> None:
        if not self.isVisible():
            return
        image = self.model.render(
            self._floor,
            self._viewport_bounds,
            (max(1, self.canvas.width() - 4), max(1, self.canvas.height() - 4)),
        )
        pixmap = QPixmap.fromImage(image).scaled(
            max(1, self.canvas.width() - 4),
            max(1, self.canvas.height() - 4),
            Qt.KeepAspectRatio,
            Qt.FastTransformation,
        )
        self.canvas.setPixmap(pixmap)

    def _on_visibility_changed(self, visible: bool) -> None:
        if visible:
            self.schedule_refresh(self._floor, self._viewport_bounds)
