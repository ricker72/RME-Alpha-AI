"""
workspace_core/brushes/rope_spot_brush.py
===========================================
Rope spot brush for climbing areas in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class RopeSpotBrush(BaseBrush):
    """Rope spot brush for creating climbing areas."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "structure"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("rope", "climb", "vertical")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview rope spot brush operation."""
        # Rope spots are typically 1x1
        coords = [center_coord]

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message="Rope Spot: 1 tile"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate rope spot brush operation."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No rope spot position provided")

        coord = coords_list[0]
        tile_state = self._engine.get_tile_state(coord)

        # Rope spots typically need to be on non-walkable terrain (cliffs, mountains)
        if tile_state and tile_state.walkable:
            return CoreOperationResult(False, f"Rope spot should be on non-walkable terrain at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords_list)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for rope spot brush."""
        return f"Rope Spot Brush at ({coord.x}, {coord.y}, {coord.z})"