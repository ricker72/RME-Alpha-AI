"""Semantic gameplay gates before map materialization."""

from __future__ import annotations

from typing import Any


def validate_gameplay_plan(gameplay: dict[str, Any], blueprint: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    routes = gameplay.get("routes") or gameplay.get("connections")
    if not routes:
        errors.append("at least one player route is required")
    floors = int(blueprint.get("floors", 1) or 1)
    connectors = gameplay.get("vertical_connectors") or blueprint.get("vertical_connectors")
    if floors > 1 and not connectors:
        errors.append("multi-floor blueprint requires vertical connectors")
    monsters = gameplay.get("monsters") or gameplay.get("spawn_policy")
    if monsters and not gameplay.get("density_budget"):
        errors.append("monster gameplay requires density_budget")
    budget = gameplay.get("density_budget") or {}
    if budget:
        maximum = budget.get("max_monsters", budget.get("max_per_area"))
        if maximum is not None and (not isinstance(maximum, int) or maximum < 0):
            errors.append("density budget must be a non-negative integer")
    return {"status": "PASS" if not errors else "BLOCKED", "errors": tuple(errors),
            "rules": ("routes_required", "vertical_connectors_for_multiple_floors", "bounded_monster_density")}


def validate_playability(area_analysis: dict[str, Any], gameplay: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    if area_analysis.get("status") == "BLOCKED":
        errors.append("area analysis is blocked")
    if "walkable_tiles" in area_analysis and int(area_analysis.get("walkable_tiles", 0)) < 1:
        errors.append("area has no walkable tiles")
    ratio = area_analysis.get("accessibility_ratio")
    if ratio is not None and float(ratio) <= 0:
        errors.append("area accessibility ratio is zero")
    budget = gameplay.get("density_budget") or {}
    capacity = area_analysis.get("walkable_tiles")
    maximum = budget.get("max_monsters") if isinstance(budget, dict) else None
    if capacity is not None and maximum is not None and int(maximum) > int(capacity):
        errors.append("monster density exceeds walkable area capacity")
    return {"status": "PASS" if not errors else "BLOCKED", "errors": tuple(errors),
            "rules": ("walkable_capacity", "nonzero_accessibility", "density_capacity")}
