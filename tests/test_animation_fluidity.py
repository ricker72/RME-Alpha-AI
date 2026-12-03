"""Fluidez de animación estilo Remere: pacing, capacidad y telemetría.

- El timer de animación usa PreciseTimer (CoarseTimer produce judder).
- Ambas cachés del renderer tienen margen sobre un viewport lleno.
- Cada tick registra telemetría (EMA, pico, sobre-budget, visitados)
  para que el Matrix audit la muestre en vivo en floor 7.
"""
from __future__ import annotations

import inspect
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from viewport import map_scene


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def test_animation_timer_is_precise():
    source = inspect.getsource(map_scene.MapScene.__init__)
    assert "setTimerType" in source and "PreciseTimer" in source


def test_renderer_caches_have_viewport_headroom():
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    renderer = create_tile_renderer()
    # 64x64 = 4096 llena un viewport: sin margen, cualquier overlay/fase
    # extra expulsa tiles visibles (churn FIFO -> re-composite en frío).
    assert renderer.pixmap_cache.max_entries >= 8192
    assert renderer._frame_cache.max_entries >= 16384


def test_tick_telemetry_recorded():
    from viewport.map_scene import MapScene

    state = SimpleNamespace(coord=SimpleNamespace(x=1, y=2, z=7))
    scene = SimpleNamespace(
        _animated_tile_states={(1, 2, 7): state},
        _animated_tile_frames={},
        _animated_tile_min_duration={(1, 2, 7): 500.0},
        _animated_tile_last_refresh={},
        _animation_cursor=0,
        _animation_stats={"ticks": 0, "refreshed": 0, "errors": 0},
        _render_stats={},
        _render_diagnostics=[],
        _animation_timer=None,
        _animation_clock_ms=None,
    )
    MapScene._refresh_animated_tiles(scene)
    assert scene._animation_stats["ticks"] == 1
    stats = scene._render_stats
    assert stats["anim_registry_size"] == 1
    assert stats["anim_visited"] == 1
    assert stats["anim_tick_ema_ms"] >= 0
    assert stats["anim_tick_max_ms"] >= stats["anim_tick_ema_ms"]
    assert isinstance(stats["anim_over_budget_ticks"], int)
    assert isinstance(stats["anim_probe_skipped"], int)
    assert isinstance(stats["anim_reblit_ok"], int)
    assert isinstance(stats["anim_cell_fallback"], int)


def _prune_scene(states, floor=7):
    from types import SimpleNamespace

    calls = []
    return SimpleNamespace(
        _animated_tile_states=dict(states),
        _animated_tile_frames={key: () for key in states},
        _animated_tile_min_duration={key: 500.0 for key in states},
        _animated_tile_last_refresh={},
        _current_floor=floor,
        _animation_timer=SimpleNamespace(stop=lambda: calls.append("stop")),
        _stop_calls=calls,
    )


def test_prune_keeps_visible_plus_small_margin():
    from viewport.map_scene import MapScene

    scene = _prune_scene({(10, 10, 7): object(), (12, 12, 7): object(), (200, 200, 7): object()})
    MapScene._prune_animated_tiles(scene, (8, 8, 14, 14))
    assert set(scene._animated_tile_states) == {(10, 10, 7), (12, 12, 7)}


def test_prune_default_margin_is_tight():
    import inspect

    from viewport.map_scene import MapScene

    margin = inspect.signature(MapScene._prune_animated_tiles).parameters["margin"].default
    assert margin <= 8  # el margen 64 retenía el chunk entero (~5000 tiles)


def test_render_visible_chunks_prunes_registry():
    import inspect

    from viewport import map_scene

    source = inspect.getsource(map_scene.MapScene.render_visible_chunks)
    assert "_prune_animated_tiles" in source


def test_matrix_verdict_reads_tick_telemetry():
    from workspace_core.matrix_audit import CodebaseReport, format_report

    report = CodebaseReport(root="r", files_scanned=0, files_skipped=0, elapsed_ms=1.0)
    metrics = {
        "available": True,
        "animated_registry_size": 10,
        "animation_stats": {"ticks": 20, "refreshed": 30, "errors": 0},
        "timer_interval_ms": 33,
        "timer_active": True,
        "render_stats": {
            "anim_tick_ema_ms": 4.5,
            "anim_tick_max_ms": 30.0,
            "anim_over_budget_ticks": 5,
            "anim_visited": 10,
        },
    }
    text = format_report(report, metrics, {"available": False})
    assert "ema=4.50ms" in text
    assert "sobre-budget=5/20" in text
