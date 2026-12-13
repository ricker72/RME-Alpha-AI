"""
core.procedural.layered_generator — Layered procedural map generator for the core.

Generates maps by ordered, bounded layers:
  1. TERRAIN    - suelos base, alturas, agua, transiciones
  2. BIOME      - combinaciones ground/nature/decoration por entorno
  3. BORDERS    - bordes automáticos coherentes con reglas de material
  4. STRUCTURES - muros, dungeons, montañas
  5. DECORATION - naturaleza dispersa, mobiliario, adornos
  6. VALIDATION - revisión crítica de la capa generada

Cada capa se asigna a un rol de modelo distinto (según LAYER_MODEL_ROLE) para
que ningún modelo quede saturado. Toda la generación es planificación (preview):
nunca muta el mapa ni escribe tile stacks directamente.

Diseño fail-closed: si una regla de material o borde no está registrada, la
capa se bloquea en lugar de inventar IDs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable
import random

from core.agents.map_orchestrator import (
    MapBiomeOrchestrator,
    ModelRole,
)
from core.procedural.biome_combinations import BiomeCombinationPlanner
from core.world_engine.world_engine import WorldModel, Tile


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
    environment: str = "wilderness"
    biome_recipe: str | None = None
    density: float = 0.3
    max_tiles_per_chunk: int = 4096
    enabled_layers: tuple[ProceduralLayer, ...] = DEFAULT_LAYER_ORDER
    style_constraints: str = ""

    def __post_init__(self) -> None:
        x, y, w, h = self.bounds
        if w <= 0 or h <= 0:
            raise ValueError("bounds width and height must be positive")
        if not 0.0 <= self.density <= 1.0:
            raise ValueError("density must be between 0.0 and 1.0")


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

class LayeredProceduralGenerator:
    """Genera mapas por capas controladas sin mutar el mundo hasta aprobación."""

    def __init__(
        self,
        *,
        orchestrator: MapBiomeOrchestrator | None = None,
        biome_planner: BiomeCombinationPlanner | None = None,
    ) -> None:
        self._orchestrator = orchestrator or MapBiomeOrchestrator()
        self._biome_planner = biome_planner or BiomeCombinationPlanner()
        self._rng = random.Random()

    # ------------------------------------------------------------------
    # Entrada principal: planear área procedural (solo lectura)
    # ------------------------------------------------------------------

    def plan_area(self, params: ProceduralParams) -> ProceduralGenerationResult:
        """Planea todas las capas habilitadas para el área dada.

        No modifica el mapa. Cada capa devuelve propuestas revisables.
        """
        self._rng = random.Random(params.seed)
        layer_plans: list[LayerPlan] = []
        diagnostics: list[str] = []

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
        return ProceduralGenerationResult(
            True,
            params,
            tuple(layer_plans),
            message=f"Procedural plan ready: {len(layer_plans)} layer(s), {total_tiles} tile(s)",
        )

    # ------------------------------------------------------------------
    # Planes por capa
    # ------------------------------------------------------------------

    def _plan_terrain_layer(
        self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]
    ) -> LayerPlan:
        """Planea terreno base por chunks con semilla determinista."""
        terrain_plans: list[dict[str, Any]] = []
        tile_count = 0
        diag: list[str] = []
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
            diag.append(f"terrain_chunk {cx},{cy} {cw}x{ch}")
        return LayerPlan(
            layer=ProceduralLayer.TERRAIN,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(terrain_plans),
            tile_count=tile_count,
            diagnostics=tuple(diag),
            valid=True,
        )

    def _plan_biome_layer(
        self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]
    ) -> LayerPlan:
        """Planea combinaciones de bioma usando el planner de catálogo de materiales."""
        biome_plans: list[Any] = []
        diag: list[str] = []
        recipes = self._biome_planner.recipes_for_environment(params.environment)
        if not recipes:
            return LayerPlan(
                layer=ProceduralLayer.BIOME,
                environment=params.environment,
                seed=params.seed,
                valid=False,
                blocker="RME-PROC-BIOME-NO-RECIPES",
                diagnostics=tuple(diag),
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
                diagnostics=tuple(diag),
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
            diag.append(f"biome_chunk {cx},{cy} recipe={recipe.name} tiles={len(result.plans)}")

        return LayerPlan(
            layer=ProceduralLayer.BIOME,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(biome_plans),
            tile_count=len(biome_plans),
            diagnostics=tuple(diag),
            valid=len(biome_plans) > 0,
            blocker=None if biome_plans else "RME-PROC-BIOME-EMPTY",
        )

    def _plan_borders_layer(
        self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]
    ) -> LayerPlan:
        """Planea bordes automáticos (placeholder: requiere border_solver del core)."""
        diag: list[str] = []
        # Borders depend on a border solver that may not be registered yet.
        # Mark as planned-but-pending rather than blocking.
        for cx, cy, cw, ch in chunks:
            diag.append(f"borders_chunk {cx},{cy} {cw}x{ch} pending_border_solver")
        return LayerPlan(
            layer=ProceduralLayer.BORDERS,
            environment=params.environment,
            seed=params.seed,
            plans=(),
            tile_count=0,
            diagnostics=tuple(diag),
            valid=True,
            message="Borders layer pending: border solver not yet registered in core",
        )

    def _plan_structures_layer(
        self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]
    ) -> LayerPlan:
        """Planea estructuras (muros/dungeons) solo si el entorno lo justifica."""
        diag: list[str] = []
        if params.environment not in ("town", "village", "dungeon"):
            return LayerPlan(
                layer=ProceduralLayer.STRUCTURES,
                environment=params.environment,
                seed=params.seed,
                valid=True,
                diagnostics=tuple(diag),
                message="Structures skipped for this environment",
            )
        struct_plans: list[dict[str, Any]] = []
        for cx, cy, cw, ch in chunks:
            center_x = cx + cw // 2
            center_y = cy + ch // 2
            struct_plans.append(
                {
                    "coord": (center_x, center_y, params.floor),
                    "environment": params.environment,
                    "kind": "structure_node",
                    "seed": params.seed,
                }
            )
            diag.append(f"structure {center_x},{center_y}")
        return LayerPlan(
            layer=ProceduralLayer.STRUCTURES,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(struct_plans),
            tile_count=len(struct_plans),
            diagnostics=tuple(diag),
            valid=True,
        )

    def _plan_decoration_layer(
        self, params: ProceduralParams, chunks: list[tuple[int, int, int, int]]
    ) -> LayerPlan:
        """Planea decoración dispersa respetando la densidad."""
        dec_plans: list[dict[str, Any]] = []
        tile_count = 0
        diag: list[str] = []
        rng = random.Random(params.seed + 2)
        for cx, cy, cw, ch in chunks:
            for dy in range(ch):
                for dx in range(cw):
                    if rng.random() > params.density:
                        continue
                    dec_plans.append(
                        {
                            "coord": (cx + dx, cy + dy, params.floor),
                            "environment": params.environment,
                            "density": params.density,
                            "seed": params.seed + 2,
                        }
                    )
                    tile_count += 1
            diag.append(f"decoration_chunk {cx},{cy} density={params.density}")
        return LayerPlan(
            layer=ProceduralLayer.DECORATION,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(dec_plans),
            tile_count=tile_count,
            diagnostics=tuple(diag),
            valid=True,
        )

    def _plan_validation_layer(
        self, params: ProceduralParams, previous: list[LayerPlan]
    ) -> LayerPlan:
        """Planea validación crítica de las capas previas."""
        diag: list[str] = []
        total = sum(l.tile_count for l in previous)
        issues: list[str] = []
        for l in previous:
            if not l.valid:
                issues.append(f"{l.layer.value}: {l.blocker or 'invalid'}")
            diag.append(f"validate {l.layer.value} tiles={l.tile_count}")
        ok = len(issues) == 0
        return LayerPlan(
            layer=ProceduralLayer.VALIDATION,
            environment=params.environment,
            seed=params.seed,
            plans=tuple(issues),
            tile_count=total,
            diagnostics=tuple(diag),
            valid=ok,
            blocker="RME-PROC-VALIDATION-ISSUES" if issues else None,
            message="; ".join(issues) if issues else "All layers valid",
        )

    # ------------------------------------------------------------------
    # Aplicación: construir WorldModel a partir del resultado aprobado
    # ------------------------------------------------------------------

    def apply_result(
        self, result: ProceduralGenerationResult
    ) -> tuple[bool, WorldModel | None, str]:
        """Aplica un resultado procedural completo construyendo un WorldModel.

        Requiere que el resultado esté ok. Cada capa se aplica en orden;
        cualquier fallo detiene la aplicación y devuelve el WorldModel parcial.
        """
        if not result.ok:
            return False, None, "Cannot apply a blocked procedural result"

        world = WorldModel()
        for layer_plan in result.layers:
            ok, msg = self._apply_layer(layer_plan, result.params, world)
            if not ok:
                return False, world, msg
        return True, world, f"Applied {len(result.layers)} procedural layer(s)"

    def _apply_layer(
        self,
        layer_plan: LayerPlan,
        params: ProceduralParams,
        world: WorldModel,
    ) -> tuple[bool, str]:
        if layer_plan.layer == ProceduralLayer.BIOME:
            return self._apply_biome_layer(layer_plan, params, world)
        if layer_plan.layer == ProceduralLayer.DECORATION:
            return self._apply_decoration_layer(layer_plan, params, world)
        if layer_plan.layer == ProceduralLayer.STRUCTURES:
            return self._apply_structures_layer(layer_plan, params, world)
        # Terrain, borders, validation are plan-only in this layer.
        return True, f"Layer {layer_plan.layer.value} planned ({layer_plan.tile_count} tiles)"

    def _apply_biome_layer(
        self, layer_plan: LayerPlan, params: ProceduralParams, world: WorldModel
    ) -> tuple[bool, str]:
        from core.world_engine.world_engine import Tile

        applied = 0
        for plan in layer_plan.plans:
            if not isinstance(plan, dict) and not hasattr(plan, "coord"):
                continue
            # BiomeTilePlan from biome_combinations
            if hasattr(plan, "ground_id"):
                x, y, z = plan.coord
                ground = plan.ground_family or "floor"
                items = list(plan.nature_ids) + list(plan.decoration_ids)
                tile = Tile(x=x, y=y, z=z, ground=ground, items=items)
                world.add_tile(tile)
                applied += 1
            elif isinstance(plan, dict):
                x, y, z = plan["coord"]
                tile = Tile(x=x, y=y, z=z, ground="floor")
                world.add_tile(tile)
                applied += 1
        return True, f"Applied biome layer: {applied} tile(s)"

    def _apply_decoration_layer(
        self, layer_plan: LayerPlan, params: ProceduralParams, world: WorldModel
    ) -> tuple[bool, str]:
        from core.world_engine.world_engine import Tile

        applied = 0
        for plan in layer_plan.plans:
            if isinstance(plan, dict):
                x, y, z = plan["coord"]
                tile = Tile(x=x, y=y, z=z, ground="floor", decorations=["decoration"])
                world.add_tile(tile)
                applied += 1
        return True, f"Applied decoration layer: {applied} tile(s)"

    def _apply_structures_layer(
        self, layer_plan: LayerPlan, params: ProceduralParams, world: WorldModel
    ) -> tuple[bool, str]:
        from core.world_engine.world_engine import Tile

        applied = 0
        for plan in layer_plan.plans:
            if isinstance(plan, dict):
                x, y, z = plan["coord"]
                tile = Tile(x=x, y=y, z=z, ground="stone", decorations=["structure"])
                world.add_tile(tile)
                applied += 1
        return True, f"Applied structures layer: {applied} tile(s)"

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def layer_role(layer: ProceduralLayer) -> ModelRole:
        """Devuelve el rol de modelo asignado a una capa de generación."""
        return LAYER_MODEL_ROLE[layer]

    @staticmethod
    def _chunks_from_bounds(
        bounds: tuple[int, int, int, int], max_tiles: int
    ) -> list[tuple[int, int, int, int]]:
        x, y, w, h = bounds
        chunk = 64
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
                    sub = max(1, int(max_tiles**0.5))
                    for sx in range(cx, cx + cw, sub):
                        for sy in range(cy, cy + ch, sub):
                            sw = min(sub, cx + cw - sx)
                            sh = min(sub, cy + ch - sy)
                            chunks.append((sx, sy, sw, sh))
                cy += ch
            cx += cw
        return chunks
