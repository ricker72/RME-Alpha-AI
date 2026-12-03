from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from workspace_core.editor.palette_models import (
    ALL_RAW_TILESET_ID,
    PaletteCategory,
    RME_PALETTE_CATEGORIES,
    TilesetDefinition,
)
from workspace_core.editor.rme_material_loader import RmeMaterialLoader


@dataclass(frozen=True)
class TilesetGroup:
    category_id: str
    tilesets: tuple[TilesetDefinition, ...]


class TilesetManager:
    """RME-like tileset grouping and lookup over the asset service."""

    def __init__(self, services: Any) -> None:
        self._services = services
        self._catalog = RmeMaterialLoader().load()
        from workspace_core.hybrid_assets import (
            brush_is_visible,
            shared_appearance_check,
        )

        self._hybrid_has_id = shared_appearance_check()
        self._hybrid_brush_is_visible = brush_is_visible

    def categories(self) -> list[PaletteCategory]:
        return list(RME_PALETTE_CATEGORIES)

    def groups(self) -> list[TilesetGroup]:
        return [TilesetGroup(category.id, tuple(self.tilesets_for_category(category.id))) for category in self.categories()]

    def tilesets_for_category(self, category_id: str | None) -> list[TilesetDefinition]:
        category = category_id or "terrain"
        material_tilesets = [
            TilesetDefinition(
                id=tileset.id,
                name=tileset.name,
                category=tileset.category,
                order=tileset.order,
            )
            for tileset in self._catalog.tilesets
            if tileset.category == category
        ]
        if material_tilesets:
            if self._hybrid_has_id is not None:
                visible_ids = {
                    brush.tileset
                    for brush in self._catalog.brushes
                    if self._hybrid_brush_is_visible(brush, self._hybrid_has_id)
                }
                material_tilesets = [
                    tileset for tileset in material_tilesets
                    if tileset.id in visible_ids
                ]
        else:
            asset_category = self._asset_category_for(category)
            asset_tilesets = self._services.asset.get_tilesets(asset_category)
            if not asset_tilesets and category == "raw":
                asset_tilesets = self._services.asset.get_tilesets(None)
            material_tilesets = [
                TilesetDefinition(
                    id=f"{category}:{tileset.id}",
                    name=self._rme_tileset_label(category, tileset.label),
                    category=category,
                    order=index,
                )
                for index, tileset in enumerate(asset_tilesets)
            ]
        if category == "raw":
            # RME keeps a single RAW category fed from every ItemType
            # (materials.cpp:105-131); expose the equivalent aggregate first.
            aggregate = TilesetDefinition(
                id=ALL_RAW_TILESET_ID,
                name="All RAW items",
                category="raw",
                order=-1,
            )
            if not any(tileset.id == aggregate.id for tileset in material_tilesets):
                material_tilesets.insert(0, aggregate)
        return material_tilesets

    def search(self, category_id: str, text: str) -> list[TilesetDefinition]:
        needle = text.strip().lower()
        tilesets = self.tilesets_for_category(category_id)
        if not needle:
            return tilesets
        return [tileset for tileset in tilesets if needle in tileset.name.lower()]

    def find(self, tileset_id: str) -> TilesetDefinition | None:
        for group in self.groups():
            for tileset in group.tilesets:
                if tileset.id == tileset_id:
                    return tileset
        return None

    def _asset_category_for(self, category_id: str) -> str | None:
        categories = self._services.asset.get_terrain_categories()
        if not categories:
            return None
        offsets = {
            "terrain": 0,
            "doodad": 1,
            "items": 2,
            "creatures": 3,
            "npc": 3,
            "spawns": 3,
            "houses": 2,
            "waypoints": 2,
            "zones": 2,
            "raw": 0,
        }
        index = min(offsets.get(category_id, 0), len(categories) - 1)
        return categories[index].id

    @staticmethod
    def _default_tileset_name(category_id: str) -> str:
        names = {
            "terrain": "Grounds",
            "doodad": "Doodads",
            "items": "Items",
            "creatures": "Creatures",
            "npc": "NPCs",
            "spawns": "Spawns",
            "houses": "Houses",
            "waypoints": "Waypoints",
            "zones": "Zones",
            "raw": "Raw Items",
        }
        return names.get(category_id, category_id.title())

    def _rme_tileset_label(self, category_id: str, source_label: str) -> str:
        prefix = self._default_tileset_name(category_id)
        return source_label if source_label.startswith(prefix) else f"{prefix} - {source_label}"
