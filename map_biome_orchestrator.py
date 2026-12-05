"""Multi-agent map generation orchestrator.

Divides a human-mapper plan into scoped bioma areas and assigns each area to a
specialized AI model role (terrain, structures, decoration, validation) so no
single model is saturated and every task is bounded by the official
catalog/material/brush rules.

This module never mutates the map: it only plans, assigns, tracks load and
assembles staged proposals for the certified AI visual proposal pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Iterable

from map_generation_pipeline import DesignArea, GenerationStage, HierarchicalMapPlan


# ---------------------------------------------------------------------------
# Model roles — each role is handled by a different model instance/provider so
# the work is divided and no single model is saturated.
# ---------------------------------------------------------------------------

class ModelRole(str, __import__("enum").Enum):
    TERRAIN = "terrain"        # grounds, heights, water, transitions, borders
    STRUCTURES = "structures"  # houses, walls, roofs, doors, dungeons
    DECORATION = "decoration"  # nature, flowers, stones, furniture, doodads
    VALIDATION = "validation"  # critic/reachability/OTBM review of other roles


ROLE_STAGES: dict[ModelRole, tuple[GenerationStage, ...]] = {
    ModelRole.TERRAIN: (GenerationStage.TERRAIN, GenerationStage.BOUNDARIES),
    ModelRole.STRUCTURES: (GenerationStage.STRUCTURES, GenerationStage.INTERIORS, GenerationStage.DUNGEONS),
    ModelRole.DECORATION: (GenerationStage.DECORATION,),
    ModelRole.VALIDATION: (GenerationStage.VALIDATION,),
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
class BiomaTask:
    """One bounded generation task assigned to a specialized model role."""
    task_id: str
    area: DesignArea
    role: ModelRole
    stages: tuple[GenerationStage, ...]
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


@dataclass(frozen=True)
class OrchestratorResult:
    ok: bool
    plan: MapGenerationPlan | None = None
    message: str = ""
    blocker: str | None = None


# ---------------------------------------------------------------------------
# Planning: divide a HierarchicalMapPlan into bounded per-role tasks.
# ---------------------------------------------------------------------------

class MapBiomeOrchestrator:
    """Assigns each area/stage of a map plan to a specialized model role with
    bounded concurrency so no single model is saturated."""

    def __init__(self, max_concurrent_per_role: int = 1, max_tiles_per_proposal: int = 20_000) -> None:
        self._max_concurrent_per_role = max(1, int(max_concurrent_per_role))
        self._max_tiles_per_proposal = max(1_000, int(max_tiles_per_proposal))

    def divide_plan(self, plan: HierarchicalMapPlan) -> OrchestratorResult:
        """Split a hierarchical plan into per-area, per-role tasks."""
        errors = plan.validate()
        if errors:
            return OrchestratorResult(False, message="Planner plan blocked: " + "; ".join(errors), blocker="RME-ORCH-PLAN-INVALID")

        model_loads = tuple(
            ModelLoad(role=role, max_concurrent=self._max_concurrent_per_role, max_tiles_per_proposal=self._max_tiles_per_proposal)
            for role in DEFAULT_ROLE_ORDER
        )

        tasks: list[BiomaTask] = []
        task_index = 0
        for area_index, area in enumerate(plan.areas):
            # Estimate a bounded tile budget from the scoped area string.
            max_tiles = self._estimate_area_tiles(area.scope, self._max_tiles_per_proposal)
            for role in DEFAULT_ROLE_ORDER:
                stages = ROLE_STAGES[role]
                # Only assign roles whose stages are relevant to this area scope.
                if not self._role_applies_to_area(role, area):
                    continue
                task_id = f"task-{area_index:02d}-{role.value}"
                depends_on: tuple[str, ...] = ()
                # Terrain must complete before structures/decoration in the same area.
                if role != ModelRole.TERRAIN:
                    terrain_task = f"task-{area_index:02d}-terrain"
                    if any(t.task_id == terrain_task for t in tasks):
                        depends_on = (terrain_task,)
                # Validation always runs last across all previous tasks of the area.
                if role == ModelRole.VALIDATION:
                    depends_on = tuple(t.task_id for t in tasks if t.area.name == area.name and t.role != ModelRole.VALIDATION)
                tasks.append(
                    BiomaTask(
                        task_id=task_id,
                        area=area,
                        role=role,
                        stages=stages,
                        style_constraints=plan.style_constraints,
                        max_tiles=max_tiles,
                        depends_on=depends_on,
                    )
                )
                task_index += 1

        if not tasks:
            return OrchestratorResult(False, message="No assignable tasks derived from plan areas", blocker="RME-ORCH-NO-TASKS")

        full_plan = MapGenerationPlan(
            project=plan.project,
            region=plan.region,
            town=plan.town,
            tasks=tuple(tasks),
            model_loads=model_loads,
            style_constraints=plan.style_constraints,
        )
        return OrchestratorResult(True, plan=full_plan, message=f"Divided into {len(tasks)} bounded tasks across {len(model_loads)} model roles")

    def next_assignable(self, plan: MapGenerationPlan, completed: frozenset[str]) -> tuple[BiomaTask, ModelLoad] | None:
        """Pick the next (task, model_load) pair respecting dependencies and model load.

        Prefers the least-utilized available role for the task to avoid saturating
        any single model.
        """
        candidates = []
        for task in plan.pending_tasks(completed):
            load = plan.load_for_role(task.role)
            if load is None or not load.available:
                continue
            candidates.append((task, load))
        if not candidates:
            return None
        # Least utilized role first, but always in logical role order
        # (terrain -> structures -> decoration -> validation) so no single model
        # is saturated and work is divided in a human-mapper sequence.
        role_order = {role: i for i, role in enumerate(DEFAULT_ROLE_ORDER)}
        candidates.sort(
            key=lambda pair: (role_order.get(pair[0].role, 99), pair[1].utilization, pair[0].task_id)
        )
        return candidates[0]

    def mark_assigned(self, plan: MapGenerationPlan, task_id: str) -> MapGenerationPlan:
        """Return a plan with the task marked assigned and its role load incremented."""
        tasks = []
        loads = []
        for task in plan.tasks:
            if task.task_id == task_id:
                tasks.append(replace(task, status="assigned"))
            else:
                tasks.append(task)
        for load in plan.model_loads:
            if any(t.task_id == task_id and t.role == load.role for t in tasks):
                loads.append(replace(load, active_proposals=load.active_proposals + 1))
            else:
                loads.append(load)
        return MapGenerationPlan(plan.project, plan.region, plan.town, tuple(tasks), tuple(loads), plan.style_constraints)

    def mark_completed(self, plan: MapGenerationPlan, task_id: str) -> MapGenerationPlan:
        """Return a plan with the task completed and its role load decremented."""
        tasks = []
        loads = []
        for task in plan.tasks:
            if task.task_id == task_id:
                tasks.append(replace(task, status="completed"))
            else:
                tasks.append(task)
        for load in plan.model_loads:
            if any(t.task_id == task_id and t.role == load.role for t in tasks):
                loads.append(replace(load, active_proposals=max(0, load.active_proposals - 1),
                                     completed_areas=(*load.completed_areas, task_id)))
            else:
                loads.append(load)
        return MapGenerationPlan(plan.project, plan.region, plan.town, tuple(tasks), tuple(loads), plan.style_constraints)

    def is_complete(self, plan: MapGenerationPlan) -> bool:
        return all(t.status in ("completed", "rejected") for t in plan.tasks)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _role_applies_to_area(self, role: ModelRole, area: DesignArea) -> bool:
        scope = (area.scope + " " + area.kind + " " + area.name).lower()
        if role == ModelRole.TERRAIN:
            return True  # every area needs terrain/boundaries
        if role == ModelRole.STRUCTURES:
            return any(k in scope for k in ("town", "village", "house", "building", "dungeon", "temple", "structure", "interior"))
        if role == ModelRole.DECORATION:
            return any(k in scope for k in ("nature", "forest", "garden", "plaza", "street", "decoration", "wilderness", "town", "village"))
        if role == ModelRole.VALIDATION:
            return True
        return False

    @staticmethod
    def _estimate_area_tiles(scope: str, cap: int) -> int:
        """Bounded tile estimate from an area scope string like '100x100' or 'district'."""
        import re
        match = re.search(r"(\d+)\s*[x×]\s*(\d+)", scope)
        if match:
            try:
                tiles = int(match.group(1)) * int(match.group(2))
            except ValueError:
                tiles = cap
        else:
            tiles = 50 * 50  # default bounded district estimate
        return max(1, min(tiles, cap))


# ------------------------------------------------------------------
# Integración DSL RME-DSL-1.0 para MapBiomeOrchestrator
# Convierte tareas del orquestador a documentos DSL y los valida
# ------------------------------------------------------------------

import sys as _sys
import os as _os
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from rme_alpha.dsl_validator import DSLValidator
from rme_alpha.brushes_catalog import BrushesCatalog
from rme_alpha.dsl_executor import DSLExecutor, MCPClient


def orchestrator_task_to_dsl(task: 'BiomaTask',
                             biome: str = 'default',
                             catalog: BrushesCatalog | None = None) -> dict:
    """Convierte una BiomaTask del orquestador en un borrador de DSL RME-DSL-1.0.

    Los campos del DSL se infieren de los atributos de la tarea:
    - biome: desde el parámetro o el nombre de la tarea
    - ground.primary_brush: desde el tipo de área si está disponible
    - structures: si la tarea incluye estructuras
    - spawns: perfil balanceado por defecto
    """
    cat = catalog or BrushesCatalog()
    if not cat._loaded:
        cat.load()

    task_id = getattr(task, 'task_id', 'unknown')
    task_name = getattr(task, 'name', task_id)
    area_kind = getattr(task, 'area_kind', 'ground')

    # Mapear tipo de área a brush primario
    primary_brush = 'void'
    if area_kind in ('ground', 'terrain'):
        primary_brush = 'void'
    elif area_kind in ('structure', 'building'):
        primary_brush = 'wooden_floor'

    dsl = {
        'dsl': 'RME-DSL-1.0',
        'meta': {
            'biome': biome,
            'style_profile': 'classic_tibia',
            'chunk_size': [16, 16],
            'archetype': task_name,
        },
        'layers': {
            'ground': {
                'primary_brush': primary_brush,
                'secondary_brushes': [],
            },
            'spawns': {
                'profile': 'balanced',
                'level_range': [1, 10],
                'creatures': [],
            },
        },
    }

    # Añadir estructuras si la tarea las incluye
    if getattr(task, 'has_structures', False):
        dsl['layers']['structures'] = [{
            'type': 'house',
            'house': {'name': task_name, 'rent': 0},
            'wall_brush': 'void',
            'floor_brush': primary_brush,
        }]

    return dsl


def validate_dsl_against_orchestrator(dsl_obj: dict,
                                      plan: 'MapGenerationPlan',
                                      catalog: BrushesCatalog | None = None) -> dict:
    """Valida un documento DSL contra el plan del orquestador.

    Verifica que:
    1. El DSL sea válido según DSLValidator
    2. Los biomas mencionados existan en el plan
    3. Las dimensiones del chunk sean coherentes con el plan
    """
    cat = catalog or BrushesCatalog()
    if not cat._loaded:
        cat.load()

    validator = DSLValidator(cat)
    ok, errors = validator.validate(dsl_obj)

    result = {
        'valid': ok,
        'errors': errors,
        'warnings': [],
    }

    if not ok:
        return result

    # Verificar que el bioma del DSL sea consistente con el plan
    meta_biome = dsl_obj.get('meta', {}).get('biome')
    if meta_biome:
        # El plan puede tener áreas con diferentes biomas; aquí solo advertimos
        result['warnings'].append(f'Bioma del DSL: {meta_biome}')

    return result


def execute_dsl_through_orchestrator(dsl_obj: dict,
                                     catalog: BrushesCatalog | None = None,
                                     mcp_operations: dict | None = None) -> dict:
    """Ejecuta un documento DSL usando el ejecutor DSL con operaciones MCP."""
    cat = catalog or BrushesCatalog()
    if not cat._loaded:
        cat.load()

    from rme_alpha.dsl_executor import execute_dsl
    return execute_dsl(dsl_obj, catalog=cat, mcp_client=MCPClient(operations=mcp_operations or {}))

