"""GroundBrush chance parity: a chance=0 member is never painted.

RME accumulates ``chance`` and draws with ``random(1, total_chance)``
(ground_brush.cpp:167,186,190,549-556). The sea brush in the certified
material XML declares the 5755-5761 turtle pieces with chance=0
(grounds.xml:120-126), so they must never come out of a ground stroke or of
Randomize Selection (editor.cpp:870-892).
"""
from __future__ import annotations

from types import SimpleNamespace

from workspace_core.editor.controller import EditorController
from workspace_core.editor.rme_material_loader import RmeMaterialLoader
from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack

_TURTLES = frozenset({5755, 5756, 5757, 5758, 5759, 5760, 5761})


def _sea_definition():
    catalog = RmeMaterialLoader().load()
    definition = next(
        brush for brush in catalog.brushes
        if brush.name == "sea" and brush.brush_type == "ground"
    )
    return definition


def test_sea_zero_chance_members_are_not_candidates():
    candidates = EditorController._ground_candidates(_sea_definition())
    item_ids = {item_id for item_id, _weight in candidates}
    assert 4597 in item_ids
    assert not item_ids.intersection(_TURTLES)
    assert all(weight > 0 for _item_id, weight in candidates)


def test_sea_stroke_never_selects_a_turtle():
    definition = _sea_definition()
    for y in range(24):
        for x in range(24):
            chosen = EditorController._ground_variant_for(
                definition, TileCoord(x, y, 7)
            )
            assert chosen is not None
            assert chosen not in _TURTLES

    # The chance=0 ids remain catalog members for ownership/borders, but never
    # enter the deterministic ground variant pool.
    assert _TURTLES.issubset(set(definition.ground_ids))


def test_randomize_selection_never_emits_a_turtle():
    definition = _sea_definition()
    coord = TileCoord(5, 5, 7)
    stack = TileStack(coord, ground_id=4597)
    painted: list[int | None] = []

    def _replace(replacement):
        painted.append(replacement.ground_id)
        return CoreOperationResult(True, "")

    map_stub = SimpleNamespace(
        get_tile_stack=lambda x, y, z: stack,
        capture_edit_snapshot=lambda coords: CoreOperationResult(True, "", "checkpoint"),
        replace_tile_stack=_replace,
        commit_edit_transaction=lambda payload, label: CoreOperationResult(True, ""),
    )
    controller = EditorController.__new__(EditorController)
    controller.services = SimpleNamespace(map=map_stub)
    controller.brush_database = SimpleNamespace(
        ground_brush_for_item_id=lambda item_id: definition
    )
    controller.command_manager = SimpleNamespace(
        record_external_commit=lambda result: result
    )

    result = controller.randomize_grounds([coord])
    assert result.ok
    assert painted and painted[0] not in _TURTLES
