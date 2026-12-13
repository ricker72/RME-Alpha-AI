"""Derive procedural roles from the active appearances object namespace.

This module intentionally learns only metadata and references.  It never
guesses an item id and never writes a map.  The active AppearanceProvider is
the authority for dimensions, flags and sprite references.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


@dataclass(frozen=True)
class AppearanceTemplate:
    appearance_id: int
    role: str
    category: int
    width: int
    height: int
    layers: int
    pattern_x: int
    pattern_y: int
    pattern_z: int
    animation_frames: int
    sprite_ids: tuple[int, ...]
    flags: tuple[str, ...]
    satellites: tuple[str, ...] = ()


def learn_appearance_templates(provider: Any, category: int = 1, catalog: Any | None = None) -> tuple[AppearanceTemplate, ...]:
    """Build deterministic, appearance-backed procedural templates."""
    all_appearances = getattr(provider, "all", None)
    if not callable(all_appearances):
        return ()
    ground_ids: set[int] = set()
    border_ids: set[int] = set()
    wall_ids: set[int] = set()
    doodad_ids: set[int] = set()
    for brush in tuple(getattr(catalog, "brushes", ()) if catalog is not None else ()):
        ground_ids.update(int(value) for value in getattr(brush, "ground_ids", ()) if str(value).isdigit())
        border_ids.update(int(value) for value in getattr(brush, "border_ids", ()) if str(value).isdigit())
        wall_ids.update(int(value) for value in getattr(brush, "wall_ids", ()) if str(value).isdigit())
        doodad_ids.update(int(value) for value in getattr(brush, "doodad_ids", ()) if str(value).isdigit())
    result: list[AppearanceTemplate] = []
    for appearance in all_appearances(category):
        role = _role_for(appearance, ground_ids, border_ids, wall_ids, doodad_ids)
        flags = tuple(sorted(str(key) for key, value in (getattr(appearance, "flags", {}) or {}).items() if value))
        result.append(
            AppearanceTemplate(
                appearance_id=int(appearance.appearance_id),
                role=role,
                category=int(appearance.category),
                width=max(1, int(appearance.width)),
                height=max(1, int(appearance.height)),
                layers=max(1, int(appearance.layers)),
                pattern_x=max(1, int(appearance.pattern_x)),
                pattern_y=max(1, int(appearance.pattern_y)),
                pattern_z=max(1, int(appearance.pattern_z)),
                animation_frames=max(1, int(appearance.animation_frames)),
                sprite_ids=tuple(int(value) for value in appearance.sprite_ids),
                flags=flags,
                satellites=_satellites(role, flags),
            )
        )
    return tuple(result)


def _role_for(appearance: Any, ground_ids: set[int] | None = None, border_ids: set[int] | None = None,
              wall_ids: set[int] | None = None, doodad_ids: set[int] | None = None) -> str:
    appearance_id = int(getattr(appearance, "appearance_id", 0))
    if appearance_id in (ground_ids or set()):
        return "ground"
    if appearance_id in (border_ids or set()):
        return "terrain_detail"
    if appearance_id in (wall_ids or set()):
        return "structure"
    if appearance_id in (doodad_ids or set()):
        return "decoration"
    flags = {str(key).casefold() for key, value in (getattr(appearance, "flags", {}) or {}).items() if value}
    if "full_ground" in flags or "fullbank" in flags:
        return "ground"
    if any(token in flags for token in ("block_solid", "block_projectile", "elevation")):
        return "structure"
    if "automap" in flags or "minimap" in flags:
        return "terrain_detail"
    if int(getattr(appearance, "width", 1)) > 1 or int(getattr(appearance, "height", 1)) > 1:
        return "large_decoration"
    return "decoration"


def _satellites(role: str, flags: Iterable[str]) -> tuple[str, ...]:
    values = set(flags)
    satellites: list[str] = []
    if role == "ground":
        satellites.extend(("border", "transition", "nature", "navigation"))
    if role == "structure":
        satellites.extend(("door", "wall_decoration", "walkable_entrance"))
    if "light" in values:
        satellites.append("light")
    if "rotateable" in values or "rotate" in values:
        satellites.append("rotation")
    return tuple(satellites)


__all__ = ["AppearanceTemplate", "learn_appearance_templates"]
