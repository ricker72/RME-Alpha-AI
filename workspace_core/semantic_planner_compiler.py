"""Deterministic phase compiler between model output and certified Core."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from workspace_core.planner_contract import PHASES, SemanticPlan, compile_semantic_plan


@dataclass(frozen=True)
class CompiledPlan:
    plan: SemanticPlan
    phase_status: dict[str, str]
    gates: dict[str, bool]

    @property
    def materialization_ready(self) -> bool:
        return all(self.gates.values())


def compile_for_materialization(value: dict[str, Any]) -> CompiledPlan:
    plan = compile_semantic_plan(value)
    from workspace_core.intent_classifier import classify_intent
    intent_result = classify_intent(plan.intent, plan.blueprint, plan.gameplay)
    plan.intent["classification"] = intent_result
    from workspace_core.intent_layer_gate import validate_intent_layers
    layer_policy = validate_intent_layers(intent_result, plan.blueprint)
    phase_values = {
        "intent": plan.intent,
        "area_analysis": plan.area_analysis,
        "blueprint": plan.blueprint,
        "materials": plan.materials,
        "gameplay": plan.gameplay,
        "validation": plan.validation,
    }
    missing = [phase for phase in PHASES[:-1] if not phase_values[phase]]
    if missing:
        raise ValueError("Planner phases missing before materialization: " + ", ".join(missing))
    gates = {
        "semantic_contract": True,
        "intent_classified": intent_result["status"] == "PASS",
        "intent_layers": layer_policy["status"] == "PASS",
        "area_analyzed": bool(plan.area_analysis.get("status", "") in {"PASS", "READY"} or plan.area_analysis),
        "blueprint_ready": bool(plan.blueprint),
        "materials_semantic": not _contains_concrete_ids(plan.materials),
        "gameplay_ready": bool(plan.gameplay),
        "validation_ready": bool(plan.validation),
    }
    from workspace_core.construction_layers import compile_construction_layers
    layer_result = compile_construction_layers(plan.blueprint, plan.materials)
    gates["construction_order"] = layer_result["status"] == "PASS"
    from workspace_core.gameplay_plan import validate_gameplay_plan
    gameplay_result = validate_gameplay_plan(plan.gameplay, plan.blueprint)
    gates["gameplay_rules"] = gameplay_result["status"] == "PASS"
    from workspace_core.gameplay_plan import validate_playability
    playability_result = validate_playability(plan.area_analysis, plan.gameplay)
    gates["playability"] = playability_result["status"] == "PASS"
    status = {phase: "READY" for phase in PHASES[:-1]}
    status["intent"] = "READY" if gates["intent_classified"] else "BLOCKED"
    status["intent_layers"] = "READY" if gates["intent_layers"] else "BLOCKED"
    status["materialization"] = "READY" if all(gates.values()) else "BLOCKED"
    status["construction_layers"] = "READY" if gates["construction_order"] else "BLOCKED"
    status["gameplay_rules"] = "READY" if gates["gameplay_rules"] else "BLOCKED"
    status["playability"] = "READY" if gates["playability"] else "BLOCKED"
    return CompiledPlan(plan, status, gates)


def _contains_concrete_ids(value: Any) -> bool:
    if isinstance(value, dict):
        return any(str(key).casefold().endswith("_id") or _contains_concrete_ids(nested) for key, nested in value.items())
    if isinstance(value, (list, tuple)):
        return any(_contains_concrete_ids(nested) for nested in value)
    return False
