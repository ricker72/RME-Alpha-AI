"""Paridad de animaciones con LegacyX — SpriteAnimator + AnimationPolicyEngine.

Autoridad: sharpmaptracker-master/SharpMapTracker/Viewport/SpriteAnimator.cs
y Viewport/AnimationPolicyEngine.cs (validadores en Program.cs
ValidateAnimator + AreaGen 13.3). Solo se porta la ruta stateless del
canvas del editor (ResolvePhase); el SpriteAnimator con estado es para
Sim+GOD y no aplica al TileRenderer.
"""
from __future__ import annotations

from workspace_core.rendering.animation_resolver import (
    DEFAULT_FRAME_DURATION_MS,
    AnimationResolver,
    _phase_duration,
    _stable_hash,
)
from workspace_core.rendering.appearance_provider import Appearance


def _appearance(**overrides) -> Appearance:
    base = dict(
        appearance_id=1, category=1, width=1, height=1, layers=1,
        pattern_x=1, pattern_y=1, pattern_z=1, animation_frames=2,
        sprite_ids=(10, 11), flags={},
        animation_phases=((100, 100), (100, 100)),
        animation_loop_type=0, animation_loop_count=0,
        animation_synchronized=True, animation_random_start=False,
        animation_start_phase=0,
    )
    base.update(overrides)
    return Appearance(**base)


def test_zero_phase_lasts_1ms_not_frozen():
    # LegacyX ClampDuration: (0,0) -> 1ms (OTClient unserialize fallback).
    assert _phase_duration((0, 0)) == 1
    resolver = AnimationResolver()
    appearance = _appearance(animation_phases=((0, 0), (0, 0)))
    assert resolver.frame_at(appearance, 0) == 0
    assert resolver.frame_at(appearance, 1) == 1
    assert resolver.frame_at(appearance, 2) == 0


def test_zero_phase_inherits_first_nonzero_sibling():
    # OTClient Animator::unserializeAppearance: (0,0) takes the first
    # non-zero (min, max) pair instead of collapsing to 1ms.
    assert _phase_duration((0, 0), seed=0, index=0, fallback=(200, 200)) == 200
    pick = _phase_duration((0, 0), seed=7, index=3, fallback=(100, 500))
    assert 100 <= pick <= 500
    assert pick == 100 + _stable_hash(7, 3) % 401
    # Degenerate fallbacks stay at 1ms, never 0/freezing.
    assert _phase_duration((0, 0), fallback=(0, 0)) == 1
    assert _phase_duration((0, 0), fallback=None) == 1
    resolver = AnimationResolver()
    appearance = _appearance(animation_phases=((0, 0), (200, 200)))
    assert [frame.duration_ms for frame in resolver.frames_for(appearance)] == [200, 200]
    assert resolver.frame_at(appearance, 199) == 0
    assert resolver.frame_at(appearance, 200) == 1
    # Malformed siblings are skipped when hunting the inheritance source.
    sloppy = _appearance(animation_phases=((0, 0), None, (300, 300)))
    assert [frame.duration_ms for frame in resolver.frames_for(sloppy)] == [300, 500]


def test_range_duration_is_stable_hash_pick():
    # LegacyX ResolveDuration: sorteo determinista en [min, max].
    duration = _phase_duration((100, 500), seed=7, index=3)
    assert 100 <= duration <= 500
    assert duration == 100 + _stable_hash(7, 3) % 401
    assert _phase_duration((100, 500), seed=7, index=3) == duration
    assert _phase_duration((100, 100), seed=7, index=3) == 100


def test_missing_phase_fallback_is_500ms():
    # RME ITEM_FRAME_DURATION + LegacyX DefaultFrameDuration.
    assert DEFAULT_FRAME_DURATION_MS == 500
    assert _phase_duration(None) == 500
    assert _phase_duration((None, None)) == 500


def test_synchronized_ignores_seed_async_desyncs():
    resolver = AnimationResolver()
    sync = _appearance(animation_synchronized=True)
    assert resolver.frame_at(sync, 150, seed=0) == resolver.frame_at(sync, 150, seed=999)
    async_app = _appearance(animation_synchronized=False)
    frames = {resolver.frame_at(async_app, 150, seed=seed) for seed in range(20)}
    assert len(frames) > 1


def test_pingpong_triangle_no_doubled_endpoints():
    resolver = AnimationResolver()
    appearance = _appearance(
        animation_frames=3, sprite_ids=(1, 2, 3),
        animation_phases=((10, 10), (10, 10), (10, 10)),
        animation_loop_type=-1,
    )
    assert [resolver.frame_at(appearance, t) for t in (0, 10, 20, 30, 40, 50)] == [0, 1, 2, 1, 0, 1]


def test_counted_loop_freezes_on_last_frame():
    resolver = AnimationResolver()
    appearance = _appearance(
        animation_frames=3, sprite_ids=(1, 2, 3),
        animation_phases=((10, 10), (10, 10), (10, 10)),
        animation_loop_type=1, animation_loop_count=2,
    )
    assert [resolver.frame_at(appearance, t) for t in (10, 20, 30, 40, 50, 60)] == [1, 2, 0, 1, 2, 2]
