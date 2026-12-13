"""
workspace_core/brushes/magic_effect_brush.py
============================================
Magic effect brush for visual effects in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class MagicEffectBrush(BaseBrush):
    """Magic effect brush for creating visual effects."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "effects"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("magic", "effect", "visual")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview magic effect brush operation."""
        # Magic effects are typically 1x1
        coords = [center_coord]

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message="Magic Effect: 1 tile"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate magic effect brush operation."""
        # Magic effects can be placed on most terrain
        return super().validate(coords)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for magic effect brush."""
        return f"Magic Effect Brush at ({coord.x}, {coord.y}, {coord.z})"