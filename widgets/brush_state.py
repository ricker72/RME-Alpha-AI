"""
widgets/brush_state.py
=======================
Estado global de la "brocha activa" — equivalente conceptual al singleton
g_gui / editor.selected_brush de RME original. Se comparte entre las tres
paletas (Terrain -> Tileset -> Sprite Grid) y el viewport central.

Se implementa como QObject con señales para que todos los widgets se
mantengan sincronizados automáticamente (mismo patrón observer que usa
RME entre PaletteWindow y MapCanvas).
"""

from __future__ import annotations
from PySide6.QtCore import QObject, Signal
from typing import Any, Optional

from workspace_core.interfaces import BrushData, TerrainCategory, TilesetEntry, SpriteEntry
from rme_alpha.brushes_catalog import BrushesCatalog, UNVERIFIED


RME_BRUSH_FOOTPRINTS = {1: 1, 2: 3, 3: 5, 5: 9, 7: 13, 9: 17, 12: 23}


class BrushState(QObject):
    category_changed = Signal(object)   # TerrainCategory | None
    tileset_changed = Signal(object)    # TilesetEntry | None
    sprite_changed = Signal(object)     # SpriteEntry | None
    brush_size_changed = Signal(int)
    brush_type_changed = Signal(object)  # str brush_type (paint/pz/item/...)

    def __init__(self) -> None:
        super().__init__()
        self._category: Optional[TerrainCategory] = None
        self._tileset: Optional[TilesetEntry] = None
        self._sprite: Optional[SpriteEntry] = None
        self._brush_size: int = 1
        self._brush_type = "paint"
        self._floor = 7
        self._randomize = False
        self._variation: str | None = None
        # BrushPatternEngine accepts geometry, while the selected material owns
        # the semantic kind (ground, wall, doodad, ...).
        self._placement_mode = "square"
        self._validation_flags: tuple[str, ...] = ()
        self._momentary_flags: tuple[str, ...] = ()
        self._material_id: str | None = None
        self._material_tileset_id: str | None = None
        self._brush_definition: Any = None
        self._thickness_enabled = False
        self._brush_thickness = 8
        self._entity_kind: str | None = None
        self._entity_name: str | None = None
        self._entity_spawn = False
        self._spawn_time = 60
        self._spawn_size = 1
        self._spawn_density = 100
        self._spawn_candidates: tuple[str, ...] = ()
        self._semantic_context: str | None = None

        # Initialize default brush (ground "void" with item_id=100) so painting works immediately
        self._ensure_default_brush()

    def _ensure_default_brush(self) -> None:
        """Ensure a default brush is selected so painting works out of the box."""
        try:
            cat = BrushesCatalog()
            cat.load()
            # Find a ground brush with a valid item_id
            for item_id in [100, 16316, 1, 2, 3]:
                name, btype = cat.lookup(item_id)
                if name != UNVERIFIED and btype == 'ground':
                    # Create a sprite entry for this brush
                    from workspace_core.interfaces import SpriteEntry
                    sprite = SpriteEntry(
                        brush_key=str(item_id),
                        name=name,
                        tileset='ground',
                        icon_ref=None,
                    )
                    self.set_sprite(sprite)
                    self._brush_type = 'ground'
                    self._log('Default brush set: ' + name + ' (item_id=' + str(item_id) + ')')
                    return
        except Exception:
            pass  # If catalog not available, brush remains unset

    def _log(self, text: str) -> None:
        print('[BrushState] ' + text)


    # -- category -----------------------------------------------------
    @property
    def category(self) -> Optional[TerrainCategory]:
        return self._category

    def set_category(self, category: Optional[TerrainCategory]) -> None:
        self._category = category
        self._tileset = None
        self._sprite = None
        self._material_id = None
        self._material_tileset_id = None
        self._brush_definition = None
        self.category_changed.emit(category)
        self.tileset_changed.emit(None)
        self.sprite_changed.emit(None)

    # -- tileset --------------------------------------------------------
    @property
    def tileset(self) -> Optional[TilesetEntry]:
        return self._tileset

    def set_tileset(self, tileset: Optional[TilesetEntry]) -> None:
        self._tileset = tileset
        self._sprite = None
        self._material_id = None
        self._material_tileset_id = None
        self._brush_definition = None
        self.tileset_changed.emit(tileset)
        self.sprite_changed.emit(None)

    # -- sprite ---------------------------------------------------------
    @property
    def sprite(self) -> Optional[SpriteEntry]:
        return self._sprite

    def set_sprite(self, sprite: Optional[SpriteEntry]) -> None:
        self._sprite = sprite
        self.sprite_changed.emit(sprite)

    def set_palette_entry(self, entry: Any) -> None:
        """Keep the complete RME material contract selected by the palette."""
        self._material_id = getattr(entry, "material_id", None)
        self._material_tileset_id = getattr(entry, "tileset", None)
        self._brush_definition = getattr(entry, "brush_definition", None)
        self.set_sprite(getattr(entry, "sprite", None) or SpriteEntry(
            str(getattr(entry, "item_id", None) or getattr(entry, "id", "")),
            str(getattr(entry, "name", "")),
            str(getattr(entry, "tileset", "")),
            getattr(entry, "icon_ref", None),
        ))
        material_brush_type = getattr(self._brush_definition, "brush_type", None)
        self.set_brush_type(str(material_brush_type or getattr(entry, "brush_type", "paint")))
        self.set_validation_flags(tuple(getattr(entry, "diagnostics", ()) or ()))

    def clear_active_brush(self) -> None:
        """Disarm the current paint source without changing brush geometry."""
        self._sprite = None
        self._material_id = None
        self._material_tileset_id = None
        self._brush_definition = None
        self._entity_kind = None
        self._entity_name = None
        self._entity_spawn = False
        self._spawn_candidates = ()
        self.set_brush_type("paint")
        self.sprite_changed.emit(None)

    # -- brush size -------------------------------------------------------
    @property
    def brush_size(self) -> int:
        return self._brush_size

    def set_brush_size(self, size: int) -> None:
        self._brush_size = max(1, size)
        self.brush_size_changed.emit(self._brush_size)

    @property
    def floor(self) -> int:
        return self._floor

    def set_floor(self, floor: int) -> None:
        self._floor = max(0, min(15, floor))

    @property
    def brush_type(self) -> str:
        return self._brush_type

    def set_brush_type(self, brush_type: str) -> None:
        self._brush_type = brush_type
        try:
            self.brush_type_changed.emit(brush_type)
        except Exception:
            pass

    def set_semantic_context(self, value: str | None) -> None:
        self._semantic_context = str(value).strip() if value not in (None, "") else None

    @property
    def placement_mode(self) -> str:
        return self._placement_mode

    def set_placement_mode(self, mode: str) -> None:
        self._placement_mode = mode

    def set_randomization(self, enabled: bool, variation: str | None = None) -> None:
        self._randomize = enabled
        self._variation = variation

    def set_brush_thickness(self, enabled: bool, value: int) -> None:
        self._thickness_enabled = bool(enabled)
        self._brush_thickness = max(1, min(80, int(value)))

    def set_entity_brush(
        self,
        kind: str,
        name: str,
        spawn: bool,
        spawn_time: int = 60,
        spawn_size: int = 1,
        spawn_density: int = 100,
        spawn_candidates: tuple[str, ...] = (),
    ) -> None:
        self._entity_kind = kind
        self._entity_name = name.strip()
        self._entity_spawn = bool(spawn)
        self._spawn_time = min(3600, max(0, int(spawn_time)))
        self._spawn_size = max(1, int(spawn_size))
        self._spawn_density = min(3600, max(0, int(spawn_density)))
        self._spawn_candidates = tuple(value.strip() for value in spawn_candidates if value.strip())
        self.set_brush_type(f"spawn-{kind}" if spawn else kind)
        self.set_brush_size(self._spawn_size if spawn else 1)

    def set_validation_flags(self, flags: tuple[str, ...]) -> None:
        self._validation_flags = flags

    def set_momentary_flags(self, flags: tuple[str, ...]) -> None:
        """Transient mouse-modifier flags for the next paint gesture only."""
        self._momentary_flags = tuple(dict.fromkeys(flags))

    def to_brush_data(self) -> BrushData:
        tile_id: int | None = None
        if self._sprite is not None:
            try:
                tile_id = int(self._sprite.id)
            except ValueError:
                tile_id = None
        return BrushData(
            tile_id=tile_id,
            sprite_ref=self._sprite.sprite_ref if self._sprite else None,
            brush_type=self._brush_type,
            tileset_id=self._material_tileset_id or (self._tileset.id if self._tileset else None),
            z=self._floor,
            size=RME_BRUSH_FOOTPRINTS.get(self._brush_size, max(1, self._brush_size * 2 - 1)),
            randomize=self._randomize or self._thickness_enabled,
            variation=self._variation or (
                f"thickness:{self._brush_thickness}" if self._thickness_enabled else
                (
                    f"entity:{self._entity_kind}:{self._entity_name}:time={self._spawn_time}:"
                    f"size={self._spawn_size}:density={self._spawn_density}:"
                    f"candidates={'|'.join(self._spawn_candidates)}"
                ) if self._entity_kind else
                self._semantic_context
            ),
            placement_mode=self._placement_mode,
            validation_flags=tuple(dict.fromkeys(self._validation_flags + self._momentary_flags)),
            material_id=self._material_id,
            brush_definition=self._brush_definition,
        )

    def active_brush_label(self) -> str:
        if self._sprite:
            return self._sprite.label
        if self._tileset:
            return f"{self._tileset.label} (sin sprite)"
        if self._category:
            return f"{self._category.label} (sin tileset)"
        return "Sin brocha"
