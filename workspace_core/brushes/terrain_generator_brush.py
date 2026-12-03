"""
workspace_core/brushes/terrain_generator_brush.py
=================================================
Terrain generator brush for procedural terrain in PMX-10.
"""

from PySide6.QtGui import QIcon
from typing import Iterable, Any
from workspace_core.brushes.base_brush import BaseBrush, BrushPreview
from workspace_core.interfaces import TileCoord, CoreOperationResult

class TerrainGeneratorBrush(BaseBrush):
    """Terrain generator brush for procedural terrain generation."""

    def __init__(self, engine: Any, brush_data, generator_type: str = "hills"):
        super().__init__(engine, brush_data)
        self._generator_type = generator_type
        self._intensity = 1.0
        self._seed = 42

    @property
    def icon(self) -> QIcon:
        return QIcon()  # TODO: Add actual icon

    @property
    def category(self) -> str:
        return "procedural"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground", "mountain", "water")

    def set_generator_type(self, generator_type: str) -> None:
        """Set the terrain generator type."""
        if generator_type in ["hills", "lakes", "rivers", "beaches", "forests"]:
            self._generator_type = generator_type

    def set_intensity(self, intensity: float) -> None:
        """Set the generation intensity."""
        self._intensity = max(0.1, min(2.0, intensity))

    def set_seed(self, seed: int) -> None:
        """Set the random seed."""
        self._seed = seed

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview terrain generation operation."""
        # Generate affected area based on brush size
        coords = self._generate_affected_coords(center_coord, brush_size)

        return BrushPreview(
            valid=True,
            coords=tuple(coords),
            message=f"Terrain Generator ({self._generator_type}): {len(coords)} tiles, intensity {self._intensity}"
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate terrain generation operation."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No generation area provided")

        # Check if area is within map bounds
        min_x, min_y, max_x, max_y = self._engine.get_map_bounds()
        for coord in coords_list:
            if not (min_x <= coord.x < max_x and min_y <= coord.y < max_y):
                return CoreOperationResult(False, f"Generation area out of bounds at ({coord.x}, {coord.y})")

        return CoreOperationResult(True, "Terrain generation area valid")

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Generate procedural terrain."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No generation area provided")

        # Validate first
        validation = self.validate(coords_list)
        if not validation.ok:
            return validation

        # Call the certified World Engine through the adapter for generation
        # This ensures we never bypass validators and maintain deterministic architecture
        if self._generator_type == "hills":
            prompt = f"generate hills with intensity {self._intensity} in area {len(coords_list)} tiles"
        elif self._generator_type == "lakes":
            prompt = f"generate lakes with intensity {self._intensity} in area {len(coords_list)} tiles"
        elif self._generator_type == "rivers":
            prompt = f"generate rivers with intensity {self._intensity} in area {len(coords_list)} tiles"
        elif self._generator_type == "beaches":
            prompt = f"generate beaches with intensity {self._intensity} in area {len(coords_list)} tiles"
        else:  # forests
            prompt = f"generate forests with intensity {self._intensity} in area {len(coords_list)} tiles"

        # Use the engine's generate_region method which goes through the certified adapter
        result = self._engine.generate_region(prompt)

        if result.ok:
            return CoreOperationResult(True, f"Generated {self._generator_type} terrain: {result.message}")
        else:
            return CoreOperationResult(False, f"Terrain generation failed: {result.message}")

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor for terrain generator brush."""
        return f"Terrain Generator ({self._generator_type}, intensity {self._intensity}) at ({coord.x}, {coord.y}, {coord.z})"