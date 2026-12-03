from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from workspace_core.editor.brush_pattern_engine import BrushPatternEngine
from workspace_core.interfaces import BrushData, TileCoord


@dataclass(frozen=True)
class BrushPreviewState:
    cursor_tile: TileCoord | None = None
    footprint: tuple[TileCoord, ...] = ()
    valid: bool = False
    visible: bool = False
    color: str = "#ffcc00"
    message: str = "No preview"


class BrushPreviewController:
    """Computes brush preview state without mutating map data."""

    VALID_COLOR = "#ffcc00"
    INVALID_COLOR = "#ff4d4d"

    def __init__(self, services: Any) -> None:
        self._services = services
        self.state = BrushPreviewState()
        self.updates = 0
        self.diagnostics: list[str] = []
        self._pattern_engine = BrushPatternEngine()

    def update_preview(self, cursor: TileCoord, brush: BrushData | None) -> BrushPreviewState:
        self.updates += 1
        if brush is None or brush.tile_id is None:
            self.state = BrushPreviewState(
                cursor_tile=cursor,
                visible=False,
                valid=False,
                color=self.INVALID_COLOR,
                message="Preview unavailable: no active brush",
            )
            self.diagnostics.append("preview rejected: no active brush")
            return self.state

        placement = self._pattern_engine.footprint(cursor, brush.size, brush.placement_mode)
        footprint = placement.ordered_coords
        validation = self._validate(footprint, brush)
        self.state = BrushPreviewState(
            cursor_tile=cursor,
            footprint=footprint,
            valid=validation.ok,
            visible=True,
            color=self.VALID_COLOR if validation.ok else self.INVALID_COLOR,
            message=validation.message,
        )
        self.diagnostics.append(
            f"preview updated: x={cursor.x} y={cursor.y} z={cursor.z} "
            f"tiles={len(footprint)} valid={validation.ok} {'; '.join(placement.diagnostics)}"
        )
        return self.state

    def clear(self) -> BrushPreviewState:
        self.state = BrushPreviewState()
        self.diagnostics.append("preview cleared")
        return self.state

    def _validate(self, coords: tuple[TileCoord, ...], brush: BrushData):
        for coord in coords:
            result = self._services.validator.validate_tile_placement(
                coord.x, coord.y, coord.z, brush
            )
            if not result.ok:
                return result
        return self._services.validator.validate_selection(coords)
