from __future__ import annotations

from dataclasses import replace
from typing import Any

from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack


class CreatureSpawnBrushEngine:
    """Apply the placement constraints used by RME creature/spawn brushes.

    The Workspace tile model currently owns one creature and one spawn record per
    tile. This engine therefore rejects an occupied monster tile instead of
    pretending to support RME's multi-monster vector.
    """

    MAX_SPAWN_TIME = 3600

    @classmethod
    def apply(
        cls,
        stack: TileStack,
        tool: str,
        context: str,
        coord: TileCoord,
    ) -> CoreOperationResult:
        parsed = cls._parse_context(context)
        if not parsed.ok:
            return parsed
        options = parsed.payload
        kind = "npc" if tool.endswith("npc") else "monster"

        if stack.ground_id is None:
            return CoreOperationResult(False, "Creature and spawn brushes require a ground tile")
        if tool.startswith("spawn-"):
            return cls._place_spawn(stack, kind, options, coord)
        return cls._place_creature(stack, kind, options, coord)

    @classmethod
    def _place_spawn(
        cls,
        stack: TileStack,
        kind: str,
        options: dict[str, Any],
        coord: TileCoord,
    ) -> CoreOperationResult:
        if stack.spawn is not None:
            return CoreOperationResult(False, "This tile already owns a spawn center")
        radius = max(1, int(options["size"]))
        spawn = {
            "kind": kind,
            "x": coord.x,
            "y": coord.y,
            "z": coord.z,
            "radius": radius,
            "spawntime": options["time"],
        }
        if kind == "monster":
            spawn["density"] = options["density"]
            spawn["candidates"] = tuple(options["candidates"])
        return CoreOperationResult(True, f"{kind.title()} spawn placed", replace(stack, spawn=spawn))

    @classmethod
    def _place_creature(
        cls,
        stack: TileStack,
        kind: str,
        options: dict[str, Any],
        coord: TileCoord,
    ) -> CoreOperationResult:
        if not stack.walkable:
            return CoreOperationResult(False, "Creature brushes require a walkable tile")
        if kind == "monster" and (stack.protection_zone or bool(int(stack.flags) & 0x0001)):
            return CoreOperationResult(False, "Monster brushes cannot draw in a protection zone")

        existing = stack.creature if isinstance(stack.creature, dict) else None
        if kind == "monster" and existing is not None:
            existing_name = str(existing.get("name", "")).casefold()
            if existing_name == str(options["name"]).casefold():
                return CoreOperationResult(False, "The same monster is already present on this tile")
            return CoreOperationResult(
                False,
                "Workspace cannot losslessly store multiple monsters on one tile yet",
                blocker="RME-MULTI-MONSTER-MODEL",
            )

        spawn = stack.spawn
        if spawn is None:
            spawn = {
                "kind": kind,
                "x": coord.x,
                "y": coord.y,
                "z": coord.z,
                "radius": 1,
                "spawntime": options["time"],
            }
        elif isinstance(spawn, dict) and str(spawn.get("kind", kind)) != kind:
            return CoreOperationResult(False, f"Tile belongs to a {spawn.get('kind')} spawn")

        creature = {
            "name": options["name"],
            "kind": kind,
            "x": coord.x,
            "y": coord.y,
            "z": coord.z,
            "spawntime": options["time"],
        }
        return CoreOperationResult(
            True,
            f"{kind.title()} placed",
            replace(stack, creature=creature, spawn=spawn),
        )

    @classmethod
    def _parse_context(cls, context: str) -> CoreOperationResult:
        parts = context.split(":")
        name = parts[2].strip() if len(parts) > 2 else ""
        raw = {
            part.split("=", 1)[0]: part.split("=", 1)[1]
            for part in parts[3:]
            if "=" in part
        }
        candidates = tuple(value for value in raw.get("candidates", "").split("|") if value)
        if not name and candidates:
            name = candidates[0]
        if not name:
            return CoreOperationResult(False, "Select a creature first")
        try:
            spawn_time = min(cls.MAX_SPAWN_TIME, max(0, int(raw.get("time", 60))))
            size = max(1, int(raw.get("size", 1)))
            density = min(3600, max(0, int(raw.get("density", 100))))
        except ValueError:
            return CoreOperationResult(False, "Invalid creature brush numeric option")
        return CoreOperationResult(
            True,
            "Creature context parsed",
            {
                "name": name,
                "time": spawn_time,
                "size": size,
                "density": density,
                "candidates": candidates or (name,),
            },
        )
