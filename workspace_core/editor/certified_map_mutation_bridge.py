from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Callable, Iterable

from workspace_core.interfaces import TileStack


@dataclass(frozen=True)
class MutationBridgeReport:
    applied: int
    removed: int
    diagnostics: tuple[str, ...]


class CertifiedMapMutationBridge:
    """Copy-on-write bridge from editable TileStacks to certified WorldModel tiles."""

    def __init__(self, tile_factory: Callable[..., Any]) -> None:
        self._tile_factory = tile_factory

    def apply(
        self,
        world_model: Any,
        entries: Iterable[tuple[tuple[int, int, int], TileStack | None]],
    ) -> MutationBridgeReport:
        tiles = getattr(world_model, "tiles", None)
        if not isinstance(tiles, dict):
            raise TypeError("Certified WorldModel does not expose a mutable tiles dictionary")
        applied = 0
        removed = 0
        diagnostics: list[str] = []
        missing = object()
        journal: dict[str, Any] = {}
        try:
            for coord_key, stack in entries:
                key = (
                    f"{coord_key[0]}:{coord_key[1]}:{coord_key[2]}"
                    if stack is None
                    else f"{stack.coord.x}:{stack.coord.y}:{stack.coord.z}"
                )
                if key not in journal:
                    journal[key] = tiles.get(key, missing)
                if stack is None or (stack.ground_id is None and not stack.items):
                    if key in tiles:
                        tiles.pop(key)
                        removed += 1
                    continue
                tile = copy.deepcopy(tiles.get(key)) if key in tiles else self._tile_factory(
                    x=stack.coord.x,
                    y=stack.coord.y,
                    z=stack.coord.z,
                )
                tile.ground = str(stack.ground_id or 0)
                tile.items = [self._normalize_item(item) for item in stack.items]
                tile.spawn = copy.deepcopy(stack.spawn)
                tile.creature = copy.deepcopy(stack.creature)
                tile.flags = int(stack.flags)
                if stack.house_id is not None:
                    setattr(tile, "house_id", int(stack.house_id))
                tiles[key] = tile
                applied += 1
        except Exception:
            for key, previous in journal.items():
                if previous is missing:
                    tiles.pop(key, None)
                else:
                    tiles[key] = previous
            raise
        diagnostics.append(f"world_model_tiles_synchronized={applied}")
        diagnostics.append(f"world_model_tiles_removed={removed}")
        diagnostics.append(f"world_model_patch_journal={len(journal)}")
        return MutationBridgeReport(applied, removed, tuple(diagnostics))

    @classmethod
    def _normalize_item(cls, item: Any) -> Any:
        if not isinstance(item, dict):
            return copy.deepcopy(item)
        normalized = {
            key: copy.deepcopy(value)
            for key, value in item.items()
            if key not in {"role", "source", "structural", "decorative"}
        }
        attributes = normalized.pop("attributes", None)
        if isinstance(attributes, dict):
            names = {
                0x04: "action_id",
                0x05: "unique_id",
                0x06: "text",
                0x07: "description",
                0x0F: "count",
                0x10: "duration",
                0x11: "decaying_state",
                0x13: "written_by",
                0x16: "charges",
            }
            for key, value in attributes.items():
                try:
                    attribute = int(key)
                except (TypeError, ValueError):
                    continue
                name = names.get(attribute)
                if name and name not in normalized:
                    normalized[name] = copy.deepcopy(value)
        children = normalized.get("children")
        if isinstance(children, (list, tuple)):
            normalized["children"] = [cls._normalize_item(child) for child in children]
        return normalized
