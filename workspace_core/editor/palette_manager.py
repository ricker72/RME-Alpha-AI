from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from workspace_core.editor.palette_models import PaletteCategory, PaletteEntry, TilesetDefinition
from workspace_core.interfaces import BrushData, SpriteEntry


@dataclass
class PaletteState:
    selected_category: PaletteCategory | None = None
    selected_tileset: TilesetDefinition | None = None
    selected_brush_id: str | None = None
    selected_item: PaletteEntry | SpriteEntry | None = None
    selected_brush: BrushData | None = None


class PaletteManager:
    """Coordinates palette selection state independently from Qt widgets."""

    def __init__(self, services: Any) -> None:
        self._services = services
        self.state = PaletteState()
        self._callbacks: list[Callable[[PaletteState], None]] = []

    def add_callback(self, callback: Callable[[PaletteState], None]) -> None:
        self._callbacks.append(callback)

    def categories(self) -> list[PaletteCategory]:
        return self._services.editor.tileset_manager.categories()

    def select_category(self, category: PaletteCategory | None) -> None:
        self.state.selected_category = category
        self.state.selected_tileset = None
        self.state.selected_brush_id = None
        self.state.selected_item = None
        self.state.selected_brush = None
        self._notify()

    def tilesets_for_active_category(self) -> list[TilesetDefinition]:
        if self.state.selected_category is None:
            return []
        return self._services.editor.tileset_manager.tilesets_for_category(self.state.selected_category.id)

    def select_tileset(self, tileset: TilesetDefinition | None) -> None:
        self.state.selected_tileset = tileset
        self.state.selected_brush_id = None
        self.state.selected_item = None
        self.state.selected_brush = None
        self._notify()

    def select_brush(self, brush_id: str | None, item: PaletteEntry | SpriteEntry | None = None) -> BrushData | None:
        selected_item = item
        if isinstance(item, SpriteEntry):
            entry = self._entry_from_sprite(item)
        else:
            entry = item
        self.state.selected_brush_id = brush_id or (entry.id if entry else None)
        self.state.selected_item = selected_item
        self.state.selected_brush = self._services.editor.brush_database.create_brush(brush_id, entry=entry) if entry else None
        self._notify()
        return self.state.selected_brush

    def sprite_grid(self) -> list[PaletteEntry]:
        if self.state.selected_tileset is None:
            return []
        category = getattr(
            self.state.selected_tileset,
            "category",
            getattr(self.state.selected_tileset, "category_id", "terrain"),
        )
        return self._services.editor.brush_database.entries_for_tileset(self.state.selected_tileset.id, category)

    def _notify(self) -> None:
        for callback in list(self._callbacks):
            callback(self.state)

    @staticmethod
    def _asset_tileset_id(tileset_id: str) -> str:
        return tileset_id.split(":", 1)[1] if ":" in tileset_id else tileset_id

    def _entry_from_sprite(self, sprite: SpriteEntry) -> PaletteEntry:
        category = self.state.selected_category.id if self.state.selected_category else "terrain"
        return self._services.editor.brush_database.entry_from_sprite(sprite, category)
