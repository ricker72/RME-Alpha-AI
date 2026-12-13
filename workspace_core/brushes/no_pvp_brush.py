"""
workspace_core/brushes/no_pvp_brush.py
======================================
No-PVP brush for PVP-free zones in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class NoPVPBrush(BaseBrush):
    """No-PVP brush for creating PVP-free zones."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "gameplay"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("no-pvp", "safe-pvp", "peace")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview no-PVP brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=f"No-PVP Zone: {len(coords)} tiles"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate no-PVP brush operation."""
        # No-PVP zones can be placed on most terrain
        return super().validate(coords)

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Create no-PVP zone."""
        # Set no-PVP flags on tiles
        coords_list = list(coords)
        result = super().paint(coords_list)

        if result.ok:
            # In real implementation, set no-PVP flags on these tiles
            return CoreOperationResult(True, f"Created no-PVP zone: {len(coords_list)} tiles")
        else:
            return result

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for no-PVP brush."""
        return f"No-PVP Brush at ({coord.x}, {coord.y}, {coord.z})"