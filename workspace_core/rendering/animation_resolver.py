from __future__ import annotations

from dataclasses import dataclass

from .appearance_provider import Appearance


# Mirror of canary ANIMATION_LOOP_TYPE (appearances.proto:56-60).
LOOP_PINGPONG = -1
LOOP_INFINITE = 0
LOOP_COUNTED = 1

# Fallback when a phase carries no usable duration. RME uses a fixed
# ITEM_FRAME_DURATION (graphics.h:42) and LegacyX DefaultFrameDuration
# (Viewport/SpriteAnimator.cs:19) of 500ms for the same case.
DEFAULT_FRAME_DURATION_MS = 500


@dataclass(frozen=True)
class AnimationFrame:
    frame: int
    duration_ms: int = DEFAULT_FRAME_DURATION_MS


def _stable_hash(*values: int) -> int:
    """Deterministic 32-bit hash (LegacyX AnimationPolicyEngine.StableHash).

    FNV-1a over the inputs plus the same finalizer (>>13, *0x5bd1e995,
    >>15). LegacyX uses it to pick per-tile durations and offsets without
    per-cycle RNG, keeping the editor canvas deterministic while every
    tile still desynchronizes like RME's uniform_random draws.
    """
    hashed = 2166136261
    for value in values:
        hashed = ((hashed ^ (int(value) & 0xFFFFFFFF)) * 16777619) & 0xFFFFFFFF
    hashed ^= hashed >> 13
    hashed = (hashed * 0x5BD1E995) & 0xFFFFFFFF
    hashed ^= hashed >> 15
    return hashed


def _phase_duration(
    phase: object,
    seed: int = 0,
    index: int = 0,
    fallback: tuple[int, int] = (1, 1),
) -> int:
    """Deterministic duration for one (duration_min, duration_max) phase.

    OTClient parity (Animator::unserializeAppearance): a (0, 0) phase
    inherits the first non-zero (min, max) pair of the animation; 1ms
    applies only when every phase is zero. Callers without sibling context
    keep the default fallback, so a lone (0, 0) still lasts 1ms.

    LegacyX parity (AnimationPolicyEngine.ResolveDuration +
    SpriteAnimator.GetDuration/ClampDuration):
    - each bound is clamped to >= 1, so a (0, 5) phase draws from [1, 5]
      instead of freezing or stretching the cycle (OTClient unserializeAppearance
      zero-duration fallback; LegacyX NormalizeDurations animator.cpp:27-42);
    - min == max returns that value;
    - otherwise the duration is drawn deterministically from
      [min, max] via _stable_hash(seed, index), mirroring RME's
      uniform_random(min, max) without per-cycle RNG.
    """
    try:
        duration_min, duration_max = phase  # type: ignore[misc]
    except (TypeError, ValueError):
        return DEFAULT_FRAME_DURATION_MS
    try:
        raw_minimum = int(duration_min)
        raw_maximum = int(duration_max)
    except (TypeError, ValueError):
        return DEFAULT_FRAME_DURATION_MS
    if raw_minimum == 0 and raw_maximum == 0:
        try:
            fallback_minimum, fallback_maximum = int(fallback[0]), int(fallback[1])
        except (TypeError, ValueError, IndexError):
            return 1
        if fallback_minimum <= 0 and fallback_maximum <= 0:
            return 1
        raw_minimum, raw_maximum = fallback_minimum, fallback_maximum
    try:
        minimum = max(1, raw_minimum)
        maximum = max(1, raw_maximum)
    except (TypeError, ValueError):
        return DEFAULT_FRAME_DURATION_MS
    if maximum < minimum:
        maximum = minimum
    if minimum == maximum:
        return minimum
    return minimum + _stable_hash(seed, index) % (maximum - minimum + 1)


class AnimationResolver:
    def frames_for(self, appearance: Appearance, seed: int = 0) -> tuple[AnimationFrame, ...]:
        count = max(1, int(getattr(appearance, "animation_frames", 1) or 1))
        phases = tuple(getattr(appearance, "animation_phases", ()) or ())
        # OTClient inheritance source: first raw non-zero (min, max) pair.
        fallback: tuple[int, int] = (1, 1)
        for phase in phases:
            try:
                raw_minimum, raw_maximum = int(phase[0]), int(phase[1])  # type: ignore[index]
            except (TypeError, ValueError, IndexError, KeyError):
                continue
            if raw_minimum > 0 or raw_maximum > 0:
                fallback = (raw_minimum, raw_maximum)
                break
        durations: list[int] = []
        for index in range(count):
            if index < len(phases):
                durations.append(_phase_duration(phases[index], seed, index, fallback))
            else:
                # Heuristically inferred frames (no animation block): legacy timing.
                durations.append(DEFAULT_FRAME_DURATION_MS)
        return tuple(AnimationFrame(index, duration) for index, duration in enumerate(durations))

    def frame_at(self, appearance: Appearance, elapsed_ms: int = 0, seed: int = 0) -> int:
        """Wall-clock frame for one appearance, using real Canary timing.

        Semantics follow RME's Animator (graphics.cpp) and LegacyX's
        AnimationPolicyEngine.ResolvePhase (stateless editor-canvas path):
        synchronized phases share the global clock (time % total, as in
        calculateSynchronous); loop_count<=0 means infinite (as in
        getLoopFrame); pingpong walks the phase triangle without doubling
        the endpoints. The seed offset applies only to random_start_phase /
        non-synchronized appearances, as hash % cycle (LegacyX
        StableOffsetMilliseconds), mirroring RME's uniform_random start
        frame with a deterministic per-tile value supplied by the caller
        (TileRenderer derives it from the coord).
        """
        frames = self.frames_for(appearance, seed)
        count = len(frames)
        if count <= 1:
            return 0
        start = int(getattr(appearance, "animation_start_phase", 0) or 0) % count
        order = [(start + position) % count for position in range(count)]
        durations = [frames[phase].duration_ms for phase in order]
        total = sum(durations)
        if total <= 0:
            return order[0]
        synchronized = bool(getattr(appearance, "animation_synchronized", True))
        random_start = bool(getattr(appearance, "animation_random_start", False))
        cursor = int(elapsed_ms or 0)
        if random_start or not synchronized:
            cursor += _stable_hash(int(seed or 0)) % total
        loop_type = int(getattr(appearance, "animation_loop_type", LOOP_INFINITE) or 0)
        loop_count = int(getattr(appearance, "animation_loop_count", 0) or 0)
        if loop_type == LOOP_COUNTED and loop_count > 0:
            # RME freezes on the last frame once the counted loops are spent.
            if cursor >= total * loop_count:
                return order[-1]
            cursor %= total
        elif loop_type == LOOP_PINGPONG and count > 1:
            # Triangle walk over positions: endpoints held once, middles twice.
            run = list(range(count))
            if count > 2:
                run.extend(range(count - 2, 0, -1))
            period = sum(durations[position] for position in run)
            cursor %= period
            walked = 0
            for position in run:
                walked += durations[position]
                if cursor < walked:
                    return order[position]
            return order[run[-1]]
        else:
            cursor %= total
        walked = 0
        for position, phase in enumerate(order):
            walked += durations[position]
            if cursor < walked:
                return phase
        return order[-1]
