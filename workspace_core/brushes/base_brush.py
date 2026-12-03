"""
workspace_core/brushes/base_brush.py
====================================
Base brush interface and implementation for PMX-10.
"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Optional, Iterable, Any
from dataclasses import dataclass
from PySide6.QtGui import QIcon

from workspace_core.editor.brush_pattern_engine import BrushPatternEngine
from workspace_core.interfaces import (
    BrushData, TileCoord, SpriteEntry, CoreOperationResult
)

@dataclass(frozen=True)
class BrushPreview:
    """Preview data for brush operations."""
    valid: bool
    coords: tuple[TileCoord, ...]
    message: str = ""
    sprite: Optional[SpriteEntry] = None

class IBrush(ABC):
    """Interface for all brush types in the PMX-10 editor."""

    @property
    @abstractmethod
    def icon(self) -> QIcon:
        """Get the brush icon for UI representation."""
        pass

    @property
    @abstractmethod
    def category(self) -> str:
        """Get the brush category for grouping."""
        pass

    @property
    @abstractmethod
    def supported_tiles(self) -> tuple[str, ...]:
        """Get supported tile types for this brush."""
        pass

    @abstractmethod
    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Preview the brush operation before applying."""
        pass

    @abstractmethod
    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate if the brush operation is valid for the given coordinates."""
        pass

    @abstractmethod
    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Paint using the brush at the specified coordinates."""
        pass

    @abstractmethod
    def erase(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Erase using the brush at the specified coordinates."""
        pass

    @abstractmethod
    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor display based on current position."""
        pass

class BaseBrush(IBrush):
    """Base implementation for brushes with common functionality."""

    def __init__(self, engine: Any, brush_data: BrushData):
        self._engine = engine
        self._brush_data = brush_data

    @property
    def icon(self) -> QIcon:
        return QIcon()  # Base implementation, override in subclasses

    @property
    def category(self) -> str:
        return "basic"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground", "border", "wall")

    def preview(self, center_coord: TileCoord, brush_size: int = 1) -> BrushPreview:
        """Generate preview for brush operation."""
        # Generate affected coordinates based on brush size and shape
        coords = self._generate_affected_coords(center_coord, brush_size)

        # Validate each coordinate
        valid_coords = []
        invalid_coords = []

        for coord in coords:
            validation = self.validate([coord])
            if validation.ok:
                valid_coords.append(coord)
            else:
                invalid_coords.append(coord)

        is_valid = len(invalid_coords) == 0
        if invalid_coords:
            messages = []
            for coord in invalid_coords:
                validation = self.validate([coord])
                if validation.message:
                    messages.append(validation.message)
            detail = "; ".join(dict.fromkeys(messages))
            summary = f"{len(valid_coords)} valid, {len(invalid_coords)} invalid"
            message = f"{summary}: {detail}" if detail else summary
        else:
            message = "All valid"

        return BrushPreview(
            valid=is_valid,
            coords=tuple(coords),
            message=message
        )

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Validate brush operation using engine validation."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # Use engine's validation system
        validation_result = self._engine.validate_selection(coords_list)
        if not validation_result.ok:
            return validation_result

        # Additional brush-specific validation
        custom_result = self._custom_validation(coords_list)
        if custom_result.ok and custom_result.message == "Brush validation passed":
            return validation_result
        return custom_result

    def paint(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Paint using the brush."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # Validate first
        validation = self.validate(coords_list)
        if not validation.ok:
            return validation

        # Apply the brush operation
        return self._engine.paint_brush(coords_list, self._brush_data)

    def erase(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Erase using the brush."""
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")

        # Validate first
        validation = self.validate(coords_list)
        if not validation.ok:
            return validation

        # Erase the tiles
        return self._engine.erase_tiles(coords_list)

    def update_cursor(self, coord: TileCoord) -> str:
        """Update cursor display."""
        return f"Brush: {self._brush_data.brush_type} at ({coord.x}, {coord.y}, {coord.z})"

    def _generate_affected_coords(self, center_coord: TileCoord, brush_size: int) -> list[TileCoord]:
        """Generate coordinates affected by brush based on size and shape."""
        placement = BrushPatternEngine().footprint(center_coord, brush_size, self._brush_data.placement_mode)
        return list(placement.ordered_coords)

    def _custom_validation(self, coords: list[TileCoord]) -> CoreOperationResult:
        """Override for brush-specific validation logic."""
        return CoreOperationResult(True, "Brush validation passed")
