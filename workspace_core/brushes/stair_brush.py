"""
workspace_core/brushes/stair_brush.py
=====================================
Stair brush for multi-level connections in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class StairBrush(BaseBrush):
    """Stair brush for creating stairs between floors."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "structure"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("stair", "ladder", "elevation")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview stair brush operation."""
        # Stairs are typically 1x1
        coords = [center_coord]

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message="Stair: 1 tile"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate stair brush operation."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No stair position provided")

        coord = coords_list[0]
        tile_state = self._engine.get_tile_state(coord)

        # Stairs need to be on walkable ground
        if tile_state and not tile_state.walkable:
            return CoreOperationResult(False, f"Stair cannot be placed on non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords_list)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for stair brush."""
        return f"Stair Brush at ({coord.x}, {coord.y}, {coord.z})"