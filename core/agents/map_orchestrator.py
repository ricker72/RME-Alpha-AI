"""
core.agents.map_orchestrator — Multi-agent map generation orchestrator.

Divides a human-mapper plan into scoped biome areas and assigns each area to a
specialized AI model role (terrain, structures, decoration, validation) so no
single model is saturated and every task is bounded by certified rules.

This module never mutates the map or writes tile stacks: it only plans, assigns,
tracks load and assembles staged proposals for the certified pipeline.

Architecture (workspace-aligned):
    HierarchicalMapPlan -> divide_plan() -> MapGenerationPlan
                                     -> next_assignable() -> (task, model_load)
                                     -> mark_assigned() / mark_completed()

Model roles:
    terrain      -> grounds, heights, water, transitions, borders
    structures   -> houses, walls, roofs, doors, dungeons
    decoration   -> nature, flowers, stones, furniture, doodads
    validation   -> critic / reachability / OTBM review of other roles
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace as dataclass_replace
from enum import Enum
from typing import Iterable


class ModelRole(str, Enum):
    TERRAIN = "terrain"
    STRUCTURES = "structures"
    DECORATION = "decoration"
    VALIDATION = "validation"


ROLE_STAGES: dict[ModelRole, tuple[str, ...]] = {
    ModelRole.TERRAIN: ("terrain", "boundaries"),
    ModelRole.STRUCTURES: ("structures", "interiors", "dungeons"),
    ModelRole.DECORATION: ("decoration",),
    ModelRole.VALIDATION: ("validation",),
}

DEFAULT_ROLE_ORDER = (ModelRole.TERRAIN, ModelRole.STRUCTURES, ModelRole.DECORATION, ModelRole.VALIDATION)


@dataclass(frozen=True)
class ModelLoad:
    """Current load of one model role. Used to avoid saturating a single model."""

    role: ModelRole
    active_proposals: int = 0
    max_concurrent: int = 1
    max_tiles_per_proposal: int = 20_000
    completed_areas: tuple[str, ...] = ()
    blocked: bool = False

    @property
    def available(self) -> bool:
        return not self.blocked and self.active_proposals < self.max_concurrent

    @property
    def utilization(self) -> float:
        if self.max_concurrent <= 0:
            return 0.0
        return round(self.active_proposals / self.max_concurrent * 100.0, 1)


@dataclass(frozen=True)
class DesignArea:
    """One scoped area of a map plan."""

    name: str
    kind: str
    scope: str  # e.g. "100x100" or "district"
    coordinates: str  # e.g. "100,100,7"


@dataclass(frozen=True)
class BiomaTask:
    """One bounded generation task assigned to a specialized model role."""

    task_id: str
    area: DesignArea
    role: ModelRole
    stages: tuple[str, ...]
    style_constraints: str
    max_tiles: int
    depends_on: tuple[str, ...] = ()
    status: str = "pending"  # pending | assigned | completed | blocked | rejected

    def can_start(self, completed: frozenset[str]) -> bool:
        return self.status == "pending" and all(d in completed for d in self.depends_on)


@dataclass(frozen=True)
class MapGenerationPlan:
    """The full divided plan: one task per (area, role) with dependencies."""

    project: str
    region: str
    town: str
    tasks: tuple[BiomaTask, ...]
    model_loads: tuple[ModelLoad, ...]
    style_constraints: str

    def task_by_id(self, task_id: str) -> BiomaTask | None:
        for task in self.tasks:
            if task.task_id == task_id:
                return task
        return None

    def load_for_role(self, role: ModelRole) -> ModelLoad | None:
        for load in self.model_loads:
            if load.role == role:
                return load
        return None

    def pending_tasks(self, completed: frozenset[str]) -> tuple[BiomaTask, ...]:
        return tuple(t for t in self.tasks if t.can_start(completed))

    def available_roles(self) -> tuple[ModelLoad, ...]:
        return tuple(l for l in self.model_loads if l.available)

    def validate(self) -> tuple[str, ...]:
        errors: list[str] = []
        for label, value in (("project", self.project), ("region", self.region), ("town", self.town)):
            if not value.strip():
                errors.append(f"missing {label}")
        if not self.tasks:
            errors.append("at least one task is required")
        for task in self.tasks:
            if not task.task_id.strip():
                errors.append("task requires task_id")
            if not task.area.name.strip():
                errors.append(f"task {task.task_id} requires area name")
        return tuple(errors)


@dataclass(frozen=True)
class OrchestratorResult:
    ok: bool
    plan: MapGenerationPlan | None = None
    message: str = ""
    blocker: str | None = None


class MapBiomeOrchestrator:
    """Assigns each area/stage of a map plan to a specialized model role with
    bounded concurrency so no single model is saturated."""

    def __init__(
        self,
        max_concurrent_per_role: int = 1,
        max_tiles_per_proposal: int = 20_000,
    ) -> None:
        self._max_concurrent_per_role = max(1, int(max_concurrent_per_role))
        self._max_tiles_per_proposal = max(1_000, int(max_tiles_per_proposal))

    def divide_plan(
        self,
        project: str,
        region: str,
        town: str,
        areas: Iterable[DesignArea],
        style_constraints: str,
    ) -> OrchestratorResult:
        """Split a hierarchical plan into per-area, per-role tasks."""
        areas_tuple = tuple(areas)
        # Build tasks first so validation can check them.
        tasks: list[BiomaTask] = []
        for area_index, area in enumerate(areas_tuple):
            max_tiles = self._estimate_area_tiles(area.scope, self._max_tiles_per_proposal)
            for role in DEFAULT_ROLE_ORDER:
                if not self._role_applies_to_area(role, area):
                    continue
                task_id = f"task-{area_index:02d}-{role.value}"
                stages = ROLE_STAGES[role]
                depends_on: tuple[str, ...] = ()
                if role != ModelRole.TERRAIN:
                    terrain_task = f"task-{area_index:02d}-terrain"
                    if any(t.task_id == terrain_task for t in tasks):
                        depends_on = (terrain_task,)
                if role == ModelRole.VALIDATION:
                    depends_on = tuple(
                        t.task_id
                        for t in tasks
                        if t.area.name == area.name and t.role != ModelRole.VALIDATION
                    )
                tasks.append(
                    BiomaTask(
                        task_id=task_id,
                        area=area,
                        role=role,
                        stages=stages,
                        style_constraints=style_constraints,
                        max_tiles=max_tiles,
                        depends_on=depends_on,
                    )
                )

        if not tasks:
            return OrchestratorResult(
                False,
                message="No assignable tasks derived from plan areas",
                blocker="RME-ORCH-NO-TASKS",
            )

        # Validate project/region/town/fields before assembling the plan.
        errors: list[str] = []
        for label, value in (("project", project), ("region", region), ("town", town)):
            if not value.strip():
                errors.append(f"missing {label}")
        if not style_constraints.strip():
            errors.append("style profile constraints are required")
        if errors:
            return OrchestratorResult(
                False,
                message="Planner plan blocked: " + "; ".join(errors),
                blocker="RME-ORCH-PLAN-INVALID",
            )

        full_plan = MapGenerationPlan(
            project=project,
            region=region,
            town=town,
            tasks=tuple(tasks),
            model_loads=tuple(
                ModelLoad(
                    role=role,
                    max_concurrent=self._max_concurrent_per_role,
                    max_tiles_per_proposal=self._max_tiles_per_proposal,
                )
                for role in DEFAULT_ROLE_ORDER
            ),
            style_constraints=style_constraints,
        )
        return OrchestratorResult(
            True,
            plan=full_plan,
            message=f"Divided into {len(tasks)} bounded tasks across {len(full_plan.model_loads)} model roles",
        )

    def next_assignable(
        self,
        plan: MapGenerationPlan,
        completed: frozenset[str] | None = None,
    ) -> tuple[BiomaTask, ModelLoad] | None:
        """Pick the next (task, model_load) pair respecting dependencies and model load.

        Prefers the least-utilized available role in logical role order
        (terrain -> structures -> decoration -> validation).
        """
        done = completed or frozenset()
        candidates: list[tuple[BiomaTask, ModelLoad]] = []
        for task in plan.pending_tasks(done):
            load = plan.load_for_role(task.role)
            if load is None or not load.available:
                continue
            candidates.append((task, load))
        if not candidates:
            return None
        role_order = {role: i for i, role in enumerate(DEFAULT_ROLE_ORDER)}
        candidates.sort(
            key=lambda pair: (
                role_order.get(pair[0].role, 99),
                pair[1].utilization,
                pair[0].task_id,
            )
        )
        return candidates[0]

    def mark_assigned(self, plan: MapGenerationPlan, task_id: str) -> MapGenerationPlan:
        """Return a plan with the task marked assigned and its role load incremented."""
        tasks = []
        loads = []
        for task in plan.tasks:
            if task.task_id == task_id:
                tasks.append(dataclass_replace(task, status="assigned"))
            else:
                tasks.append(task)
        for load in plan.model_loads:
            if any(t.task_id == task_id and t.role == load.role for t in tasks):
                loads.append(dataclass_replace(load, active_proposals=load.active_proposals + 1))
            else:
                loads.append(load)
        return MapGenerationPlan(
            plan.project, plan.region, plan.town, tuple(tasks), tuple(loads), plan.style_constraints
        )

    def mark_completed(self, plan: MapGenerationPlan, task_id: str) -> MapGenerationPlan:
        """Return a plan with the task completed and its role load decremented."""
        tasks = []
        loads = []
        for task in plan.tasks:
            if task.task_id == task_id:
                tasks.append(dataclass_replace(task, status="completed"))
            else:
                tasks.append(task)
        for load in plan.model_loads:
            if any(t.task_id == task_id and t.role == load.role for t in tasks):
                loads.append(
                    dataclass_replace(
                        load,
                        active_proposals=max(0, load.active_proposals - 1),
                        completed_areas=(*load.completed_areas, task_id),
                    )
                )
            else:
                loads.append(load)
        return MapGenerationPlan(
            plan.project, plan.region, plan.town, tuple(tasks), tuple(loads), plan.style_constraints
        )

    def is_complete(self, plan: MapGenerationPlan) -> bool:
        return all(t.status in ("completed", "rejected") for t in plan.tasks)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _role_applies_to_area(role: ModelRole, area: DesignArea) -> bool:
        scope = (area.scope + " " + area.kind + " " + area.name).lower()
        if role == ModelRole.TERRAIN:
            return True
        if role == ModelRole.STRUCTURES:
            return any(k in scope for k in ("town", "village", "house", "building", "dungeon", "temple", "structure", "interior"))
        if role == ModelRole.DECORATION:
            return any(k in scope for k in ("nature", "forest", "garden", "plaza", "street", "decoration", "wilderness", "town", "village"))
        if role == ModelRole.VALIDATION:
            return True
        return False

    @staticmethod
    def _estimate_area_tiles(scope: str, cap: int) -> int:
        import re
        match = re.search(r"(\d+)\s*[x×]\s*(\d+)", scope)
        if match:
            try:
                tiles = int(match.group(1)) * int(match.group(2))
            except ValueError:
                tiles = cap
        else:
            tiles = 50 * 50
        return max(1, min(tiles, cap))
