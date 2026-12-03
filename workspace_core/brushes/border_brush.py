"""
workspace_core/brushes/border_brush.py
======================================
Border brush with auto-border generation for PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class BorderBrush(BaseBrush):
    """Border brush with automatic border generation."""

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "terrain"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("border", "ground")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview border brush with auto-border generation."""
        # Generate main ground coordinates
        ground_coords = self._generate_affected_coords(center_coord, brush_size)

        # Generate border coordinates based on neighbors
        border_coords = self._generate_auto_borders(ground_coords)

        # Combine all coordinates for preview
        all_coords = ground_coords + border_coords

        return BrushPreview(
            valid=True,
            coords=tuple(all_coords),
            message=f"Ground: {len(ground_coords)}, Borders: {len(border_coords)}"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate border brush operation."""
        # Border brush requires walkable ground tiles
        for coord in coords:
            tile_state = self._safe_get_tile_state(coord)
            if tile_state and not tile_state.walkable:
                return CoreOperationResult(False, f"Cannot place border on non-walkable tile at ({coord.x}, {coord.y}, {coord.z})")

        return super().validate(coords)

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Paint with border brush including auto-border generation."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # First paint the main ground tiles
        ground_result = super().paint(coords_list)
        if not ground_result.ok:
            return ground_result

        # Then generate and paint borders automatically
        border_coords = self._generate_auto_borders(coords_list)

        if border_coords:
            # Use a border-specific brush data
            border_brush_data = self._create_border_brush_data()
            border_result = self._engine.paint_brush(border_coords, border_brush_data)
            if not border_result.ok:
                return border_result

        return CoreOperationResult(True, f"Painted ground and {len(border_coords)} auto borders")

    def _generate_auto_borders(self, ground_coords: list[TileCoord]) -> list[TileCoord]:
        """Generate border coordinates based on ground tile neighbors."""
        border_coords = []
        processed = set((coord.x, coord.y) for coord in ground_coords)

        for coord in ground_coords:
            # Check all 8 neighbors
            for dx in [-1, 0, 1]:
                for dy in [-1, 0, 1]:
                    if dx == 0 and dy == 0:
                        continue  # Skip self

                    neighbor_x, neighbor_y = coord.x + dx, coord.y + dy
                    neighbor_coord = TileCoord(neighbor_x, neighbor_y, coord.z)

                    # Only add border if neighbor is not in ground area and is empty/walkable
                    if (neighbor_x, neighbor_y) not in processed:
                        neighbor_state = self._safe_get_tile_state(neighbor_coord)
                        if neighbor_state is None or neighbor_state.walkable:
                            border_coords.append(neighbor_coord)
                            processed.add((neighbor_x, neighbor_y))

        return border_coords

    def _safe_get_tile_state(self, coord: TileCoord):
        try:
            return self._engine.get_tile_state(coord)
        except (StopIteration, RuntimeError):
            return None

    def _create_border_brush_data(self):
        """Create brush data for border tiles."""
        # This would use border-specific tile IDs in a real implementation
        from workspace_core.interfaces import BrushData
        return BrushData(
            tile_id=self._brush_data.tile_id,  # Would be border variant
            brush_type="border",
            placement_mode="border",
            validation_flags=("auto-border",)
        )

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for border brush."""
        return f"Border Brush (Auto) at ({coord.x}, {coord.y}, {coord.z})"
