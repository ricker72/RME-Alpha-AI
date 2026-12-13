import pytest

from workspace_core.planner_contract import compile_semantic_plan


def test_semantic_plan_has_ordered_phases():
    plan = compile_semantic_plan({"intent": {"type": "dungeon"}, "blueprint": {"rooms": []}})
    assert plan.phase_names()[:3] == ("intent", "area_analysis", "blueprint")


def test_models_cannot_supply_item_ids():
    with pytest.raises(ValueError, match="item_id"):
        compile_semantic_plan({"intent": {"type": "dungeon"}, "blueprint": {"item_id": 123}})


def test_top_level_construction_layers_are_normalized_into_blueprint():
    plan = compile_semantic_plan({
        "intent": {"type": "terrain"},
        "construction_layers": ["ground"],
        "area_analysis": {"status": "PASS"},
    })
    assert plan.blueprint["layers"] == ("ground",)
