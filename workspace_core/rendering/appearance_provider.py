from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
import threading
from typing import Any, ClassVar


# Versión del esquema del caché en disco: subir si Appearance cambia.
# Bump whenever the protobuf interpretation changes.  The frame-group
# selection changed from "first serialized group" to the official fixed
# group (OBJECT_INITIAL/OUTFIT_IDLE); reusing v1 would silently preserve the
# wrong sprite lists and keep the viewport looking like a scrambled atlas.
_DISK_CACHE_SCHEMA = 2


def _disk_cache_dir() -> Path:
    import tempfile

    override = os.environ.get("RME_APPEARANCE_CACHE_DIR", "").strip()
    base = Path(override).expanduser() if override else Path(tempfile.gettempdir())
    return base / "rme_alpha_ai" / f"appearances_v{_DISK_CACHE_SCHEMA}"


def _disk_cache_path(key: tuple[str, int, int]) -> Path:
    digest = hashlib.sha256(repr(key).encode("utf-8")).hexdigest()[:32]
    return _disk_cache_dir() / f"{digest}.pkl"


def _read_disk_cache(key: tuple[str, int, int]) -> tuple[dict, dict] | None:
    """L2: parseo cacheado en disco (clave = path+mtime+size; fail-closed)."""
    try:
        import pickle

        path = _disk_cache_path(key)
        if not path.is_file():
            return None
        with path.open("rb") as handle:
            payload = pickle.load(handle)
        if not isinstance(payload, dict) or payload.get("schema") != _DISK_CACHE_SCHEMA:
            return None
        if payload.get("key") != list(key):
            return None
        appearances = payload.get("appearances")
        counts = payload.get("category_counts")
        if not isinstance(appearances, dict) or not isinstance(counts, dict):
            return None
        if not appearances:
            return None
        return appearances, counts
    except Exception:
        return None


def _write_disk_cache(key: tuple[str, int, int], cached: tuple[dict, dict]) -> None:
    """Guarda el parseo en disco (mejor esfuerzo; nunca lanza)."""
    try:
        import pickle

        path = _disk_cache_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        with tmp.open("wb") as handle:
            pickle.dump(
                {"schema": _DISK_CACHE_SCHEMA, "key": list(key),
                 "appearances": cached[0], "category_counts": cached[1]},
                handle, protocol=4,
            )
        os.replace(tmp, path)
    except Exception:
        pass


@dataclass(frozen=True)
class Appearance:
    appearance_id: int
    category: int
    width: int
    height: int
    layers: int
    pattern_x: int
    pattern_y: int
    pattern_z: int
    animation_frames: int
    sprite_ids: tuple[int, ...]
    flags: dict[str, Any]
    # Real Canary animation data (appearances.proto SpriteAnimation:80-87).
    # Each phase is a (duration_min, duration_max) pair from SpritePhase:75-78.
    # loop_type mirrors ANIMATION_LOOP_TYPE:56-60 (-1 pingpong, 0 infinite,
    # 1 counted). Defaults preserve the legacy fixed-100ms behavior when the
    # data carries no animation block.
    animation_phases: tuple[tuple[int, int], ...] = ()
    animation_loop_type: int = 0
    animation_loop_count: int = 0
    animation_synchronized: bool = True
    animation_random_start: bool = False
    animation_start_phase: int = 0


# appearances.proto (otclient/canary): FrameGroup fixed_frame_group=1,
# id=2, sprite_info=3. FIXED_FRAME_GROUP: OUTFIT_IDLE=0, MOVING=1,
# OBJECT_INITIAL=2.
FRAME_GROUP_OUTFIT_IDLE = 0
FRAME_GROUP_OUTFIT_MOVING = 1
FRAME_GROUP_OBJECT_INITIAL = 2


class _ProtoReader:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.i = 0

    def done(self) -> bool:
        return self.i >= len(self.data)

    def varint(self) -> int:
        shift = 0
        value = 0
        while self.i < len(self.data):
            byte = self.data[self.i]
            self.i += 1
            value |= (byte & 0x7F) << shift
            if not byte & 0x80:
                return value
            shift += 7
        raise ValueError("Truncated varint in appearances.dat")

    def field(self) -> tuple[int, int, Any]:
        key = self.varint()
        number = key >> 3
        wire_type = key & 7
        if wire_type == 0:
            return number, wire_type, self.varint()
        if wire_type == 2:
            length = self.varint()
            payload = self.data[self.i : self.i + length]
            self.i += length
            return number, wire_type, payload
        if wire_type == 5:
            payload = self.data[self.i : self.i + 4]
            self.i += 4
            return number, wire_type, int.from_bytes(payload, "little")
        if wire_type == 1:
            payload = self.data[self.i : self.i + 8]
            self.i += 8
            return number, wire_type, int.from_bytes(payload, "little")
        raise ValueError(f"Unsupported protobuf wire type: {wire_type}")


class AppearanceProvider:
    _shared_lock: ClassVar[threading.RLock] = threading.RLock()
    _shared_cache: ClassVar[dict[tuple[str, int, int], tuple[dict[tuple[int, int], Appearance], dict[int, int]]]] = {}

    def __init__(self, appearances_path: str | Path) -> None:
        self.appearances_path = Path(appearances_path)
        # Object, outfit, effect and missile IDs live in independent numeric
        # namespaces.  OTBM item IDs must always resolve against category 1.
        self._appearances: dict[tuple[int, int], Appearance] = {}
        self._category_counts: dict[int, int] = {}
        self._diagnostics: list[str] = []
        self._loaded = False
        self._load_lock = threading.RLock()

    def load(self) -> None:
        if self._loaded:
            return
        with self._load_lock:
            if self._loaded:
                return
            stat = self.appearances_path.stat()
            key = (str(self.appearances_path.resolve()), stat.st_mtime_ns, stat.st_size)
            with self._shared_lock:
                cached = self._shared_cache.get(key)
                if cached is None:
                    cached = _read_disk_cache(key)
                if cached is None:
                    data = self.appearances_path.read_bytes()
                    reader = _ProtoReader(data)
                    appearances: dict[tuple[int, int], Appearance] = {}
                    category_counts: dict[int, int] = {}
                    while not reader.done():
                        category, wire_type, payload = reader.field()
                        if wire_type != 2 or not isinstance(payload, bytes):
                            continue
                        # message Appearances: object=1, outfit=2, effect=3,
                        # missile=4. El campo 5 (special_meaning_appearance_ids)
                        # comparte field 1 varint (gold_coin_id) y sin guarda
                        # crearia una appearance fantasma en categoria 5.
                        if category not in (1, 2, 3, 4):
                            continue
                        appearance = self._parse_appearance(category, payload)
                        if appearance is not None:
                            appearances[(category, appearance.appearance_id)] = appearance
                            category_counts[category] = category_counts.get(category, 0) + 1
                    cached = (appearances, category_counts)
                    self._shared_cache.clear()
                    self._shared_cache[key] = cached
                    _write_disk_cache(key, cached)
                self._appearances, self._category_counts = cached
                self._loaded = True

    def get(self, appearance_id: int, category: int = 1) -> Appearance | None:
        self.load()
        appearance = self._appearances.get((category, appearance_id))
        if appearance is None:
            self._diagnostics.append(f"missing appearance: category={category} id={appearance_id}")
        return appearance

    def get_appearance(self, appearance_id: int, category: int = 1) -> Appearance | None:
        return self.get(appearance_id, category)

    def has(self, appearance_id: int, category: int = 1) -> bool:
        """Existence check without recording a missing-appearance diagnostic."""
        self.load()
        try:
            key = (int(category), int(appearance_id))
        except (TypeError, ValueError):
            return False
        return key in self._appearances

    def is_loaded(self) -> bool:
        return self._loaded

    def all(self, category: int | None = None) -> tuple[Appearance, ...]:
        self.load()
        if category is None:
            return tuple(self._appearances.values())
        return tuple(
            appearance
            for (appearance_category, _appearance_id), appearance in self._appearances.items()
            if appearance_category == category
        )

    def stats(self, *, load: bool = True) -> dict[str, Any]:
        if load:
            self.load()
        return {
            "appearances": len(self._appearances),
            "categories": dict(self._category_counts),
            "path": str(self.appearances_path),
            "loaded": self._loaded,
        }

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics)

    def _parse_appearance(self, category: int, payload: bytes) -> Appearance | None:
        reader = _ProtoReader(payload)
        appearance_id: int | None = None
        width = height = layers = pattern_x = pattern_y = pattern_z = animation_frames = 1
        frame_group_seen = False
        frame_groups: list[dict[str, Any]] = []
        sprite_ids: list[int] = []
        flags: dict[str, Any] = {}
        animation_phases: tuple[tuple[int, int], ...] = ()
        animation_loop_type = 0
        animation_loop_count = 0
        animation_synchronized = True
        animation_random_start = False
        animation_start_phase = 0

        while not reader.done():
            field, wire_type, value = reader.field()
            if field == 1 and wire_type == 0:
                appearance_id = int(value)
            elif field == 2 and wire_type == 2:
                props = self._parse_frame_group(value)
                frame_groups.append(props)
                continue
            elif field == 3 and wire_type == 2:
                flags.update(self._parse_flags(value))
            elif field == 4 and wire_type == 2:
                # appearances.proto Appearance:4 name (UTF-8 string).
                flags["name"] = bytes(value).decode("utf-8", errors="replace")
            elif field == 5 and wire_type == 2:
                # appearances.proto Appearance:5 description.
                flags["description"] = bytes(value).decode("utf-8", errors="replace")
            elif wire_type == 2:
                flags[f"field_{field}"] = len(value)
            else:
                flags[f"field_{field}"] = value

        # Canary/OTClient do not assume the serialized order of FrameGroup.
        # Objects use OBJECT_INITIAL=2 and outfits use IDLE=0. Taking the
        # first group makes valid objects render unrelated sprites when a
        # client serializes another group first.
        wanted_group = {1: FRAME_GROUP_OBJECT_INITIAL, 2: FRAME_GROUP_OUTFIT_IDLE}.get(category)
        props = next(
            (group for group in frame_groups if group.get("frame_group_fixed") == wanted_group),
            frame_groups[0] if frame_groups else {},
        )
        frame_group_seen = bool(props)
        if props:
                width = props.get("width", width)
                height = props.get("height", height)
                layers = props.get("layers", layers)
                pattern_x = props.get("pattern_x", pattern_x)
                pattern_y = props.get("pattern_y", pattern_y)
                pattern_z = props.get("pattern_z", pattern_z)
                animation_frames = props.get("animation_frames", animation_frames)
                sprite_ids.extend(props.get("sprite_ids", ()))
                animation_phases = props.get("animation_phases", animation_phases)
                animation_loop_type = props.get("animation_loop_type", animation_loop_type)
                animation_loop_count = props.get("animation_loop_count", animation_loop_count)
                animation_synchronized = props.get("animation_synchronized", animation_synchronized)
                animation_random_start = props.get("animation_random_start", animation_random_start)
                animation_start_phase = props.get("animation_start_phase", animation_start_phase)
                if "bounding_square" in props:
                    flags["bounding_square"] = props["bounding_square"]
                if "is_opaque" in props:
                    flags["is_opaque"] = props["is_opaque"]
                if props.get("bounding_box_groups", 0):
                    flags["bounding_box_groups"] = props["bounding_box_groups"]
                if "frame_group_fixed" in props:
                    flags["frame_group_fixed"] = props["frame_group_fixed"]
                if "frame_group_id" in props:
                    flags["frame_group_id"] = props["frame_group_id"]

        if appearance_id is None:
            return None
        return Appearance(
            appearance_id=appearance_id,
            category=category,
            width=width,
            height=height,
            layers=layers,
            pattern_x=pattern_x,
            pattern_y=pattern_y,
            pattern_z=pattern_z,
            animation_frames=animation_frames,
            sprite_ids=tuple(sprite_ids),
            flags=flags,
            animation_phases=animation_phases,
            animation_loop_type=animation_loop_type,
            animation_loop_count=animation_loop_count,
            animation_synchronized=animation_synchronized,
            animation_random_start=animation_random_start,
            animation_start_phase=animation_start_phase,
        )

    def _parse_frame_group(self, payload: bytes) -> dict[str, Any]:
        reader = _ProtoReader(payload)
        props: dict[str, Any] = {}
        while not reader.done():
            field, wire_type, value = reader.field()
            if field == 1 and wire_type == 0:
                # appearances.proto FrameGroup:1 fixed_frame_group.
                props["frame_group_fixed"] = int(value)
            elif field == 2 and wire_type == 0:
                # appearances.proto FrameGroup:2 id.
                props["frame_group_id"] = int(value)
            elif field == 3 and wire_type == 2:
                props.update(self._parse_sprite_info(value))
        return props

    def _parse_sprite_info(self, payload: bytes) -> dict[str, Any]:
        reader = _ProtoReader(payload)
        sprite_ids: list[int] = []
        result: dict[str, Any] = {}
        animation: dict[str, Any] = {}
        bounding_box_groups = 0
        while not reader.done():
            field, wire_type, value = reader.field()
            if field == 1 and wire_type == 0:
                result["pattern_x"] = int(value)
            elif field == 2 and wire_type == 0:
                result["pattern_y"] = int(value)
            elif field == 3 and wire_type == 0:
                result["pattern_z"] = int(value)
            elif field == 4 and wire_type == 0:
                result["layers"] = int(value)
            elif field == 5 and wire_type == 0:
                sprite_ids.append(int(value))
            elif field == 6 and wire_type == 2:
                animation = self._parse_animation(value)
            elif field == 7 and wire_type == 0:
                # appearances.proto SpriteInfo:7 bounding_square.
                result["bounding_square"] = int(value)
            elif field == 8 and wire_type == 0:
                # appearances.proto SpriteInfo:8 is_opaque.
                result["is_opaque"] = bool(value)
            elif field == 9 and wire_type == 2:
                # appearances.proto SpriteInfo:9 bounding_box_per_direction.
                bounding_box_groups += 1
        phases = animation.get("phases", ())
        animation_frames = max(1, len(phases))
        base_count = (
            max(1, result.get("pattern_x", 1))
            * max(1, result.get("pattern_y", 1))
            * max(1, result.get("pattern_z", 1))
            * max(1, result.get("layers", 1))
        )
        if animation_frames == 1 and len(sprite_ids) > base_count:
            animation_frames = max(1, len(sprite_ids) // base_count)
        result["animation_frames"] = animation_frames
        result["sprite_ids"] = tuple(sprite_ids)
        result["bounding_box_groups"] = bounding_box_groups
        result["animation_phases"] = tuple(phases)
        result["animation_loop_type"] = animation.get("loop_type", 0)
        result["animation_loop_count"] = animation.get("loop_count", 0)
        result["animation_synchronized"] = animation.get("synchronized", True)
        result["animation_random_start"] = animation.get("random_start", False)
        result["animation_start_phase"] = animation.get("start_phase", 0)
        return result

    def _parse_animation(self, payload: bytes) -> dict[str, Any]:
        """Parse the Canary SpriteAnimation block.

        Field numbers follow appearances.proto:80-87 exactly: 1
        default_start_phase, 2 synchronized, 3 random_start_phase, 4
        loop_type (ANIMATION_LOOP_TYPE:56-60), 5 loop_count, 6 repeated
        SpritePhase. Unknown fields are ignored so newer exports keep
        parsing.
        """
        reader = _ProtoReader(payload)
        phases: list[tuple[int, int]] = []
        start_phase = 0
        synchronized = True
        random_start = False
        loop_type = 0
        loop_count = 0
        while not reader.done():
            field, wire_type, value = reader.field()
            if field == 1 and wire_type == 0:
                start_phase = max(0, int(value))
            elif field == 2 and wire_type == 0:
                synchronized = bool(value)
            elif field == 3 and wire_type == 0:
                random_start = bool(value)
            elif field == 4 and wire_type == 0:
                loop_type = self._signed_enum(value)
            elif field == 5 and wire_type == 0:
                loop_count = max(0, int(value))
            elif field == 6 and wire_type == 2:
                phase = self._parse_sprite_phase(value)
                if phase is not None:
                    phases.append(phase)
        return {
            "phases": tuple(phases),
            "start_phase": start_phase,
            "synchronized": synchronized,
            "random_start": random_start,
            "loop_type": loop_type,
            "loop_count": loop_count,
        }

    @staticmethod
    def _parse_sprite_phase(payload: bytes) -> tuple[int, int] | None:
        """Parse one Canary SpritePhase: 1 duration_min, 2 duration_max
        (appearances.proto:75-78). Returns None when the block carries no
        duration data."""
        reader = _ProtoReader(payload)
        duration_min = 0
        duration_max = 0
        seen = False
        while not reader.done():
            field, wire_type, value = reader.field()
            if wire_type != 0:
                continue
            if field == 1:
                duration_min = max(0, int(value))
                seen = True
            elif field == 2:
                duration_max = max(0, int(value))
                seen = True
        if not seen:
            return None
        return (duration_min, duration_max)

    @staticmethod
    def _signed_enum(value: int) -> int:
        """Decode a protobuf enum that may hold a negative value.

        ANIMATION_LOOP_TYPE_PINGPONG (-1) is encoded as a 64-bit varint, so
        the raw unsigned read must be converted back to signed.
        """
        value = int(value)
        if value >= 1 << 63:
            value -= 1 << 64
        return value

    def _parse_flags(self, payload: bytes) -> dict[str, Any]:
        reader = _ProtoReader(payload)
        flags: dict[str, Any] = {}
        while not reader.done():
            field, wire_type, value = reader.field()
            # AppearanceFlags field numbers (appearances.proto:122-171). The
            # subtype-relevant ones mirror RME's ItemType: cumulative (6) =
            # stackable, liquidpool (12) = splash, liquidcontainer (19) = fluid
            # container, hang (20) = hangable, hook (21) = hook direction.
            # Etapa 16: container (5), avoid (16), rotate (22) y corpse (42)
            # son bool wire 0 verbatim del proto.
            if wire_type == 0 and field in {2, 3, 4, 5, 6, 12, 13, 14, 15, 16, 18, 19, 20, 22, 24, 25, 28, 29, 39, 42}:
                names = {
                    2: "clip", 3: "bottom", 4: "top", 5: "container", 6: "stackable",
                    12: "splash", 13: "unpass", 14: "unmove", 15: "unsight",
                    16: "avoid", 18: "take", 19: "fluid_container", 20: "hangable",
                    22: "rotate", 24: "dont_hide", 25: "translucent", 28: "lying_object",
                    29: "animate_always", 39: "top_effect", 42: "corpse",
                }
                flags[names[field]] = bool(value)
            if field == 21 and wire_type == 2:
                flags.update(self._parse_hook(value))
            elif field == 26 and wire_type == 2:
                flags.update(self._parse_xy(value))
            elif field == 27 and wire_type == 2:
                flags["elevation"] = self._first_varint(value, 1)
            elif field == 30 and wire_type == 2:
                flags["automap_color"] = self._first_varint(value, 1)
            elif field == 23 and wire_type == 2:
                light = self._parse_light(value)
                if light:
                    flags.update(light)
        return flags

    @staticmethod
    def _parse_hook(payload: bytes) -> dict[str, bool]:
        """Parse AppearanceFlagHook: south=1, east=2 (HOOK_TYPE SOUTH=1,
        EAST=2). RME exposes type.hookSouth / type.hookEast y el renderer
        los lee independientes (tile_renderer.py:599-600, south wins).
        Compat: un payload legacy con solo field 1 = 2 se lee como east."""
        reader = _ProtoReader(payload)
        south = 0
        east = 0
        east_seen = False
        while not reader.done():
            field, wire_type, value = reader.field()
            if wire_type != 0:
                continue
            if field == 1:
                south = int(value)
            elif field == 2:
                east = int(value)
                east_seen = True
        hook_south = south == 1
        hook_east = (east == 2) or (south == 2 and not east_seen)
        return {"hook_south": hook_south, "hook_east": hook_east}

    @staticmethod
    def _parse_light(payload: bytes) -> dict[str, int]:
        reader = _ProtoReader(payload)
        result: dict[str, int] = {}
        while not reader.done():
            field, wire_type, value = reader.field()
            if wire_type != 0:
                continue
            if field == 1:
                result["light_brightness"] = int(value)
            elif field == 2:
                result["light_color"] = int(value)
        return result

    @staticmethod
    def _first_varint(payload: bytes, wanted_field: int) -> int:
        reader = _ProtoReader(payload)
        while not reader.done():
            field, wire_type, value = reader.field()
            if field == wanted_field and wire_type == 0:
                return int(value)
        return 0

    def _parse_xy(self, payload: bytes) -> dict[str, int]:
        reader = _ProtoReader(payload)
        values = {"draw_offset_x": 0, "draw_offset_y": 0}
        while not reader.done():
            field, wire_type, value = reader.field()
            if wire_type != 0:
                continue
            if field == 1:
                values["draw_offset_x"] = int(value)
            elif field == 2:
                values["draw_offset_y"] = int(value)
        return values
