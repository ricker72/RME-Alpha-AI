"""Ordered semantic construction plan; concrete brush execution remains in Core."""

from __future__ import annotations

from typing import Any


CONSTRUCTION_ORDER = (
    "ground", "borders", "walls", "vertical_connectors", "liquids",
    "doodads", "decoration", "houses", "gameplay_metadata",
)


def compile_construction_layers(blueprint: dict[str, Any], materials: dict[str, Any]) -> dict[str, Any]:
    requested = blueprint.get("layers") or ("ground",)
    requested = tuple(str(value) for value in requested)
    unknown = tuple(value for value in requested if value not in CONSTRUCTION_ORDER)
    if unknown:
        return {"status": "BLOCKED", "reason": "unknown construction layer", "unknown": unknown}
    positions = {value: index for index, value in enumerate(CONSTRUCTION_ORDER)}
    if tuple(sorted(requested, key=positions.get)) != requested:
        return {"status": "BLOCKED", "reason": "construction layers are out of order", "order": requested}
    if "ground" not in requested:
        return {"status": "BLOCKED", "reason": "ground layer is required"}
    required_roles = {"ground": ("ground",), "walls": ("wall", "walls")}
    missing_roles = tuple(
        layer for layer, aliases in required_roles.items()
        if layer in requested and not any(alias in materials for alias in aliases)
    )
    if missing_roles:
        return {"status": "BLOCKED", "reason": "missing certified material role", "roles": missing_roles}
    return {
        "status": "PASS", "order": requested,
        "layers": tuple({"name": layer, "material": next((materials.get(alias) for alias in required_roles.get(layer, (layer,)) if alias in materials), materials.get(layer))} for layer in requested),
        "execution_policy": "Each layer is applied through its certified brush engine inside one transaction.",
    }
