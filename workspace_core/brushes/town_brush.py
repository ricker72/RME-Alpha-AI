"""
workspace_core/brushes/town_brush.py
====================================
Town brush for town management in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Optional, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class TownBrush(BaseBrush):
    """Town brush for creating and managing towns."""

    def __init__(self, engine: Any, brush_data):
        super().__init__(engine, brush_data)
        self._town_id: Optional[int] = None
        self._town_name: str = "New Town"
        self._temple_position: Optional[TileCoord] = None
        self._town_area: list[TileCoord] = []

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "structure"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("town", "temple", "hometown")

    def set_town_id(self, town_id: int) -> None:
        """Set the town ID."""
        self._town_id = town_id

    def set_town_name(self, name: str) -> None:
        """Set the town name."""
        self._town_name = name

    def set_temple_position(self, coord: TileCoord) -> None:
        """Set the temple position."""
        self._temple_position = coord

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview town brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        if self._town_id is None:
            message = f"New town: {self._town_name}, {len(coords)} tiles"
        else:
            message = f"Town {self._town_id}: {self._town_name}, {len(coords)} tiles"

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=message
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate town brush operation."""
        coords_list = list(coords)

        # Towns need to be on walkable ground
        for coord in coords_list:
            tile_state = self._engine.get_tile_state(coord)
            if tile_state and not tile_state.walkable:
                return CoreOperationResult(False, f"Town cannot include non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        # Check minimum size for new towns
        if self._town_id is None and len(coords_list) < 9:
            return CoreOperationResult(False, "Town must be at least 9 tiles (3x3)")

        return super().validate(coords_list)

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Create or update town."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # Validate first
        validation = self.validate(coords_list)
        if not validation.ok:
            return validation

        # Store town area
        self._town_area = coords_list

        # If no temple position set, use center of town area
        if self._temple_position is None and coords_list:
            center_index = len(coords_list) // 2
            self._temple_position = coords_list[center_index]

        # In real implementation, this would call town management system
        if self._town_id is None:
            # Create new town
            self._town_id = self._derive_town_id(coords_list)
            if self._temple_position:
                return CoreOperationResult(True, f"Created town {self._town_name} with {len(coords_list)} tiles, temple at ({self._temple_position.x}, {self._temple_position.y}, {self._temple_position.z})")
            else:
                return CoreOperationResult(True, f"Created town {self._town_name} with {len(coords_list)} tiles")
        else:
            # Update existing town
            return CoreOperationResult(True, f"Updated town {self._town_id} ({self._town_name}) with {len(coords_list)} tiles")

    def set_hometown(self, player_id: str) -> CoreOperationResult:
        """Set this town as a player's hometown."""
        if self._town_id is None:
            return CoreOperationResult(False, "No town selected for hometown assignment")

        # In real implementation, this would update player data
        return CoreOperationResult(True, f"Set town {self._town_id} ({self._town_name}) as hometown for player {player_id}")

    def _derive_town_id(self, coords: list[TileCoord]) -> int:
        if hasattr(self._engine, "create_town"):
            result = self._engine.create_town(coords, self._town_name)
            payload = getattr(result, "payload", None)
            if isinstance(payload, int):
                return payload
            if isinstance(payload, dict) and isinstance(payload.get("town_id"), int):
                return payload["town_id"]
        first = coords[0]
        return first.z * 1_000_000 + first.y * 1_000 + first.x

    def visualize_town(self) -> list[TileCoord]:
        """Get town visualization coordinates."""
        visualization = self._town_area.copy()

        # Highlight temple position
        if self._temple_position:
            visualization.append(self._temple_position)

        return visualization

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for town brush."""
        if self._town_id is None:
            return f"Town Brush (New: {self._town_name}) at ({coord.x}, {coord.y}, {coord.z})"
        else:
            return f"Town Brush (ID: {self._town_id}, {self._town_name}) at ({coord.x}, {coord.y}, {coord.z})"
