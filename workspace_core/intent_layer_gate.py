"""Required construction layers derived from classified planner intent."""

from __future__ import annotations

from typing import Any, Iterable


REQUIRED_LAYERS = {
    "terrain": ("ground",),
    "architecture": ("ground", "walls"),
    "gameplay": ("ground",),
    "decoration": ("ground", "doodads"),
    "connectivity": ("ground", "vertical_connectors"),
    "mixed": ("ground",),
}


def validate_intent_layers(classification: dict[str, Any], blueprint: dict[str, Any]) -> dict[str, Any]:
    category = str(classification.get("category", "ambiguous"))
    required = set(REQUIRED_LAYERS.get(category, ()))
    requested = tuple(str(value) for value in (blueprint.get("layers") or ()))
    missing = tuple(sorted(required.difference(requested)))
    if not required:
        return {"status": "BLOCKED", "category": category, "required": (), "requested": requested, "missing": (), "reason": "intent has no layer policy"}
    if missing:
        return {"status": "BLOCKED", "category": category, "required": tuple(sorted(required)), "requested": requested, "missing": missing, "reason": "intent requires construction layers"}
    return {"status": "PASS", "category": category, "required": tuple(sorted(required)), "requested": requested, "missing": ()}
