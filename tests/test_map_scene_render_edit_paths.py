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
    scene._render_ai_diff_overlay = lambda: None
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
