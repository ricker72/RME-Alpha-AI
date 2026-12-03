"""Semantic Planner contract: models describe intent; Core materializes data."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


PHASES = ("intent", "area_analysis", "blueprint", "materials", "gameplay", "validation", "materialization")
FORBIDDEN_KEYS = {"item_id", "ground_id", "wall_id", "otbm_node", "tile_stack", "absolute_coordinates"}


@dataclass(frozen=True)
class SemanticPlan:
    intent: dict[str, Any]
    area_analysis: dict[str, Any] = field(default_factory=dict)
    blueprint: dict[str, Any] = field(default_factory=dict)
    materials: dict[str, Any] = field(default_factory=dict)
    gameplay: dict[str, Any] = field(default_factory=dict)
    validation: dict[str, Any] = field(default_factory=dict)

    def phase_names(self) -> tuple[str, ...]:
        return PHASES

    def validate(self) -> tuple[str, ...]:
        errors: list[str] = []
        if not self.intent:
            errors.append("intent is required")
        if not self.blueprint and not self.area_analysis:
            errors.append("area_analysis or blueprint is required")
        payload = {"intent": self.intent, "area_analysis": self.area_analysis,
                   "blueprint": self.blueprint, "materials": self.materials,
                   "gameplay": self.gameplay, "validation": self.validation}
        forbidden = _find_forbidden(payload)
        errors.extend(f"model cannot provide concrete field: {key}" for key in sorted(forbidden))
        return tuple(errors)

    def to_prompt_context(self) -> dict[str, Any]:
        return {"phases": self.phase_names(), "plan": {
            "intent": self.intent, "area_analysis": self.area_analysis,
            "blueprint": self.blueprint, "materials": self.materials,
            "gameplay": self.gameplay, "validation": self.validation,
        }, "materialization": "certified Core only"}


def _find_forbidden(value: Any, path: str = "") -> set[str]:
    found: set[str] = set()
    if isinstance(value, dict):
        for key, nested in value.items():
            normalized = str(key).casefold()
            if normalized in FORBIDDEN_KEYS:
                found.add(str(key))
            found.update(_find_forbidden(nested, f"{path}.{key}"))
    elif isinstance(value, (list, tuple)):
        for nested in value:
            found.update(_find_forbidden(nested, path))
    return found


def compile_semantic_plan(value: dict[str, Any]) -> SemanticPlan:
    blueprint = dict(value.get("blueprint") or {})
    top_level_layers = value.get("construction_layers") or value.get("layers")
    if top_level_layers is not None and "layers" not in blueprint:
        blueprint["layers"] = tuple(str(layer) for layer in top_level_layers)
    plan = SemanticPlan(
        intent=dict(value.get("intent") or value.get("analysis") or {}),
        area_analysis=dict(value.get("area_analysis") or {}),
        blueprint=blueprint,
        materials=dict(value.get("materials") or value.get("material_plan") or {}),
        gameplay=dict(value.get("gameplay") or {}),
        validation=dict(value.get("validation") or value.get("validation_plan") or {}),
    )
    errors = plan.validate()
    if errors:
        raise ValueError("Invalid semantic Planner plan: " + "; ".join(errors))
    return plan
