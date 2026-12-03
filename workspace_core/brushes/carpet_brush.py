"""
workspace_core/brushes/carpet_brush.py
=======================================
Carpet brush for indoor flooring in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class CarpetBrush(BaseBrush):
    """Carpet brush for indoor flooring and decoration."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "decoration"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("carpet", "rug", "indoor")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview carpet brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=f"Carpet: {len(coords)} tiles"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate carpet brush operation."""
        # Carpet needs to be placed indoors (on walkable ground)
        for coord in coords:
            tile_state = self._engine.get_tile_state(coord)
            if tile_state and not tile_state.walkable:
                return CoreOperationResult(False, f"Carpet cannot be placed on non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for carpet brush."""
        return f"Carpet Brush at ({coord.x}, {coord.y}, {coord.z})"