"""Real TileRenderer scenario tests backed by the synthetic protobuf/BMP pack."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from workspace_core.interfaces import TileCoord, TileStack, TileState
from workspace_core.rendering.render_context import RenderContext
from workspace_core.rendering.tile_renderer import TileRenderer


def _app():
    return QApplication.instance() or QApplication([])


def _renderer(asset_root):
    _app()
    return TileRenderer(asset_root)


def test_draw_commands_keep_ground_and_material_layer_order(synthetic_client_assets):
    renderer = _renderer(synthetic_client_assets)
    tile = TileStack(
        TileCoord(1, 1, 7),
        ground_id=100,
        items=({"id": 1755}, {"id": 200}),
    )
    commands = renderer.draw_commands(tile, RenderContext())

    assert commands
    assert commands[0].layer == "Ground"
    assert any(command.layer == "Bottom Item" for command in commands)
    assert renderer._item_draw_layer(1755) == "Bottom Item"
    assert renderer._item_draw_layer(99999) == "Stack Item"


def test_render_empty_unmodified_and_real_fixture_tiles(synthetic_client_assets):
    renderer = _renderer(synthetic_client_assets)
    empty = TileStack(TileCoord(0, 0, 7))
    assert renderer.render(empty).pixmap is None

    unmodified = TileState(
        coord=TileCoord(1, 1, 7), ground_sprite=None, item_count=0,
        walkable=True, ground_id=100, modified=False,
    )
    filtered = renderer.render(unmodified, RenderContext(show_only_modified=True))
    assert filtered.pixmap is None
    assert filtered.debug_info["filtered"] == "unmodified"

    rendered = renderer.render(TileStack(TileCoord(2, 2, 7), ground_id=100))
    assert rendered.pixmap is not None
    assert not rendered.pixmap.isNull()


def test_render_cache_hit_and_clear_cache(synthetic_client_assets):
    renderer = _renderer(synthetic_client_assets)
    tile = TileStack(TileCoord(3, 3, 7), ground_id=100)
    first = renderer.render(tile)
    second = renderer.render(tile)

    assert first.pixmap is not None
    assert second.pixmap is first.pixmap
    assert second.debug_info["cache_hit"] is True
    assert renderer.stats()["render_count"] >= 1
    renderer.invalidate_tile(3, 3, 7)
    renderer.clear_caches()
    assert renderer.pixmap_cache.stats()["pixmaps_cached"] == 0


def test_appearance_flags_light_and_spawn_fallback(synthetic_client_assets):
    renderer = _renderer(synthetic_client_assets)
    light_tile = TileStack(TileCoord(4, 4, 7), ground_id=2112)
    assert renderer._tile_lights(light_tile)
    assert renderer._tile_blocks_sight(light_tile) is False
    assert renderer._tile_lights(TileStack(TileCoord(4, 5, 7), ground_id=100)) == ()

    spawn_tile = TileStack(
        TileCoord(5, 5, 7),
        spawn={"kind": "npc", "radius": 2},
    )
    commands = renderer.draw_commands(spawn_tile, RenderContext())
    assert any(command.layer == "SpawnIndicator" for command in commands)
    icon = renderer._spawn_icon_for_tile(spawn_tile)
    assert icon is not None and not icon.isNull()


def test_creature_spawn_visibility_respects_context_flags(synthetic_client_assets):
    renderer = _renderer(synthetic_client_assets)
    context = RenderContext(show_monsters=False, show_npcs=True, show_npc_spawns=False)
    assert renderer._creature_visible({"kind": "npc"}, context)
    assert not renderer._creature_visible({"kind": "monster"}, context)
    assert not renderer._spawn_visible({"kind": "npc"}, context)
    assert renderer._spawn_visible({"kind": "monster"}, context)


def test_animated_fixture_exposes_palette_frames_and_diagnostics(synthetic_client_assets):
    renderer = _renderer(synthetic_client_assets)
    appearance = renderer.appearance_resolver.resolve(946)
    assert appearance is not None
    assert appearance.animation_frames >= 1
    frames = renderer.icon_frames_for_item(946)
    assert isinstance(frames, tuple)
    assert renderer.icon_frames_for_item(None) == ()
    assert renderer.icon_frames_for_item("not-an-id") == ()
    assert renderer.diagnostics() is not None
