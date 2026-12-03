"""House-exit brush — parity with source/house_exit_brush.cpp/h."""
from __future__ import annotations
from PySide6.QtGui import QIcon
from workspace_core.brushes.base_brush import BaseBrush
from workspace_core.interfaces import TileCoord


class HouseExitBrush(BaseBrush):
    """Marks house exit tile. Upstream: house_exit_brush.cpp."""

    @property
    def icon(self) -> QIcon:
        return QIcon()

    @property
    def category(self) -> str:
        return "houses"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground",)

    def update_cursor(self, coord: TileCoord) -> str:
        return f"House exit at ({coord.x}, {coord.y}, {coord.z})"
