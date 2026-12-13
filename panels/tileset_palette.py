from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDockWidget, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from workspace_core.interfaces import ICoreEngine, TerrainCategory, TilesetEntry
from widgets.brush_state import BrushState

from i18n import tr


class TilesetPaletteDock(QDockWidget):
    def __init__(
        self,
        engine: ICoreEngine,
        brush_state: BrushState,
        parent: QWidget | None = None,
        palette_manager: Any | None = None,
    ) -> None:
        super().__init__("Tileset", parent)
        self.setObjectName("dock_tileset_palette")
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

        self._title_label = QLabel(tr("select_palette"))
        layout.addWidget(self._title_label)

        self.list_widget = QListWidget(container)
        self.list_widget.setUniformItemSizes(True)
        self.list_widget.setMaximumHeight(220)
        layout.addWidget(self.list_widget)

        self.setWidget(container)

        self.list_widget.currentItemChanged.connect(self._on_selection_changed)
        self._brush_state.category_changed.connect(self._on_category_changed)

    def _on_category_changed(self, category: TerrainCategory | None) -> None:
        self.list_widget.clear()
        if category is None:
            self._title_label.setText(tr("select_palette"))
            return

        self._title_label.setText(f"{tr('tileset')}: {category.label}")
        tilesets = (
            self._palette_manager.tilesets_for_active_category()
            if self._palette_manager
            else self._engine.ep.get_tilesets(category.id)
        )
        for tileset in tilesets:
            item = QListWidgetItem(tileset.label)
            item.setData(Qt.UserRole, tileset)
            self.list_widget.addItem(item)
        if self.list_widget.count():
            self.list_widget.setCurrentRow(0)

    def _on_selection_changed(self, current: QListWidgetItem, _previous) -> None:
        tileset: TilesetEntry | None = current.data(Qt.UserRole) if current else None
        if self._palette_manager:
            self._palette_manager.select_tileset(tileset)
        self._brush_state.set_tileset(tileset)
