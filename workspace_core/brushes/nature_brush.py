"""
workspace_core/brushes/nature_brush.py
======================================
Nature brush for random nature placement in PMX-10.
"""

import random
from PySide6.QtGui import QIcon
from typing import Iterable, Dict, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class NatureBrush(BaseBrush):
    """Nature brush for random placement of grass, flowers, bushes, etc."""

    def __init__(self, engine: Any, brush_data, nature_types: Dict[str, float], density: float = 0.3):
        super().__init__(engine, brush_data)
        self._nature_types = nature_types
        self._density = max(0.0, min(1.0, density))  # 0.0 to 1.0
        self._types = list(nature_types.keys())
        self._weights = [nature_types[t] for t in self._types]

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "decoration"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground", "decoration")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview nature brush operation."""
        coords = self._generate_affected_coords(center_coord, brush_size)

        # Calculate expected placement count based on density
        expected_count = int(len(coords) * self._density)
        distribution = ", ".join(f"{t}: {self._nature_types[t]:.0%}" for t in list(self._nature_types)[:3])

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=f"Nature brush: ~{expected_count} items ({distribution}...)"
        )

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Paint with nature brush using random placement."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # Validate all coordinates first
        validation = self.validate(coords_list)
        if not validation.ok:
            return validation

        # Apply nature items based on density
        placed_count = 0
        results = []

        for coord in coords_list:
            # Randomly decide if we place something here based on density
            if random.random() <= self._density:
                # Select random nature type
                nature_type = random.choices(self._types, weights=self._weights, k=1)[0]

                # Create brush data for selected nature type
                nature_brush_data = self._create_nature_brush_data(nature_type)

                # Paint the nature item
                result = self._engine.paint_brush([coord], nature_brush_data)
                results.append(result)
                if result.ok:
                    placed_count += 1

        # Check overall success
        if results and all(result.ok for result in results):
            return CoreOperationResult(True, f"Placed {placed_count} nature items")
        elif placed_count > 0:
            return CoreOperationResult(True, f"Placed {placed_count} nature items with some failures")
        else:
            return CoreOperationResult(False, "Failed to place any nature items")

    def _create_nature_brush_data(self, nature_type: str):
        """Create brush data for specific nature type."""
        from workspace_core.interfaces import BrushData

        # Map nature type to appropriate tile IDs
        nature_mapping = {
            "grass": 1001,
            "flowers": 1002,
            "bushes": 1003,
            "stones": 1004,
            "plants": 1005,
            "mushrooms": 1006
        }

        tile_id = nature_mapping.get(nature_type, 1001)  # Default to grass

        return BrushData(
            tile_id=tile_id,
            brush_type=f"nature_{nature_type}",
            placement_mode="decoration",
            validation_flags=("nature", "random")
        )

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for nature brush."""
        distribution = ", ".join(f"{self._nature_types[t]:.0%}" for t in list(self._nature_types)[:2])
        return f"Nature Brush ({self._density*100:.0%} density, {distribution}...) at ({coord.x}, {coord.y}, {coord.z})"