from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from workspace_core.interfaces import SpriteEntry


# Aggregated RAW tileset, mirroring RME's TILESET_RAW "Others" category
# (materials.cpp:105-131). It collects every raw brush regardless of the
# source tileset prefix so the RAW palette is not limited to raw:*.
ALL_RAW_TILESET_ID = "raw:all-items"


@dataclass(frozen=True)
class PaletteCategory:
    id: str
    name: str
    order: int
    icon_hint: str | None = None

    @property
    def label(self) -> str:
        return self.name


@dataclass(frozen=True)
class TilesetDefinition:
    id: str
    name: str
    category: str
    order: int = 0

    @property
    def label(self) -> str:
        return self.name

    @property
    def category_id(self) -> str:
        return self.category


@dataclass(frozen=True)
class PaletteEntry:
    id: str
    name: str
    category: str
    tileset: str
    brush_type: str = "paint"
    item_id: int | None = None
    appearance_id: int | None = None
    sprite_id: int | None = None
    icon_ref: Any = None
    tooltip: str = ""
    is_brush: bool = True
    is_raw_item: bool = False
    sprite: SpriteEntry | None = None
    material_id: str | None = None
    material_name: str | None = None
    behavior_key: str = ""
    parameters: dict[str, Any] | None = None
    enabled: bool = True
    diagnostics: tuple[str, ...] = ()
    source_file: str = ""
    source_format: str = ""
    brush_definition: Any = None

    @property
    def label(self) -> str:
        return self.name

    @property
    def tileset_id(self) -> str:
        return self.tileset


BrushEntry = PaletteEntry
ItemEntry = PaletteEntry
SpriteGridEntry = PaletteEntry


RME_PALETTE_CATEGORIES: tuple[PaletteCategory, ...] = (
    PaletteCategory("terrain", "Terrain", 0),
    PaletteCategory("doodad", "Doodad", 1),
    PaletteCategory("items", "Items", 2),
    PaletteCategory("creatures", "Creatures", 3),
    PaletteCategory("npc", "NPCs", 4),
    PaletteCategory("spawns", "Spawns", 5),
    PaletteCategory("houses", "Houses", 6),
    PaletteCategory("waypoints", "Waypoints", 7),
    PaletteCategory("zones", "Zones", 8),
    PaletteCategory("raw", "Raw", 9),
)
