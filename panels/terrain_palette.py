from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from workspace_core.interfaces import ICoreEngine, TerrainCategory
from widgets.brush_state import BrushState
from i18n import tr


class TerrainPaletteDock(QDockWidget):
    def __init__(
        self,
        engine: ICoreEngine,
        brush_state: BrushState,
        parent: QWidget | None = None,
        palette_manager: Any | None = None,
    ) -> None:
        super().__init__(tr("terrain_palette"), parent)
        self.setObjectName("dock_terrain_palette")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setMinimumWidth(210)
        self.setMaximumWidth(340)

        self._engine = engine
        self._brush_state = brush_state
        self._palette_manager = palette_manager

        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        layout.addWidget(QLabel(tr("terrain_palette")))

        self.list_widget = QListWidget(container)
        self.list_widget.setUniformItemSizes(True)
        self.list_widget.setMaximumHeight(180)
        layout.addWidget(self.list_widget)

        self.list_widget.currentItemChanged.connect(self._on_selection_changed)
        self.setWidget(container)
        self._populate()

    def _populate(self) -> None:
        self.list_widget.clear()
        categories = (
            self._palette_manager.categories()
            if self._palette_manager
            else self._engine.ep.get_terrain_categories()
        )
        for category in categories:
            item = QListWidgetItem(category.label)
            item.setData(Qt.UserRole, category)
            self.list_widget.addItem(item)
        # The authoritative RME palette activates its first page after the
        # progressive Core warmup. This legacy dock remains lazy while hidden.

    def _on_selection_changed(self, current: QListWidgetItem, _previous) -> None:
        category: TerrainCategory | None = current.data(Qt.UserRole) if current else None
        if self._palette_manager:
            self._palette_manager.select_category(category)
        self._brush_state.set_category(category)

    def reemit_current_selection(self) -> None:
        self._on_selection_changed(self.list_widget.currentItem(), None)
