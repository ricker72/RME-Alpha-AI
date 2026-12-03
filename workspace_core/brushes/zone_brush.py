"""Zone brush genérico — parity con source/zone_brush.cpp/h.

Upstream ZoneBrush cubre protection/PVP/zones lógicas. Local ya tenía
ProtectionZoneBrush y NoPVPBrush; este genérico los unifica por zone_type
sin inventar flags: el flag real lo aplica el Core certificado.
"""
from __future__ import annotations
from PySide6.QtGui import QIcon
from workspace_core.brushes.base_brush import BaseBrush
from workspace_core.interfaces import TileCoord

VALID_ZONE_TYPES = ("protection", "no_pvp", "pvp", "logic", "nondark")


class ZoneBrush(BaseBrush):
    def __init__(self, engine, brush_data, zone_type: str = "protection") -> None:
        super().__init__(engine, brush_data)
        if zone_type not in VALID_ZONE_TYPES:
            raise ValueError(f"zone_type must be one of {VALID_ZONE_TYPES}")
        self._zone_type = zone_type

    @property
    def icon(self) -> QIcon:
        return QIcon()

    @property
    def category(self) -> str:
        return "zones"

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground",)

    @property
    def zone_type(self) -> str:
        return self._zone_type

    def update_cursor(self, coord: TileCoord) -> str:
        return f"Zone[{self._zone_type}] at ({coord.x}, {coord.y}, {coord.z})"
