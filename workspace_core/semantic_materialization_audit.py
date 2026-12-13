"""Post-commit audit for semantic materialization.

The auditor reads the resulting TileStacks; it never trusts the planner
payload as evidence that a layer was actually written.
"""

from __future__ import annotations

from typing import Any, Iterable


def audit_materialized_area(
    coords: Iterable[Any],
    layers: Iterable[str],
    stacks: Iterable[Any],
    house_records: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    targets = tuple(coords)
    values = tuple(stacks)
    requested = tuple(str(layer) for layer in layers)
    errors: list[str] = []
    if len(values) != len(targets):
        errors.append("audit stack count does not match certified selection")

    def items_with_role(role: str, *, structural: bool = False) -> int:
        count = 0
        for stack in values:
            for item in getattr(stack, "items", ()) or ():
                if isinstance(item, dict) and item.get("role") == role and (not structural or item.get("structural")):
                    count += 1
        return count

    if "ground" in requested and not all(getattr(stack, "ground_id", None) is not None for stack in values):
        errors.append("ground layer missing from one or more target tiles")
    wall_count = sum(
        1
        for stack in values
        for item in getattr(stack, "items", ()) or ()
        if isinstance(item, dict)
        and str(item.get("role", "")).startswith("wall_")
        and item.get("structural")
    )
    if "walls" in requested and wall_count == 0:
        errors.append("walls layer left no certified structural placements")
    if "doodads" in requested and items_with_role("doodad") == 0:
        errors.append("doodads layer left no certified doodad placements")
    if "vertical_connectors" in requested and items_with_role("item") + items_with_role("doodad") == 0:
        errors.append("vertical connector layer left no certified item")

    house = None
    if "houses" in requested:
        house_ids = {getattr(stack, "house_id", None) for stack in values if getattr(stack, "house_id", None) is not None}
        records = tuple(house_records)
        house = next((record for record in records if int(record.get("house_id", 0) or 0) in house_ids), None)
        if len(house_ids) != 1 or house is None:
            errors.append("house layer has no matching certified metadata record")
        else:
            entrance = (int(house.get("x", 0)), int(house.get("y", 0)), int(house.get("z", 0)))
            if not any(
                (coord.x, coord.y, coord.z) == entrance and bool(getattr(stack, "walkable", False))
                for coord, stack in zip(targets, values)
            ):
                errors.append("house metadata entrance is not a walkable materialized tile")

    return {
        "status": "PASS" if not errors else "BLOCKED",
        "errors": tuple(errors),
        "layers": requested,
        "tile_count": len(values),
        "house": house,
    }
