"""Spawn + actor brushes — parity with source/spawn_monster_brush, spawn_npc_brush, monster_brush, npc_brush."""
from __future__ import annotations
from PySide6.QtGui import QIcon
from workspace_core.brushes.base_brush import BaseBrush
from workspace_core.interfaces import TileCoord


class _ActorBase(BaseBrush):
    @property
    def icon(self) -> QIcon:
        return QIcon()

    @property
    def supported_tiles(self) -> tuple[str, ...]:
        return ("ground",)


class MonsterBrush(_ActorBase):
    """Upstream: monster_brush.cpp."""

    @property
    def category(self) -> str:
        return "creatures"

    def update_cursor(self, coord: TileCoord) -> str:
        return f"Monster at ({coord.x}, {coord.y}, {coord.z})"


class NpcBrush(_ActorBase):
    """Upstream: npc_brush.cpp."""

    @property
    def category(self) -> str:
        return "npc"

    def update_cursor(self, coord: TileCoord) -> str:
        return f"NPC at ({coord.x}, {coord.y}, {coord.z})"


class SpawnMonsterBrush(_ActorBase):
    """Upstream: spawn_monster_brush.cpp."""

    @property
    def category(self) -> str:
        return "spawns"

    def update_cursor(self, coord: TileCoord) -> str:
        return f"Monster spawn at ({coord.x}, {coord.y}, {coord.z})"


class SpawnNpcBrush(_ActorBase):
    """Upstream: spawn_npc_brush.cpp."""

    @property
    def category(self) -> str:
        return "spawns"

    def update_cursor(self, coord: TileCoord) -> str:
        return f"NPC spawn at ({coord.x}, {coord.y}, {coord.z})"
