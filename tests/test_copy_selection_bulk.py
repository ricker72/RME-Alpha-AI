"""Copiar-seleccion masiva: UN chunk bulk por piso (no N lecturas 1x1).

Regresion del "No responde": ClipboardEngine.copy() hacia get_tile_state por
tile; en un rectangulo gigante o todo el piso eso son miles de extracciones
1x1 y cada una re-escanea areas indexadas de 256x256 byte a byte -> O(n^2)
que congelaba el hilo GUI. Mismo patron que refresh_light_overlay
(tests/test_light_overlay_bulk.py): un solo get_map_chunk por piso y
construccion del clipboard desde ese bulk.
"""
from __future__ import annotations

from types import SimpleNamespace

from workspace_core.editor.clipboard_engine import ClipboardEngine
from workspace_core.interfaces import TileCoord, TileState


def _services_with_selection(coords, chunk_tiles, calls):
    tile_calls: list = []

    def get_map_chunk(x, y, z, w, h):
        calls.append((x, y, z, w, h))
        return SimpleNamespace(tiles=list(chunk_tiles))

    def get_tile_state(coord):
        tile_calls.append((coord.x, coord.y, coord.z))
        return None

    selection = SimpleNamespace(selected_tiles=tuple(coords))
    services = SimpleNamespace(
        editor=SimpleNamespace(selection_controller=SimpleNamespace(get_selection_state=lambda: selection)),
        map=SimpleNamespace(get_map_chunk=get_map_chunk, get_tile_state=get_tile_state),
    )
    return services, tile_calls


def test_copy_uses_single_bulk_chunk_per_floor():
    coords = [TileCoord(x, y, 7) for y in range(100, 110) for x in range(100, 120)]
    chunk_tiles = [
        TileState(coord=coord, ground_sprite=None, item_count=0, walkable=True, ground_id=100)
        for coord in coords
    ]
    calls: list = []
    services, tile_calls = _services_with_selection(coords, chunk_tiles, calls)
    engine = ClipboardEngine(services)

    result = engine.copy()

    assert result.ok
    chunk_calls = [call for call in calls if len(call) == 5]
    assert len(chunk_calls) == 1
    assert chunk_calls[0] == (100, 100, 7, 20, 10)
    # Todo vino del bulk: cero fallbacks 1x1.
    assert tile_calls == []
    assert engine.buffer.tile_count == len(coords)
    assert result.payload.tile_count == len(coords)


def test_copy_clipboard_built_from_bulk_tiles():
    coords = [TileCoord(110, 110, 7), TileCoord(111, 110, 7)]
    chunk_tiles = [
        TileState(coord=coords[0], ground_sprite=None, item_count=1, walkable=True, ground_id=2112, items=({"id": 2112},)),
        TileState(coord=coords[1], ground_sprite=None, item_count=0, walkable=True, ground_id=100),
    ]
    calls: list = []
    services, _tile_calls = _services_with_selection(coords, chunk_tiles, calls)
    engine = ClipboardEngine(services)

    result = engine.copy()

    assert result.ok
    by_source = {entry.source_coord: entry for entry in result.payload.entries}
    assert by_source[coords[0]].snapshot.ground_id == 2112
    assert by_source[coords[0]].snapshot.items == ({"id": 2112},)
    assert by_source[coords[1]].snapshot.ground_id == 100
    # Relativos al origen del bounding box, como antes del cambio.
    assert by_source[coords[0]].relative_x == 0
    assert by_source[coords[1]].relative_x == 1


def test_copy_falls_back_when_no_bulk_provider():
    coords = [TileCoord(5, 5, 7)]
    state = TileState(coord=coords[0], ground_sprite=None, item_count=0, walkable=True, ground_id=42)
    selection = SimpleNamespace(selected_tiles=tuple(coords))
    services = SimpleNamespace(
        editor=SimpleNamespace(selection_controller=SimpleNamespace(get_selection_state=lambda: selection)),
        map=SimpleNamespace(get_tile_state=lambda coord: state),
    )
    engine = ClipboardEngine(services)

    result = engine.copy()

    assert result.ok
    assert engine.buffer.tile_count == 1
    assert result.payload.entries[0].snapshot.ground_id == 42
