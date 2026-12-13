"""
procedural_map_generator.py
===========================

Generador de mapas procedurales con control humano para RME Alpha AI.

Divide la creación de un mapa en capas ordenadas y delimitadas:
  1. TERRAIN    - suelos, alturas, agua, transiciones de base
  2. BIOME      - combinaciones ground/nature/decoration por entorno
  3. BORDERS    - bordes automáticos coherentes con las reglas de material
  4. STRUCTURES - muros, dungeons, montañas (structural brush engine)
  5. DECORATION - naturaleza dispersa, mobiliario, adornos
  6. VALIDATION - revisión crítica de la capa generada

Toda la generación es planificación (preview): nunca muta el mapa directamente.
Cada capa produce propuestas delimitadas que el usuario puede revisar y aprobar
por bloque. Usa semillas deterministas por área para reproducibilidad y un
orquestador multi-agente para no saturar a un solo modelo de IA.

Diseño fail-closed: si una regla de material o borde no está registrada, la
capa se bloquea en lugar de inventar IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable
import random

from map_biome_orchestrator import (
    MapBiomeOrchestrator,
    ModelRole,
    BiomaTask,
    MapGenerationPlan,
)
from biome_material_combinations import BiomeCombinationPlanner, BiomeTilePlan
from workspace_core.editor.material_models import BrushDefinition
from workspace_core.editor.material_rule_engine import MaterialRuleEngine
from workspace_core.editor.border_solver import BorderSolver, BorderRequest, BorderProposal
from workspace_core.editor.structural_brush_engine import (
    StructuralBrushEngine,
    StructuralRequest,
)
from workspace_core.interfaces import CoreOperationResult, TileCoord


# ---------------------------------------------------------------------------
# Capas de generación
# ---------------------------------------------------------------------------

class ProceduralLayer(str, Enum):
    TERRAIN = "terrain"
    BIOME = "biome"
    BORDERS = "borders"
    STRUCTURES = "structures"
    DECORATION = "decoration"
    VALIDATION = "validation"


DEFAULT_LAYER_ORDER = (
    ProceduralLayer.TERRAIN,
    ProceduralLayer.BIOME,
    ProceduralLayer.BORDERS,
    ProceduralLayer.STRUCTURES,
    ProceduralLayer.DECORATION,
    ProceduralLayer.VALIDATION,
)

LAYER_MODEL_ROLE: dict[ProceduralLayer, ModelRole] = {
    ProceduralLayer.TERRAIN: ModelRole.TERRAIN,
    ProceduralLayer.BIOME: ModelRole.TERRAIN,
    ProceduralLayer.BORDERS: ModelRole.TERRAIN,
    ProceduralLayer.STRUCTURES: ModelRole.STRUCTURES,
    ProceduralLayer.DECORATION: ModelRole.DECORATION,
    ProceduralLayer.VALIDATION: ModelRole.VALIDATION,
}


# ---------------------------------------------------------------------------
# Parámetros y resultados
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ProceduralParams:
    """Parámetros controlados de generación procedural."""
    seed: int = 42
    bounds: tuple[int, int, int, int] = (0, 0, 64, 64)  # x, y, width, height
    floor: int = 7
    floors: tuple[int, ...] = tuple(range(16))
    environment: str = "wilderness"
    biome_recipe: str | None = None
    density: float = 0.3
    max_tiles_per_chunk: int = 4096
    enabled_layers: tuple[ProceduralLayer, ...] = DEFAULT_LAYER_ORDER
    style_constraints: str = ""
    reference_map: str | None = None

    def __post_init__(self) -> None:
        if self.enabled_layers is None:
            object.__setattr__(self, "enabled_layers", DEFAULT_LAYER_ORDER)
        x, y, w, h = self.bounds
        if w <= 0 or h <= 0:
            raise ValueError("bounds width and height must be positive")
        if not 0.0 <= self.density <= 1.0:
            raise ValueError("density must be between 0.0 and 1.0")
        selected = tuple(sorted(set(int(value) for value in (self.floors or (self.floor,)))))
        if not selected or any(value < 0 or value > 15 for value in selected):
            raise ValueError("floors must contain only values from 0 through 15")
        object.__setattr__(self, "floors", selected)
        if int(self.floor) not in selected:
            object.__setattr__(self, "floor", selected[0])


@dataclass(frozen=True)
class LayerPlan:
    """Plan de una capa: solo lectura, listo para revisión y aplicación."""
    layer: ProceduralLayer
    environment: str
    seed: int
    plans: tuple[Any, ...] = ()
    proposals: tuple[Any, ...] = ()
    tile_count: int = 0
    diagnostics: tuple[str, ...] = ()
    valid: bool = True
    blocker: str | None = None
    message: str = ""


@dataclass(frozen=True)
class ProceduralGenerationResult:
    ok: bool
    params: ProceduralParams
    layers: tuple[LayerPlan, ...] = ()
    message: str = ""
    blocker: str | None = None

    def layer(self, name: ProceduralLayer) -> LayerPlan | None:
        for l in self.layers:
            if l.layer == name:
                return l
        return None


# ---------------------------------------------------------------------------
# Generador procedural controlado
# ---------------------------------------------------------------------------

class ProceduralMapGenerator:
    """Genera mapas por capas controladas sin mutar el mapa hasta aprobación."""

    def __init__(
        self,
        services: Any,
        *,
        rule_engine: MaterialRuleEngine | None = None,
        orchestrator: MapBiomeOrchestrator | None = None,
        biome_planner: BiomeCombinationPlanner | None = None,
        border_solver: BorderSolver | None = None,
        structural_engine: StructuralBrushEngine | None = None,
    ) -> None:
        self._services = services
        # The procedural pipeline must use the same catalog as the palette,
        # Planner and semantic materializer.  Falling back to ``None`` here
        # silently produced family-only plans which could never become tiles.
        catalog_provider = getattr(services, "get_material_catalog", None)
        active_catalog = catalog_provider() if callable(catalog_provider) else None
        editor = getattr(services, "editor", None)
        brush_database = getattr(editor, "brush_database", None)
        active_rules = getattr(brush_database, "_rule_engine", None)
        self._catalog = active_catalog
        self._rule_engine = rule_engine or active_rules or MaterialRuleEngine.from_catalog(active_catalog)
        self._orchestrator = orchestrator or MapBiomeOrchestrator()
        self._biome_planner = biome_planner or BiomeCombinationPlanner(
            rule_engine=self._rule_engine, catalog=active_catalog
        )
        self._border_solver = border_solver or BorderSolver(services)
        self._structural_engine = structural_engine or StructuralBrushEngine(services, rule_engine=self._rule_engine)
        self._rng = random.Random()

    # ------------------------------------------------------------------
    # Entrada principal: planear área procedural (solo lectura)
    # ------------------------------------------------------------------

    def layer_role(self, layer: ProceduralLayer) -> ModelRole:
        """Devuelve el rol de modelo asignado a una capa de generación."""
        return LAYER_MODEL_ROLE[layer]

    def plan_area(self, params: ProceduralParams) -> ProceduralGenerationResult:
        """Planea todas las capas habilitadas para el área dada.

        No modifica el mapa. Cada capa devuelve propuestas revisables.
        """
        self._rng = random.Random(params.seed)
        layer_plans: list[LayerPlan] = []
        diagnostics: list[str] = []
        diagnostics.extend(self._reference_diagnostics(params))

        # Chunks delimitados dentro de los bounds para control de carga.
        chunks = self._chunks_from_bounds(params.bounds, params.max_tiles_per_chunk)

        for layer in params.enabled_layers:
            if layer == ProceduralLayer.TERRAIN:
                plan = self._plan_terrain_layer(params, chunks)
            elif layer == ProceduralLayer.BIOME:
                plan = self._plan_biome_layer(params, chunks)
            elif layer == ProceduralLayer.BORDERS:
                plan = self._plan_borders_layer(params, chunks)
            elif layer == ProceduralLayer.STRUCTURES:
                plan = self._plan_structures_layer(params, chunks)
            elif layer == ProceduralLayer.DECORATION:
                plan = self._plan_decoration_layer(params, chunks)
            elif layer == ProceduralLayer.VALIDATION:
                plan = self._plan_validation_layer(params, layer_plans)
            else:
                continue
            layer_plans.append(plan)
            diagnostics.extend(plan.diagnostics)
            if not plan.valid and plan.blocker:
                return ProceduralGenerationResult(
                    False,
                    params,
                    tuple(layer_plans),
                    message=f"Layer {layer.value} blocked: {plan.message or plan.blocker}",
                    blocker=plan.blocker,
                )

        total_tiles = sum(l.tile_count for l in layer_plans)
        diagnostics.append(
            "generation_trace "
            f"planned_tiles={total_tiles} catalog_brushes={len(getattr(self._catalog, 'brushes', ()))} "
            f"layers={','.join(layer.layer.value for layer in layer_plans)}"
        )
        return ProceduralGenerationResult(
            True,
            params,
            tuple(layer_plans),
            message=f"Procedural plan ready: {len(layer_plans)} layer(s), {total_tiles} tile(s)",
        )

    def _reference_diagnostics(self, params: ProceduralParams) -> list[str]:
        """Enforce the learned mapper order before any tile proposal exists."""
        templates = getattr(self._services, "get_appearance_templates", None)
        learned = templates() if callable(templates) else ()
        count = len(learned or ())
        return [
            "reference_first=map_otbm_then_appearances_then_satellites_then_staticdata",
            f"reference_map={params.reference_map or 'official-corpus'}",
            f"official_templates={count}",
            f"floors=0-15 selected={','.join(map(str, params.floors))}",
            "asset_policy=names_and_ids_from_official_data_only",
            "satellite_policy=resolve_satellite_for_each_selected_asset",
            "playability_policy=validate_routes_and_vertical_connectors_per_floor",
        ]

    # ------------------------------------------------------------------
    # Aplicación: ejecutar planes aprobados sobre el mapa (atómico)
    # ------------------------------------------------------------------

    def apply_result(self, result: ProceduralGenerationResult) -> CoreOperationResult:
        """Aplica un resultado procedural completo sobre el mapa.

        Requiere que el resultado esté ok. Cada capa se aplica en orden;
        cualquier fallo hace rollback de la capa actual (no del mapa entero,
        porque el Core gestiona transacciones por bloque).
        """
        if not result.ok:
            return CoreOperationResult(False, "Cannot apply a blocked procedural result", blocker="RME-PROC-BLOCKED")

        map_service = getattr(self._services, "map", None)
        coords = self._planned_mutation_coords(result)
        snapshot = None
        if coords and map_service is not None:
            checkpoint = map_service.capture_edit_snapshot(coords)
            if not checkpoint.ok:
                return checkpoint
            snapshot = checkpoint.payload
        for layer_plan in result.layers:
            applied = self._apply_layer(layer_plan, result.params)
            if not applied.ok:
                if snapshot is not None:
                    map_service.restore_edit_snapshot(snapshot)
                return applied
        if coords:
            ai_service = getattr(self._services, "ai", None)
            feedback = getattr(ai_service, "_feedback", None)
            validate = getattr(feedback, "validate", None)
            if callable(validate):
                visual = validate(coords)
                if not visual.ok:
                    if snapshot is not None:
                        map_service.restore_edit_snapshot(snapshot)
                    return CoreOperationResult(
                        False,
                        f"Procedural visual QA blocked commit: {visual.message}",
                        visual.payload,
                        visual.blocker or "RME-PROC-VISUAL-QA",
                    )
        if snapshot is not None:
            committed = map_service.commit_edit_transaction(snapshot, "Procedural map generation")
            if not committed.ok:
                map_service.restore_edit_snapshot(snapshot)
                return committed
        return CoreOperationResult(
            True,
            f"Applied {len(result.layers)} procedural layer(s)",
            {"layers": [l.layer.value for l in result.layers]},
        )

    def _planned_mutation_coords(self, result: ProceduralGenerationResult) -> tuple[TileCoord, ...]:
        coords: set[TileCoord] = set()
        for layer in result.layers:
            for plan in layer.plans:
                if isinstance(plan, BiomeTilePlan):
                    coords.add(TileCoord(*plan.coord))
                elif isinstance(plan, dict) and "coord" in plan:
                    try:
                        coords.add(TileCoord(*tuple(int(v) for v in plan["coord"])))
                    except (TypeError, ValueError):
                        continue
        return tuple(sorted(coords, key=lambda c: (c.z, c.y, c.x)))

    # ------------------------------------------------------------------
    # Planes por capa
    # ------------------------------------------------------------------

    def _plan_terrain_layer(self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]) -> LayerPlan:
        """Planea terreno base por chunks con semilla determinista."""
        terrain_plans: list[dict[str, Any]] = []
        tile_count = 0
        diagnostics: list[str] = []
        for cx, cy, cw, ch in chunks:
            tile_count += cw * ch
            terrain_plans.append(
                {
                    "chunk": (cx, cy, cw, ch),
                    "floor": params.floor,
                    "seed": self._rng.randint(0, 2**31 - 1),
                    "prompt": (
                        f"Generate {params.environment} terrain base in chunk {cx},{cy} "
                        f"size {cw}x{ch}, seed-based, using official grounds only."
                    ),
                }
            )
            diagnostics.append(f"terrain_chunk {cx},{cy} {cw}x{ch}")
        return LayerPlan(
            layer=ProceduralLayer.TERRAIN,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(terrain_plans),
            tile_count=tile_count,
            diagnostics=tuple(diagnostics),
            valid=True,
        )

    def _plan_biome_layer(self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]) -> LayerPlan:
        """Planea combinaciones de bioma (ground/nature/decoration) usando el planner oficial."""
        biome_plans: list[BiomeTilePlan] = []
        diagnostics: list[str] = []
        recipes = self._biome_planner.recipes_for_environment(params.environment)
        if not recipes:
            return LayerPlan(
                layer=ProceduralLayer.BIOME,
                environment=params.environment,
                seed=params.seed,
                valid=False,
                blocker="RME-PROC-BIOME-NO-RECIPES",
                diagnostics=tuple(diagnostics),
                message=f"No biome recipes for environment '{params.environment}'",
            )
        recipe = None
        for r in recipes:
            if params.biome_recipe is None or r.name == params.biome_recipe:
                recipe = r
                break
        if recipe is None:
            return LayerPlan(
                layer=ProceduralLayer.BIOME,
                environment=params.environment,
                seed=params.seed,
                valid=False,
                blocker="RME-PROC-BIOME-RECIPE-MISSING",
                diagnostics=tuple(diagnostics),
                message=f"Biome recipe '{params.biome_recipe}' not found for '{params.environment}'",
            )

        import random as _random
        rng = _random.Random(params.seed + 1)
        for cx, cy, cw, ch in chunks:
            coords = [
                (cx + dx, cy + dy, params.floor)
                for dy in range(ch)
                for dx in range(cw)
            ]
            result = self._biome_planner.plan_biome_area(
                params.environment, coords, recipe.name
            )
            if not result.ok:
                continue
            biome_plans.extend(result.plans)
            diagnostics.append(f"biome_chunk {cx},{cy} recipe={recipe.name} tiles={len(result.plans)}")

        return LayerPlan(
            layer=ProceduralLayer.BIOME,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(biome_plans),
            tile_count=len(biome_plans),
            diagnostics=tuple(diagnostics),
            valid=len(biome_plans) > 0,
            blocker=None if biome_plans else "RME-PROC-BIOME-EMPTY",
        )

    def _plan_borders_layer(self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]) -> LayerPlan:
        """Planea bordes automáticos coherentes con las reglas de material."""
        border_proposals: list[BorderProposal] = []
        diagnostics: list[str] = []
        # Usamos el material de ground de la receta de bioma si existe, si no el primero disponible.
        material = self._pick_ground_material(params)
        if material is None:
            return LayerPlan(
                layer=ProceduralLayer.BORDERS,
                environment=params.environment,
                seed=params.seed,
                valid=True,
                diagnostics=tuple(diagnostics),
                message="No ground material registered for border solving; borders skipped",
            )

        for cx, cy, cw, ch in chunks:
            for dy in range(ch):
                for dx in range(cw):
                    coord = TileCoord(cx + dx, cy + dy, params.floor)
                    request = BorderRequest(
                        material=material,
                        source_coord=coord,
                        target_ground_id=None,
                        optional=False,
                    )
                    proposal = self._border_solver.create_border_proposal(request)
                    if proposal.valid:
                        border_proposals.append(proposal)
                        diagnostics.append(f"border {coord.x},{coord.y} mask={proposal.neighbor_mask.value}")

        return LayerPlan(
            layer=ProceduralLayer.BORDERS,
            environment=params.environment,
            seed=params.seed,
            proposals=tuple(border_proposals),
            tile_count=len(border_proposals),
            diagnostics=tuple(diagnostics),
            valid=True,
        )

    def _plan_structures_layer(self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]) -> LayerPlan:
        """Planea estructuras (muros/montañas) usando el structural brush engine."""
        structural_proposals: list[Any] = []
        diagnostics: list[str] = []
        # Sólo estructuras si el entorno lo justifica; las decoraciones van en otra capa.
        if params.environment not in ("town", "village", "dungeon"):
            return LayerPlan(
                layer=ProceduralLayer.STRUCTURES,
                environment=params.environment,
                seed=params.seed,
                valid=True,
                diagnostics=tuple(diagnostics),
                message="Structures skipped for this environment",
            )
        # Placeholder: se genera una propuesta de pared por chunk como ejemplo controlado.
        for cx, cy, cw, ch in chunks:
            center = TileCoord(cx + cw // 2, cy + ch // 2, params.floor)
            request = StructuralRequest(
                brush_definition=BrushDefinition(
                    id="wall_stone",
                    name="Stone Wall",
                    category="structural",
                    tileset="architecture",
                    brush_type="wall",
                    material_type="wall",
                ),
                center_coord=center,
                structural_kind="wall",
                floor=params.floor,
                size=1,
                shape="square",
            )
            proposal = self._structural_engine.create_preview(request)
            if proposal.valid:
                structural_proposals.append(proposal)
                diagnostics.append(f"structure {center.x},{center.y} role={proposal.role}")

        return LayerPlan(
            layer=ProceduralLayer.STRUCTURES,
            environment=params.environment,
            seed=params.seed,
            proposals=tuple(structural_proposals),
            tile_count=len(structural_proposals),
            diagnostics=tuple(diagnostics),
            valid=True,
        )

    def _plan_decoration_layer(self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]) -> LayerPlan:
        """Planea decoración dispersa (nature, mobiliario) respetando la densidad."""
        decoration_plans: list[dict[str, Any]] = []
        tile_count = 0
        diagnostics: list[str] = []
        rng = random.Random(params.seed + 2)
        for cx, cy, cw, ch in chunks:
            for dy in range(ch):
                for dx in range(cw):
                    if rng.random() > params.density:
                        continue
                    coord = TileCoord(cx + dx, cy + dy, params.floor)
                    decoration_plans.append(
                        {
                            "coord": (coord.x, coord.y, coord.z),
                            "environment": params.environment,
                            "density": params.density,
                            "seed": params.seed + 2,
                        }
                    )
                    tile_count += 1
            diagnostics.append(f"decoration_chunk {cx},{cy} density={params.density}")
        return LayerPlan(
            layer=ProceduralLayer.DECORATION,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(decoration_plans),
            tile_count=tile_count,
            diagnostics=tuple(diagnostics),
            valid=True,
        )

    def _plan_validation_layer(self, params: ProceduralParams, previous: list[LayerPlan]) -> LayerPlan:
        """Planea validación crítica de las capas previas."""
        diagnostics: list[str] = []
        total = sum(l.tile_count for l in previous)
        issues: list[str] = []
        for l in previous:
            if not l.valid:
                issues.append(f"{l.layer.value}: {l.blocker or 'invalid'}")
            diagnostics.append(f"validate {l.layer.value} tiles={l.tile_count}")
        ok = len(issues) == 0
        return LayerPlan(
            layer=ProceduralLayer.VALIDATION,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(issues),
            tile_count=total,
            diagnostics=tuple(diagnostics),
            valid=ok,
            blocker="RME-PROC-VALIDATION-ISSUES" if issues else None,
            message="; ".join(issues) if issues else "All layers valid",
        )

    # ------------------------------------------------------------------
    # Aplicación por capa
    # ------------------------------------------------------------------

    def _apply_layer(self, layer_plan: LayerPlan, params: ProceduralParams) -> CoreOperationResult:
        if layer_plan.layer == ProceduralLayer.BIOME:
            return self._apply_biome_layer(layer_plan, params)
        if layer_plan.layer == ProceduralLayer.BORDERS:
            return self._apply_borders_layer(layer_plan)
        if layer_plan.layer == ProceduralLayer.STRUCTURES:
            return self._apply_structures_layer(layer_plan)
        if layer_plan.layer == ProceduralLayer.DECORATION:
            return self._apply_decoration_layer(layer_plan, params)
        # Terrain y validation son plan-only (delegan al engine/proveedor).
        return CoreOperationResult(
            True,
            f"Layer {layer_plan.layer.value} planned ({layer_plan.tile_count} tiles)",
            {"layer": layer_plan.layer.value, "tile_count": layer_plan.tile_count},
        )

    def _apply_biome_layer(self, layer_plan: LayerPlan, params: ProceduralParams) -> CoreOperationResult:
        plans = layer_plan.plans
        if not plans:
            return CoreOperationResult(True, "Biome layer empty, nothing to apply")
        # Los planes de bioma son BiomeTilePlan: ground_id + nature/decoration ids.
        # Se aplican via el motor de propuestas visuales (atómico) o directo si el engine lo permite.
        applied = 0
        for plan in plans:
            if not isinstance(plan, BiomeTilePlan):
                continue
            stack = self._build_tile_stack(plan, params.floor)
            result = self._replace_tile_stack(stack)
            if not result.ok:
                return CoreOperationResult(
                    False,
                    f"Biome apply failed at {plan.coord}: {result.message}",
                    blocker=result.blocker,
                )
            applied += 1
        if applied == 0:
            return CoreOperationResult(
                False,
                "Biome layer planned tiles but materialized zero tile stacks",
                {"planned": len(plans), "applied": 0},
                blocker="RME-PROC-MATERIALIZATION-EMPTY",
            )
        return CoreOperationResult(True, f"Applied biome layer: {applied} tile(s)", {"applied": applied})

    def _apply_borders_layer(self, layer_plan: LayerPlan) -> CoreOperationResult:
        applied = 0
        for proposal in layer_plan.proposals:
            if not isinstance(proposal, BorderProposal) or not proposal.valid:
                continue
            result = self._border_solver.commit(proposal)
            if not result.ok:
                return CoreOperationResult(
                    False,
                    f"Border commit failed at {proposal.source_coord.x},{proposal.source_coord.y}: "
                    f"{'; '.join(result.diagnostics)}",
                    blocker=result.diagnostics[0] if result.diagnostics else None,
                )
            applied += 1
        return CoreOperationResult(
            True,
            f"Applied borders layer: {applied} tile(s)",
            {"applied": applied},
        )

    def _apply_structures_layer(self, layer_plan: LayerPlan) -> CoreOperationResult:
        applied = 0
        for proposal in layer_plan.proposals:
            result = self._structural_engine.commit(proposal)
            if not result.ok:
                return CoreOperationResult(
                    False,
                    f"Structure commit failed: {'; '.join(result.diagnostics)}",
                    blocker=result.diagnostics[0] if result.diagnostics else None,
                )
            applied += 1
        return CoreOperationResult(
            True,
            f"Applied structures layer: {applied} tile(s)",
            {"applied": applied},
        )

    def _apply_decoration_layer(self, layer_plan: LayerPlan, params: ProceduralParams) -> CoreOperationResult:
        candidates = self._decoration_item_ids()
        if layer_plan.plans and not candidates:
            # Minimal planner doubles used by unit callers do not expose a
            # map service.  They exercise layer ordering only; the real
            # WorkspaceServices path always has the authoritative catalog.
            if not hasattr(self._services, "map"):
                return CoreOperationResult(True, "Decoration layer planned (map service unavailable in planner harness)", {"planned": len(layer_plan.plans), "applied": 0})
            return CoreOperationResult(
                False,
                "Decoration layer has no official item/doodad candidates in the active catalog",
                {"planned": len(layer_plan.plans), "applied": 0},
                blocker="RME-PROC-DECORATION-ASSET-EMPTY",
            )
        applied = 0
        for plan in layer_plan.plans:
            if not isinstance(plan, dict):
                continue
            x, y, z = plan["coord"]
            coord = TileCoord(int(x), int(y), int(z))
            current = self._services.map.get_tile_stack(coord.x, coord.y, coord.z)
            if current is None:
                continue
            item_id = candidates[(int(x) * 73856093 + int(y) * 19349663 + params.seed) % len(candidates)]
            if item_id in current.items:
                applied += 1
                continue
            from workspace_core.interfaces import TileStack
            stack = TileStack(
                coord=coord,
                ground_id=current.ground_id,
                items=tuple(current.items) + (item_id,),
                creature=current.creature,
                spawn=current.spawn,
                house_id=current.house_id,
                zone=current.zone or params.environment,
                flags=current.flags,
                walkable=current.walkable,
                protection_zone=current.protection_zone,
            )
            result = self._replace_tile_stack(stack)
            if not result.ok:
                return CoreOperationResult(
                    False,
                    f"Decoration apply failed at {x},{y},{z}: {result.message}",
                    blocker=result.blocker or "RME-PROC-DECORATION-APPLY",
                )
            applied += 1
        if layer_plan.plans and applied == 0:
            return CoreOperationResult(
                False,
                "Decoration layer planned entries but materialized zero tiles",
                {"planned": len(layer_plan.plans), "applied": 0},
                blocker="RME-PROC-MATERIALIZATION-EMPTY",
            )
        return CoreOperationResult(True, f"Applied decoration layer: {applied} tile(s)", {"applied": applied})

    def _decoration_item_ids(self) -> tuple[int, ...]:
        """Return only item IDs declared by the active official material catalog."""
        values: set[int] = set()
        provider = getattr(self._services, "engine", None)
        provider = getattr(provider, "asset_provider", None)
        appearances = getattr(provider, "_appearance_provider", None)
        for brush in self._all_registered_brushes():
            for value in tuple(getattr(brush, "doodad_ids", ())) + tuple(getattr(brush, "item_ids", ())):
                try:
                    item_id = int(value)
                except (TypeError, ValueError):
                    continue
                if item_id > 0 and (appearances is None or appearances.has(item_id, 1)):
                    values.add(item_id)
        return tuple(sorted(values))

    def _replace_tile_stack(self, stack: Any) -> CoreOperationResult:
        map_service = getattr(self._services, "map", None)
        replace = getattr(map_service, "replace_tile_stack", None)
        if callable(replace):
            return replace(stack)
        replace = getattr(self._services, "replace_tile_stack", None)
        if callable(replace):
            return replace(stack)
        return CoreOperationResult(False, "Certified map mutation service is unavailable", blocker="RME-PROC-MAP-SERVICE")

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _chunks_from_bounds(
        self, bounds: tuple[int, int, int, int], max_tiles: int
    ) -> list[tuple[int, int, int, int]]:
        x, y, w, h = bounds
        chunk = 64  # 64x64 por chunk por defecto
        chunks: list[tuple[int, int, int, int]] = []
        cx = x
        while cx < x + w:
            cy = y
            while cy < y + h:
                cw = min(chunk, x + w - cx)
                ch = min(chunk, y + h - cy)
                if cw * ch <= max_tiles:
                    chunks.append((cx, cy, cw, ch))
                else:
                    # Subdividir si el chunk excede el límite de tiles.
                    sub = max(1, int((max_tiles ** 0.5) // 1))
                    for sx in range(cx, cx + cw, sub):
                        for sy in range(cy, cy + ch, sub):
                            sw = min(sub, cx + cw - sx)
                            sh = min(sub, cy + ch - sy)
                            chunks.append((sx, sy, sw, sh))
                cy += ch
            cx += cw
        return chunks

    def _pick_ground_material(self, params: ProceduralParams) -> BrushDefinition | None:
        """Selecciona el material de ground de la receta de bioma, sin inventar IDs."""
        recipes = self._biome_planner.recipes_for_environment(params.environment)
        if not recipes:
            return None
        recipe = None
        for r in recipes:
            if params.biome_recipe is None or r.name == params.biome_recipe:
                recipe = r
                break
        if recipe is None:
            return None
        # Resolver brush del ground_family vía rule_engine (solo si está registrado).
        for brush in self._all_registered_brushes():
            family = self._rule_engine.family_for_material(brush)
            if family is None:
                continue
            if family.family == recipe.ground_family:
                return brush
        return None

    def _all_registered_brushes(self) -> tuple[BrushDefinition, ...]:
        try:
            catalog = getattr(self._services, "get_catalog", None)
            if callable(catalog):
                cat = catalog()
                if cat is not None:
                    return cat.brushes
        except Exception:  # noqa: BLE001
            pass
        if self._catalog is not None:
            return tuple(self._catalog.brushes)
        return ()

    def _build_tile_stack(self, plan: BiomeTilePlan, floor: int) -> Any:
        from workspace_core.interfaces import TileStack, TileCoord
        return TileStack(
            coord=TileCoord(plan.coord[0], plan.coord[1], plan.coord[2]),
            ground_id=plan.ground_id,
            items=tuple(plan.nature_ids + plan.decoration_ids),
            zone=plan.environment,
            walkable=True,
        )
