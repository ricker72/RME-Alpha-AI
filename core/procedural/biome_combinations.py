"""
core.procedural.biome_combinations — Biome material combinations for the core.

Builds coherent biome recipes (ground + nature + decoration) resolved through
the certified RMEMaterialCatalog. Concrete item/ground ids are only returned
when a real catalog is available; plans never invent ids.

Read-only planning: never mutates tiles or the map.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from core.editor.material_catalog import RMEMaterialCatalog, MaterialBrushRef


# ---------------------------------------------------------------------------
# Biome recipes
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BiomeRecipe:
    """One coherent combination of ground + nature/decoration for a biome.

    Families are matched against the material catalog at plan time; concrete
    ids come from the active catalog, never invented here.
    """

    name: str
    environment: str  # town, village, wilderness, dungeon, coast, desert, snow
    ground_family: str
    ground_material_ids: tuple[int, ...] = ()
    nature_families: tuple[str, ...] = ()
    decoration_families: tuple[str, ...] = ()
    border_group: str = ""
    transition_to: tuple[str, ...] = ()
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
# *shape* of a combination; concrete IDs are resolved from the catalog at plan
# time so they always match the active client pack.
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
    """Resolves DEFAULT_BIOMES into concrete, catalog-validated tile plans."""

    def __init__(self, catalog: RMEMaterialCatalog | None = None) -> None:
        self._catalog = catalog

    def recipes_for_environment(self, environment: str) -> tuple[BiomeRecipe, ...]:
        return tuple(r for r in DEFAULT_BIOMES if r.environment == environment)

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
        within the density, all resolved through the catalog. Never invents ids.
        """
        recipes = self.recipes_for_environment(environment)
        if not recipes:
            return BiomeCombinationResult(
                False,
                message=f"No biome recipes for environment '{environment}'",
                blocker="RME-BIOME-NO-RECIPES",
            )

        recipe = None
        for r in recipes:
            if recipe_name is None or r.name == recipe_name:
                recipe = r
                break
        if recipe is None:
            return BiomeCombinationResult(
                False,
                message=f"Recipe '{recipe_name}' not found for environment '{environment}'",
                blocker="RME-BIOME-RECIPE-MISSING",
            )

        coord_list = list(coords)
        if not coord_list:
            return BiomeCombinationResult(
                False, message="No coordinates provided", blocker="RME-BIOME-EMPTY-COORDS"
            )

        ground_id, ground_family = self._resolve_ground(recipe)
        nature_ids, nature_families = self._resolve_family_list(recipe.nature_families)
        decoration_ids, decoration_families = self._resolve_family_list(recipe.decoration_families)

        plans: list[BiomeTilePlan] = []
        import random
        rng = random.Random(hash((environment, recipe.name, len(coord_list))) & 0xFFFFFFFF)
        for index, (x, y, z) in enumerate(coord_list):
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

        return BiomeCombinationResult(
            True,
            recipes=(recipe,),
            plans=tuple(plans),
            message=f"Planned {len(plans)} tile(s) for biome '{recipe.name}' ({environment})",
        )

    # ------------------------------------------------------------------
    # Resolution helpers (catalog backed, fail-closed).
    # ------------------------------------------------------------------

    def _resolve_ground(self, recipe: BiomeRecipe) -> tuple[int | None, str]:
        """Return (ground_id, family). ground_id is None when no catalog can
        resolve it; we never invent an id."""
        if recipe.ground_material_ids:
            return recipe.ground_material_ids[0], recipe.ground_family
        resolved = self._find_ids_for_family(recipe.ground_family)
        if resolved:
            return resolved[0], recipe.ground_family
        return None, recipe.ground_family

    def _resolve_family_list(
        self, families: tuple[str, ...]
    ) -> tuple[tuple[int, ...], tuple[str, ...]]:
        ids: list[int] = []
        resolved_families: list[str] = []
        for fam in families:
            found = self._find_ids_for_family(fam)
            if found:
                ids.extend(found)
                resolved_families.append(fam)
        return tuple(sorted(set(ids))), tuple(resolved_families)

    def _find_ids_for_family(self, family: str) -> tuple[int, ...]:
        """Resolve concrete ids for a material family using the catalog.

        Fail-closed: returns () when nothing is registered for the family.
        """
        if self._catalog is None:
            return ()
        found: set[int] = set()
        for brush in self._catalog.brushes.values():
            if self._matches_family(brush, family):
                if brush.item_id is not None:
                    found.add(brush.item_id)
                for iid in brush.item_ids:
                    if iid is not None:
                        found.add(iid)
        return tuple(sorted(found))

    @staticmethod
    def _matches_family(brush: MaterialBrushRef, family: str) -> bool:
        """Match a brush to a family by category or name (cleaned)."""
        import re

        def clean(text: str) -> str:
            return re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-") or "unnamed"

        target = clean(family)
        if clean(brush.category) == target:
            return True
        if clean(brush.name) == target:
            return True
        # Category-based hints: "Grounds" -> ground family, "Nature" -> nature family
        if target in {"ground", "grounds"} and brush.category.lower() in {"grounds", "ground"}:
            return True
        if target in {"nature"} and brush.category.lower() in {"nature"}:
            return True
        if target in {"decoration"} and brush.category.lower() in {"decoration"}:
            return True
        return False
