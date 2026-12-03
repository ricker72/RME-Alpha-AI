"""Offscreen tests for MapScene edit paths, overlays and render options."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from viewport.map_scene import MapScene, _solid_rect_bounds, tile_has_paintable_content
from widgets.brush_state import BrushState
from workspace_core.adapter import AssetProvider, BaseWorkspaceEngine
from workspace_core.interfaces import BrushData, SpriteEntry, TileCoord, TileStack
from workspace_core.services import WorkspaceServices


def _app():
    return QApplication.instance() or QApplication([])


def _scene(monkeypatch, asset_root, *, services=True):
    _app()
    from workspace_core.editor.viewport_observer import ViewportObserverService

    monkeypatch.setattr(ViewportObserverService, "warmup_async", lambda self: None)
    engine = BaseWorkspaceEngine(AssetProvider(asset_root))
    engine.get_item_type_catalog = lambda: None
    workspace = WorkspaceServices(engine) if services else None
    brush = BrushState()
    calls = {"render": 0, "light": 0}

    # MapScene schedules an initial render via QTimer.singleShot from its
    # constructor. Replace the class method before construction so the queued
    # callback also takes the deterministic test path and cannot start an
    # OTBM ChunkExtractor for this Null engine.
    def _render_stub(_scene, bounds=None):
        calls["render"] += 1

    monkeypatch.setattr(MapScene, "render_visible_chunks", _render_stub)
    monkeypatch.setattr(MapScene, "_ensure_chunk_extractor", lambda self: None)
    scene = MapScene(engine, brush, services=workspace)
    scene.refresh_light_overlay = lambda *args, **kwargs: calls.__setitem__("light", calls["light"] + 1)
    scene._update_client_box = lambda: None
    return engine, workspace, brush, scene, calls


def test_scene_default_state_and_paintable_content(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    try:
        assert scene.current_floor == 7
        assert scene.active_tool() == "brush"
        assert scene.render_option("show_ground") is False
        assert tile_has_paintable_content(TileStack(TileCoord(1, 1, 7), ground_id=100))
        assert not tile_has_paintable_content(TileStack(TileCoord(1, 1, 7)))
    finally:
        scene.shutdown()


def test_solid_rect_bounds_detects_contiguous_and_sparse_regions():
    coords = tuple(TileCoord(x, y, 7) for y in range(2) for x in range(3))
    assert _solid_rect_bounds(coords) == (0, 0, 2, 1)
    assert _solid_rect_bounds((TileCoord(1, 1, 7), TileCoord(3, 3, 7))) is None
    assert _solid_rect_bounds(()) is None


def test_render_option_validation_instant_and_full_refresh(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    try:
        scene.set_render_option("show_shade", False)
        assert scene.render_option("show_shade") is False
        assert calls["render"] == 0
        scene.set_render_option("show_items", False)
        assert scene.render_option("show_items") is False
        assert calls["render"] == 1
        assert calls["light"] == 1
        import pytest
        with pytest.raises(ValueError):
            scene.set_render_option("no-such-option", True)
    finally:
        scene.shutdown()


def test_light_controls_clamp_and_only_refresh_on_change(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    try:
        scene.set_light_percent(75)
        assert scene.light_percent() == 75
        assert calls["light"] == 1
        scene.set_light_percent(180)
        assert scene.light_percent() == 100
        assert calls["light"] == 2
        scene.set_light_percent(0)
        assert scene.light_percent() == 0
        assert calls["light"] == 3
        scene.set_shadow_percent(-5)
        assert scene.shadow_percent() == 0
        scene.set_light_respect_collisions(False)
        assert scene.light_respect_collisions() is False
    finally:
        scene.shutdown()


def test_selection_spawn_move_and_delete_overlays_are_managed(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    try:
        coords = (TileCoord(1, 1, 7), TileCoord(2, 1, 7))
        scene.set_selection_overlay(coords)
        assert len(scene._selection_overlay_items) == 1
        scene.clear_selection_overlay()
        assert scene.selection_overlay_count == 0

        scene.set_spawn_preview(({"coord": (3, 3, 7), "radius": 2},))
        assert len(scene._spawn_preview_items) == 1
        spawn_item = scene._spawn_preview_items[0]
        assert spawn_item.scene() is scene
        assert spawn_item.rect().width() == 5 * 32

        scene.set_move_preview_overlay(coords, valid=False)
        assert scene.move_preview_count == 2
        scene.clear_move_preview_overlay()
        scene.set_delete_preview_overlay(coords, valid=True)
        assert scene.delete_preview_count == 2
        scene.clear_delete_preview_overlay()
        assert scene.delete_preview_count == 0
    finally:
        scene.shutdown()


def test_selection_visual_mode_and_floor_changes_update_state(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    try:
        scene.set_selection_visual_mode("export")
        assert scene._selection_visual_mode == "export"
        scene.set_shift_selection_export(False)
        assert scene._selection_visual_mode == "normal"
        import pytest
        with pytest.raises(ValueError):
            scene.set_selection_visual_mode("invalid")

        scene.set_floor(99)
        assert scene.current_floor == 15
        assert engine.get_current_floor() == 15
        assert calls["render"] >= 1
        assert calls["light"] >= 1
    finally:
        scene.shutdown()


def test_brush_preview_and_animation_speed_controls(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    try:
        coords = (TileCoord(8, 8, 7), TileCoord(9, 8, 7))
        scene.set_brush_preview(coords)
        assert scene.brush_preview_count == 2
        scene.set_brush_preview_enabled(False)
        assert scene.brush_preview_count == 0
        assert scene.brush_preview_enabled is False

        assert scene.set_animation_speed(50) == 8.0
        assert scene.set_animation_speed(0) == 0.25
        before = scene.animation_preview_enabled
        scene.set_animation_preview_enabled(not before)
        assert scene.animation_preview_enabled is not before
    finally:
        scene.shutdown()


def test_scene_paint_stroke_is_atomic_and_undoable(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    coord = TileCoord(15, 15, 7)
    try:
        brush.set_sprite(SpriteEntry("100", "Grass", "fixture-ground"))
        brush.set_brush_type("ground")
        assert scene.begin_paint_stroke() is True
        assert scene.paint_at(coord.x, coord.y) is True
        assert engine.get_tile_stack(coord.x, coord.y, coord.z).ground_id == 100
        assert scene.commit_paint_stroke() is True
        assert engine.undo().ok
        assert engine.get_tile_stack(coord.x, coord.y, coord.z).ground_id is None
    finally:
        scene.cancel_paint_stroke()
        scene.shutdown()


def test_scene_failed_stroke_without_active_services_fails_closed(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets, services=False)
    try:
        assert scene.paint_at(1, 1) is False
        assert "WorkspaceServices unavailable" in scene.render_diagnostics()[-1]
        assert scene.begin_paint_stroke() is False
    finally:
        scene.shutdown()
def test_scene_creature_properties_selectors_and_tile_helpers(synthetic_client_assets, monkeypatch):
    from workspace_core.interfaces import TileStack
    from PySide6.QtCore import QObject

    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    coord = TileCoord(190, 191, 7)
    assert engine.replace_tile_stack(
        TileStack(coord, ground_id=100, creature={"kind": "monster", "name": "Rat", "direction": 0, "spawntime": 60})
    ).ok
    try:
        assert scene.tile_stack_at(190, 191).ground_id == 100
        assert scene.top_item_id(TileStack(coord, items=({"itemid": "201"},))) == 201
        assert scene.top_item_id(TileStack(coord, items=("not-an-id",))) is None
        assert scene.item_name(100) == "Item 100"
        assert scene.can_select_creature_brush({"kind": "monster", "name": "Rat"})
        assert scene.select_creature_brush({"kind": "monster", "name": "Rat"})
        assert brush.to_brush_data().brush_type == "monster"
        assert not scene.can_select_creature_brush({"kind": "unknown", "name": "x"})
        assert not scene.can_select_creature_brush({"kind": "npc", "name": " "})

        changed = scene.update_creature_properties(190, 191, spawntime=9999, direction=5)
        assert changed.ok
        creature = engine.get_tile_stack(190, 191, 7).creature
        assert creature["spawntime"] == 3600
        assert creature["direction"] == 1
        assert not scene.update_creature_properties("bad", 191).ok
        assert not scene.update_creature_properties(199, 199).ok
        assert scene.stack_has_properties(engine.get_tile_stack(190, 191, 7))
        assert not scene.stack_has_properties(None)
        scene.request_properties_at(190, 191)
        assert scene.selection_state().selected_tiles == (coord,)
    finally:
        scene.shutdown()


def test_scene_preview_overlays_ai_diff_review_and_observations(synthetic_client_assets, monkeypatch):
    from types import SimpleNamespace

    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    coords = (TileCoord(10, 10, 7), TileCoord(11, 10, 7))
    try:
        scene.set_paste_preview_overlay(coords, valid=False)
        assert scene.paste_preview_count == 2
        scene.clear_paste_preview_overlay()
        scene.set_transform_preview_overlay(coords, valid=True)
        assert scene.transform_preview_count == 2
        scene.clear_transform_preview_overlay()
        scene.set_ai_diff_overlay(SimpleNamespace(entries=(
            SimpleNamespace(coord=coords[0], change_type="add", valid=True),
            SimpleNamespace(coord=coords[1], change_type="modify", valid=False),
            SimpleNamespace(coord=TileCoord(10, 10, 6), change_type="remove", valid=True),
        )))
        assert scene.ai_diff_overlay_count == 2
        scene.set_ai_review_block(coords + (TileCoord(10, 10, 6),))
        assert len(scene._ai_review_block_items) == 2
        scene.clear_ai_diff_overlay()
        assert scene.ai_diff_overlay_count == 0
        scene.set_viewport_observations({"observations": (
            {"x": 10, "y": 10, "z": 7, "severity": "error", "message": "bad tile"},
            {"x": 11, "y": 10, "z": 6, "severity": "warning", "message": "hidden floor"},
        )})
        assert len(scene._critic_items) == 1
        scene.clear_viewport_observations()
        assert scene._critic_items == []
        scene.set_viewport_observations(None)
        assert scene._critic_items == []
    finally:
        scene.shutdown()


def test_scene_floor_layers_visible_bounds_and_context_brushes(synthetic_client_assets, monkeypatch):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    try:
        assert scene.can_select_house(None) is False
        assert scene.select_house(None) is False
        scene.set_active_tool("selection")
        assert scene.active_tool() == "selection"
        scene.set_selection_overlay((TileCoord(2, 2, 7),))
        previous_show_all = scene.show_all_floors
        scene.set_show_all_floors(not previous_show_all)
        assert scene.show_all_floors is (not previous_show_all)
        assert calls["render"] >= 1
        render_calls = calls["render"]
        scene.set_show_all_floors(scene.show_all_floors)
        assert calls["render"] == render_calls
        scene.set_layer_visible("Ground", False)
        assert engine.get_layers()[0].visible is False
        scene.refresh_visible_bounds((0, 0, 32, 32))
        scene.set_floor(10)
        assert scene.current_floor == 10
        assert engine.get_current_floor() == 10
        scene.set_selection_visual_mode("normal")
    finally:
        scene.shutdown()


def test_scene_top_item_and_creature_metadata_variants(synthetic_client_assets, monkeypatch):
    from workspace_core.interfaces import TileStack

    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    try:
        assert scene.top_item_id(TileStack(TileCoord(1, 2, 7), ground_id=100)) == 100
        assert scene.top_item_id(TileStack(TileCoord(1, 2, 7), items=({"item_id": 201},))) == 201
        assert scene.top_item_id(TileStack(TileCoord(1, 2, 7), items=({"id": "202"},))) == 202
        assert scene.creature_of(TileStack(TileCoord(1, 2, 7), creature={"name": "Rat"})) == {"name": "Rat"}
        assert scene.creature_of(TileStack(TileCoord(1, 2, 7), creature="Rat")) is None
        assert scene.top_item_id(TileStack(TileCoord(1, 2, 7), ground_id=100, items=())) == 100
    finally:
        scene.shutdown()


def test_real_map_scene_renders_chunks_progressively_and_rebuilds_caches(
    synthetic_client_assets, monkeypatch,
):
    from workspace_core.editor.viewport_observer import ViewportObserverService

    _app()
    monkeypatch.setattr(ViewportObserverService, "warmup_async", lambda self: None)
    engine = BaseWorkspaceEngine(AssetProvider(synthetic_client_assets))
    engine.get_item_type_catalog = lambda: None
    services = WorkspaceServices(engine)

    static_coord = TileCoord(4, 4, 7)
    animated_coord = TileCoord(5, 4, 7)
    assert engine.replace_tile_stack(
        TileStack(static_coord, ground_id=100, items=({"id": 200},))
    ).ok
    assert engine.replace_tile_stack(
        TileStack(animated_coord, ground_id=100, items=({"id": 946},))
    ).ok

    # Suppress only the constructor's queued initial viewport render. Restore
    # the real renderer before the assertions below; no rendering method is
    # replaced during the test itself.
    with monkeypatch.context() as scoped:
        scoped.setattr(MapScene, "render_visible_chunks", lambda self, bounds=None: None)
        scoped.setattr(MapScene, "_ensure_chunk_extractor", lambda self: None)
        scene = MapScene(engine, BrushState(), services=services)

    try:
        scene.render_visible_chunks((0, 0, 12, 12))
        assert (4, 4, 7) in scene._pixmap_items
        assert (5, 4, 7) in scene._pixmap_items
        assert scene._chunk_cache
        assert scene._animated_tile_states
        assert scene.animation_stats()["errors"] == 0
        assert scene._animation_context().floor == 7

        # Changing the clock rebuilds deadlines without discarding tile pixmaps.
        before_pixmap_key = scene._pixmap_items[(4, 4, 7)].pixmap().cacheKey()
        assert scene.set_animation_speed(1.5) == 1.5
        assert scene._pixmap_items[(4, 4, 7)].pixmap().cacheKey() == before_pixmap_key
        scene.set_animation_preview_enabled(False)
        assert not scene._animation_timer.isActive()
        scene.set_animation_preview_enabled(True)

        scene.set_render_option("ghost_higher_floors", True)
        assert scene.render_option("ghost_higher_floors") is True
        scene.set_render_option("show_items", False)
        assert scene.render_option("show_items") is False
        scene.set_render_option("show_items", True)
        scene.set_show_all_floors(False)
        assert scene.show_all_floors is False
        scene.set_show_all_floors(True)
        assert scene.show_all_floors is True

        # Force the bounded progressive path (400 visible cells > batch limit).
        scene.set_grid_visible(True)
        scene.render_visible_chunks((0, 0, 20, 20))
        assert scene._progressive_render_timer.isActive()
        assert scene._render_stats["progressive_render_pending"] > 0
        for _ in range(6):
            scene._render_progressive_batch()
        assert not scene._progressive_render_timer.isActive()
        assert scene._render_stats["progressive_render_pending"] == 0
        scene.set_grid_visible(False)

        # Dirty-tile invalidation patches the retained chunk from current map
        # state and then refreshes only the affected cell.
        assert engine.replace_tile_stack(
            TileStack(static_coord, ground_id=200, items=({"id": 201},))
        ).ok
        scene.invalidate_changed_chunks((static_coord,))
        assert scene._pixmap_items[(4, 4, 7)].pixmap() is not None
        stats = scene.render_stats()
        assert stats["tiles_rendered"] >= 2
        assert stats["renderer"]["render_count"] >= 1
        assert isinstance(scene.render_diagnostics(), tuple)

        old_renderer = scene._tile_renderer
        # Queue a real sheet decode so the previous renderer owns a live
        # AsyncSheetLoader/QThread while the catalog is being reloaded.
        old_renderer.sprite_resolver.prefetch_async((5987,))
        old_loader = old_renderer.sprite_decoder._loader
        assert old_loader is not None
        assert old_loader._thread.isRunning()

        assert scene.reload_render_catalog() is True
        assert scene._tile_renderer is not old_renderer
        assert not old_loader._thread.isRunning()
        scene.clear_render_caches()
        assert scene._pixmap_items == {}
        assert scene._chunk_cache == {}
    finally:
        scene.shutdown()



def test_reload_render_catalog_keeps_previous_renderer_when_cleanup_fails(
    synthetic_client_assets, monkeypatch,
):
    import pytest

    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    previous_renderer = scene._tile_renderer

    def fail_cleanup():
        raise RuntimeError("simulated worker shutdown failure")

    try:
        with monkeypatch.context() as scoped:
            scoped.setattr(previous_renderer, "clear_caches", fail_cleanup)
            with pytest.raises(RuntimeError, match="keeping it active"):
                scene.reload_render_catalog()
            assert scene._tile_renderer is previous_renderer
    finally:
        scene.shutdown()


def test_shutdown_stops_all_scene_timers_and_is_idempotent(
    synthetic_client_assets, monkeypatch,
):
    engine, services, brush, scene, calls = _scene(monkeypatch, synthetic_client_assets)
    timers = (
        scene._animation_timer,
        scene._prefetch_timer,
        scene._overlay_timer,
        scene._progressive_render_timer,
    )
    try:
        for timer in timers:
            timer.start()
        assert all(timer.isActive() for timer in timers)

        scene.shutdown()

        assert all(not timer.isActive() for timer in timers)
        scene.shutdown()
        assert all(not timer.isActive() for timer in timers)
    finally:
        scene.shutdown()
