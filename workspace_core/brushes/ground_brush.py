"""
workspace_core/brushes/ground_brush.py
=====================================
Ground brush implementation for PMX-10.
"""

from PySide6.QtGui import QIcon
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from typing import Iterable
from workspace_core.interfaces import TileCoord, CoreOperationResult

class GroundBrush(BaseBrush):
    """Ground brush for painting terrain."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "terrain"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground",)

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview ground brush operation."""
        return super().preview(center_coord, brush_size)

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate ground brush operation."""
        # Ground brush can only be applied to ground tiles
        for coord in coords:
            tile_state = self._engine.get_tile_state(coord)
            if tile_state and not tile_state.walkable:
                return CoreOperationResult(False, f"Cannot paint ground on non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords)

    def can_draw(self, coord: TileCoord) -> bool:
        """Paridad Brush::canDraw — ground no pinta sobre no-walkable conocido."""
        tile_state = self._engine.get_tile_state(coord)
        if tile_state is None:
            return True
        return bool(tile_state.walkable)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for ground brush."""
        return f"Ground Brush: {self._brush_data.brush_type} at ({coord.x}, {coord.y}, {coord.z})"