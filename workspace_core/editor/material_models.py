from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class BrushIconRef:
    item_id: int | None = None
    appearance_id: int | None = None
    sprite_ref: Any = None
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class BrushBehaviorRef:
    key: str
    parameters: dict[str, Any] = field(default_factory=dict)
    supported_tool_modes: tuple[str, ...] = ()
    validation_flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class BrushDefinition:
    id: str
    name: str
    category: str
    tileset: str
    brush_type: str
    material_type: str
    item_ids: tuple[int, ...] = ()
    ground_ids: tuple[int, ...] = ()
    border_ids: tuple[int, ...] = ()
    wall_ids: tuple[int, ...] = ()
    doodad_ids: tuple[int, ...] = ()
    icon_item_id: int | None = None
    appearance_id: int | None = None
    sprite_ref: Any = None
    source_file: str = ""
    source_format: str = "rme-material-xml"
    behavior_key: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    draggable: bool = True
    on_blocking: bool = False
    on_duplicate: bool = False
    redo_borders: bool = False
    one_size: bool = False
    thickness_num: int = 0
    thickness_den: int = 100
    diagnostics: tuple[str, ...] = ()
    icon: BrushIconRef | None = None
    behavior: BrushBehaviorRef | None = None

    @property
    def label(self) -> str:
        return self.name

    @property
    def tileset_id(self) -> str:
        return self.tileset


@dataclass(frozen=True)
class MaterialDefinition:
    id: str
    name: str
    category: str
    tileset: str
    source_file: str
    brushes: tuple[BrushDefinition, ...] = ()
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class TilesetDefinition:
    id: str
    name: str
    category: str
    order: int = 0
    source_file: str = ""
    diagnostics: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return self.name

    @property
    def category_id(self) -> str:
        return self.category


@dataclass(frozen=True)
class PaletteCategoryDefinition:
    id: str
    name: str
    page: str
    order: int = 0
    tilesets: tuple[TilesetDefinition, ...] = ()
    diagnostics: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return self.name


@dataclass(frozen=True)
class PalettePageDefinition:
    id: str
    name: str
    order: int
    categories: tuple[PaletteCategoryDefinition, ...] = ()
    diagnostics: tuple[str, ...] = ()

    @property
    def label(self) -> str:
        return self.name


@dataclass(frozen=True)
class MaterialCatalog:
    source_root: str
    pages: tuple[PalettePageDefinition, ...]
    tilesets: tuple[TilesetDefinition, ...]
    brushes: tuple[BrushDefinition, ...]
    diagnostics: tuple[str, ...] = ()
    material_files_loaded: int = 0
    raw_fallback_count: int = 0

    def summary(self) -> dict[str, int]:
        return {
            "material_files_loaded": self.material_files_loaded,
            "palette_page_count": len(self.pages),
            "tileset_count": len(self.tilesets),
            "brush_count": len(self.brushes),
            "entries_without_icons": sum(1 for brush in self.brushes if brush.icon_item_id is None),
            "entries_without_behavior": sum(1 for brush in self.brushes if not brush.behavior_key),
            "disabled_entries": sum(1 for brush in self.brushes if not brush.enabled),
            "raw_fallback_count": self.raw_fallback_count,
        }
