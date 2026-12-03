"""
workspace_core/brushes/replace_brush.py
======================================
Replace brush for tile replacement in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult, BrushData

class ReplaceBrush(BaseBrush):
    """Replace brush for replacing one tile type with another."""

    def __init__(self, engine: Any, brush_data: BrushData, target_brush_data: BrushData):
        super().__init__(engine, brush_data)
        self._target_brush_data = target_brush_data
        self._replace_mode = "selected"  # "selected", "visible", "whole_map", "current_selection"

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "editing"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground", "border", "wall", "decoration")

    def set_replace_mode(self, mode: str) -> None:
        """Set the replace mode."""
        if mode in ["selected", "visible", "whole_map", "current_selection"]:
            self._replace_mode = mode

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview replace operation."""
        if self._replace_mode == "selected":
            # Use brush size to determine selection area
            coords = self._generate_selected_area(center_coord, brush_size)
        elif self._replace_mode == "visible":
            # Get visible bounds from engine
            min_x, min_y, max_x, max_y = self._engine.get_visible_bounds()
            coords = []
            for x in range(min_x, max_x):
                for y in range(min_y, max_y):
                    coords.append(TileCoord(x, y, center_coord.z))
        elif self._replace_mode == "whole_map":
            # Get entire map bounds
            min_x, min_y, max_x, max_y = self._engine.get_map_bounds()
            coords = []
            for x in range(min_x, max_x):
                for y in range(min_y, max_y):
                    coords.append(TileCoord(x, y, center_coord.z))
        else:  # current_selection
            coords = [center_coord]

        # Filter to only tiles matching target. For selected previews, keep the
        # intended candidate area visible even when no current tile matches.
        target_coords = self._find_matching_tiles(coords)
        preview_coords = coords if not target_coords else target_coords

        return BrushPreview(
            valid=True,
            coords=tuple(preview_coords),
            message=f"Replace {self._replace_mode}: {len(target_coords)} tiles match target, {len(coords) - len(target_coords)} skipped"
        )

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Replace tiles matching target with new brush."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # Get preview to determine which tiles will be replaced
        preview = self.preview(coords_list[0], 1)  # Use first coord for preview
        if not preview.valid or not preview.coords:
            return CoreOperationResult(False, f"No matching tiles found for replacement")

        # Validate the replacement
        validation = self.validate(preview.coords)
        if not validation.ok:
            return validation

        # Perform the replacement
        return super().paint(preview.coords)

    def _find_matching_tiles(self, coords: list[TileCoord]) -> list[TileCoord]:
        """Find tiles that match the target brush data."""
        matching_coords = []

        for coord in coords:
            tile_state = self._engine.get_tile_state(coord)
            if tile_state is None:
                continue

            # Check if tile matches target criteria
            if (self._target_brush_data.tile_id is not None and
                tile_state.ground_id == self._target_brush_data.tile_id):
                matching_coords.append(coord)
            elif (self._target_brush_data.brush_type and
                  self._matches_brush_type(tile_state, self._target_brush_data.brush_type)):
                matching_coords.append(coord)

        return matching_coords

    def _generate_selected_area(self, center_coord: TileCoord, brush_size: int) -> list[TileCoord]:
        size = max(1, brush_size)
        return [
            TileCoord(center_coord.x + dx, center_coord.y + dy, center_coord.z)
            for dy in range(size)
            for dx in range(size)
        ]

    def _matches_brush_type(self, tile_state, brush_type: str) -> bool:
        """Check if tile state matches brush type."""
        # Simplified matching logic
        if brush_type.startswith("ground") and tile_state.walkable:
            return True
        elif brush_type.startswith("wall") and not tile_state.walkable:
            return True
        elif brush_type.startswith("water") and tile_state.ground_id in [2001, 2002]:  # Example water IDs
            return True
        return False

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for replace brush."""
        return f"Replace Brush ({self._replace_mode}): {self._target_brush_data.brush_type} -> {self._brush_data.brush_type} at ({coord.x}, {coord.y}, {coord.z})"
