"""
workspace_core/brushes/wall_brush.py
====================================
Wall brush with auto-wall connections for PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class WallBrush(BaseBrush):
    """Wall brush with automatic wall connections."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "structure"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("wall",)

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview wall brush with auto-connections."""
        # Generate main wall coordinates
        wall_coords = self._generate_affected_coords(center_coord, brush_size)

        # Generate connection coordinates
        connection_coords = self._generate_wall_connections(wall_coords)

        # Combine all coordinates for preview
        all_coords = wall_coords + connection_coords

        return BrushPreview(
            valid=True,
            coords=tuple(all_coords),
            message=f"Walls: {len(wall_coords)}, Connections: {len(connection_coords)}"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate wall brush operation."""
        # Wall brush requires non-walkable tiles
        for coord in coords:
            tile_state = self._engine.get_tile_state(coord)
            if tile_state and tile_state.walkable:
                return CoreOperationResult(False, f"Cannot place wall on walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords)

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Paint with wall brush including auto-connections."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # First paint the main wall tiles
        wall_result = super().paint(coords_list)
        if not wall_result.ok:
            return wall_result

        # Then generate and paint connections automatically
        connection_coords = self._generate_wall_connections(coords_list)

        if connection_coords:
            # Use connection-specific brush data
            connection_brush_data = self._create_connection_brush_data()
            connection_result = self._engine.paint_brush(connection_coords, connection_brush_data)
            if not connection_result.ok:
                return connection_result

        return CoreOperationResult(True, f"Painted walls and {len(connection_coords)} connections")

    def _generate_wall_connections(self, wall_coords: list[TileCoord]) -> list[TileCoord]:
        """Generate wall connection coordinates based on neighbors."""
        connection_coords = []
        processed = set((coord.x, coord.y) for coord in wall_coords)

        for coord in wall_coords:
            # Check 4 orthogonal neighbors for wall connections
            for dx, dy, connection_type in [(-1, 0, "W"), (1, 0, "E"), (0, -1, "N"), (0, 1, "S")]:
                neighbor_x, neighbor_y = coord.x + dx, coord.y + dy
                neighbor_coord = TileCoord(neighbor_x, neighbor_y, coord.z)

                # Check if neighbor should have a connection
                if (neighbor_x, neighbor_y) not in processed:
                    neighbor_state = self._engine.get_tile_state(neighbor_coord)
                    # Add connection if neighbor is empty or has compatible wall
                    if neighbor_state is None or self._is_compatible_wall(neighbor_state):
                        connection_coords.append(neighbor_coord)
                        processed.add((neighbor_x, neighbor_y))

            # Check diagonal neighbors for corner connections
            for dx, dy, corner_type in [(-1, -1, "NW"), (-1, 1, "SW"), (1, -1, "NE"), (1, 1, "SE")]:
                neighbor_x, neighbor_y = coord.x + dx, coord.y + dy
                neighbor_coord = TileCoord(neighbor_x, neighbor_y, coord.z)

                if (neighbor_x, neighbor_y) not in processed:
                    neighbor_state = self._engine.get_tile_state(neighbor_coord)
                    if neighbor_state is None or self._is_compatible_wall(neighbor_state):
                        connection_coords.append(neighbor_coord)
                        processed.add((neighbor_x, neighbor_y))

        return connection_coords

    def _is_compatible_wall(self, tile_state) -> bool:
        """Check if tile state represents a compatible wall."""
        # In real implementation, this would check wall types, materials, etc.
        return tile_state is not None and not tile_state.walkable

    def _create_connection_brush_data(self):
        """Create brush data for wall connections."""
        from workspace_core.interfaces import BrushData
        return BrushData(
            tile_id=self._brush_data.tile_id,  # Would be connection variant
            brush_type="wall_connection",
            placement_mode="wall",
            validation_flags=("auto-wall",)
        )

    def can_draw(self, coord: TileCoord) -> bool:
        """Paridad Brush::canDraw — wall no pinta sobre walkable conocido."""
        tile_state = self._engine.get_tile_state(coord)
        if tile_state is None:
            return True
        return not bool(tile_state.walkable)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for wall brush."""
        return f"Wall Brush (Auto-Connect) at ({coord.x}, {coord.y}, {coord.z})"