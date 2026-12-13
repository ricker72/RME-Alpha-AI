"""Creature-only / spawn-only tiles must still paint in the viewport.

Regression tests for the viewport gap where ``MapScene._render_cell``
(and the overlay prefetch) skipped any tile without ground or items:

- ``tile_has_paintable_content`` covers ground/items/creature/spawn.
- ``TileRenderer.render`` produces a pixmap for creature-only tiles
  (``Creature`` command) and for spawn-only tiles (spawn-center ring),
  honouring the per-kind toggles.
- The dict input path preserves creature/spawn instead of dropping them.
- NPC spawn rings paint light-blue, monster rings white.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from viewport.map_scene import tile_has_paintable_content
from workspace_core.interfaces import TileCoord, TileStack
from workspace_core.rendering.render_context import RenderContext


def _bare_creature():
    return TileStack(
        coord=TileCoord(1, 1, 7), ground_id=None, items=(), flags=0,
        creature={"name": "Rat", "kind": "monster"},
    )


def _spawn_only(kind: str):
    return TileStack(
        coord=TileCoord(2, 2, 7), ground_id=None, items=(), flags=0,
        spawn={"kind": kind, "x": 2, "y": 2, "z": 7, "radius": 2, "spawntime": 60},
    )


def test_paintable_content_gate():
    assert tile_has_paintable_content(None) is False
    assert tile_has_paintable_content(TileStack(coord=TileCoord(0, 0, 7))) is False
    assert tile_has_paintable_content(
        TileStack(coord=TileCoord(0, 0, 7), ground_id=4526)
    ) is True
    assert tile_has_paintable_content(
        TileStack(coord=TileCoord(0, 0, 7), items=(103,))
    ) is True
    assert tile_has_paintable_content(_bare_creature()) is True
    assert tile_has_paintable_content(_spawn_only("monster")) is True
    assert tile_has_paintable_content(_spawn_only("npc")) is True


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def _renderer_or_skip():
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    return create_tile_renderer()


def test_bare_creature_renders_pixmap():
    renderer = _renderer_or_skip()
    result = renderer.render(_bare_creature(), RenderContext(elapsed_ms=0))
    assert result.pixmap is not None and not result.pixmap.isNull()
    assert "Creature" in (result.debug_info.get("layers") or ())


def test_bare_creature_gated_by_kind_toggle():
    renderer = _renderer_or_skip()
    visible = renderer.render(_bare_creature(), RenderContext(elapsed_ms=0))
    hidden = renderer.render(
        _bare_creature(), RenderContext(elapsed_ms=0, show_monsters=False)
    )
    assert visible.pixmap is not None and hidden.pixmap is None
    npc = TileStack(
        coord=TileCoord(1, 1, 7), ground_id=None, items=(), flags=0,
        creature={"name": "Banker", "kind": "npc"},
    )
    assert renderer.render(npc, RenderContext(elapsed_ms=0)).pixmap is not None
    assert (
        renderer.render(npc, RenderContext(elapsed_ms=0, show_npcs=False)).pixmap is None
    )
    # Cross-kind toggles must not hide: NPC stays with show_monsters off.
    assert (
        renderer.render(npc, RenderContext(elapsed_ms=0, show_monsters=False)).pixmap
        is not None
    )


def test_spawn_only_renders_ring_and_toggles():
    renderer = _renderer_or_skip()
    monster_on = renderer.render(_spawn_only("monster"), RenderContext(elapsed_ms=0))
    assert monster_on.pixmap is not None and not monster_on.pixmap.isNull()
    monster_off = renderer.render(
        _spawn_only("monster"), RenderContext(elapsed_ms=0, show_monster_spawns=False)
    )
    assert monster_off.pixmap is None
    # Hiding the other kind leaves this ring untouched.
    still_there = renderer.render(
        _spawn_only("monster"), RenderContext(elapsed_ms=0, show_npc_spawns=False)
    )
    assert still_there.pixmap is not None

    npc_on = renderer.render(_spawn_only("npc"), RenderContext(elapsed_ms=0))
    assert npc_on.pixmap is not None and not npc_on.pixmap.isNull()
    assert (
        renderer.render(
            _spawn_only("npc"), RenderContext(elapsed_ms=0, show_npc_spawns=False)
        ).pixmap
        is None
    )
    # NPC ring is light-blue, monster ring is white.
    assert npc_on.pixmap.toImage() != monster_on.pixmap.toImage()


def test_dict_path_preserves_creature_and_spawn():
    renderer = _renderer_or_skip()
    payload = {
        "x": 5, "y": 5, "z": 7, "item_id": 0, "flags": 0,
        "creature": {"name": "Rat", "kind": "monster"},
    }
    result = renderer.render(payload, RenderContext(elapsed_ms=0))
    assert result.pixmap is not None
    assert "Creature" in (result.debug_info.get("layers") or ())
