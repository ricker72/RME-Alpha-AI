"""Preview fidelity etapa 18 — la animacion no se congela por un tile roto.

Evidencia RME: Animator avanza por reloj global (graphics.cpp); el loop
local debe refrescar todos los tiles registrados aunque uno falle.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from viewport.map_scene import MapScene
from workspace_core.interfaces import TileCoord, TileState
from workspace_core.rendering.animation_resolver import AnimationResolver
from workspace_core.rendering.appearance_provider import Appearance


def _animated_appearance() -> Appearance:
    return Appearance(
        appearance_id=1, category=1, width=1, height=1, layers=1,
        pattern_x=1, pattern_y=1, pattern_z=1, animation_frames=2,
        sprite_ids=(10, 11), flags={},
        animation_phases=((100, 100), (100, 100)),
        animation_loop_type=0, animation_loop_count=0,
        animation_synchronized=True, animation_random_start=False,
        animation_start_phase=0,
    )


def test_frames_avanzan_con_reloj_global():
    resolver = AnimationResolver()
    appearance = _animated_appearance()
    assert resolver.frame_at(appearance, 0) == 0
    assert resolver.frame_at(appearance, 150) == 1
    assert resolver.frame_at(appearance, 250) == 0


def _tile(x: int) -> TileState:
    return TileState(
        coord=TileCoord(x, 2, 7), ground_sprite=None, item_count=0,
        walkable=True, ground_id=100, items=(),
    )


def test_tile_roto_no_congela_al_resto():
    good, bad = _tile(1), _tile(2)
    calls: list[tuple[int, int]] = []

    def render_cell(x: int, y: int, state: TileState, track_animation: bool = False) -> None:
        calls.append((x, y))
        if state.coord.x == 2:
            raise RuntimeError("boom")

    scene = SimpleNamespace(
        _animated_tile_states={(1, 2, 7): good, (2, 2, 7): bad},
        _animated_tile_frames={},
        _animation_cursor=0,
        _animation_stats={"ticks": 0, "refreshed": 0, "errors": 0},
        _render_diagnostics=[],
        _current_tile_frames=lambda state: ((1, 0),),
        # Reblit no aplicable en este stub -> fuerza la vía _render_cell,
        # que es lo que este test de robustez del loop verifica.
        _reblit_tile_frame=lambda state: False,
        _render_cell=render_cell,
    )
    MapScene._refresh_animated_tiles(scene)
    assert sorted(calls) == [(1, 2), (2, 2)]
    assert scene._animation_stats == {"ticks": 1, "refreshed": 1, "errors": 1}
    assert scene._animation_cursor == 0
    assert any("animation refresh failed at (2, 2, 7)" in message for message in scene._render_diagnostics)


def test_animation_stats_accesor():
    scene = SimpleNamespace(_animation_stats={"ticks": 3, "refreshed": 5, "errors": 1})
    assert MapScene.animation_stats(scene) == {"ticks": 3, "refreshed": 5, "errors": 1}
