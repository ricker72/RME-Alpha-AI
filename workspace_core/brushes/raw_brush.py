"""Raw brush — parity with source/raw_brush.cpp/h (direct item id placement)."""
from __future__ import annotations
from PySide6.QtGui import QIcon
from workspace_core.brushes.base_brush import BaseBrush
from workspace_core.interfaces import TileCoord


class RawBrush(BaseBrush):
    """Places a raw server id without auto-border. Upstream: raw_brush.cpp."""

    @property
    def icon(self) -> QIcon:
        return QIcon()

    @property
    def category(self) -> str:
        return "raw"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground",)

    def update_cursor(self, coord: TileCoord) -> str:
        return f"Raw #{self._brush_data.brush_type} at ({coord.x}, {coord.y}, {coord.z})"
