"""
workspace_core/brushes/house_brush.py
====================================
House brush for house management in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Optional, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class HouseBrush(BaseBrush):
    """House brush for creating and managing houses."""

    def __init__(self, engine: Any, brush_data, house_id: Optional[int] = None):
        super().__init__(engine, brush_data)
        self._house_id = house_id
        self._house_tiles: list[TileCoord] = []

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "structure"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("house", "door", "window")

    def set_house_id(self, house_id: int) -> None:
        """Set the house ID."""
        self._house_id = house_id

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview house brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        if self._house_id is None:
            message = f"Create new house: {len(coords)} tiles"
        else:
            message = f"House {self._house_id}: {len(coords)} tiles"

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=message
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate house brush operation."""
        coords_list = list(coords)

        # Houses need to be on walkable ground
        for coord in coords_list:
            tile_state = self._engine.get_tile_state(coord)
            if tile_state and not tile_state.walkable:
                return CoreOperationResult(False, f"House cannot be placed on non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        # Check minimum size for new houses
        if self._house_id is None and len(coords_list) < 4:
            return CoreOperationResult(False, "House must be at least 4 tiles")

        return super().validate(coords_list)

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Create or update house."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # Validate first
        validation = self.validate(coords_list)
        if not validation.ok:
            return validation

        # Store house tiles
        self._house_tiles = coords_list

        # In real implementation, this would call house management system
        if self._house_id is None:
            # Create new house
            self._house_id = self._derive_house_id(coords_list)
            return CoreOperationResult(True, f"Created new house with {len(coords_list)} tiles")
        else:
            # Update existing house
            return CoreOperationResult(True, f"Updated house {self._house_id} with {len(coords_list)} tiles")

    def resize_house(self, new_coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Resize an existing house."""
        if self._house_id is None:
            return CoreOperationResult(False, "No house selected for resizing")

        return self.paint(new_coords)

    def delete_house(self) -> CoreOperationResult:
        """Delete the current house."""
        if self._house_id is None:
            return CoreOperationResult(False, "No house selected for deletion")

        # Clear house tiles
        if self._house_tiles:
            erase_result = self._engine.erase_tiles(self._house_tiles)
            if not erase_result.ok:
                return erase_result

        self._house_tiles = []
        return CoreOperationResult(True, f"Deleted house {self._house_id}")

    def _derive_house_id(self, coords: list[TileCoord]) -> int:
        if hasattr(self._engine, "create_house"):
            result = self._engine.create_house(coords)
            payload = getattr(result, "payload", None)
            if isinstance(payload, int):
                return payload
            if isinstance(payload, dict) and isinstance(payload.get("house_id"), int):
                return payload["house_id"]
        first = coords[0]
        return first.z * 1_000_000 + first.y * 1_000 + first.x

    def visualize_house(self) -> list[TileCoord]:
        """Get house visualization coordinates."""
        return self._house_tiles

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for house brush."""
        if self._house_id is None:
            return f"House Brush (New) at ({coord.x}, {coord.y}, {coord.z})"
        else:
            return f"House Brush (ID: {self._house_id}) at ({coord.x}, {coord.y}, {coord.z})"
