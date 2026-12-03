"""
workspace_core/brushes/lava_brush.py
====================================
Lava brush for volcanic terrain in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class LavaBrush(BaseBrush):
    """Lava brush for creating lava pools and rivers."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "terrain"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("lava", "volcanic")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview lava brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=f"Lava: {len(coords)} tiles"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate lava brush operation."""
        # Lava needs appropriate terrain (usually near mountains/volcanoes)
        return super().validate(coords)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for lava brush."""
        return f"Lava Brush at ({coord.x}, {coord.y}, {coord.z})"