"""Eraser brush — parity with source/eraser_brush.cpp."""
from __future__ import annotations
from typing import Iterable
from PySide6.QtGui import QIcon
from workspace_core.brushes.base_brush import BaseBrush
from workspace_core.interfaces import TileCoord, CoreOperationResult


class EraserBrush(BaseBrush):
    """Removes top item / clears tile. Upstream: eraser_brush.cpp."""

    @property
    def icon(self) -> QIcon:
        return QIcon()

    @property
    def category(self) -> str:
        return "terrain"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground", "wall", "border")

    def update_cursor(self, coord: TileCoord) -> str:
        return f"Eraser at ({coord.x}, {coord.y}, {coord.z})"

    def erase(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        coords_list = list(coords)
        if not coords_list:
            return CoreOperationResult(False, "No coordinates provided")
        return self._engine.erase_tiles(coords_list)
