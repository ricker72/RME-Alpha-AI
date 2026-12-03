"""Shade/ghost toggles: instant scene updates, RME-like dark overlay.

Regression: toggling Show shade rebuilt every visible chunk synchronously
(minutes on large maps, reading as "stuck on"). Shade/ghosting are now
scene-only (black overlay / item opacity), applied in place with caches
untouched. Upstream parity: DrawShade darkens with (0,0,0,128), not by
ghosting tiles.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from viewport.map_scene import MapScene


def _opacity(z: int, *, shade: bool, ghost: bool, current: int = 7) -> float:
    fake = SimpleNamespace(
        _render_options={"show_shade": shade, "ghost_higher_floors": ghost},
        _current_floor=current,
    )
    return MapScene._tile_opacity(fake, z)


def test_tile_opacity_ghost_only():
    assert _opacity(7, shade=True, ghost=False) == 1.0
    assert _opacity(5, shade=True, ghost=False) == 1.0
    assert _opacity(8, shade=False, ghost=True) == 0.45
    assert _opacity(7, shade=False, ghost=True) == 1.0
    assert _opacity(8, shade=False, ghost=False) == 1.0


def test_instant_options_declared():
    assert MapScene._INSTANT_OPTIONS == frozenset({"show_shade", "ghost_higher_floors"})


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def test_scene_only_flags_not_in_cache_key():
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from workspace_core.interfaces import TileCoord, TileStack
    from workspace_core.rendering.render_context import RenderContext
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    renderer = create_tile_renderer()
    stack = TileStack(coord=TileCoord(3, 3, 7), ground_id=4526, items=(), flags=0)
    base = RenderContext(elapsed_ms=0)
    assert renderer._cache_key(stack, base) == renderer._cache_key(
        stack,
        RenderContext(
            elapsed_ms=0, show_shade=True, show_ingame_box=True,
            transparent_floors=True, floor_fade=0.2,
        ),
    )
    assert renderer._cache_key(stack, base) != renderer._cache_key(
        stack, RenderContext(elapsed_ms=0, show_grid=True)
    )
