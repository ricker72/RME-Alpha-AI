"""
workspace_core/brushes/random_brush.py
======================================
Random brush with weighted placement for PMX-10.
"""

import random
from PySide6.QtGui import QIcon
from typing import Iterable, Dict, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult, BrushData

class RandomBrush(BaseBrush):
    """Random brush with weighted tile placement."""

    def __init__(self, engine: Any, brush_data: BrushData, weights: Dict[Any, float]):
        super().__init__(engine, brush_data)
        self._weight_map = dict(weights)
        self._tiles = list(weights.keys())
        self._weights = [weights[tile] for tile in self._tiles]
        self._probabilities = list(self._weights)

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "advanced"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground", "decoration")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview random brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        # Show distribution info in preview
        total_weight = sum(self._weight_map.values())
        distribution = ", ".join(f"{tile}: {self._weight_map[tile]/total_weight:.1%}"
                              for tile in self._weight_map)

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=f"Random distribution: {distribution}"
        )

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Paint with random brush using weighted selection."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # Validate all coordinates first
        validation = self.validate(coords_list)
        if not validation.ok:
            return validation

        # Apply random tiles to each coordinate
        results = []
        for coord in coords_list:
            # Select random tile based on weights
            selected_tile = random.choices(self._tiles, weights=self._probabilities, k=1)[0]

            # Create brush data for selected tile
            if isinstance(selected_tile, int):
                tile_brush_data = BrushData(
                    tile_id=selected_tile,
                    brush_type=self._brush_data.brush_type,
                    placement_mode=self._brush_data.placement_mode,
                    validation_flags=self._brush_data.validation_flags
                )
            else:
                # For sprite entries or other types
                tile_brush_data = BrushData(
                    tile_id=getattr(selected_tile, 'id', None),
                    sprite_ref=getattr(selected_tile, 'sprite_ref', None),
                    brush_type=self._brush_data.brush_type,
                    placement_mode=self._brush_data.placement_mode,
                    validation_flags=self._brush_data.validation_flags
                )

            # Paint individual tile
            result = self._engine.paint_brush([coord], tile_brush_data)
            results.append(result)

        # Check if all operations succeeded
        if all(result.ok for result in results):
            return CoreOperationResult(True, f"Painted {len(coords_list)} random tiles")
        else:
            failed = [i for i, result in enumerate(results) if not result.ok]
            return CoreOperationResult(False, f"Random brush failed on {len(failed)} tiles")

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for random brush."""
        total_weight = sum(self._weight_map.values())
        distribution = ", ".join(f"{self._weight_map[tile]/total_weight:.1%}"
                              for tile in list(self._weight_map)[:3])
        return f"Random Brush ({distribution}...) at ({coord.x}, {coord.y}, {coord.z})"
