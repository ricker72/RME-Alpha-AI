"""
workspace_core/brushes/protection_zone_brush.py
================================================
Protection zone brush for safe areas in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class ProtectionZoneBrush(BaseBrush):
    """Protection zone brush for creating safe areas."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "gameplay"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("protection", "safe", "pz")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview protection zone brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=f"Protection Zone: {len(coords)} tiles"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate protection zone brush operation."""
        # Protection zones can be placed on most terrain
        return super().validate(coords)

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Create protection zone."""
        # Set protection flags on tiles
        coords_list = list(coords)
        result = super().paint(coords_list)

        if result.ok:
            # In real implementation, set protection flags on these tiles
            return CoreOperationResult(True, f"Created protection zone: {len(coords_list)} tiles")
        else:
            return result

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for protection zone brush."""
        return f"Protection Zone Brush at ({coord.x}, {coord.y}, {coord.z})"