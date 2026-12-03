"""
workspace_core/brushes/door_brush.py
====================================
Door brush for house and building entrances in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class DoorBrush(BaseBrush):
    """Door brush for creating doors and entrances."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "structure"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("door", "entrance", "gate")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview door brush operation."""
        # Doors are typically 1x1
        coords = [center_coord]

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message="Door: 1 tile"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate door brush operation."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No door position provided")

        coord = coords_list[0]
        tile_state = self._engine.get_tile_state(coord)

        # Doors need to be on walkable ground, typically adjacent to walls
        if tile_state and not tile_state.walkable:
            return CoreOperationResult(False, f"Door cannot be placed on non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords_list)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for door brush."""
        return f"Door Brush at ({coord.x}, {coord.y}, {coord.z})"