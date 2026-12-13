"""Pan fluidity: area index, async adoption parity, background worker."""
from __future__ import annotations

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

MAP = "tests/fixtures/test_map.otbm"


def _engine():
    from pathlib import Path
    from workspace_core.adapter import CertifiedCoreAdapter

    if not Path(MAP).is_file():
        return None

    engine = CertifiedCoreAdapter()
    assert engine.open_otbm(MAP).ok
    return engine


def _snapshot(stack):
    creature = getattr(stack, "creature", None)
    spawn = getattr(stack, "spawn", None)
    return (
        getattr(stack, "ground_id", None),
        tuple(
            (value.get("id", value.get("item_id", value.get("itemid")))
             if isinstance(value, dict) else getattr(value, "id", value))
            for value in tuple(getattr(stack, "items", ()) or ())
        ),
        str(creature.get("name") if isinstance(creature, dict) else None),
        bool(spawn is not None),
        getattr(stack, "house_id", None),
    )


@pytest.mark.skipif(sys.platform != "win32", reason="Ruta .otbm de Windows del desarrollador")
def test_area_candidates_preserve_extraction():
    engine = _engine()
    if engine is None:
        pytest.skip(f"OTBM fixture not found: {MAP}")
    areas = list(engine._otbm_index.get("tile_areas", ()) or ())
    assert len(areas) > 100000
    candidates = engine._area_candidates(140, 40, 7, 20, 20)
    assert 0 < len(candidates) < len(areas)
    reader = engine._otbm_reader
    full = reader.extract_chunk_indexed(140, 40, 7, 20, 20, areas, max_tiles=400)
    part = reader.extract_chunk_indexed(140, 40, 7, 20, 20, candidates, max_tiles=400)
    left = sorted((t["x"], t["y"], t["z"]) for t in full.get("tiles", []))
    right = sorted((t["x"], t["y"], t["z"]) for t in part.get("tiles", []))
    assert left == right and left


@pytest.mark.skipif(sys.platform != "win32", reason="Ruta .otbm de Windows del desarrollador")
def test_adopt_matches_sync_path():
    engine = _engine()
    if engine is None:
        pytest.skip(f"OTBM fixture not found: {MAP}")
    sync_chunk = engine.get_map_chunk(140, 40, 7, 16, 16)
    assert sync_chunk.tiles
    raw = engine._otbm_reader.extract_chunk_indexed(
        140, 40, 7, 16, 16,
        engine._area_candidates(140, 40, 7, 16, 16),
        max_tiles=16 * 16,
    )
    adopted = engine.adopt_raw_tiles(140, 40, 7, 16, 16, list(raw.get("tiles", [])))
    sync_map = {(s.coord.x, s.coord.y): _snapshot(
        engine.get_tile_stack(s.coord.x, s.coord.y, 7)) for s in sync_chunk.tiles}
    for state in adopted.tiles:
        key = (state.coord.x, state.coord.y)
        assert key in sync_map, key
        assert _snapshot(engine.get_tile_stack(*key, 7)) == sync_map[key]


@pytest.mark.skipif(sys.platform != "win32", reason="Ruta .otbm de Windows del desarrollador")
def test_background_extractor_delivers():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QEventLoop, QTimer

    from viewport.chunk_extractor import ChunkExtractor

    QApplication.instance() or QApplication([])
    engine = _engine()
    if engine is None:
        pytest.skip(f"OTBM fixture not found: {MAP}")
    spec = engine.async_extract_spec(140, 40, 7, 8, 8)
    assert spec and spec["path"]
    extractor = ChunkExtractor()
    received: dict = {}
    loop = QEventLoop()

    def _done(key, tiles):
        received["key"] = tuple(key)
        received["tiles"] = list(tiles)
        loop.quit()

    extractor.chunk_ready.connect(_done)
    extractor.chunk_failed.connect(lambda key, msg: loop.quit())
    assert extractor.submit((2, 0, 7), {
        "path": spec["path"], "areas": spec["areas"],
        "x": 140, "y": 40, "z": 7, "width": 8, "height": 8, "max_tiles": 64,
    })
    QTimer.singleShot(120000, loop.quit)
    loop.exec()
    extractor.shutdown()
    assert received.get("key") == (2, 0, 7), received.get("tiles")
    assert received["tiles"], "empty delivery"
    sync = engine.get_map_chunk(140, 40, 7, 8, 8)
    assert {(t["x"], t["y"]) for t in received["tiles"]} == {
        (s.coord.x, s.coord.y) for s in sync.tiles
    }

