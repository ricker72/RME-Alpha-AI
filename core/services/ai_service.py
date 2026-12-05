"""
core.services — Service layer for AI-driven map generation in Agente RME.

Integrates the multi-agent orchestrator, biome material combinations, and
layered procedural generator into a single service surface consumed by the
workspace editor and MCP clients.
"""

from __future__ import annotations

from dataclasses import replace as dataclass_replace
from typing import Any, Iterable

from core.agents.map_orchestrator import (
    MapBiomeOrchestrator,
    ModelRole,
    MapGenerationPlan,
    BiomaTask,
    DesignArea,
    OrchestratorResult,
)
from core.procedural.biome_combinations import (
    BiomeCombinationPlanner,
    BiomeRecipe,
    BiomeTilePlan,
    BiomeCombinationResult,
)
from core.procedural.layered_generator import (
    LayeredProceduralGenerator,
    ProceduralLayer,
    ProceduralParams,
    ProceduralGenerationResult,
    LayerPlan,
)
from core.critic.critic_engine import CriticEngine


class AIService:
    """AI / map generation service: proposals require approval before applying.

    Coordinates:
      * MapBiomeOrchestrator  — divides map work into per-role tasks
      * BiomeCombinationPlanner — resolves ground/nature/decoration per biome
      * LayeredProceduralGenerator — layered procedural generation
      * CriticEngine — visual QA / validation of generated worlds
    """

    def __init__(self) -> None:
        self._orchestrator = MapBiomeOrchestrator()
        self._biome_planner = BiomeCombinationPlanner()
        self._procedural = LayeredProceduralGenerator()
        self._critic = CriticEngine()
        self._divided_plan: MapGenerationPlan | None = None
        self._last_procedural_result: ProceduralGenerationResult | None = None

    # ------------------------------------------------------------------
    # Multi-agent map division
    # ------------------------------------------------------------------

    def divide_map_plan(
        self,
        project: str,
        region: str,
        town: str,
        areas: Iterable[DesignArea],
        style_constraints: str,
    ) -> dict[str, Any]:
        """Divide a hierarchical map plan into per-area, per-role tasks."""
        result = self._orchestrator.divide_plan(
            project, region, town, areas, style_constraints
        )
        if not result.ok:
            return {"ok": False, "message": result.message, "blocker": result.blocker}
        self._divided_plan = result.plan
        return {
            "ok": True,
            "message": result.message,
            "tasks": [
                {
                    "task_id": t.task_id,
                    "area": t.area.name,
                    "role": t.role.value,
                    "stages": list(t.stages),
                    "max_tiles": t.max_tiles,
                    "depends_on": list(t.depends_on),
                    "status": t.status,
                }
                for t in result.plan.tasks
            ],
            "roles": [l.role.value for l in result.plan.model_loads],
        }

    def next_assignment(self, completed: frozenset[str] | None = None) -> dict[str, Any]:
        """Return the next (task, role) ready to run, respecting dependencies
        and model load."""
        if self._divided_plan is None:
            return {"ok": False, "message": "No divided plan yet", "blocker": "RME-ORCH-NO-PLAN"}
        done = completed or frozenset()
        pick = self._orchestrator.next_assignable(self._divided_plan, done)
        if pick is None:
            return {
                "ok": True,
                "message": "No assignable tasks remaining",
                "complete": self._orchestrator.is_complete(self._divided_plan),
            }
        task, load = pick
        return {
            "ok": True,
            "message": f"Assign {task.task_id} to role {task.role.value}",
            "task": {
                "task_id": task.task_id,
                "area": task.area.name,
                "role": task.role.value,
                "stages": list(task.stages),
                "max_tiles": task.max_tiles,
                "depends_on": list(task.depends_on),
                "style_constraints": self._divided_plan.style_constraints,
            },
            "role_utilization": load.utilization,
        }

    def mark_task_assigned(self, task_id: str) -> dict[str, Any]:
        if self._divided_plan is None:
            return {"ok": False, "message": "No divided plan yet", "blocker": "RME-ORCH-NO-PLAN"}
        if self._divided_plan.task_by_id(task_id) is None:
            return {"ok": False, "message": f"Unknown task {task_id}", "blocker": "RME-ORCH-UNKNOWN-TASK"}
        self._divided_plan = self._orchestrator.mark_assigned(self._divided_plan, task_id)
        return {"ok": True, "message": f"Task {task_id} marked assigned"}

    def mark_task_completed(self, task_id: str) -> dict[str, Any]:
        if self._divided_plan is None:
            return {"ok": False, "message": "No divided plan yet", "blocker": "RME-ORCH-NO-PLAN"}
        if self._divided_plan.task_by_id(task_id) is None:
            return {"ok": False, "message": f"Unknown task {task_id}", "blocker": "RME-ORCH-UNKNOWN-TASK"}
        self._divided_plan = self._orchestrator.mark_completed(self._divided_plan, task_id)
        return {"ok": True, "message": f"Task {task_id} marked completed"}

    def is_division_complete(self) -> bool:
        if self._divided_plan is None:
            return False
        return self._orchestrator.is_complete(self._divided_plan)

    # ------------------------------------------------------------------
    # Biome combinations
    # ------------------------------------------------------------------

    def plan_biome_area(
        self,
        environment: str,
        coords: Iterable[tuple[int, int, int]],
        recipe_name: str | None = None,
    ) -> dict[str, Any]:
        """Plan coherent tile/ground/nature combinations for one biome area."""
        result = self._biome_planner.plan_biome_area(environment, coords, recipe_name)
        if not result.ok:
            return {"ok": False, "message": result.message, "blocker": result.blocker}
        return {
            "ok": True,
            "message": result.message,
            "biome": result.recipes[0].name if result.recipes else "",
            "environment": environment,
            "plans": [
                {
                    "coord": list(p.coord),
                    "ground_id": p.ground_id,
                    "ground_family": p.ground_family,
                    "nature_ids": list(p.nature_ids),
                    "nature_families": list(p.nature_families),
                    "decoration_ids": list(p.decoration_ids),
                    "decoration_families": list(p.decoration_families),
                    "reason": p.reason,
                }
                for p in result.plans
            ],
        }

    def biome_recipes_for(self, environment: str) -> dict[str, Any]:
        recipes = self._biome_planner.recipes_for_environment(environment)
        if not recipes:
            return {
                "ok": False,
                "message": f"No biome recipes for environment '{environment}'",
                "blocker": "RME-BIOME-NO-RECIPES",
            }
        return {
            "ok": True,
            "message": f"{len(recipes)} recipe(s) for {environment}",
            "recipes": [
                {
                    "name": r.name,
                    "ground_family": r.ground_family,
                    "nature_families": list(r.nature_families),
                    "decoration_families": list(r.decoration_families),
                    "border_group": r.border_group,
                    "max_nature_density": r.max_nature_density,
                    "transition_to": list(r.transition_to),
                    "style_notes": r.style_notes,
                }
                for r in recipes
            ],
        }

    # ------------------------------------------------------------------
    # Layered procedural generation
    # ------------------------------------------------------------------

    def plan_procedural_area(
        self,
        seed: int = 42,
        bounds: tuple[int, int, int, int] = (0, 0, 64, 64),
        floor: int = 7,
        environment: str = "wilderness",
        biome_recipe: str | None = None,
        density: float = 0.3,
        max_tiles_per_chunk: int = 4096,
        enabled_layers: tuple[str, ...] | None = None,
        style_constraints: str = "",
    ) -> dict[str, Any]:
        """Plan a procedural area by controlled layers.

        Each layer is assigned to a specialized model role. Returns
        reviewable proposals per layer; does not mutate the map.
        """
        try:
            params = ProceduralParams(
                seed=seed,
                bounds=bounds,
                floor=floor,
                environment=environment,
                biome_recipe=biome_recipe,
                density=density,
                max_tiles_per_chunk=max_tiles_per_chunk,
                enabled_layers=tuple(ProceduralLayer(v) for v in enabled_layers)
                if enabled_layers is not None
                else None,
                style_constraints=style_constraints,
            )
        except ValueError as exc:
            return {"ok": False, "message": str(exc), "blocker": "RME-PROC-PARAMS"}

        result = self._procedural.plan_area(params)
        self._last_procedural_result = result
        if not result.ok:
            return {"ok": False, "message": result.message, "blocker": result.blocker}
        return {
            "ok": True,
            "message": result.message,
            "seed": result.params.seed,
            "environment": result.params.environment,
            "layers": [
                {
                    "layer": l.layer.value,
                    "role": self._procedural.layer_role(l.layer).value,
                    "tile_count": l.tile_count,
                    "valid": l.valid,
                    "blocker": l.blocker,
                    "message": l.message,
                    "diagnostics": list(l.diagnostics),
                }
                for l in result.layers
            ],
        }

    def apply_procedural_result(self) -> dict[str, Any]:
        """Apply the last planned procedural result to build a WorldModel."""
        if self._last_procedural_result is None:
            return {
                "ok": False,
                "message": "No procedural result to apply",
                "blocker": "RME-PROC-NO-RESULT",
            }
        if not self._last_procedural_result.ok:
            return {
                "ok": False,
                "message": "Cannot apply a blocked procedural result",
                "blocker": "RME-PROC-BLOCKED",
            }
        ok, world, msg = self._procedural.apply_result(self._last_procedural_result)
        if ok:
            self._last_procedural_result = None
        return {
            "ok": ok,
            "message": msg,
            "world": world.to_dict() if world is not None else None,
        }

    def get_layer_roles(self) -> dict[str, Any]:
        """Return the model role assigned to each procedural layer."""
        return {
            "ok": True,
            "message": "Procedural layer roles",
            "roles": {
                layer.value: self._procedural.layer_role(layer).value
                for layer in ProceduralLayer
            },
        }

    def get_last_procedural_result(self) -> dict[str, Any]:
        """Return the last procedural result (serialized)."""
        if self._last_procedural_result is None:
            return {
                "ok": False,
                "message": "No procedural result available",
                "blocker": "RME-PROC-NO-RESULT",
            }
        result = self._last_procedural_result
        return {
            "ok": result.ok,
            "message": result.message,
            "blocker": result.blocker,
            "layers": [
                {
                    "layer": l.layer.value,
                    "role": self._procedural.layer_role(l.layer).value,
                    "tile_count": l.tile_count,
                    "valid": l.valid,
                    "blocker": l.blocker,
                    "message": l.message,
                }
                for l in result.layers
            ],
        }

    # ------------------------------------------------------------------
    # Critic / visual QA
    # ------------------------------------------------------------------

    def run_critic(self, world: Any, map_name: str = "") -> dict[str, Any]:
        """Run the visual map critic on a generated world."""
        try:
            result = self._critic.analyze(world, map_name=map_name)
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "message": f"Critic analysis failed: {exc}",
                "blocker": "RME-CRITIC-FAILED",
            }
        return {
            "ok": True,
            "message": f"Critic analysis complete: overall {result.overall_score.value:.1f}",
            "overall_score": result.overall_score.value,
            "scores": {
                cat: cr.score.value for cat, cr in result.scores.items()
            },
            "issues": [
                {
                    "type": i.issue_type.value,
                    "severity": i.severity.value,
                    "category": i.category,
                    "message": i.message,
                }
                for i in result.issues
            ],
            "recommendations": [
                {
                    "title": r.title,
                    "category": r.category,
                    "priority": r.priority.value,
                }
                for r in result.recommendations
            ],
        }
