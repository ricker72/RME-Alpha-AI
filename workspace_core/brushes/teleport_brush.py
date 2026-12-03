"""
workspace_core/brushes/teleport_brush.py
========================================
Teleport brush for fast travel points in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any, Optional
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class TeleportBrush(BaseBrush):
    """Teleport brush for creating teleport destinations."""

    def __init__(self, engine: Any, brush_data):
        super().__init__(engine, brush_data)
        self._teleport_id: Optional[str] = None
        self._destination: Optional[TileCoord] = None

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "gameplay"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("teleport", "portal", "travel")

    def set_teleport_id(self, teleport_id: str) -> None:
        """Set the teleport ID."""
        self._teleport_id = teleport_id

    def set_destination(self, coord: TileCoord) -> None:
        """Set the teleport destination."""
        self._destination = coord

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview teleport brush operation."""
        # Teleports are typically 1x1
        coords = [center_coord]

        if self._teleport_id:
            message = f"Teleport {self._teleport_id}: 1 tile"
        else:
            message = "New teleport: 1 tile"

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=message
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate teleport brush operation."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No teleport position provided")

        coord = coords_list[0]
        tile_state = self._engine.get_tile_state(coord)

        # Teleports need to be on walkable ground
        if tile_state and not tile_state.walkable:
            return CoreOperationResult(False, f"Teleport cannot be placed on non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords_list)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for teleport brush."""
        if self._teleport_id:
            return f"Teleport Brush ({self._teleport_id}) at ({coord.x}, {coord.y}, {coord.z})"
        else:
            return f"Teleport Brush (New) at ({coord.x}, {coord.y}, {coord.z})"