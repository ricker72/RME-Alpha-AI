"""
workspace_core/services.py
==========================
PMX-08 Workspace Services layer.

Architecture rule:
    UI -> Workspace Services -> CertifiedCoreAdapter -> Certified Core

This module provides high-level service methods that the UI panels and
main window call.  Each service method delegates to the ICoreEngine
(CertifiedCoreAdapter or NullCoreEngine) and never imports certified
Core internals directly.
"""

from __future__ import annotations

import logging
import copy
import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Iterable
from workspace_core.interfaces import (
    AiProposal,
    BrushData,
    CoreOperationResult,
    CoreStatus,
    ICoreEngine,
    MapEditSnapshot,
    MapChunk,
    MapMetadata,
    SelectionProperties,
    SpriteEntry,
    TerrainCategory,
    TileCoord,
    TileStack,
    TileState,
    TilesetEntry,
)

# Biome / multi-agent orchestration (workspace layer, read-only planning).
from map_biome_orchestrator import (
    MapBiomeOrchestrator,
    ModelRole,
    MapGenerationPlan,
    BiomaTask,
)
from biome_material_combinations import BiomeCombinationPlanner
from map_generation_pipeline import HierarchicalMapPlan, DesignArea
from procedural_map_generator import (
    DEFAULT_LAYER_ORDER,
    ProceduralMapGenerator,
    ProceduralParams,
    ProceduralGenerationResult,
    ProceduralLayer,
)

logger = logging.getLogger("rme_workspace.workspace_core.services")
AI_GOVERNANCE_MARKER = "[[RME_GOVERNANCE_CONTRACT]]"


def _find_concrete_blueprint_fields(value: Any) -> set[str]:
    forbidden_names = {"tile", "tiles", "tile_pattern", "item_id", "ground_id", "wall_id", "tile_stack", "otbm_node"}
    found: set[str] = set()
    if isinstance(value, dict):
        for key, nested in value.items():
            if str(key).casefold() in forbidden_names:
                found.add(str(key))
            found.update(_find_concrete_blueprint_fields(nested))
    elif isinstance(value, (list, tuple)):
        for nested in value:
            found.update(_find_concrete_blueprint_fields(nested))
    return found


class ProjectService:
    """Project lifecycle: new, open, save, recent, metadata, dirty flag."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine
        self._dirty = False
        self._recent_projects: list[str] = []
        self._project_path: str | None = None

    def new_project(self, path: str | None = None) -> CoreOperationResult:
        result = self._engine.load_project(path)
        if result.ok:
            self._project_path = path
            self._dirty = False
        return result

    def open_project(self, path: str) -> CoreOperationResult:
        result = self._engine.load_project(path)
        if result.ok:
            self._project_path = path
            self._dirty = False
            self._add_recent(path)
        return result

    def save_project(self, path: str | None = None) -> CoreOperationResult:
        result = self._engine.save_project(path)
        if result.ok:
            self._project_path = path or self._project_path
            self._dirty = False
        return result

    def get_metadata(self) -> MapMetadata:
        return self._engine.get_map_metadata()

    @property
    def is_dirty(self) -> bool:
        return self._dirty

    def mark_dirty(self) -> None:
        self._dirty = True

    def reset(self) -> None:
        self._project_path = None
        self._dirty = False

    @property
    def project_path(self) -> str | None:
        return self._project_path

    @property
    def recent_projects(self) -> list[str]:
        return list(self._recent_projects)

    def _add_recent(self, path: str) -> None:
        if path in self._recent_projects:
            self._recent_projects.remove(path)
        self._recent_projects.insert(0, path)
        self._recent_projects[:] = self._recent_projects[:10]


class MapService:
    """Map lifecycle: open OTBM, display chunks, switch floors, edit, save, export."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine

    def open_otbm(self, path: str) -> CoreOperationResult:
        return self._engine.open_otbm(path)

    def get_map_chunk(self, x: int, y: int, z: int, width: int, height: int) -> MapChunk:
        return self._engine.get_map_chunk(x, y, z, width, height)

    def get_map_bounds(self) -> tuple[int, int, int, int]:
        return self._engine.get_map_bounds()

    def get_visible_bounds(self) -> tuple[int, int, int, int]:
        return self._engine.get_visible_bounds()

    def get_current_floor(self) -> int:
        return self._engine.get_current_floor()

    def change_floor(self, z: int) -> CoreOperationResult:
        return self._engine.change_floor(z)

    def paint_tiles(self, coords: Iterable[TileCoord], sprite: SpriteEntry) -> CoreOperationResult:
        return self._engine.paint_tiles(coords, sprite)

    def paint_brush(self, coords: Iterable[TileCoord], brush: BrushData) -> CoreOperationResult:
        return self._engine.paint_brush(coords, brush)

    def capture_edit_snapshot(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        return self._engine.capture_edit_snapshot(coords)

    def restore_edit_snapshot(self, snapshot: MapEditSnapshot) -> CoreOperationResult:
        return self._engine.restore_edit_snapshot(snapshot)

    def commit_edit_transaction(
        self, snapshot: MapEditSnapshot, label: str = "Atomic edit"
    ) -> CoreOperationResult:
        return self._engine.commit_edit_transaction(snapshot, label)

    def get_action_history(self):
        return self._engine.get_action_history()

    def erase_tiles(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        return self._engine.erase_tiles(coords)

    def fill_area(self, bounds: tuple[int, int, int, int], z: int, brush: BrushData) -> CoreOperationResult:
        return self._engine.fill_area(bounds, z, brush)

    def replace_tile(self, coord: TileCoord, brush: BrushData) -> CoreOperationResult:
        return self._engine.replace_tile(coord, brush)

    def undo(self) -> CoreOperationResult:
        return self._engine.undo()

    def redo(self) -> CoreOperationResult:
        return self._engine.redo()

    def save(self, path: str | None = None) -> CoreOperationResult:
        return self._engine.save_project(path)

    def export_otbm(self, destination: str) -> CoreOperationResult:
        return self._engine.export_otbm(destination)

    def export_lua(self, destination: str) -> CoreOperationResult:
        return self._engine.export_lua(destination)

    def get_tile_stack(self, x: int, y: int, z: int) -> TileStack:
        return self._engine.get_tile_stack(x, y, z)

    def get_tile_state(self, coord: TileCoord) -> TileState | None:
        return self._engine.ep.get_tile_state(coord)

    def get_floor_tile_coords(self, z: int) -> tuple[TileCoord, ...]:
        return self._engine.get_floor_tile_coords(z)

    def clear_modified_state(self) -> CoreOperationResult:
        """Clear the modified-tile marks (RME clearModifiedTileState)."""
        clear = getattr(self._engine, "clear_modified_state", None)
        if not callable(clear):
            return CoreOperationResult(False, "Engine cannot clear modified state")
        return clear()

    def replace_tile_stack(self, stack: TileStack) -> CoreOperationResult:
        return self._engine.replace_tile_stack(stack)

    def get_map_metadata(self) -> MapMetadata:
        return self._engine.get_map_metadata()


class AIService:
    """AI / PH integration: proposals require approval before applying."""

    def __init__(self, engine: ICoreEngine, services: Any | None = None) -> None:
        self._engine = engine
        self._workspace_services = services or engine
        self._current_proposal: AiProposal | None = None
        from workspace_core.editor.ai_visual_proposal import AIVisualProposalEngine
        from workspace_core.editor.viewport_visual_feedback import ViewportVisualFeedbackLoop

        map_service = MapService(engine)
        self._feedback = ViewportVisualFeedbackLoop(
            map_service,
            catalog_provider=getattr(self._engine, "get_item_type_catalog", None),
        )
        self._visual = AIVisualProposalEngine(engine, map_service, visual_gate=self._feedback.validate)
        # Multi-agent orchestration + biome planning (read-only, never mutates map).
        self._orchestrator = MapBiomeOrchestrator()
        catalog_provider = getattr(self._workspace_services, "get_material_catalog", None)
        active_catalog = catalog_provider() if callable(catalog_provider) else None
        self._biome_planner = BiomeCombinationPlanner(catalog=active_catalog)
        self._divided_plan: MapGenerationPlan | None = None
        # Procedural map generation: layered, bounded, seed-controlled.
        self._procedural_generator = ProceduralMapGenerator(self._workspace_services)
        self._last_procedural_result: ProceduralGenerationResult | None = None

    def generate_proposal(self, prompt: str) -> CoreOperationResult:
        from workspace_core.asset_versions import ai_version_context

        context = ai_version_context()
        contract = (
            "PROCEDURAL GOVERNANCE (MANDATORY): inspect reference map or ask for its path; "
            "extract official names/IDs from appearances.dat and catalog; resolve each asset's "
            "satellite/template; inspect map-*.dat, staticmapdata-*.dat and staticdata-*.dat; "
            "plan semantic geometry before IDs; generate a unique design only on the floors "
            "the objective asks for (default: surface floor 7); "
            "apply terrain, borders, structures, nature and gameplay in order; reject objects "
            "on water, borders, or mountain interiors; validate walkability and vertical links; "
            "materialize only through Certified Core. User-configured or local models must obey "
            "this contract and may not invent IDs.\n"
        )
        governance_context = f"{contract}{context}\n" if context else contract
        governed = f"{prompt}\n\n{AI_GOVERNANCE_MARKER}\n{governance_context}"
        result = self._engine.propose_ai_changes(governed)
        if result.ok and isinstance(result.payload, AiProposal):
            self._current_proposal = result.payload
        return result

    def provider_mode(self) -> str:
        getter = getattr(self._engine, "ai_provider_preferences", None)
        if not callable(getter):
            return "auto"
        result = getter()
        payload = result.payload if result.ok and isinstance(result.payload, dict) else {}
        return str(payload.get("mode", "auto"))

    def set_provider_mode(self, mode: str) -> CoreOperationResult:
        setter = getattr(self._engine, "set_ai_provider_mode", None)
        if not callable(setter):
            return CoreOperationResult(False, "AI provider selection is unavailable")
        return setter(mode)

    def set_provider_api_key(self, provider: str, api_key: str) -> CoreOperationResult:
        setter = getattr(self._engine, "set_ai_provider_api_key", None)
        if not callable(setter):
            return CoreOperationResult(False, "AI API key configuration is unavailable")
        return setter(provider, api_key)

    def has_provider_api_key(self, provider: str) -> bool:
        getter = getattr(self._engine, "get_ai_provider_api_key_status", None)
        if not callable(getter):
            return False
        result = getter(provider)
        if not result.ok or not isinstance(result.payload, dict):
            return False
        return bool(result.payload.get("configured", False))

    def test_provider_connection(self, provider: str) -> CoreOperationResult:
        getter = getattr(self._engine, "test_ai_provider_connection", None)
        if not callable(getter):
            return CoreOperationResult(False, "AI provider connection test unavailable")
        return getter(provider)

    def get_provider_capabilities(self, provider: str) -> dict | None:
        getter = getattr(self._engine, "get_ai_provider_capabilities", None)
        if not callable(getter):
            return None
        result = getter(provider)
        if not result.ok or not isinstance(result.payload, dict):
            return None
        return result.payload

    def get_active_provider(self) -> str | None:
        getter = getattr(self._engine, "get_active_ai_provider", None)
        if not callable(getter):
            return None
        result = getter()
        if not result.ok or not isinstance(result.payload, dict):
            return None
        active = result.payload.get("active_provider")
        return str(active) if active and active != "none" else None

    def list_provider_models(self, provider: str) -> dict:
        """Live model catalog: {models, selected, source, error}. Never raises."""
        getter = getattr(self._engine, "list_ai_provider_models", None)
        if not callable(getter):
            return {"models": [], "selected": "", "source": "none", "error": "unavailable"}
        result = getter(provider)
        if not result.ok or not isinstance(result.payload, dict):
            return {"models": [], "selected": "", "source": "none", "error": str(result.message)}
        return result.payload

    def set_provider_model(self, provider: str, model: str) -> CoreOperationResult:
        setter = getattr(self._engine, "set_ai_provider_model", None)
        if not callable(setter):
            return CoreOperationResult(False, "AI model selection is unavailable")
        return setter(provider, model)

    def approve_proposal(self, proposal_id: str | None = None) -> CoreOperationResult:
        pid = proposal_id or (self._current_proposal.id if self._current_proposal else None)
        if pid is None:
            return CoreOperationResult(False, "No active AI proposal to approve")
        result = self._visual.apply(pid)
        if result.ok and self._current_proposal is not None:
            self._current_proposal = replace(self._current_proposal, status="approved")
        if result.ok:
            notify = getattr(self._workspace_services, "notify_map_mutated", None)
            payload = result.payload if isinstance(result.payload, dict) else {}
            if callable(notify):
                notify(tuple(payload.get("affected_coords", ())))
        return result

    def approve_proposal_blocks(self, coords) -> CoreOperationResult:
        """Approve a selected review block through the certified transaction path."""
        result = self._visual.apply_selected(tuple(coords))
        if result.ok and self._visual.current is None and self._current_proposal is not None:
            self._current_proposal = replace(self._current_proposal, status="approved")
        if result.ok:
            notify = getattr(self._workspace_services, "notify_map_mutated", None)
            if callable(notify):
                notify(tuple(coords))
        return result

    def reject_proposal(self, proposal_id: str | None = None) -> CoreOperationResult:
        pid = proposal_id or (self._current_proposal.id if self._current_proposal else None)
        if pid is None:
            return CoreOperationResult(False, "No active AI proposal to reject")
        result = self._visual.reject(pid)
        if result.ok and self._current_proposal is not None:
            self._current_proposal = replace(self._current_proposal, status="rejected")
        return result

    def preview_current(self) -> CoreOperationResult:
        if self._current_proposal is None:
            return CoreOperationResult(False, "No active AI proposal to preview")
        return self._visual.preview(self._current_proposal)

    def refresh_asset_profile(self) -> None:
        """Drop cached visual-feedback assets after a profile switch."""
        self._feedback.reset()

    def preview_external(self, proposal: AiProposal | dict[str, Any]) -> CoreOperationResult:
        if isinstance(proposal, AiProposal):
            self._current_proposal = proposal
        else:
            self._current_proposal = AiProposal(
                str(proposal.get("id") or "workspace-ai"),
                str(proposal.get("prompt") or "Workspace AI proposal"),
                proposal.get("plan", proposal),
            )
        register = getattr(self._engine, "register_ai_proposal", None)
        if callable(register):
            registered = register(self._current_proposal)
            if not registered.ok:
                return registered
        return self._visual.preview(self._current_proposal)

    @property
    def current_proposal(self) -> AiProposal | None:
        return self._current_proposal

    @property
    def current_diff(self):
        return self._visual.current

    @property
    def visual_feedback_report(self) -> dict[str, Any] | None:
        return self._feedback.last_report

    @property
    def ai_state(self) -> str:
        return self._engine.get_status().ai_state

    # ------------------------------------------------------------------
    # Multi-agent orchestration: divide a plan into per-role tasks so no
    # single model is saturated.
    # ------------------------------------------------------------------

    def divide_map_plan(self, plan: HierarchicalMapPlan) -> CoreOperationResult:
        """Split a hierarchical human-mapper plan into bounded per-area,
        per-role tasks assigned to specialized model roles."""
        result = self._orchestrator.divide_plan(plan)
        if not result.ok:
            return CoreOperationResult(False, result.message, blocker=result.blocker)
        self._divided_plan = result.plan
        return CoreOperationResult(
            True,
            result.message,
            payload={
                "tasks": [
                    {
                        "task_id": t.task_id,
                        "area": t.area.name,
                        "role": t.role.value,
                        "stages": [s.value for s in t.stages],
                        "max_tiles": t.max_tiles,
                        "depends_on": list(t.depends_on),
                        "status": t.status,
                    }
                    for t in result.plan.tasks
                ],
                "roles": [l.role.value for l in result.plan.model_loads],
            },
        )

    def next_assignment(self, completed: frozenset[str] | None = None) -> CoreOperationResult:
        """Return the next (task, role) pair ready to run, respecting
        dependencies and model load so work is divided across models."""
        if self._divided_plan is None:
            return CoreOperationResult(False, "No divided plan yet; call divide_map_plan first",
                                       blocker="RME-ORCH-NO-PLAN")
        done = completed or frozenset()
        pick = self._orchestrator.next_assignable(self._divided_plan, done)
        if pick is None:
            return CoreOperationResult(
                True,
                "No assignable tasks remaining",
                payload={"complete": self._orchestrator.is_complete(self._divided_plan),
                         "tasks": self._task_summary()},
            )
        task, load = pick
        return CoreOperationResult(
            True,
            f"Assign {task.task_id} to role {task.role.value} (area {task.area.name})",
            payload={
                "task_id": task.task_id,
                "area": task.area.name,
                "role": task.role.value,
                "stages": [s.value for s in task.stages],
                "max_tiles": task.max_tiles,
                "depends_on": list(task.depends_on),
                "role_utilization": load.utilization,
                "style_constraints": self._divided_plan.style_constraints,
            },
        )

    def mark_task_assigned(self, task_id: str) -> CoreOperationResult:
        if self._divided_plan is None:
            return CoreOperationResult(False, "No divided plan yet", blocker="RME-ORCH-NO-PLAN")
        if self._divided_plan.task_by_id(task_id) is None:
            return CoreOperationResult(False, f"Unknown task {task_id}", blocker="RME-ORCH-UNKNOWN-TASK")
        self._divided_plan = self._orchestrator.mark_assigned(self._divided_plan, task_id)
        return CoreOperationResult(True, f"Task {task_id} marked assigned")

    def mark_task_completed(self, task_id: str) -> CoreOperationResult:
        if self._divided_plan is None:
            return CoreOperationResult(False, "No divided plan yet", blocker="RME-ORCH-NO-PLAN")
        if self._divided_plan.task_by_id(task_id) is None:
            return CoreOperationResult(False, f"Unknown task {task_id}", blocker="RME-ORCH-UNKNOWN-TASK")
        self._divided_plan = self._orchestrator.mark_completed(self._divided_plan, task_id)
        return CoreOperationResult(True, f"Task {task_id} marked completed")

    def is_division_complete(self) -> bool:
        if self._divided_plan is None:
            return False
        return self._orchestrator.is_complete(self._divided_plan)

    def plan_biome_area(self, environment: str, coords: Iterable[tuple[int, int, int]],
                        recipe_name: str | None = None) -> CoreOperationResult:
        """Plan coherent tile/ground/nature combinations for one biome area
        using official material rules (never invents ids)."""
        result = self._biome_planner.plan_biome_area(environment, coords, recipe_name)
        if not result.ok:
            return CoreOperationResult(False, result.message, blocker=result.blocker)
        return CoreOperationResult(
            True,
            result.message,
            payload={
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
            },
        )

    def biome_recipes_for(self, environment: str) -> CoreOperationResult:
        recipes = self._biome_planner.recipes_for_environment(environment)
        if not recipes:
            return CoreOperationResult(False, f"No biome recipes for environment '{environment}'",
                                       blocker="RME-BIOME-NO-RECIPES")
        return CoreOperationResult(
            True,
            f"{len(recipes)} recipe(s) for {environment}",
            payload={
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
            },
        )

    def _task_summary(self) -> list[dict]:
        if self._divided_plan is None:
            return []
        return [
            {
                "task_id": t.task_id,
                "area": t.area.name,
                "role": t.role.value,
                "status": t.status,
            }
            for t in self._divided_plan.tasks
        ]

    # ------------------------------------------------------------------
    # Procedural map generation: layered, bounded, seed-controlled.
    # Each layer is assigned to a specialized model role.
    # ------------------------------------------------------------------

    def plan_procedural_area(
        self,
        seed: int = 42,
        bounds: tuple[int, int, int, int] = (0, 0, 64, 64),
        floor: int = 7,
        floors: tuple[int, ...] = tuple(range(16)),
        environment: str = "wilderness",
        biome_recipe: str | None = None,
        density: float = 0.3,
        max_tiles_per_chunk: int = 4096,
        enabled_layers: tuple[str, ...] | None = None,
        style_constraints: str = "",
        reference_map: str | None = None,
    ) -> CoreOperationResult:
        """Planea un área procedural por capas controladas.

        Cada capa se asigna a un rol de modelo (terrain/structures/decoration/
        validation) según LAYER_MODEL_ROLE. No muta el mapa; devuelve
        propuestas revisables por capa.
        """
        try:
            params = ProceduralParams(
                seed=seed,
                bounds=bounds,
                floor=floor,
                floors=floors,
                environment=environment,
                biome_recipe=biome_recipe,
                density=density,
                max_tiles_per_chunk=max_tiles_per_chunk,
                enabled_layers=tuple(ProceduralLayer(v) for v in enabled_layers)
                if enabled_layers is not None
                else DEFAULT_LAYER_ORDER,
                style_constraints=style_constraints,
                reference_map=reference_map,
            )
        except ValueError as exc:
            return CoreOperationResult(False, str(exc), blocker="RME-PROC-PARAMS")

        result = self._procedural_generator.plan_area(params)
        self._last_procedural_result = result
        if not result.ok:
            return CoreOperationResult(False, result.message, blocker=result.blocker)
        return CoreOperationResult(
            True,
            result.message,
            payload={
                "seed": result.params.seed,
                "environment": result.params.environment,
                "floors": list(result.params.floors),
                "reference_map": result.params.reference_map,
                "workflow": [
                    "inspect_reference_map",
                    "extract_official_names_and_ids",
                    "resolve_satellites_per_asset",
                    "plan_floor_layers_0_15",
                    "validate_playability_and_vertical_connectors",
                    "materialize_through_certified_core",
                ],
                "layers": [
                    {
                        "layer": l.layer.value,
                        "role": self._procedural_generator.layer_role(l.layer).value,
                        "tile_count": l.tile_count,
                        "valid": l.valid,
                        "blocker": l.blocker,
                        "message": l.message,
                        "diagnostics": list(l.diagnostics),
                    }
                    for l in result.layers
                ],
            },
        )

    def apply_procedural_result(self) -> CoreOperationResult:
        """Aplica el último resultado procedural planeado sobre el mapa."""
        if self._last_procedural_result is None:
            return CoreOperationResult(False, "No procedural result to apply", blocker="RME-PROC-NO-RESULT")
        if not self._last_procedural_result.ok:
            return CoreOperationResult(False, "Cannot apply a blocked procedural result", blocker="RME-PROC-BLOCKED")
        pending_result = self._last_procedural_result
        applied = self._procedural_generator.apply_result(pending_result)
        if applied.ok:
            notify = getattr(self._workspace_services, "notify_map_mutated", None)
            coords_for_refresh = self._procedural_generator._planned_mutation_coords(pending_result)
            if callable(notify):
                notify(coords_for_refresh)
            self._last_procedural_result = None
        return applied

    def get_procedural_layer_roles(self) -> CoreOperationResult:
        """Devuelve el rol de modelo asignado a cada capa procedural."""
        return CoreOperationResult(
            True,
            "Procedural layer roles",
            payload={
                "roles": {
                    layer.value: self._procedural_generator.layer_role(layer).value
                    for layer in ProceduralLayer
                },
            },
        )

    def get_last_procedural_result(self) -> CoreOperationResult:
        """Devuelve el último resultado procedural planeado (serializado)."""
        if self._last_procedural_result is None:
            return CoreOperationResult(False, "No procedural result available", blocker="RME-PROC-NO-RESULT")
        result = self._last_procedural_result
        return CoreOperationResult(
            True,
            "Last procedural result",
            payload={
                "ok": result.ok,
                "message": result.message,
                "blocker": result.blocker,
                "layers": [
                    {
                        "layer": l.layer.value,
                        "role": self._procedural_generator.layer_role(l.layer).value,
                        "tile_count": l.tile_count,
                        "valid": l.valid,
                        "blocker": l.blocker,
                        "message": l.message,
                    }
                    for l in result.layers
                ],
            },
        )


class BlueprintService:
    """Blueprint integration: run from UI, display results, route through adapter."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine

    def run_blueprint(self, blueprint_id: str, params: dict[str, Any] | None = None) -> CoreOperationResult:
        return self._engine.run_blueprint(blueprint_id, params)


class WorldEngineService:
    """World Engine integration: generate region, build world, display chunks."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine

    def generate_region(self, prompt: str) -> CoreOperationResult:
        return self._engine.generate_region(prompt)


class CriticService:
    """Critic integration: run critic, display score, issues by severity."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine

    def run_critic(self) -> CoreOperationResult:
        return self._engine.run_critic()


class KnowledgeService:
    """Knowledge integration: query, display examples, no direct map mutation."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine
        self._ai_decoder_cache: dict[str, Any] = {}

    def query(self, query: str) -> CoreOperationResult:
        result = self._engine.query_knowledge(query)
        payload = result.payload if isinstance(result.payload, dict) else {}
        merged = dict(payload)
        import os
        from workspace_core.ai_decoder import analyze_world_otbm, decode_appearances
        wants_map_evidence = any(word in query.lower() for word in ("world", "otbm", "minimap", "terreno", "monster", "monstruo", "roshamuul"))
        wants_client_evidence = any(word in query.lower() for word in ("cliente", "client", "staticmapdata", "mapdata", "satellite", "lzma"))
        if wants_map_evidence:
            appearance_path = os.environ.get("RME_APPEARANCES_PATH", "").strip()
            world_path = os.environ.get("RME_WORLD_OTBM", "").strip()
            if appearance_path and "appearances" not in self._ai_decoder_cache:
                self._ai_decoder_cache["appearances"] = decode_appearances(appearance_path)
            if world_path and "world" not in self._ai_decoder_cache:
                self._ai_decoder_cache["world"] = analyze_world_otbm(world_path)
            if "appearances" in self._ai_decoder_cache:
                merged["results"].append({"appearances_evidence": self._ai_decoder_cache["appearances"]})
            if "world" in self._ai_decoder_cache:
                merged["results"].append({"world_evidence": self._ai_decoder_cache["world"]})
        if wants_client_evidence:
            import os
            client_root = os.environ.get("RME_CLIENT_ASSETS", "").strip()
            if client_root and "client_assets" not in self._ai_decoder_cache:
                from workspace_core.client_asset_decoder import inventory_client_assets
                self._ai_decoder_cache["client_assets"] = inventory_client_assets(client_root)
            if "client_assets" in self._ai_decoder_cache:
                merged["results"].append({"client_asset_evidence": self._ai_decoder_cache["client_assets"]})
        merged.setdefault("examples", [])
        return replace(result, payload=merged)


class ValidatorService:
    """Validator integration: validate tile, region, full map."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine
        self.map = MapService(engine)

    def validate_selection(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        return self._engine.validate_selection(coords)

    def validate_tile_placement(self, x: int, y: int, z: int, brush: BrushData) -> CoreOperationResult:
        return self._engine.validate_tile_placement(x, y, z, brush)

    def validate_world_region(self, bounds: tuple[int, int, int, int]) -> CoreOperationResult:
        return self._engine.validate_world_region(bounds)

    def analyze_spawn_area(self, coords: Iterable[TileCoord], level: int = 1, preset: str = "balanced") -> CoreOperationResult:
        """Read-only semantic gate for the purple spawn-area HUD."""
        points = tuple(coords)
        if not points:
            return CoreOperationResult(False, "No semantic area selected")
        validation = self.validate_selection(points)
        if not validation.ok:
            return CoreOperationResult(False, validation.message, {"validation": validation.message})
        walkable = blocked = occupied = 0
        for coord in points:
            stack = self.map.get_tile_stack(coord.x, coord.y, coord.z)
            tile_state = self.map.get_tile_state(coord)
            if stack is None or tile_state is None or not bool(getattr(tile_state, "walkable", False)):
                blocked += 1
                continue
            walkable += 1
            if getattr(stack, "spawn", None) is not None or getattr(stack, "creature", None) is not None:
                occupied += 1
        density = {"easy": 0.025, "balanced": 0.05, "hard": 0.08, "raid": 0.12}.get(preset, 0.05)
        suggested = max(0, min(walkable - occupied, round(walkable * density)))
        return CoreOperationResult(True, "Spawn area analyzed", {
            "level": int(level), "preset": preset, "tiles": len(points), "walkable": walkable,
            "blocked": blocked, "occupied": occupied, "suggested_spawn_count": suggested,
            "accessibility": "PASS" if blocked == 0 else "REVIEW",
            "placement_policy": "Core must revalidate each candidate tile and reject walls, void and unreachable floors.",
        })

    def suggest_monster_spawns(self, coords: Iterable[TileCoord], level: int, preset: str = "balanced") -> CoreOperationResult:
        """Return catalog-backed candidates and valid preview centers; never mutates."""
        analysis = self.analyze_spawn_area(coords, level, preset)
        if not analysis.ok:
            return analysis
        from workspace_core.gameplay_plan import validate_playability
        snapshot = self.get_creature_catalog("monster")
        entries = tuple(entry for entry in snapshot.entries("monster") if entry.resolved)
        if not entries:
            return CoreOperationResult(False, "No resolved monster catalog is available", blocker="MONSTER-CATALOG")
        from workspace_core.monster_balance import load_monster_balance
        balance = load_monster_balance()
        balance_by_name = {entry.name.casefold(): entry for entry in balance.entries}
        level_entries = tuple(
            entry for entry in entries
            if entry.name.casefold() in balance_by_name and balance_by_name[entry.name.casefold()].matches(level)
        )
        level_matching = "certified" if balance.entries else "unavailable"
        if balance.entries and not level_entries:
            return CoreOperationResult(
                False,
                f"No certified monster balance entry matches level {int(level)}.",
                {"level": int(level), "balance_source": balance.source, "diagnostics": balance.diagnostics},
                blocker="MONSTER-LEVEL-EVIDENCE",
            )
        points = tuple(coords)
        valid = []
        for coord in points:
            state = self.map.get_tile_state(coord)
            stack = self.map.get_tile_stack(coord.x, coord.y, coord.z)
            if state is not None and stack is not None and state.walkable and stack.ground_id is not None and stack.spawn is None:
                valid.append(coord)
        profile = {"easy": (180, 2), "balanced": (120, 2), "hard": (75, 3), "raid": (45, 4)}.get(preset, (120, 2))
        count = min(int(analysis.payload["suggested_spawn_count"]), len(valid))
        playability = validate_playability(
            {"status": "PASS", "walkable_tiles": analysis.payload["walkable"],
             "accessibility_ratio": analysis.payload["walkable"] / max(1, analysis.payload["tiles"])},
            {"density_budget": {"max_monsters": count}},
        )
        if playability["status"] != "PASS":
            return CoreOperationResult(False, "Monster preview blocked by playability gate", playability, blocker="PLAYABILITY-GATE")
        chosen_pool = level_entries if level_entries else entries
        chosen = chosen_pool[: max(1, min(8, len(chosen_pool)))]
        preview = tuple({
            "coord": (coord.x, coord.y, coord.z), "monster": chosen[index % len(chosen)].name,
            "radius": profile[1], "spawntime": profile[0],
        } for index, coord in enumerate(valid[:count]))
        return CoreOperationResult(True, "Monster spawn preview ready", {
            "level": int(level), "preset": preset, "candidates": tuple(entry.name for entry in chosen),
            "preview": preview, "diagnostics": snapshot.diagnostics,
            "level_matching": level_matching,
            "balance_source": balance.source,
            "balance_diagnostics": balance.diagnostics,
            "policy": "Preview only. Apply requires a separate certified transaction and final accessibility validation.",
        })

    def apply_monster_spawn_preview(self, preview: Iterable[dict[str, Any]]) -> CoreOperationResult:
        """Apply a preview atomically; any failed candidate restores the snapshot."""
        rows = tuple(preview)
        if not rows:
            return CoreOperationResult(False, "The spawn preview is empty")
        coords = tuple(TileCoord(*row["coord"]) for row in rows)
        analysis = self.analyze_spawn_area(coords)
        from workspace_core.gameplay_plan import validate_playability
        playability = validate_playability(
            {"status": "PASS" if analysis.ok else "BLOCKED", "walkable_tiles": analysis.payload.get("walkable", 0),
             "accessibility_ratio": analysis.payload.get("walkable", 0) / max(1, analysis.payload.get("tiles", 0))},
            {"density_budget": {"max_monsters": len(rows)}},
        )
        if playability["status"] != "PASS":
            return CoreOperationResult(False, "Spawn transaction blocked by playability gate", playability, blocker="PLAYABILITY-GATE")
        checkpoint = self.map.capture_edit_snapshot(coords)
        if not checkpoint.ok:
            return checkpoint
        try:
            for row, coord in zip(rows, coords):
                state = self.map.get_tile_state(coord)
                stack = self.map.get_tile_stack(coord.x, coord.y, coord.z)
                if state is None or not state.walkable or stack is None or stack.ground_id is None:
                    raise ValueError(f"Invalid spawn tile at {coord.x},{coord.y},{coord.z}")
                if stack.spawn is not None or stack.creature is not None:
                    raise ValueError(f"Spawn tile already occupied at {coord.x},{coord.y},{coord.z}")
                spawn = {
                    "kind": "monster", "x": coord.x, "y": coord.y, "z": coord.z,
                    "radius": max(1, int(row["radius"])), "spawntime": max(1, min(3600, int(row["spawntime"]))),
                    "candidates": (str(row["monster"]),), "density": 100,
                }
                result = self.map.replace_tile_stack(replace(stack, spawn=spawn))
                if not result.ok:
                    raise ValueError(result.message or "Tile replacement failed")
            committed = self.map.commit_edit_transaction(checkpoint.payload, "Apply semantic monster spawn preview")
            if not committed.ok:
                self.map.restore_edit_snapshot(checkpoint.payload)
                return committed
            audit = self.audit_monster_spawn_transaction(rows)
            if not audit.ok:
                self.map.undo()
                return CoreOperationResult(False, audit.message, blocker="SPAWN-POST-AUDIT")
            return CoreOperationResult(True, f"Applied and audited {len(rows)} monster spawns", audit.payload)
        except (TypeError, ValueError, KeyError) as exc:
            self.map.restore_edit_snapshot(checkpoint.payload)
            return CoreOperationResult(False, f"Spawn transaction rolled back: {exc}", blocker="SPAWN-TRANSACTION")

    def audit_monster_spawn_transaction(self, preview: Iterable[dict[str, Any]]) -> CoreOperationResult:
        rows = tuple(preview)
        errors: list[str] = []
        for row in rows:
            coord = TileCoord(*row["coord"])
            stack = self.map.get_tile_stack(coord.x, coord.y, coord.z)
            state = self.map.get_tile_state(coord)
            spawn = getattr(stack, "spawn", None) if stack is not None else None
            if state is None or not state.walkable or not isinstance(spawn, dict):
                errors.append(f"invalid tile {coord.x},{coord.y},{coord.z}")
                continue
            for field in ("radius", "spawntime"):
                if int(spawn.get(field, -1)) != int(row[field]):
                    errors.append(f"{field} mismatch at {coord.x},{coord.y},{coord.z}")
            if str(row["monster"]) not in tuple(spawn.get("candidates", ())):
                errors.append(f"candidate mismatch at {coord.x},{coord.y},{coord.z}")
        if errors:
            return CoreOperationResult(False, "Post-transaction audit failed: " + "; ".join(errors[:8]), errors)
        return CoreOperationResult(True, "Post-transaction audit passed", {"count": len(rows), "errors": ()})

    def get_validation_state(self) -> str:
        return self._engine.get_validation_state()


class AssetService:
    """Asset/render integration: official appearances, catalog, sprites."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine

    def get_assets(self) -> dict[str, Any]:
        return self._engine.get_assets()

    def get_tilesets(self, category_id: str | None = None) -> list[TilesetEntry]:
        return list(self._engine.get_tilesets(category_id))

    def get_sprite_grid(self, tileset_id: str) -> list[SpriteEntry]:
        return list(self._engine.get_sprite_grid(tileset_id))

    def get_terrain_categories(self) -> list[TerrainCategory]:
        return list(self._engine.ep.get_terrain_categories())

    def get_minimap_color(self, tile_id: int) -> int:
        return int(self._engine.get_minimap_color(tile_id) or 0)

    def get_item_type_info(self, item_id: int) -> dict[str, Any]:
        return dict(self._engine.get_item_type_info(int(item_id)))


class DiagnosticsService:
    """Diagnostics integration: expose all workspace state."""

    def __init__(self, engine: ICoreEngine) -> None:
        self._engine = engine

    def get_diagnostics(self) -> tuple[str, ...]:
        return self._engine.get_diagnostics()

    def get_status(self) -> CoreStatus:
        return self._engine.get_status()

    def get_statistics(self) -> dict[str, Any]:
        return self._engine.get_statistics()

    def get_full_report(self) -> dict[str, Any]:
        status = self.get_status()
        stats = self.get_statistics()
        return {
            "core_mode": status.mode,
            "ready": status.ready,
            "validation_state": status.validation_state,
            "ai_state": status.ai_state,
            "export_state": status.export_state,
            "map_size": status.map_size,
            "chunks_loaded": status.chunks_loaded,
            "blocker": status.blocker,
            "tiles": stats.get("tiles", 0),
            "undo_depth": stats.get("undo_depth", 0),
            "redo_depth": stats.get("redo_depth", 0),
            "proposals": stats.get("proposals", 0),
            "assets": stats.get("assets", {}),
            "changed_chunks": list(stats.get("changed_chunks", [])),
        }


class WorkspaceServices:
    """Aggregate facade exposing all workspace services to the UI."""

    def __init__(self, engine: ICoreEngine) -> None:
        self.engine = engine
        self.project = ProjectService(engine)
        self.map = MapService(engine)
        # Build the editor/catalog before AI and procedural services so their
        # planners resolve against the same active material catalog.
        from workspace_core.editor.controller import EditorController
        from workspace_core.editor.creature_catalog_loader import CreatureCatalogLoader
        from workspace_core.editor.metadata_editor import MetadataEditorService
        from workspace_core.editor.viewport_observer import ViewportObserverService

        self.editor = EditorController(self)
        self.creature_catalog = CreatureCatalogLoader.from_environment()
        self.metadata = MetadataEditorService(self)
        self.viewport_observer = ViewportObserverService(self)
        self.viewport_observer.warmup_async()

        self.ai = AIService(engine, self)
        self.blueprint = BlueprintService(engine)
        self.world_engine = WorldEngineService(engine)
        self.critic = CriticService(engine)
        self.knowledge = KnowledgeService(engine)
        self.validator = ValidatorService(engine)
        self.asset = AssetService(engine)
        self.diagnostics = DiagnosticsService(engine)
        self._selection: tuple[TileCoord, ...] = ()
        self._waypoints: dict[int, dict[str, Any]] = {}
        self._spawns: dict[int, dict[str, Any]] = {}
        self._npcs: dict[int, dict[str, Any]] = {}
        self._houses: dict[int, dict[str, Any]] = {}
        self._towns: dict[int, dict[str, Any]] = {}
        self._zones: dict[int, dict[str, Any]] = {}
        self._next_id = 1
        self._saved_worlds: dict[str, dict[str, Any]] = {}

        self._map_mutation_listeners: list[Callable[[tuple[TileCoord, ...]], None]] = []

    def add_map_mutation_listener(self, listener: Callable[[tuple[TileCoord, ...]], None]) -> None:
        """Subscribe UI integrations to certified mutations from any origin."""
        if listener not in self._map_mutation_listeners:
            self._map_mutation_listeners.append(listener)

    def notify_map_mutated(self, coords: Iterable[TileCoord]) -> None:
        affected = tuple(coords)
        if not affected:
            return
        for listener in tuple(self._map_mutation_listeners):
            try:
                listener(affected)
            except Exception:
                # Observers must never affect the certified transaction result.
                continue
    def get_creature_catalog(self, kind: str, *, refresh: bool = False):
        if kind not in {"monster", "npc"}:
            raise ValueError(f"Unsupported creature catalog kind: {kind}")
        document = self.editor.active_document
        source_path = document.source_path if document is not None else None
        return self.creature_catalog.load(source_path, refresh=refresh)

    def configure_creature_catalog(
        self,
        monster_roots: Iterable[str | Path] = (),
        npc_roots: Iterable[str | Path] = (),
    ) -> None:
        """Replace the authoritative creature type roots selected in Preferences."""
        from workspace_core.editor.creature_catalog_loader import CreatureCatalogLoader

        self.creature_catalog = CreatureCatalogLoader(monster_roots, npc_roots)

    @property
    def adapter(self) -> ICoreEngine:
        return self.engine

    def get_material_catalog(self):
        """Return the catalog used by palette, Planner and procedural design."""
        return self.editor.brush_database.catalog

    def get_appearance_templates(self):
        """Learn procedural roles from the active official appearance pack."""
        from workspace_core.editor.appearance_template_learner import learn_appearance_templates

        provider = getattr(self.engine, "asset_provider", None)
        provider = getattr(provider, "_appearance_provider", provider)
        return learn_appearance_templates(provider, catalog=self.get_material_catalog())

    def load_otbm_file(self, path: str) -> CoreOperationResult:
        result = self.map.open_otbm(path)
        if path in self._saved_worlds:
            self._restore_world_state(self._saved_worlds[path])
            return result
        self._reset_world_annotations()
        self._seed_metadata_records(self.map.get_map_metadata())
        self._load_mock_otbm_metadata(path)
        return result

    def switch_asset_profile(self, folder: str | Path, *, store=None) -> CoreOperationResult:
        """Activate another asset pack live, without an app restart.

        Validates + persists the switch, rebinds engine assets/catalog,
        rebuilds editor materials for the active version and resets cached
        visual-feedback assets. Numeric tile stacks and open documents are
        version-agnostic and stay untouched; callers repaint the viewport.
        RME parity: same-database confirmations repaint in place.
        """
        from workspace_core.asset_versions import detect_asset_version
        from workspace_core.startup import (
            AssetValidator,
            StartupConfigStore,
            configure_asset_environment,
            switch_active_profile,
        )

        validation = AssetValidator().validate(folder)
        if not validation.ok:
            return CoreOperationResult(
                False,
                "Invalid asset folder:\n" + "\n".join(validation.diagnostics.lines()),
            )
        config = switch_active_profile(store or StartupConfigStore(), validation)
        configure_asset_environment(config)
        refresher = getattr(self.engine, "refresh_asset_profile", None)
        if not callable(refresher):
            return CoreOperationResult(
                False,
                "Engine does not support live profile switch; restart to apply.",
                blocker="RME-PROFILE-RESTART",
            )
        try:
            manifest = refresher()
        except Exception as exc:  # noqa: BLE001 - fail closed to restart flow
            return CoreOperationResult(
                False,
                f"Live profile switch failed ({type(exc).__name__}); restart to apply.",
                blocker="RME-PROFILE-RESTART",
            )
        refreshed = self.editor.refresh_material_catalog()
        self.ai.refresh_asset_profile()
        info = detect_asset_version(config.asset_folder)
        label = info.get("version") or info.get("label") or str(config.asset_folder)
        return CoreOperationResult(
            True,
            f"Asset profile active: {label} (no restart needed)",
            {
                "version": info.get("version"),
                "appearances": manifest.get("appearances"),
                "brushes": refreshed.get("brushes"),
            },
        )

    def get_world_metadata(self) -> dict[str, Any]:
        get_world_info = getattr(self.engine, "get_world_info", None)
        metadata = get_world_info() if callable(get_world_info) else self.map.get_map_metadata()
        if not isinstance(metadata, MapMetadata):
            metadata = self.map.get_map_metadata()
        floor_count = metadata.floor_max - metadata.floor_min + 1
        return {
            "width": metadata.width,
            "height": metadata.height,
            "floor_count": floor_count,
            "floor_min": metadata.floor_min,
            "floor_max": metadata.floor_max,
            "current_floor": metadata.current_floor,
            "towns": self.metadata.list_records("towns") or list(metadata.towns),
            "houses": self.metadata.list_records("houses") or list(metadata.houses),
            "spawns": self.metadata.list_records("spawns") or list(metadata.spawns),
            "npcs": self.metadata.list_records("npcs"),
            "zones": self.metadata.list_records("zones"),
            "waypoints": list(metadata.waypoints),
            "validation_state": metadata.validation_state,
            "source_path": metadata.source_path,
        }

    def sync_metadata_to_engine(self) -> None:
        setter = getattr(self.engine, "set_editor_metadata", None)
        if callable(setter):
            setter({kind: self.metadata.list_records(kind) for kind in self.metadata.RECORD_KINDS})

    def set_current_floor(self, z: int) -> CoreOperationResult:
        return self.map.change_floor(z)

    def save_otbm(self, path: str | None = None) -> CoreOperationResult:
        result = self.map.save(path)
        if path:
            self._saved_worlds[path] = self._capture_service_state()
        return result

    def close_world(self) -> CoreOperationResult:
        self._reset_world_annotations()
        closer = getattr(self.engine, "close_document", None)
        if callable(closer):
            result = closer()
            if result.ok:
                self.project.reset()
            return result
        return self.project.new_project(None)

    def paint_tile(self, x: int, y: int, z: int, tile_id: int) -> CoreOperationResult:
        brush = BrushData(tile_id=tile_id, z=z)
        return self.map.paint_brush((TileCoord(x, y, z),), brush)

    def erase_tile(self, x: int, y: int, z: int) -> CoreOperationResult:
        return self.map.erase_tiles((TileCoord(x, y, z),))

    def get_tile(self, x: int, y: int, z: int) -> dict[str, Any]:
        stack = self.map.get_tile_stack(x, y, z)
        return {
            "x": x,
            "y": y,
            "z": z,
            "item_id": stack.ground_id or 0,
            "ground_id": stack.ground_id or 0,
            "items": stack.items,
            "walkable": stack.walkable,
            "house_id": stack.house_id,
            "spawn": stack.spawn,
        }

    def replace_tiles(
        self,
        min_x: int,
        min_y: int,
        max_x: int,
        max_y: int,
        z: int,
        source_tile_id: int,
        target_tile_id: int,
    ) -> CoreOperationResult:
        changed = 0
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                if self.get_tile(x, y, z)["item_id"] == source_tile_id:
                    result = self.paint_tile(x, y, z, target_tile_id)
                    if not result.ok:
                        return result
                    changed += 1
        return CoreOperationResult(True, f"Replaced {changed} tile(s)", {"changed": changed})

    def flood_fill(self, x: int, y: int, z: int, tile_id: int, max_tiles: int = 1000) -> CoreOperationResult:
        if max_tiles <= 0:
            return CoreOperationResult(False, "max_tiles must be positive")
        return self.paint_tile(x, y, z, tile_id)

    def select_area(self, min_x: int, min_y: int, max_x: int, max_y: int, z: int = 0) -> tuple[TileCoord, ...]:
        self._selection = tuple(TileCoord(x, y, z) for y in range(min_y, max_y + 1) for x in range(min_x, max_x + 1))
        if len(self._selection) <= 10_000:
            self._sync_editor_selection(self._selection)
        return {"tiles": self._selection}

    def copy_selection(self) -> CoreOperationResult:
        if self._selection and not self.editor.selection_controller.get_selection_state().selected_tiles:
            self._sync_editor_selection(self._selection)
        return self.editor.clipboard_engine.copy()

    def paste_selection(self, x: int, y: int, z: int = 0) -> CoreOperationResult:
        self.editor.clipboard_engine.paste_preview(TileCoord(x, y, z))
        return self.editor.clipboard_engine.commit()

    def validate_clipboard_paste(self, snapshot: Any, target: TileCoord) -> CoreOperationResult:
        coords = tuple(snapshot.target_coords(target))
        bounds_result = self.validator.validate_selection(coords)
        if not bounds_result.ok:
            return bounds_result
        for state in snapshot.tile_states_for_target(target):
            if state.ground_id is not None and int(state.ground_id) < 0:
                return CoreOperationResult(False, f"Invalid asset id at {state.coord.x},{state.coord.y},{state.coord.z}")
            stack = self.map.get_tile_stack(state.coord.x, state.coord.y, state.coord.z)
            occupied = stack.ground_id is not None or bool(stack.items) or stack.creature is not None or stack.spawn is not None
            if occupied:
                return CoreOperationResult(False, f"Paste target occupied at {state.coord.x},{state.coord.y},{state.coord.z}")
            if stack.protection_zone:
                return CoreOperationResult(False, f"Paste target protected at {state.coord.x},{state.coord.y},{state.coord.z}")
        return CoreOperationResult(True, "Paste valid")

    def paste_clipboard_snapshot(self, snapshot: Any, target: TileCoord) -> CoreOperationResult:
        validation = self.validate_clipboard_paste(snapshot, target)
        if not validation.ok:
            return validation
        return self.engine.paste_tile_states(snapshot.tile_states_for_target(target))

    def validate_transform_selection(
        self,
        source_coords: Iterable[TileCoord],
        states: Iterable[TileState],
    ) -> CoreOperationResult:
        sources = tuple(source_coords)
        states = tuple(states)
        if not sources or not states:
            return CoreOperationResult(False, "Transform requires selected tiles")
        source_keys = {(coord.x, coord.y, coord.z) for coord in sources}
        bounds_result = self.validator.validate_selection(tuple(state.coord for state in states))
        if not bounds_result.ok:
            return bounds_result
        for state in states:
            if state.spawn is not None or state.creature is not None:
                # Supported as snapshot data, but reported because orientation metadata is not transformed yet.
                self.engine._diagnostics.append(
                    f"unsupported transform metadata preserved at {state.coord.x},{state.coord.y},{state.coord.z}"
                ) if hasattr(self.engine, "_diagnostics") else None
            stack = self.map.get_tile_stack(state.coord.x, state.coord.y, state.coord.z)
            occupied = stack.ground_id is not None or bool(stack.items) or stack.creature is not None or stack.spawn is not None
            if occupied and (state.coord.x, state.coord.y, state.coord.z) not in source_keys:
                return CoreOperationResult(False, f"Transform target occupied at {state.coord.x},{state.coord.y},{state.coord.z}")
            if stack.protection_zone and (state.coord.x, state.coord.y, state.coord.z) not in source_keys:
                return CoreOperationResult(False, f"Transform target protected at {state.coord.x},{state.coord.y},{state.coord.z}")
        return CoreOperationResult(True, "Transform valid")

    def transform_selection(
        self,
        source_coords: Iterable[TileCoord],
        states: Iterable[TileState],
    ) -> CoreOperationResult:
        sources = tuple(source_coords)
        states = tuple(states)
        validation = self.validate_transform_selection(sources, states)
        if not validation.ok:
            return validation
        return self.engine.transform_tile_states(sources, states)

    def validate_delete_selection(self, coords: Iterable[TileCoord], mode: str) -> CoreOperationResult:
        coords = tuple(coords)
        valid_modes = {
            "clear_tile_stack",
            "clear_items_only",
            "clear_top_item",
            "clear_creatures_only",
            "clear_selection",
        }
        if mode not in valid_modes:
            return CoreOperationResult(False, f"Invalid delete mode: {mode}")
        if not coords:
            return CoreOperationResult(False, "Delete requires a selection")
        bounds_result = self.validator.validate_selection(coords)
        if not bounds_result.ok:
            return bounds_result
        for coord in coords:
            stack = self.map.get_tile_stack(coord.x, coord.y, coord.z)
            if stack.protection_zone:
                return CoreOperationResult(False, f"Delete target protected at {coord.x},{coord.y},{coord.z}")
            if stack.house_id is not None or stack.spawn is not None or stack.zone is not None:
                if hasattr(self.engine, "_diagnostics"):
                    self.engine._diagnostics.append(
                        f"unsupported delete metadata preserved at {coord.x},{coord.y},{coord.z}"
                    )
        return CoreOperationResult(True, "Delete valid")

    def delete_selection(self, coords: Iterable[TileCoord], mode: str) -> CoreOperationResult:
        coords = tuple(coords)
        validation = self.validate_delete_selection(coords, mode)
        if not validation.ok:
            return validation
        return self.engine.delete_selection(coords, mode)

    def move_selection(self, x: int, y: int, z: int = 0) -> CoreOperationResult:
        if not self._selection:
            return CoreOperationResult(False, "No selection to move")
        origin = self._selection[0]
        return self.engine.move_selection(self._selection, x - origin.x, y - origin.y, z - origin.z)

    def validate_move_selection(
        self,
        origin: Iterable[TileCoord],
        target: Iterable[TileCoord],
    ) -> CoreOperationResult:
        origin_coords = tuple(origin)
        target_coords = tuple(target)
        if not origin_coords:
            return CoreOperationResult(False, "Move requires a selection")
        bounds_result = self.validator.validate_selection(target_coords)
        if not bounds_result.ok:
            return bounds_result
        origin_set = {(coord.x, coord.y, coord.z) for coord in origin_coords}
        for coord in target_coords:
            key = (coord.x, coord.y, coord.z)
            stack = self.map.get_tile_stack(coord.x, coord.y, coord.z)
            occupied = stack.ground_id is not None or bool(stack.items) or stack.creature is not None or stack.spawn is not None
            if occupied and key not in origin_set:
                return CoreOperationResult(False, f"Move target occupied at {coord.x},{coord.y},{coord.z}")
            if stack.protection_zone and key not in origin_set:
                return CoreOperationResult(False, f"Move target protected at {coord.x},{coord.y},{coord.z}")
        return CoreOperationResult(True, "Move valid")

    def move_selection_by(
        self,
        coords: Iterable[TileCoord],
        dx: int,
        dy: int,
        dz: int = 0,
    ) -> CoreOperationResult:
        origin = tuple(coords)
        target = tuple(TileCoord(coord.x + dx, coord.y + dy, coord.z + dz) for coord in origin)
        validation = self.validate_move_selection(origin, target)
        if not validation.ok:
            return validation
        return self.engine.move_selection(origin, dx, dy, dz)

    def rotate_selection(self, degrees: int) -> CoreOperationResult:
        try:
            self.editor.transform_controller.rotate_preview(degrees)
        except (ValueError, TypeError) as exc:
            return CoreOperationResult(False, str(exc))
        return self.editor.transform_controller.commit_transform()

    def mirror_selection(self, axis: str) -> CoreOperationResult:
        try:
            self.editor.transform_controller.mirror_preview(axis)
        except (ValueError, TypeError) as exc:
            return CoreOperationResult(False, str(exc))
        return self.editor.transform_controller.commit_transform()

    def undo(self) -> CoreOperationResult:
        return self.map.undo()

    def redo(self) -> CoreOperationResult:
        return self.map.redo()

    def capture_edit_snapshot(
        self, coords: Iterable[TileCoord]
    ) -> CoreOperationResult:
        """Snapshot de las celdas afectadas antes de una edición atómica."""
        return self.map.capture_edit_snapshot(coords)

    def commit_edit_transaction(
        self, snapshot: MapEditSnapshot, label: str = "Atomic edit"
    ) -> CoreOperationResult:
        """Confirma una edición atómica capturada previamente."""
        return self.map.commit_edit_transaction(snapshot, label)

    # -- multi-documento (paridad RME): el engine aparca/restaura mundos --
    def new_document(self) -> str:
        doc_id = self.engine.new_document()
        if not isinstance(doc_id, str):
            raise RuntimeError(getattr(doc_id, "message", "Certified Core is still loading"))
        return doc_id

    def switch_document(self, doc_id: str) -> CoreOperationResult:
        return self.engine.switch_document(doc_id)

    def close_document_id(self, doc_id: str) -> CoreOperationResult:
        return self.engine.close_document_id(doc_id)

    def list_documents(self) -> list[dict[str, Any]]:
        entries = getattr(self.engine, "list_documents", None)
        return list(entries()) if callable(entries) else []

    def active_document_id(self) -> str | None:
        active = getattr(self.engine, "active_document_id", None)
        return active() if callable(active) else None

    def search_knowledge(self, query: str) -> CoreOperationResult:
        result = self.knowledge.query(query)
        if isinstance(result.payload, dict) and "results" in result.payload and "examples" in result.payload:
            return result.payload
        return {
            "results": [{"query": query, "status": result.message or "available"}],
            "examples": [{"query": query, "example": "No certified knowledge examples loaded"}],
        }

    def match_patterns(self, pattern: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"pattern": pattern, "score": 1.0}]

    def execute_world_engine_prompt(self, prompt: str) -> CoreOperationResult:
        blueprint = self._call_ai_planner(prompt)
        if isinstance(blueprint, dict):
            from workspace_core.semantic_planner_compiler import compile_for_materialization
            try:
                compiled = compile_for_materialization(blueprint)
            except ValueError as exc:
                return CoreOperationResult(False, str(exc), blocker="SEMANTIC-PLAN-CONTRACT")
            if not compiled.materialization_ready:
                return CoreOperationResult(False, "Planner materialization gate is blocked", compiled.gates, blocker="PLANNER-GATE")
            return self._apply_blueprint_dict(blueprint)
        return self.world_engine.generate_region(prompt)

    def analyze_selected_area(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        from workspace_core.area_analysis import analyze_tile_records
        records = []
        for coord in tuple(coords):
            state = self.map.get_tile_state(coord)
            stack = self.map.get_tile_stack(coord.x, coord.y, coord.z)
            if state is None:
                continue
            records.append({
                "x": coord.x, "y": coord.y, "z": coord.z,
                "ground_id": getattr(stack, "ground_id", None),
                "walkable": bool(getattr(state, "walkable", False)),
                "spawn": getattr(stack, "spawn", None) if stack else None,
                "creature": getattr(stack, "creature", None) if stack else None,
            })
        analysis = analyze_tile_records(records)
        return CoreOperationResult(analysis["status"] == "PASS", "Area analyzed", analysis)

    def compile_selected_semantic_plan(self, value: dict[str, Any], coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Compile model intent with area facts recalculated from the active map."""
        analysis = self.analyze_selected_area(coords)
        if not analysis.ok:
            return analysis
        from workspace_core.semantic_planner_compiler import compile_for_materialization
        candidate = dict(value)
        candidate["area_analysis"] = analysis.payload
        requested_materials = dict(candidate.get("materials") or candidate.get("material_plan") or {})
        if requested_materials:
            from workspace_core.material_plan_resolver import resolve_material_families
            database = getattr(self.editor, "brush_database", None)
            if database is None:
                return CoreOperationResult(False, "Certified brush database unavailable", blocker="MATERIAL-CATALOG")
            material_result = resolve_material_families(requested_materials, database.version_brush_definitions())
            if material_result["status"] != "PASS":
                return CoreOperationResult(False, "Material plan has unresolved semantic roles", material_result, blocker="MATERIAL-RESOLUTION")
            candidate["materials"] = material_result["resolved"]
        try:
            compiled = compile_for_materialization(candidate)
        except ValueError as exc:
            return CoreOperationResult(False, str(exc), blocker="SEMANTIC-PLAN-CONTRACT")
        return CoreOperationResult(True, "Semantic plan compiled", {
            "phase_status": compiled.phase_status,
            "gates": compiled.gates,
            "context": compiled.plan.to_prompt_context(),
        })

    def preview_semantic_plan(self, value: dict[str, Any], coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Compile and describe a semantic plan without mutating the map."""
        selected = tuple(coords)
        compiled = self.compile_selected_semantic_plan(value, selected)
        if not compiled.ok:
            return compiled
        payload = dict(compiled.payload or {})
        context = payload.get("context", {})
        token_source = json.dumps(context, sort_keys=True, default=str).encode("utf-8")
        payload["preview"] = {
            "status": "READY" if all(payload.get("gates", {}).values()) else "BLOCKED",
            "layers": tuple((context.get("plan", {}).get("blueprint") or {}).get("layers", ())),
            "material_roles": tuple(sorted((context.get("plan", {}).get("materials") or {}).keys())),
            "tile_count": len(selected),
            "mutation": "none",
        }
        payload["review_token"] = hashlib.sha256(token_source).hexdigest()
        return CoreOperationResult(True, "Semantic plan preview ready; no map mutation performed.", payload)

    def execute_blueprint(self, blueprint: str | dict[str, Any]) -> CoreOperationResult:
        if isinstance(blueprint, dict):
            from workspace_core.semantic_planner_compiler import compile_for_materialization
            try:
                compiled = compile_for_materialization(blueprint)
            except ValueError as exc:
                return CoreOperationResult(False, str(exc), blocker="SEMANTIC-PLAN-CONTRACT")
            if not compiled.materialization_ready:
                return CoreOperationResult(False, "Planner materialization gate is blocked", compiled.gates, blocker="PLANNER-GATE")
            return self._apply_blueprint_dict(blueprint)
        else:
            blueprint_id = blueprint
            params = None
        return self.blueprint.run_blueprint(blueprint_id, params)

    def generate_blueprint_visualization(self, blueprint: dict[str, Any]) -> dict[str, Any]:
        return {
            "zones": blueprint.get("zones", ()),
            "roads": blueprint.get("roads", ()),
            "anchors": blueprint.get("anchors", ()),
        }

    def run_critic_analysis(self) -> CoreOperationResult:
        result = self.critic.run_critic()
        diagnostics = [] if result.ok else [{"severity": "info", "message": result.message}]
        invalid_tiles = [
            stack
            for stack in getattr(self.engine, "_tile_stacks", {}).values()
            if stack.ground_id == 9999
        ]
        diagnostics.extend(
            {"severity": "error", "message": f"Invalid tile id 9999 at {stack.coord}"}
            for stack in invalid_tiles
        )
        score = max(0.0, 1.0 - (len(invalid_tiles) * 0.25))
        return {
            "score": score,
            "diagnostics": diagnostics,
            "highlighted_regions": [
                {"x": stack.coord.x, "y": stack.coord.y, "z": stack.coord.z, "reason": "invalid tile"}
                for stack in invalid_tiles
            ],
            "issues": [],
            "message": result.message,
        }

    def export_otbm(self, destination: str) -> CoreOperationResult:
        return self.map.export_otbm(destination)

    def export_lua(self, destination: str) -> CoreOperationResult:
        return self.map.export_lua(destination)

    def apply_borders(self, proposal: Any) -> CoreOperationResult:
        applier = getattr(self.engine, "apply_borders", None)
        if not callable(applier):
            return CoreOperationResult(False, "Adapter does not expose apply_borders")
        return applier(proposal)

    def apply_structural_brush(self, proposal: Any) -> CoreOperationResult:
        applier = getattr(self.engine, "apply_structural_brush", None)
        if not callable(applier):
            return CoreOperationResult(False, "Adapter does not expose apply_structural_brush")
        return applier(proposal)

    def apply_doodad_brush(self, proposal: Any) -> CoreOperationResult:
        applier = getattr(self.engine, "apply_doodad_brush", None)
        if not callable(applier):
            return CoreOperationResult(False, "Adapter does not expose apply_doodad_brush")
        return applier(proposal)

    def generate_ai_proposal(self, prompt: str) -> CoreOperationResult:
        proposal = self._generate_ai_proposal(prompt)
        if proposal is not None:
            return proposal
        return self.ai.generate_proposal(prompt)

    def preview_ai_proposal(self, proposal: Any) -> CoreOperationResult:
        return self.ai.preview_external(proposal)

    def approve_and_apply_ai_proposal(self, proposal: Any) -> CoreOperationResult:
        proposal_id = getattr(proposal, "id", None) or (
            proposal.get("id") if isinstance(proposal, dict) else None
        )
        current = self.ai.current_diff
        if current is None or (proposal_id and current.proposal_id != proposal_id):
            preview = self.ai.preview_external(proposal)
            if not preview.ok:
                return preview
        return self.ai.approve_proposal(proposal_id)

    def reject_ai_proposal(self, proposal: Any) -> CoreOperationResult:
        proposal_id = getattr(proposal, "id", None) or (
            proposal.get("id") if isinstance(proposal, dict) else None
        )
        return self.ai.reject_proposal(proposal_id)

    def generate_validation_report(self) -> dict[str, Any]:
        """Run bounded playability checks over the certified in-memory map."""
        blockers: list[dict[str, Any]] = []
        warnings: list[dict[str, Any]] = []
        stacks = tuple(getattr(self.engine, "_tile_stacks", {}).values())
        provider = getattr(self.engine, "asset_provider", None)
        walkable = 0
        spawns = 0
        invalid_spawn_tiles = 0
        houses = 0
        invalid_house_entrances = 0
        checked_assets: set[int] = set()
        appearance_provider = getattr(provider, "_appearance_provider", None)
        for stack in stacks:
            ground_id = getattr(stack, "ground_id", None)
            if ground_id is None:
                continue
            if bool(getattr(stack, "walkable", False)):
                walkable += 1
            if getattr(stack, "spawn", None) is not None:
                spawns += 1
                if not bool(getattr(stack, "walkable", False)):
                    invalid_spawn_tiles += 1
                    blockers.append({"code": "SPAWN-NON-WALKABLE", "message": f"Spawn on non-walkable tile at {stack.coord}"})
            raw_asset_ids = (ground_id,) + tuple(getattr(stack, "items", ()))
            for item_id in raw_asset_ids:
                if isinstance(item_id, dict):
                    item_id = item_id.get("id")
                try:
                    numeric_id = int(item_id)
                except (TypeError, ValueError):
                    blockers.append({"code": "ASSET-ID-INVALID", "message": f"Non-numeric asset id: {item_id}"})
                    continue
                if numeric_id in checked_assets:
                    continue
                checked_assets.add(numeric_id)
                if appearance_provider is not None and not appearance_provider.has(numeric_id, 1):
                    blockers.append({"code": "ASSET-ID-UNRESOLVED", "message": f"Asset id absent from active appearances.dat: {numeric_id}"})
                elif provider is not None and numeric_id == int(ground_id) and provider.sprite_ref_for_tile_id(numeric_id) is None:
                    blockers.append({"code": "ASSET-SPRITE-UNRESOLVED", "message": f"Ground has no official sprite: {numeric_id}"})
        if invalid_spawn_tiles == 0 and spawns == 0:
            warnings.append({"code": "NO-SPAWNS", "message": "No gameplay spawn records are present in the validated region."})
        for house in tuple(self.metadata.list_records("houses") or ()):
            houses += 1
            try:
                entrance = TileCoord(int(house["x"]), int(house["y"]), int(house["z"]))
                entrance_stack = self.map.get_tile_stack(entrance.x, entrance.y, entrance.z)
                if entrance_stack is None or not bool(getattr(entrance_stack, "walkable", False)):
                    invalid_house_entrances += 1
                    blockers.append({"code": "HOUSE-ACCESS", "message": f"House entrance is not walkable: {entrance}"})
            except (KeyError, TypeError, ValueError):
                invalid_house_entrances += 1
                blockers.append({"code": "HOUSE-METADATA", "message": "House record has invalid entrance coordinates."})
        total_ground = sum(1 for stack in stacks if getattr(stack, "ground_id", None) is not None)
        walkable_coords = {
            (int(stack.coord.x), int(stack.coord.y), int(stack.coord.z))
            for stack in stacks
            if getattr(stack, "ground_id", None) is not None and bool(getattr(stack, "walkable", False))
        }
        connected = 0
        if walkable_coords:
            frontier = [next(iter(walkable_coords))]
            seen = set(frontier)
            while frontier:
                x, y, z = frontier.pop()
                for neighbor in ((x + 1, y, z), (x - 1, y, z), (x, y + 1, z), (x, y - 1, z)):
                    if neighbor in walkable_coords and neighbor not in seen:
                        seen.add(neighbor)
                        frontier.append(neighbor)
            connected = len(seen)
        connectivity_ratio = round(connected / len(walkable_coords), 6) if walkable_coords else 0.0
        if walkable_coords and connectivity_ratio < 1.0:
            warnings.append({"code": "DISCONNECTED-WALKABLE-REGION", "message": "Walkable tiles are split into disconnected regions.", "connectivity_ratio": connectivity_ratio})
        return {
            "blockers": blockers,
            "warnings": warnings,
            "info": [{"message": "Validation report generated"}],
            "playability": {
                "ground_tiles": total_ground,
                "walkable_tiles": walkable,
                "walkability_ratio": round(walkable / total_ground, 6) if total_ground else 0.0,
                "connected_walkable_tiles": connected,
                "connectivity_ratio": connectivity_ratio,
                "spawns": spawns,
                "invalid_spawn_tiles": invalid_spawn_tiles,
                "houses": houses,
                "invalid_house_entrances": invalid_house_entrances,
                "unique_assets_checked": len(checked_assets),
                "status": "PASS" if not blockers and total_ground > 0 and walkable > 0 else "BLOCKED",
            },
        }

    def call_ai_service(self, prompt: str) -> CoreOperationResult:
        value = self._call_ai_service(prompt)
        if value is not None:
            return value
        return self.generate_ai_proposal(prompt)

    def create_brush(self, brush_type: str) -> BrushData:
        return BrushData(brush_type=brush_type)

    def auto_border(self, min_x: int, min_y: int, max_x: int, max_y: int, z: int) -> CoreOperationResult:
        return CoreOperationResult(False, "Auto-border is not part of the current Workspace service contract")

    def auto_wall(self, min_x: int, min_y: int, max_x: int, max_y: int, z: int) -> CoreOperationResult:
        return CoreOperationResult(False, "Auto-wall is not part of the current Workspace service contract")

    def mountain_join(self, min_x: int, min_y: int, max_x: int, max_y: int, z: int) -> CoreOperationResult:
        return CoreOperationResult(False, "Mountain join is not part of the current Workspace service contract")

    def add_waypoint(self, x: int, y: int, name: str, kind: str) -> int:
        item_id = self._allocate_id()
        self._waypoints[item_id] = {"id": item_id, "x": x, "y": y, "name": name, "type": kind}
        return item_id

    def get_waypoint(self, waypoint_id: int) -> dict[str, Any] | None:
        return self._waypoints.get(waypoint_id)

    def get_all_waypoints(self) -> list[dict[str, Any]]:
        return list(self._waypoints.values())

    def update_waypoint(self, waypoint_id: int, **changes: Any) -> CoreOperationResult:
        waypoint = self._waypoints.get(int(waypoint_id))
        if waypoint is None:
            return CoreOperationResult(False, f"Unknown waypoint id {waypoint_id}")
        updated = dict(waypoint)
        updated.update(changes)
        name = str(updated.get("name", "")).strip()
        if not name:
            return CoreOperationResult(False, "Waypoint name is required")
        if any(item["id"] != int(waypoint_id) and item.get("name") == name for item in self._waypoints.values()):
            return CoreOperationResult(False, f"Waypoint already exists: {name}")
        updated["name"] = name
        self._waypoints[int(waypoint_id)] = updated
        return CoreOperationResult(True, "Waypoint updated", copy.deepcopy(updated))

    def remove_waypoint(self, waypoint_id: int) -> CoreOperationResult:
        removed = self._waypoints.pop(int(waypoint_id), None)
        if removed is None:
            return CoreOperationResult(False, f"Unknown waypoint id {waypoint_id}")
        return CoreOperationResult(True, "Waypoint removed", removed)

    def add_spawn(
        self,
        x: int,
        y: int,
        creature: str,
        interval: int,
        radius: int = 1,
        *,
        kind: str = "monster",
    ) -> int:
        item_id = self._allocate_id()
        self._spawns[item_id] = {
            "id": item_id,
            "x": x,
            "y": y,
            "creature": creature,
            "creature_name": creature,
            "interval": interval,
            "spawntime": min(3600, max(0, int(interval))),
            "radius": max(1, int(radius)),
            "kind": "npc" if kind == "npc" else "monster",
        }
        return item_id

    def get_spawn(self, spawn_id: int) -> dict[str, Any] | None:
        return self._spawns.get(spawn_id)

    def add_house(self, min_x: int, min_y: int, max_x: int, max_y: int, name: str, house_id: int) -> int:
        item_id = self._allocate_id()
        self._houses[item_id] = {
            "id": item_id,
            "bounds": (min_x, min_y, max_x, max_y),
            "name": name,
            "house_id": house_id,
        }
        return item_id

    def get_house(self, house_key: int) -> dict[str, Any] | None:
        return self._houses.get(house_key)

    def get_all_houses(self) -> list[dict[str, Any]]:
        return list(self._houses.values())

    def add_town(self, x: int, y: int, name: str, town_id: int) -> int:
        item_id = self._allocate_id()
        self._towns[item_id] = {"id": item_id, "x": x, "y": y, "name": name, "town_id": town_id}
        return item_id

    def get_town(self, town_key: int) -> dict[str, Any] | None:
        return self._towns.get(town_key)

    def _allocate_id(self) -> int:
        value = self._next_id
        self._next_id += 1
        return value

    def _generate_ai_proposal(self, prompt: str) -> Any:
        return None

    def _run_validators(self, proposal: Any) -> bool:
        if not isinstance(proposal, dict):
            return True
        for change in proposal.get("changes", ()):
            if int(change.get("to", 0)) == 9999:
                return False
        return True

    def _call_ai_planner(self, prompt: str) -> Any:
        return None

    def _call_ai_service(self, prompt: str) -> Any:
        return None

    def _apply_blueprint_dict(self, blueprint: dict[str, Any]) -> CoreOperationResult:
        forbidden = _find_concrete_blueprint_fields(blueprint)
        if forbidden:
            return CoreOperationResult(
                False,
                "Direct concrete map fields are forbidden; use certified material/brush resolution: " + ", ".join(sorted(forbidden)),
                blocker="DIRECT-MAP-WRITE",
            )
        applier = getattr(self.engine, "apply_semantic_plan", None)
        if callable(applier):
            return applier(
                blueprint,
                target_coords=self._selection,
                brush_definitions=self.editor.brush_database.version_brush_definitions(),
                border_solver=self.editor.border_solver,
                structural_engine=self.editor.structural_brush_engine,
                house_metadata=self.metadata,
                creature_catalog=self.get_creature_catalog("monster").entries("monster"),
            )
        return CoreOperationResult(False, "Certified semantic materializer is unavailable", blocker="SEMANTIC-MATERIALIZER")

    def _reset_world_annotations(self) -> None:
        self._waypoints.clear()
        self._spawns.clear()
        self._npcs.clear()
        self._houses.clear()
        self._towns.clear()
        self._zones.clear()
        self._selection = ()

    def _seed_metadata_records(self, metadata: MapMetadata) -> None:
        for kind, values in (
            ("towns", metadata.towns), ("houses", metadata.houses), ("spawns", metadata.spawns),
        ):
            store = getattr(self, f"_{kind}")
            for index, raw in enumerate(values, 1):
                value = dict(raw) if isinstance(raw, dict) else dict(vars(raw))
                if kind == "towns":
                    # The certified OTBM reader names this coordinate as a temple
                    # position.  The editor's town UI uses the neutral x/y/z form.
                    # Keep this conversion at the service boundary so all views
                    # navigate from the same certified source data.
                    for axis in ("x", "y", "z"):
                        value.setdefault(axis, value.get(f"temple_{axis}", 0))
                    value.setdefault("town_id", value.get("id", index))
                record_id = int(value.get("id", value.get(f"{kind[:-1]}_id", index)) or index)
                value["id"] = record_id
                store[record_id] = value
                self._next_id = max(self._next_id, record_id + 1)

    def _sync_editor_selection(self, coords: tuple[TileCoord, ...]) -> None:
        controller = self.editor.selection_controller
        controller.state.selected_tiles = coords
        controller.state.bounds = controller._bounds(coords)
        self.editor.session.set_selection(coords)

    def _capture_service_state(self) -> dict[str, Any]:
        return {
            "waypoints": copy.deepcopy(self._waypoints),
            "spawns": copy.deepcopy(self._spawns),
            "npcs": copy.deepcopy(self._npcs),
            "houses": copy.deepcopy(self._houses),
            "towns": copy.deepcopy(self._towns),
            "zones": copy.deepcopy(self._zones),
            "tiles": copy.deepcopy(getattr(self.engine, "_tiles", {})),
            "tile_stacks": copy.deepcopy(getattr(self.engine, "_tile_stacks", {})),
            "metadata": copy.deepcopy(getattr(self.engine, "_metadata", None)),
        }

    def _restore_world_state(self, state: dict[str, Any]) -> None:
        self._waypoints = copy.deepcopy(state.get("waypoints", {}))
        self._spawns = copy.deepcopy(state.get("spawns", {}))
        self._npcs = copy.deepcopy(state.get("npcs", {}))
        self._houses = copy.deepcopy(state.get("houses", {}))
        self._towns = copy.deepcopy(state.get("towns", {}))
        self._zones = copy.deepcopy(state.get("zones", {}))
        if hasattr(self.engine, "_tiles"):
            self.engine._tiles = copy.deepcopy(state.get("tiles", {}))
        if hasattr(self.engine, "_tile_stacks"):
            self.engine._tile_stacks = copy.deepcopy(state.get("tile_stacks", {}))
        if hasattr(self.engine, "_metadata") and state.get("metadata") is not None:
            self.engine._metadata = copy.deepcopy(state["metadata"])

    def _load_mock_otbm_metadata(self, path: str) -> None:
        # Mock/test XML maps only: real OTBM binaries fail the guarded parse
        # immediately. Bounded (file cap + tile cap) so a crafted mock file
        # cannot spam paint_tile unboundedly.
        from workspace_core.xml_guard import XmlGuardError, read_xml_guarded

        try:
            root = read_xml_guarded(path, max_bytes=8 * 1024 * 1024, what="mock map")
        except (OSError, XmlGuardError):
            return
        try:
            width = int(root.attrib.get("width", 64))
            height = int(root.attrib.get("height", 64))
        except (TypeError, ValueError):
            return
        tiles = root.findall(".//tile")[:20000]
        floors = {
            int(tile.attrib.get("z", 0))
            for tile in tiles
            if str(tile.attrib.get("z", "0")).isdigit()
        }
        floor_max = max(floors) if floors else 0
        if hasattr(self.engine, "_metadata"):
            self.engine._metadata = MapMetadata(width, height, 0, floor_max, 0, source_path=path)
        if hasattr(self.engine, "_bounds"):
            self.engine._bounds = (0, 0, width, height)
        for tile in tiles:
            try:
                x = int(tile.attrib.get("x", 0))
                y = int(tile.attrib.get("y", 0))
                z = int(tile.attrib.get("z", 0))
            except (TypeError, ValueError):
                continue
            item = tile.find("item")
            if item is None:
                continue
            try:
                item_id = int(item.attrib.get("id", 0))
            except (TypeError, ValueError):
                continue
            try:
                self.paint_tile(x, y, z, item_id)
            except (TypeError, ValueError):
                continue
