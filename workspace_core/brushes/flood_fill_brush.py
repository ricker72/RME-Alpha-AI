"""
workspace_core/brushes/flood_fill_brush.py
===========================================
Flood fill brush for region filling in PMX-10.
"""

from collections import deque
from PySide6.QtGui import QIcon
from typing import Iterable, Set, Tuple, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class FloodFillBrush(BaseBrush):
    """Flood fill brush for filling contiguous regions."""

    def __init__(self, engine: Any, brush_data, fill_mode: str = "contiguous"):
        super().__init__(engine, brush_data)
        self._fill_mode = fill_mode  # "contiguous", "bounded", "tile_id", "terrain_type"

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "advanced"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground", "border", "wall", "decoration")

    def preview(self, start_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview flood fill operation."""
        # Get seed tile information
        seed_state = self._engine.get_tile_state(start_coord)
        if seed_state is None:
            return BrushPreview(False, (), "No tile at starting position")

        # Determine fill boundaries based on mode
        if self._fill_mode == "contiguous":
            fill_coords = self._find_contiguous_region(start_coord, seed_state)
        elif self._fill_mode == "bounded":
            fill_coords = self._find_bounded_region(start_coord)
        elif self._fill_mode == "tile_id" and seed_state.ground_id is not None:
            fill_coords = self._find_same_tile_region(start_coord, seed_state.ground_id)
        elif self._fill_mode == "terrain_type":
            fill_coords = self._find_same_terrain_region(start_coord, seed_state)
        else:
            fill_coords = [start_coord]

        return BrushPreview(
            valid=True,
            coords=tuple(fill_coords),
            message=f"Flood fill: {len(fill_coords)} tiles ({self._fill_mode})"
        )

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Paint using flood fill."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No starting coordinate provided")

        # Use the first coordinate as seed
        seed_coord = coords_list[0]

        # Get preview to determine fill region
        preview = self.preview(seed_coord)
        if not preview.valid:
            return CoreOperationResult(False, f"Flood fill preview failed: {preview.message}")

        # Validate the entire region
        validation = self.validate(preview.coords)
        if not validation.ok:
            return validation

        # Apply brush to entire region
        return super().paint(preview.coords)

    def _find_contiguous_region(self, start_coord: TileCoord, seed_state) -> list[TileCoord]:
        """Find contiguous region with same properties as seed."""
        visited: Set[Tuple[int, int, int]] = set()
        queue = deque([start_coord])
        result = []
        min_x, min_y, max_x, max_y = self._engine.get_map_bounds()

        # Get seed properties for comparison
        seed_ground_id = seed_state.ground_id
        seed_walkable = seed_state.walkable

        while queue:
            coord = queue.popleft()
            coord_key = (coord.x, coord.y, coord.z)

            if coord_key in visited:
                continue
            if not (min_x <= coord.x < max_x and min_y <= coord.y < max_y):
                continue

            visited.add(coord_key)
            current_state = self._engine.get_tile_state(coord)

            # Check if current tile matches seed properties
            if (current_state is not None and
                current_state.ground_id == seed_ground_id and
                current_state.walkable == seed_walkable):
                result.append(coord)

                # Add neighbors to queue
                for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                    neighbor_coord = TileCoord(coord.x + dx, coord.y + dy, coord.z)
                    neighbor_key = (neighbor_coord.x, neighbor_coord.y, neighbor_coord.z)
                    if (neighbor_key not in visited and
                            min_x <= neighbor_coord.x < max_x and
                            min_y <= neighbor_coord.y < max_y):
                        queue.append(neighbor_coord)

        return result

    def _find_bounded_region(self, start_coord: TileCoord) -> list[TileCoord]:
        """Find region bounded by non-walkable tiles."""
        visited: Set[Tuple[int, int, int]] = set()
        queue = deque([start_coord])
        result = []
        min_x, min_y, max_x, max_y = self._engine.get_map_bounds()

        while queue:
            coord = queue.popleft()
            coord_key = (coord.x, coord.y, coord.z)

            if coord_key in visited:
                continue
            if not (min_x <= coord.x < max_x and min_y <= coord.y < max_y):
                continue

            visited.add(coord_key)
            current_state = self._engine.get_tile_state(coord)

            # Add if walkable (boundary)
            if current_state is None or current_state.walkable:
                result.append(coord)

                # Add neighbors to queue
                for dx, dy in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
                    neighbor_coord = TileCoord(coord.x + dx, coord.y + dy, coord.z)
                    neighbor_key = (neighbor_coord.x, neighbor_coord.y, neighbor_coord.z)
                    if (neighbor_key not in visited and
                            min_x <= neighbor_coord.x < max_x and
                            min_y <= neighbor_coord.y < max_y):
                        queue.append(neighbor_coord)

        return result

    def _find_same_tile_region(self, start_coord: TileCoord, tile_id: int) -> list[TileCoord]:
        """Find all tiles with the same tile ID."""
        result = []
        min_x, min_y, max_x, max_y = self._engine.get_map_bounds()

        for x in range(min_x, max_x):
            for y in range(min_y, max_y):
                coord = TileCoord(x, y, start_coord.z)
                state = self._engine.get_tile_state(coord)
                if (state is not None and
                    state.ground_id == tile_id):
                    result.append(coord)

        return result

    def _find_same_terrain_region(self, start_coord: TileCoord, seed_state) -> list[TileCoord]:
        """Find tiles with same terrain type."""
        result = []
        min_x, min_y, max_x, max_y = self._engine.get_map_bounds()

        # Determine terrain type from seed (simplified)
        seed_terrain = "ground" if seed_state.walkable else "wall"

        for x in range(min_x, max_x):
            for y in range(min_y, max_y):
                coord = TileCoord(x, y, start_coord.z)
                state = self._engine.get_tile_state(coord)
                if state is not None:
                    current_terrain = "ground" if state.walkable else "wall"
                    if current_terrain == seed_terrain:
                        result.append(coord)

        return result

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for flood fill brush."""
        return f"Flood Fill ({self._fill_mode}) at ({coord.x}, {coord.y}, {coord.z})"
