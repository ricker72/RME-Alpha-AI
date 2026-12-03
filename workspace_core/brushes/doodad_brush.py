"""Doodad brush — parity con source/doodad_brush.h/.cpp.

Upstream DoodadBrush: alternatives/variations con single_items +
composite_items, thickness, draggable (canSmear), on_blocking,
one_size, do_new_borders. Local: se apoya en
workspace_core/editor/doodad_brush_engine.py:17-56 (BrushProbability,
VariationRule, DensityRule) sin inventar IDs: los item_id vienen del
catálogo RME.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from PySide6.QtGui import QIcon
from workspace_core.brushes.base_brush import BaseBrush
from workspace_core.editor.doodad_brush_engine import DensityRule
from workspace_core.interfaces import TileCoord


@dataclass(frozen=True)
class DoodadVariation:
    single_chance: int = 0
    composite_chance: int = 0
    single_item_ids: tuple[int, ...] = ()
    thickness: int = 0


class DoodadBrush(BaseBrush):
    """Doodad con variaciones. Upstream: DoodadBrush::draw/undraw."""

    def __init__(self, engine, brush_data, variations: tuple[DoodadVariation, ...] = (),
                 draggable: bool = True, on_blocking: bool = False,
                 one_size: bool = False, do_new_borders: bool = False) -> None:
        super().__init__(engine, brush_data)
        self._variations = variations
        self._draggable = draggable
        self._on_blocking = on_blocking
        self._one_size = one_size
        self._do_new_borders = do_new_borders

    @property
    def icon(self) -> QIcon:
        return QIcon()

    @property
    def category(self) -> str:
        return "doodad"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground",)

    def get_max_variation(self) -> int:
        return len(self._variations)

    def has_single_objects(self, variation: int) -> bool:
        try:
            return bool(self._variations[variation].single_item_ids)
        except IndexError:
            return False

    def has_composite_objects(self, variation: int) -> bool:
        try:
            return self._variations[variation].composite_chance > 0
        except IndexError:
            return False

    def get_thickness(self, variation: int = 0) -> int:
        try:
            return self._variations[variation].thickness
        except IndexError:
            return 0

    def place_on_blocking(self) -> bool:
        return self._on_blocking

    def can_smear(self) -> bool:
        return self._draggable

    def one_size_fits_all(self) -> bool:
        return self._one_size

    def do_new_borders(self) -> bool:
        return self._do_new_borders

    def roll_variation(self, seed: int, coord: TileCoord) -> int:
        """Seleccion determinista de variacion (etapa 8).

        Usa hash estable seed+coord sin RNG global, para que el mismo
        seed+tile siempre de la misma variacion. Sin IDs inventados:
        solo elige indice entre las variaciones configuradas.
        """
        import hashlib

        if not self._variations:
            return 0
        key = f"{int(seed)}:{coord.x}:{coord.y}:{coord.z}".encode("ascii")
        digest = hashlib.sha256(key).digest()
        return int.from_bytes(digest[:4], "little") % len(self._variations)

    def update_cursor(self, coord: TileCoord) -> str:
        return f"Doodad v{self.get_max_variation()} at ({coord.x}, {coord.y}, {coord.z})"
