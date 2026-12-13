"""House/PZ zone tint is a per-pixel multiply (RME DrawTile parity).

The old translucent wash flattened textures into solid squares that read
as paint spilling past walls. RME modulates the ground/border texture
(r/=2, g/=2 & co), so detail survives and the tint cannot exist where
the sprite has no pixels. These tests pin that behavior on real data.
"""
from __future__ import annotations

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest

MAP = Path("tests/fixtures/test_map.otbm")


def _needs_map():
    if not MAP.is_file():
        pytest.skip("Naxedmap11.otbm ausente en esta máquina")


def _renderer():
    from PySide6.QtWidgets import QApplication

    from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    if resolve_appearances_file(resolve_asset_root()) is None:
        pytest.skip("sin appearances-*.dat")
    QApplication.instance() or QApplication([])
    return create_tile_renderer(None)


def _pixels(image):
    values = []
    for y in range(image.height()):
        for x in range(image.width()):
            pixel = image.pixel(x, y)
            values.append(((pixel >> 16) & 0xFF, (pixel >> 8) & 0xFF, pixel & 0xFF, (pixel >> 24) & 0xFF))
    return values


@pytest.mark.skipif(sys.platform != "win32", reason="Ruta .otbm de Windows del desarrollador")
def test_multiply_keeps_texture_detail():
    """Tinted ground is not a flat fill: channels keep variance."""
    _needs_map()
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.interfaces import TileCoord
    from workspace_core.rendering.render_context import RenderContext

    renderer = _renderer()
    engine = CertifiedCoreAdapter()
    if not MAP.is_file():
        pytest.skip(f"OTBM fixture not found: {MAP}")
    assert engine.open_otbm(str(MAP)).ok
    chunk = engine.get_map_chunk(100, 30, 7, 160, 60)
    target = next(
        s for s in chunk.tiles
        if getattr(s, "house_id", None) is not None and getattr(s, "ground_id", None)
    )
    tinted = renderer.render(target, RenderContext(elapsed_ms=0, show_houses=True)).pixmap
    plain = renderer.render(target, RenderContext(elapsed_ms=0, show_houses=False)).pixmap
    assert tinted is not None and plain is not None
    tinted_px = [p for p in _pixels(tinted.toImage()) if p[3] > 0]
    plain_px = [p for p in _pixels(plain.toImage()) if p[3] > 0]
    assert tinted_px and plain_px
    # Same opaque footprint (no invented pixels), different tone.
    assert len(tinted_px) == len(plain_px)
    assert any(a != b for a, b in zip(tinted_px, plain_px))
    # Texture survives: more than a handful of distinct colors.
    assert len(set(tinted_px)) > 8


@pytest.mark.skipif(sys.platform != "win32", reason="Ruta .otbm de Windows del desarrollador")
def test_tint_never_leaves_the_ground_cell():
    """On house edge tiles, show_houses changes no pixel outside the cell."""
    _needs_map()
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.rendering.render_context import RenderContext

    renderer = _renderer()
    engine = CertifiedCoreAdapter()
    if not MAP.is_file():
        pytest.skip(f"OTBM fixture not found: {MAP}")
    assert engine.open_otbm(str(MAP)).ok
    chunk = engine.get_map_chunk(100, 30, 7, 160, 60)
    by_coord = {(s.coord.x, s.coord.y): s for s in chunk.tiles}
    house = {k for k, s in by_coord.items() if getattr(s, "house_id", None) is not None}
    edge = [
        (x, y) for (x, y) in sorted(house)
        if any((x + dx, y + dy) not in house and (x + dx, y + dy) in by_coord
               for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
    ][:8]
    assert edge
    for x, y in edge:
        stack = by_coord[(x, y)]
        plain = renderer.render(stack, RenderContext(elapsed_ms=0, show_houses=False)).pixmap
        tinted = renderer.render(stack, RenderContext(elapsed_ms=0, show_houses=True)).pixmap
        assert plain is not None and tinted is not None
        ia, ib = plain.toImage(), tinted.toImage()
        assert ia.size() == ib.size()
        probe = renderer.render(stack, RenderContext(elapsed_ms=0, show_houses=True))
        ox, oy = -probe.offset_x, -probe.offset_y
        for py in range(ia.height()):
            for px in range(ia.width()):
                if ia.pixel(px, py) == ib.pixel(px, py):
                    continue
                assert ox <= px < ox + 32 and oy <= py < oy + 32, (x, y, px, py)

