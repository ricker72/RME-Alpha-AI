from __future__ import annotations

import pytest

from map_biome_orchestrator import (
    MapBiomeOrchestrator,
    ModelRole,
    MapGenerationPlan,
    BiomaTask,
)
from map_generation_pipeline import DesignArea, HierarchicalMapPlan


def _make_plan() -> HierarchicalMapPlan:
    return HierarchicalMapPlan(
        project="demo",
        region="coast",
        town="Venore",
        areas=(
            DesignArea("harbor", "district", "100x100", "100,100,7"),
            DesignArea("center", "town", "120x120", "300,300,7"),
        ),
        style_constraints="organic streets, human-mapper style",
    )


def test_divide_plan_creates_tasks_for_each_area_and_role():
    orch = MapBiomeOrchestrator()
    result = orch.divide_plan(_make_plan())
    assert result.ok, result.message
    plan = result.plan
    assert plan is not None
    task_ids = [t.task_id for t in plan.tasks]
    assert any(t.endswith("-terrain") for t in task_ids)
    assert any(t.endswith("-validation") for t in task_ids)
    roles = {t.role for t in plan.tasks}
    assert roles == {ModelRole.TERRAIN, ModelRole.STRUCTURES, ModelRole.DECORATION, ModelRole.VALIDATION}


def test_divide_plan_invalid_plan_fails():
    orch = MapBiomeOrchestrator()
    bad = HierarchicalMapPlan("", "", "", (), style_constraints="")
    result = orch.divide_plan(bad)
    assert not result.ok
    assert result.blocker == "RME-ORCH-PLAN-INVALID"


def test_next_assignable_starts_with_terrain():
    orch = MapBiomeOrchestrator()
    result = orch.divide_plan(_make_plan())
    plan = result.plan
    pick = orch.next_assignable(plan, frozenset())
    assert pick is not None
    task, _load = pick
    assert task.role == ModelRole.TERRAIN


def test_structures_wait_for_terrain():
    orch = MapBiomeOrchestrator()
    result = orch.divide_plan(_make_plan())
    plan = result.plan
    # Complete the terrain task of the "center" (town) area.
    terrain = [t for t in plan.tasks if t.role == ModelRole.TERRAIN and t.area.name == "center"]
    assert terrain, "expected a center terrain task"
    # Complete every terrain task so structures/decoration can be considered.
    for t in [x for x in plan.tasks if x.role == ModelRole.TERRAIN]:
        plan = orch.mark_completed(plan, t.task_id)
    done = frozenset({t.task_id for t in plan.tasks if t.role == ModelRole.TERRAIN})
    # Now a structures task should be assignable before validation (role order).
    pick = orch.next_assignable(plan, done)
    assert pick is not None
    assert pick[0].role == ModelRole.STRUCTURES
    assert pick[0].area.name == "center"


def test_saturated_role_blocks_new_assignments():
    orch = MapBiomeOrchestrator(max_concurrent_per_role=1)
    result = orch.divide_plan(_make_plan())
    plan = result.plan
    # Assign one terrain task -> the terrain role saturates (max 1).
    terrain = [t for t in plan.tasks if t.role == ModelRole.TERRAIN][0]
    plan = orch.mark_assigned(plan, terrain.task_id)
    load = plan.load_for_role(ModelRole.TERRAIN)
    assert load is not None and load.active_proposals == 1
    assert not load.available
    # While terrain is saturated, nothing that needs terrain can start;
    # structures/decoration depend on terrain of their own area (not done).
    assert orch.next_assignable(plan, frozenset()) is None
    # Completing frees the role and a new terrain task becomes assignable.
    plan = orch.mark_completed(plan, terrain.task_id)
    load = plan.load_for_role(ModelRole.TERRAIN)
    assert load.active_proposals == 0 and load.available
    pick = orch.next_assignable(plan, frozenset({terrain.task_id}))
    assert pick is not None and pick[0].role == ModelRole.TERRAIN


def test_mark_assigned_increments_load_and_mark_completed_decrements():
    orch = MapBiomeOrchestrator()
    result = orch.divide_plan(_make_plan())
    plan = result.plan
    terrain = [t for t in plan.tasks if t.role == ModelRole.TERRAIN][0]
    plan = orch.mark_assigned(plan, terrain.task_id)
    load = plan.load_for_role(ModelRole.TERRAIN)
    assert load.active_proposals == 1
    plan = orch.mark_completed(plan, terrain.task_id)
    load = plan.load_for_role(ModelRole.TERRAIN)
    assert load.active_proposals == 0


def test_is_complete_when_all_tasks_done():
    orch = MapBiomeOrchestrator()
    result = orch.divide_plan(_make_plan())
    plan = result.plan
    assert not orch.is_complete(plan)
    for t in plan.tasks:
        plan = orch.mark_completed(plan, t.task_id)
    assert orch.is_complete(plan)
