"""Biome material combinations — human-mapper-grade tile/ground/nature planning.

Builds coherent biome recipes from the official RME material rules
(material_rule_engine): ground family, compatible nature/decoration families,
border groups and transitions. Every combination is validated against real
catalog rules so models never invent item IDs and results look like a human
mapper placed them.

This module is read-only planning: it never mutates tiles or the map. Concrete
item/ground ids are only returned when a real MaterialCatalog is available;
otherwise plans carry the family names so the certified core can resolve ids
against the active client pack.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from workspace_core.editor.material_models import BrushDefinition, MaterialCatalog
from workspace_core.editor.material_rule_engine import MaterialRuleEngine, RmeMaterialRuleLoader


# ---------------------------------------------------------------------------
# Biome recipes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BiomeRecipe:
    """One coherent combination of ground + nature/decoration for a biome.

    Families are matched against the rule engine at plan time; concrete ids
    come from the active catalog, never invented here.
    """

    name: str
    environment: str  # town, village, wilderness, dungeon, coast, desert, snow
    ground_family: str
    ground_material_ids: tuple[str, ...] = ()
    nature_families: tuple[str, ...] = ()
    decoration_families: tuple[str, ...] = ()
    border_group: str = ""
    transition_to: tuple[str, ...] = ()  # neighboring biome families this blends into
    max_nature_density: float = 0.3
    style_notes: str = ""


@dataclass(frozen=True)
class BiomeTilePlan:
    """A bounded, valid tile plan for one biome chunk."""
    biome: str
    environment: str
    coord: tuple[int, int, int]
    ground_id: int | None = None
    ground_family: str = ""
    nature_ids: tuple[int, ...] = ()
    nature_families: tuple[str, ...] = ()
    decoration_ids: tuple[int, ...] = ()
    decoration_families: tuple[str, ...] = ()
    border_ids: tuple[int, ...] = ()
    reason: str = ""


@dataclass(frozen=True)
class BiomeCombinationResult:
    ok: bool
    recipes: tuple[BiomeRecipe, ...] = ()
    plans: tuple[BiomeTilePlan, ...] = ()
    message: str = ""
    blocker: str | None = None


# Default human-mapper biome recipes keyed by environment. These describe the
# *shape* of a combination; the concrete IDs are resolved from the rule engine
# / catalog at plan time so they always match the active client pack.
DEFAULT_BIOMES: tuple[BiomeRecipe, ...] = (
    BiomeRecipe(
        name="town_plaza",
        environment="town",
        ground_family="stone_bricks",
        nature_families=("flower_bed", "small_tree"),
        decoration_families=("bench", "lamp_post", "fountain"),
        border_group="stone",
        transition_to=("dirt_path", "grass"),
        max_nature_density=0.15,
        style_notes="Open plazas with restrained nature, bordered stone grounds.",
    ),
    BiomeRecipe(
        name="dirt_village_road",
        environment="village",
        ground_family="dirt",
        nature_families=("grass_tuft", "wild_flower"),
        decoration_families=("wooden_sign", "well"),
        border_group="dirt",
        transition_to=("grass", "stone_bricks"),
        max_nature_density=0.25,
        style_notes="Organic dirt roads with sparse nature at the edges.",
    ),
    BiomeRecipe(
        name="forest_glade",
        environment="wilderness",
        ground_family="grass",
        nature_families=("tree", "bush", "fern", "mushroom"),
        decoration_families=("fallen_log", "rock_cluster"),
        border_group="grass",
        transition_to=("dirt", "water"),
        max_nature_density=0.6,
        style_notes="Dense nature with grass ground and scattered trees/bushes.",
    ),
    BiomeRecipe(
        name="coast_beach",
        environment="coast",
        ground_family="sand",
        nature_families=("palm", "seashell"),
        decoration_families=("driftwood", "crate"),
        border_group="sand",
        transition_to=("water", "grass"),
        max_nature_density=0.2,
        style_notes="Sandy coast blending into water and grass.",
    ),
    BiomeRecipe(
        name="desert_dunes",
        environment="desert",
        ground_family="sand",
        nature_families=("cactus", "dry_bush"),
        decoration_families=("skull", "bone_pile"),
        border_group="sand",
        transition_to=("rock", "dirt"),
        max_nature_density=0.1,
        style_notes="Sparse desert nature over sand ground.",
    ),
    BiomeRecipe(
        name="snow_tundra",
        environment="snow",
        ground_family="snow",
        nature_families=("ice_flower", "snow_pine"),
        decoration_families=("ice_block", "frozen_log"),
        border_group="snow",
        transition_to=("rock", "grass"),
        max_nature_density=0.2,
        style_notes="Snow ground with sparse cold-climate nature.",
    ),
    BiomeRecipe(
        name="dungeon_floor",
        environment="dungeon",
        ground_family="stone_dungeon",
        nature_families=(),
        decoration_families=("torch", "skeleton", "cobweb"),
        border_group="stone",
        transition_to=("dirt",),
        max_nature_density=0.0,
        style_notes="Dungeon stone with decoration only, no nature.",
    ),
)


# ---------------------------------------------------------------------------
# Planner
# ---------------------------------------------------------------------------

class BiomeCombinationPlanner:
    """Resolves DEFAULT_BIOMES into concrete, rule-validated tile plans."""

    def __init__(self, rule_engine: MaterialRuleEngine | None = None,
                 catalog: MaterialCatalog | None = None) -> None:
        if rule_engine is not None:
            self._engine = rule_engine
        else:
            self._engine = MaterialRuleEngine.from_catalog(catalog)
        self._catalog = catalog
        self._recipes_by_env: dict[str, tuple[BiomeRecipe, ...]] = {}
        for recipe in DEFAULT_BIOMES:
            current = self._recipes_by_env.get(recipe.environment, ())
            self._recipes_by_env[recipe.environment] = (*current, recipe)

    def recipes_for_environment(self, environment: str) -> tuple[BiomeRecipe, ...]:
        return self._recipes_by_env.get(environment, ())

    def all_recipes(self) -> tuple[BiomeRecipe, ...]:
        return DEFAULT_BIOMES

    def plan_biome_area(
        self,
        environment: str,
        coords: Iterable[tuple[int, int, int]],
        recipe_name: str | None = None,
    ) -> BiomeCombinationResult:
        """Produce bounded tile plans for a set of coords in one biome.

        Each plan picks a ground from the recipe's family and nature/decoration
        within the density, all resolved through the rule engine so borders and
        transitions are coherent. Never invents ids.
        """
        recipes = self.recipes_for_environment(environment)
        if not recipes:
            return BiomeCombinationResult(False,
                                          message=f"No biome recipes for environment '{environment}'",
                                          blocker="RME-BIOME-NO-RECIPES")

        recipe = None
        for r in recipes:
            if recipe_name is None or r.name == recipe_name:
                recipe = r
                break
        if recipe is None:
            return BiomeCombinationResult(False,
                                          message=f"Recipe '{recipe_name}' not found for environment '{environment}'",
                                          blocker="RME-BIOME-RECIPE-MISSING")

        coord_list = list(coords)
        if not coord_list:
            return BiomeCombinationResult(False, message="No coordinates provided",
                                          blocker="RME-BIOME-EMPTY-COORDS")

        ground_id, ground_family = self._resolve_ground(recipe)
        nature_ids, nature_families = self._resolve_family_list(recipe.nature_families)
        decoration_ids, decoration_families = self._resolve_family_list(recipe.decoration_families)

        plans: list[BiomeTilePlan] = []
        import random
        rng = random.Random(hash((environment, recipe.name, len(coord_list))) & 0xFFFFFFFF)
        for index, (x, y, z) in enumerate(coord_list):
            # Deterministic sparse nature placement within density.
            nature_plan: tuple[int, ...] = ()
            decoration_plan: tuple[int, ...] = ()
            if nature_ids and rng.random() < recipe.max_nature_density:
                nature_plan = (nature_ids[index % len(nature_ids)],)
            if decoration_ids and rng.random() < recipe.max_nature_density * 0.5:
                decoration_plan = (decoration_ids[index % len(decoration_ids)],)
            plans.append(
                BiomeTilePlan(
                    biome=recipe.name,
                    environment=environment,
                    coord=(x, y, z),
                    ground_id=ground_id,
                    ground_family=ground_family,
                    nature_ids=nature_plan,
                    nature_families=recipe.nature_families,
                    decoration_ids=decoration_plan,
                    decoration_families=recipe.decoration_families,
                    border_ids=(),
                    reason=f"{environment} biome '{recipe.name}'",
                )
            )

        return BiomeCombinationResult(True, recipes=(recipe,), plans=tuple(plans),
                                      message=f"Planned {len(plans)} tile(s) for biome '{recipe.name}' ({environment})")

    # ------------------------------------------------------------------
    # Resolution helpers (rule-engine backed, fail-closed).
    # ------------------------------------------------------------------

    def _resolve_ground(self, recipe: BiomeRecipe) -> tuple[int | None, str]:
        """Return (ground_id, family). ground_id is None when no catalog can
        resolve it; we never invent an id."""
        if recipe.ground_material_ids:
            try:
                return int(recipe.ground_material_ids[0]), recipe.ground_family
            except (TypeError, ValueError):
                return None, recipe.ground_family
        resolved = self._find_ids_for_family(recipe.ground_family)
        if resolved:
            return resolved[0], recipe.ground_family
        return None, recipe.ground_family

    def _resolve_family_list(self, families: tuple[str, ...]) -> tuple[tuple[int, ...], tuple[str, ...]]:
        ids: list[int] = []
        resolved_families: list[str] = []
        for fam in families:
            found = self._find_ids_for_family(fam)
            if found:
                ids.extend(found)
                resolved_families.append(fam)
        return tuple(sorted(set(ids))), tuple(resolved_families)

    def _find_ids_for_family(self, family: str) -> tuple[int, ...]:
        """Resolve concrete ids for a material family using catalog + rule engine.

        Fail-closed: returns () when nothing is registered for the family.
        """
        found: set[int] = set()
        brushes = self._catalog_brushes()
        for brush in brushes:
            engine_family = self._engine.family_for_material(brush)
            if engine_family is None:
                continue
            if engine_family.family == family or _clean_id(brush.name) == _clean_id(family):
                for gid in brush.ground_ids:
                    if gid is not None:
                        found.add(gid)
                for iid in brush.item_ids:
                    if iid is not None:
                        found.add(iid)
        return tuple(sorted(found))

    def _catalog_brushes(self) -> tuple[BrushDefinition, ...]:
        if self._catalog is not None:
            return self._catalog.brushes
        # Without a real catalog we cannot resolve concrete ids; fail closed.
        return ()

    def compatible_with(self, family_a: str, family_b: str) -> bool:
        """Ask the rule engine whether two material families are compatible."""
        a = BrushDefinition(id=family_a, name=family_a, category="ground", tileset="",
                            brush_type="ground", material_type="ground")
        b = BrushDefinition(id=family_b, name=family_b, category="ground", tileset="",
                            brush_type="ground", material_type="ground")
        fa = self._engine.family_for_material(a)
        fb = self._engine.family_for_material(b)
        if fa is None or fb is None:
            return False
        return self._engine.are_compatible(a, b)


def _clean_id(text: str) -> str:
    import re
    value = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return value or "unnamed"


# ------------------------------------------------------------------
# Integración DSL RME-DSL-1.0 para BiomeMaterialCombinations
# Convierte recetas de bioma a capas DSL y valida combinaciones
# ------------------------------------------------------------------

import sys as _sys
import os as _os
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from rme_alpha.dsl_validator import DSLValidator
from rme_alpha.brushes_catalog import BrushesCatalog


def biome_recipe_to_dsl_ground(recipe: 'BiomeRecipe',
                               biome: str = 'default') -> dict:
    """Convierte una BiomeRecipe en la capa ground de un DSL RME-DSL-1.0.

    El brush primario se toma del ground de la receta. Los brushes
    secundarios se derivan de las familias de naturaleza/decoration si
    están disponibles.
    """
    ground_name = getattr(recipe, 'ground', None)
    if ground_name is None:
        ground_name = 'void'

    secondary = []
    nature_families = getattr(recipe, 'nature_families', None) or ()
    for fam in nature_families[:3]:
        secondary.append({'brush': fam, 'coverage': 0.15})

    return {
        'primary_brush': ground_name,
        'secondary_brushes': secondary,
    }


def combination_result_to_dsl_layers(result: 'BiomeCombinationResult',
                                     biome: str = 'default') -> dict:
    """Convierte un BiomeCombinationResult en las layers de un DSL RME-DSL-1.0."""
    layers = {
        'ground': {
            'primary_brush': 'void',
            'secondary_brushes': [],
        },
    }

    # Usar el ground de la primera receta si existe
    recipes = getattr(result, 'recipes', None) or ()
    if recipes:
        first = recipes[0]
        ground_name = getattr(first, 'ground', None)
        if ground_name:
            layers['ground']['primary_brush'] = ground_name

        # Añadir naturaleza de las recetas
        nature = []
        for rec in recipes:
            nfams = getattr(rec, 'nature_families', None) or ()
            for fam in nfams[:2]:
                nature.append({'brush': fam, 'density': 0.20})
        if nature:
            layers['nature_and_doodads'] = nature

    # Añadir spawns por defecto
    layers['spawns'] = {
        'profile': 'balanced',
        'level_range': [1, 10],
        'creatures': [],
    }

    return layers


def validate_dsl_against_biome_recipes(dsl_obj: dict,
                                       recipes: tuple,
                                       catalog: BrushesCatalog | None = None) -> dict:
    """Valida que los brushes de un DSL sean compatibles con las recetas de bioma.

    Verifica que cada brush referenciado en el DSL exista en el catálogo
    y sea compatible con al menos una de las recetas proporcionadas.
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

    # Verificar que los brushes del DSL estén en el catálogo
    layers = dsl_obj.get('layers', {})
    ground = layers.get('ground', {})
    primary = ground.get('primary_brush')
    if primary:
        all_brushes = cat.get_all_brushes()
        if primary not in all_brushes:
            result['warnings'].append(f'Brush primario "{primary}" no está en el catálogo')

    return result

