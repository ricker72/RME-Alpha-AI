"""Piso 7: poda del registro de animados + feathering del overlay de luz.

Causa del retraso solo en el 7: el registro de tiles animados crecía con
cada paneo sin podarse nunca, así que el tick de 33ms se agotaba probando
tiles fuera de pantalla; el piso más recorrido se veía con retraso y los
recién visitados fluidos. Causa de las franjas: el rectángulo del overlay
terminaba de golpe en ambiente oscuro.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from viewport.map_scene import MapScene, _feather_light_field


def _stub_scene(states):
    stop_calls: list[str] = []
    return SimpleNamespace(
        _animated_tile_states=dict(states),
        _animated_tile_frames={key: ((1, 0),) for key in states},
        _animated_tile_min_duration=dict.fromkeys(states, 100.0),
        _animated_tile_last_refresh=dict.fromkeys(states, 0),
        _current_floor=7,
        _animation_timer=SimpleNamespace(stop=lambda: stop_calls.append("stop")),
        _stop_calls=stop_calls,
    )


def test_prune_keeps_visible_and_margin_only():
    scene = _stub_scene({
        (10, 10, 7): object(),   # visible
        (200, 200, 7): object(),  # lejos -> fuera
        (10, 10, 8): object(),   # otro piso -> fuera
    })
    MapScene._prune_animated_tiles(scene, (0, 0, 64, 64))
    assert set(scene._animated_tile_states) == {(10, 10, 7)}
    assert set(scene._animated_tile_frames) == {(10, 10, 7)}
    assert set(scene._animated_tile_min_duration) == {(10, 10, 7)}
    assert set(scene._animated_tile_last_refresh) == {(10, 10, 7)}
    assert scene._stop_calls == []


def test_prune_stops_timer_when_empty():
    scene = _stub_scene({(500, 500, 7): object()})
    MapScene._prune_animated_tiles(scene, (0, 0, 64, 64))
    assert scene._animated_tile_states == {}
    assert scene._stop_calls == ["stop"]


def test_prune_tolerates_none_bounds():
    scene = _stub_scene({(10, 10, 7): object()})
    MapScene._prune_animated_tiles(scene, None)
    assert set(scene._animated_tile_states) == {(10, 10, 7)}


def test_feather_edges_to_white_and_keeps_center():
    field = [[(50, 50, 50)] * 20 for _ in range(20)]
    field[10][10] = (255, 255, 255)
    _feather_light_field(field)
    assert field[0][0] == (255, 255, 255)
    assert field[0][10] == (255, 255, 255)
    assert field[10][10] == (255, 255, 255)
    # A mitad de la banda el valor interpola (ni ambiente ni blanco).
    mid = field[4][10]
    assert mid != (50, 50, 50) and mid != (255, 255, 255)
    assert all(50 < channel < 255 for channel in mid)
