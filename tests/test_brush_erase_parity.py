"""Eraser parity: the eraser removes what the active brush owns.

Upstream each RME brush implements undraw for its own family
(MonsterBrush removes monsters, spawn brushes remove spawns, wall/ground
erases refresh neighbor borders). Regression tests for the eraser leaving
creatures, spawns, zones and houses behind, and for stale borders after a
wall/ground erase.
"""
from __future__ import annotations

from types import SimpleNamespace

from workspace_core.editor.controller import EditorController as Controller
from workspace_core.interfaces import TileCoord, TileStack


def _full_stack() -> TileStack:
    return TileStack(
        coord=TileCoord(10, 10, 7),
        ground_id=4526,
        items=({"id": 1234},),
        creature={"name": "Rat", "kind": "monster"},
        spawn={"kind": "monster", "x": 10, "y": 10, "z": 7, "radius": 2, "spawntime": 60},
        house_id=3,
        zone="shop",
        flags=1,
    )


def test_monster_eraser_removes_only_monster():
    out = Controller._undraw_creature(_full_stack(), "monster")
    assert out.creature is None
    assert out.spawn is not None  # the spawn center survives a monster erase
    assert out.house_id == 3 and out.zone == "shop"


def test_monster_eraser_keeps_npc():
    from dataclasses import replace

    npc_stack = replace(_full_stack(), creature={"name": "Banker", "kind": "npc"})
    assert Controller._undraw_creature(npc_stack, "monster").creature is not None
    assert Controller._undraw_creature(npc_stack, "npc").creature is None


def test_spawn_eraser_removes_only_matching_spawn():
    out = Controller._undraw_spawn(_full_stack(), "spawn-monster")
    assert out.spawn is None
    assert out.creature is not None  # the placed monster survives a spawn erase
    npc_spawn = _full_stack().__class__(
        coord=TileCoord(10, 10, 7), ground_id=4526,
        spawn={"kind": "npc", "x": 10, "y": 10, "z": 7, "radius": 1, "spawntime": 30},
    )
    assert Controller._undraw_spawn(npc_spawn, "spawn-monster").spawn is not None
    assert Controller._undraw_spawn(npc_spawn, "spawn-npc").spawn is None


def test_entity_kind_defaults_to_monster():
    assert Controller._entity_kind(None) == "monster"
    assert Controller._entity_kind({}) == "monster"
    assert Controller._entity_kind({"kind": "NPC"}) == "npc"
    assert Controller._entity_kind("garbage") == "monster"


def test_flag_tools_require_ground_like_upstream():
    """Upstream FlagBrush::canDraw/draw require tile && hasGround()."""
    assert Controller.GROUND_REQUIRED_TOOLS == {"pz", "no-pvp", "logout", "pvp"}


def _refresh_gate(semantic_type, brush_type=None, automagic=True):
    from workspace_core.interfaces import BrushData

    self = SimpleNamespace(
        border_options=SimpleNamespace(automagic=automagic),
    )
    definition = SimpleNamespace(brush_type=brush_type) if brush_type else None
    brush = BrushData(brush_type=brush_type or semantic_type)
    return Controller._erase_needs_border_refresh(self, semantic_type, definition)


def test_erase_refreshes_borders_for_wall_family():
    assert _refresh_gate("wall", "wall") is True
    assert _refresh_gate("ground", "ground") is True
    assert _refresh_gate("optional-border", "optional-border") is True
    assert _refresh_gate("raw", "raw") is False
    assert _refresh_gate("monster", "creature") is False
    assert _refresh_gate("spawn-monster", "spawn") is False
    assert _refresh_gate("zone", "zone") is False
    assert _refresh_gate("house", "house") is False
    assert _refresh_gate("wall", "wall", automagic=False) is False
