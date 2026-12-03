"""
workspace_core/brushes/water_brush.py
=====================================
Water brush for lakes, rivers, and oceans in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class WaterBrush(BaseBrush):
    """Water brush for creating water bodies."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "terrain"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("water", "lake", "river")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview water brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=f"Water: {len(coords)} tiles"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate water brush operation."""
        # Water can be placed on most terrain types
        return super().validate(coords)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for water brush."""
        return f"Water Brush at ({coord.x}, {coord.y}, {coord.z})"