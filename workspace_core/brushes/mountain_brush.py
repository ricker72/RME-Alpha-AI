"""
workspace_core/brushes/mountain_brush.py
=======================================
Mountain brush with auto-join functionality for PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class MountainBrush(BaseBrush):
    """Mountain brush with automatic mountain joining."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "terrain"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("mountain", "cliff")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview mountain brush with auto-join."""
        # Generate main mountain coordinates
        mountain_coords = self._generate_affected_coords(center_coord, brush_size)

        # Generate join coordinates
        join_coords = self._generate_mountain_joins(mountain_coords)

        # Combine all coordinates for preview
        all_coords = mountain_coords + join_coords

        return BrushPreview(
            valid=True,
            coords=tuple(all_coords),
            message=f"Mountains: {len(mountain_coords)}, Joins: {len(join_coords)}"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate mountain brush operation."""
        # Mountain brush requires specific terrain conditions
        for coord in coords:
            tile_state = self._safe_get_tile_state(coord)
            if tile_state and tile_state.walkable:
                # Can't place mountain on walkable ground without proper base
                neighbor_mountains = self._count_neighbor_mountains(coord)
                if neighbor_mountains < 1:
                    return CoreOperationResult(False, f"Mountain needs adjacent mountain support at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords)

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Paint with mountain brush including auto-joins."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # First paint the main mountain tiles
        mountain_result = super().paint(coords_list)
        if not mountain_result.ok:
            return mountain_result

        # Then generate and paint joins automatically
        join_coords = self._generate_mountain_joins(coords_list)

        if join_coords:
            # Use join-specific brush data
            join_brush_data = self._create_join_brush_data()
            join_result = self._engine.paint_brush(join_coords, join_brush_data)
            if not join_result.ok:
                return join_result

        return CoreOperationResult(True, f"Painted mountains and {len(join_coords)} joins")

    def _generate_mountain_joins(self, mountain_coords: list[TileCoord]) -> list[TileCoord]:
        """Generate mountain join coordinates for edges and transitions."""
        join_coords = []
        processed = set((coord.x, coord.y) for coord in mountain_coords)

        for coord in mountain_coords:
            # Check all 8 neighbors for join opportunities
            for dx in [-1, 0, 1]:
                for dy in [-1, 0, 1]:
                    if dx == 0 and dy == 0:
                        continue  # Skip self

                    neighbor_x, neighbor_y = coord.x + dx, coord.y + dy
                    neighbor_coord = TileCoord(neighbor_x, neighbor_y, coord.z)

                    if (neighbor_x, neighbor_y) not in processed:
                        neighbor_state = self._safe_get_tile_state(neighbor_coord)
                        # Add join for height transitions or cliff edges
                        if (neighbor_state is None or
                            self._needs_mountain_join(coord, neighbor_coord)):
                            join_coords.append(neighbor_coord)
                            processed.add((neighbor_x, neighbor_y))

        return join_coords

    def _needs_mountain_join(self, mountain_coord: TileCoord, neighbor_coord: TileCoord) -> bool:
        """Determine if a join is needed between mountain and neighbor."""
        mountain_state = self._safe_get_tile_state(mountain_coord)
        neighbor_state = self._safe_get_tile_state(neighbor_coord)

        # Join needed for height transitions
        if neighbor_state is None:
            return True  # Cliff edge

        if (mountain_state and not mountain_state.walkable and
            neighbor_state and neighbor_state.walkable):
            return True  # Mountain to ground transition

        return False

    def _count_neighbor_mountains(self, coord: TileCoord) -> int:
        """Count adjacent mountain tiles."""
        count = 0
        for dx in [-1, 0, 1]:
            for dy in [-1, 0, 1]:
                if dx == 0 and dy == 0:
                    continue

                neighbor_coord = TileCoord(coord.x + dx, coord.y + dy, coord.z)
                neighbor_state = self._safe_get_tile_state(neighbor_coord)
                if neighbor_state and not neighbor_state.walkable:
                    count += 1

        return count

    def _safe_get_tile_state(self, coord: TileCoord):
        try:
            return self._engine.get_tile_state(coord)
        except (StopIteration, RuntimeError):
            return None

    def _create_join_brush_data(self):
        """Create brush data for mountain joins."""
        from workspace_core.interfaces import BrushData
        return BrushData(
            tile_id=self._brush_data.tile_id,  # Would be join variant
            brush_type="mountain_join",
            placement_mode="mountain",
            validation_flags=("auto-mountain",)
        )

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for mountain brush."""
        return f"Mountain Brush (Auto-Join) at ({coord.x}, {coord.y}, {coord.z})"
