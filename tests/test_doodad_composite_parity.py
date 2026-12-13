"""DoodadBrush composite parity: thickness counts objects, never tiles.

RME turns ``thickness="1/500"`` into an object buffer count with a floor of
one (gui.cpp:1752-1753,1851-1875). The turtle material declares a single
``<composite chance="10">`` with seven pieces (doodads.xml:7857-7867), so a
click must emit all seven as one atomic group regardless of the small
thickness denominator. Treating the ratio as a per-tile probability made the
composite almost never appear in the viewport.
"""
from __future__ import annotations

from types import SimpleNamespace

from workspace_core.adapter import BaseWorkspaceEngine
from workspace_core.editor.doodad_brush_engine import DoodadBrushEngine
from workspace_core.editor.rme_material_loader import RmeMaterialLoader
from workspace_core.interfaces import TileCoord, TileStack

_TURTLES = frozenset({5755, 5756, 5757, 5758, 5759, 5760, 5761})


def _turtle_definition():
    catalog = RmeMaterialLoader().load()
    return next(
        brush for brush in catalog.brushes
        if brush.name == "turtle" and brush.brush_type == "doodad"
    )


def _engine() -> DoodadBrushEngine:
    rules = SimpleNamespace(family_for_material=lambda brush: None)
    return DoodadBrushEngine(SimpleNamespace(), material_rule_engine=rules)


def test_turtle_declares_the_certified_thickness_and_composite():
    definition = _turtle_definition()
    assert (definition.thickness_num, definition.thickness_den) == (1, 500)
    rule = _engine()._definition_for(definition).alternatives[0]
    assert any(
        {item.item_id for item in block.items} == _TURTLES
        for block in rule.composite_blocks
    )


def test_turtle_stroke_emits_the_whole_composite():
    definition = _turtle_definition()
    proposal = _engine().preview(definition, TileCoord(10, 10, 7), size=1)
    assert proposal.valid
    assert {candidate.item_id for candidate in proposal.candidates} == _TURTLES
    groups = {candidate.group for candidate in proposal.candidates}
    assert len(groups) == 1
    assert next(iter(groups))


def test_turtle_composite_commits_all_pieces_to_the_map():
    definition = _turtle_definition()
    proposal = _engine().preview(definition, TileCoord(10, 10, 7), size=1)
    adapter = BaseWorkspaceEngine.__new__(BaseWorkspaceEngine)
    adapter._tile_stacks = {}
    adapter._diagnostics = []
    adapter._mark_changed = lambda coord: None

    def _stack(x: int, y: int, z: int) -> TileStack:
        coord = TileCoord(x, y, z)
        return adapter._tile_stacks.get((x, y, z), TileStack(coord))

    adapter.get_tile_stack = _stack
    result = adapter.apply_doodad_brush(proposal)
    assert result.ok
    placed = {
        item["id"]
        for stack in adapter._tile_stacks.values()
        for item in stack.items
    }
    assert placed == _TURTLES
    assert len(adapter._tile_stacks) == len(_TURTLES)


def test_turtle_composite_is_stable_for_the_same_coord():
    definition = _turtle_definition()
    engine = _engine()
    first = engine.preview(definition, TileCoord(10, 10, 7), size=1)
    second = engine.preview(definition, TileCoord(10, 10, 7), size=1)
    assert [candidate.item_id for candidate in first.candidates] == [
        candidate.item_id for candidate in second.candidates
    ]
