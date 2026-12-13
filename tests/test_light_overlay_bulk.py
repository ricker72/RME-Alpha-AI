"""Overlay de luz: UN chunk bulk por rebuild (no miles de 1x1).

Regresión del cuelgue: get_tile_stack por tile hacía miles de extracciones
indexadas 1x1 y cada una re-escanea áreas de 256x256 byte a byte -> O(n²)
que congelaba el hilo GUI en mapas grandes.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication

from viewport.map_scene import MapScene
from workspace_core.interfaces import TileCoord, TileState


def _app():
    return QApplication.instance() or QApplication([])


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def _stub_scene(chunk_tiles, calls):
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    services = SimpleNamespace(
        map=SimpleNamespace(
            get_map_chunk=lambda x, y, z, w, h: calls.append((x, y, z, w, h)) or SimpleNamespace(tiles=list(chunk_tiles)),
        )
    )
    return SimpleNamespace(
        _render_options={"show_lights": True},
        _services=services,
        _current_floor=7,
        _tile_renderer=create_tile_renderer(),
        _light_overlay_item=None,
        _light_last_bounds=None,
        _light_last_key=None,
        _remove_light_overlay=lambda: None,
        addItem=lambda item: calls.append(("add", item)),
    )


def test_light_rebuild_uses_single_bulk_chunk():
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    _app()
    calls: list = []
    scene = _stub_scene([], calls)
    MapScene.refresh_light_overlay(scene, (100, 100, 160, 140))
    chunk_calls = [
        call for call in calls
        if isinstance(call, tuple) and len(call) == 5 and all(isinstance(v, int) for v in call)
    ]
    assert len(chunk_calls) == 1
    assert chunk_calls[0][2] == 7  # piso actual
    # Sin luces no hay overlay.
    assert scene._light_overlay_item is None


def test_light_overlay_created_from_bulk_tiles():
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    _app()
    state = TileState(
        coord=TileCoord(110, 110, 7), ground_sprite=None, item_count=1,
        walkable=True, ground_id=None, items=({"id": 2112},),
    )
    calls: list = []
    scene = _stub_scene([state], calls)
    MapScene.refresh_light_overlay(scene, (100, 100, 160, 140), force=True)
    assert scene._light_overlay_item is not None
    added = [call for call in calls if isinstance(call, tuple) and call[0] == "add"]
    assert len(added) == 1
