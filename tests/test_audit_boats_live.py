"""Auditoría boats end-to-end: OTBM crudo vs Core vs renderer (MiniBoats)."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from scripts.audit_boats_live import (
    BOAT_IDS,
    _stack_item_id,
    find_boat_tiles_from_raw_otbm,
)

MINIBOATS = Path(
    r"C:\Users\samatha\OneDrive\Documentos\GitHub\agente_rme"
    r"\projects\Mapas Referencia\Nature\MiniBoats.otbm"
)


def test_boat_ranges_match_boats_xml():
    text = Path("resources/materials/tilesets/boats.xml").read_text(
        encoding="utf-8", errors="ignore"
    )
    ids = set()
    for first, last in re.findall(r'fromid="(\d+)"[^>]*toid="(\d+)"', text):
        ids.update(range(int(first), int(last) + 1))
    for item_id in re.findall(r'<item id="(\d+)"', text):
        ids.add(int(item_id))
    assert frozenset(ids) == BOAT_IDS


@pytest.mark.skipif(sys.platform != "win32", reason="Ruta .otbm de Windows del desarrollador")
def test_miniboats_raw_has_boats():
    if not MINIBOATS.is_file():
        pytest.skip("mapa de referencia ausente")
    tiles = find_boat_tiles_from_raw_otbm(str(MINIBOATS), 1000)
    assert len(tiles) == 92


@pytest.mark.skipif(sys.platform != "win32", reason="Ruta .otbm de Windows del desarrollador")
def test_miniboats_live_audit_clean(monkeypatch):
    if not MINIBOATS.is_file():
        pytest.skip("mapa de referencia ausente")
    from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

    try:
        assets_ok = resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        assets_ok = False
    if not assets_ok:
        pytest.skip("sin appearances-*.dat")

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])

    monkeypatch.setenv("RME_WORKSPACE_EAGER_CORE", "1")
    from workspace_core.adapter import load_core_engine
    from workspace_core.rendering.render_context import RenderContext
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    engine = load_core_engine(start_progressive=False)
    opened = engine.open_otbm(str(MINIBOATS))
    assert opened.ok, opened.message

    renderer = create_tile_renderer(None)
    context = RenderContext(elapsed_ms=0)
    raw_tiles = find_boat_tiles_from_raw_otbm(str(MINIBOATS), 1000)
    assert raw_tiles

    from collections import defaultdict

    by_chunk: dict[tuple[int, int, int], list] = defaultdict(list)
    for row in raw_tiles:
        by_chunk[(row[0] - (row[0] % 32), row[1] - (row[1] % 32), row[2])].append(row)

    core_missing: list = []
    render_missing: list = []
    checked = 0
    for (base_x, base_y, z), rows in sorted(by_chunk.items()):
        chunk = engine.get_map_chunk(base_x, base_y, z, 32, 32)
        states = {(t.coord.x, t.coord.y, t.coord.z): t for t in chunk.tiles}
        for x, y, zz, ground_expected, items_expected in rows:
            state = states.get((x, y, zz))
            assert state is not None, f"tile ausente del chunk: {(x, y, zz)}"
            actual = {_stack_item_id(state.ground_id)}
            actual.update(_stack_item_id(v) for v in (state.items or ()))
            actual.discard(None)
            missing = ({ground_expected} | set(items_expected)) & BOAT_IDS - actual
            if missing:
                core_missing.append((x, y, zz, sorted(missing)))
                continue
            tile_result = renderer.render(state, context)
            if (
                tile_result.pixmap is None
                or tile_result.pixmap.isNull()
                or tile_result.diagnostics
            ):
                render_missing.append((x, y, zz, tuple(tile_result.diagnostics)))
                continue
            checked += 1

    assert core_missing == []
    assert render_missing == []
    assert checked == len(raw_tiles)
