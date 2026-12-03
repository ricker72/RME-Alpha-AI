from __future__ import annotations

from dataclasses import dataclass

import pytest

from biome_material_combinations import BiomeCombinationPlanner, BiomeRecipe
from workspace_core.editor.material_models import BrushDefinition


@dataclass(frozen=True)
class _StubFamily:
    family: str


class _StubEngine:
    """Minimal rule-engine stub: registers a few families, never invents ids."""

    def __init__(self, families: dict[str, str]) -> None:
        self._families = families  # lowercased name/id -> family

    def family_for_material(self, material):
        fam = self._families.get(str(material.id).lower()) or self._families.get(
            str(material.name).lower()
        )
        if fam is None:
            return None
        return _StubFamily(family=fam)

    def are_compatible(self, a, b) -> bool:
        fa = self.family_for_material(a)
        fb = self.family_for_material(b)
        if fa is None or fb is None:
            return False
        return fa.family == fb.family


def _planner() -> BiomeCombinationPlanner:
    engine = _StubEngine(
        {
            "grass": "grass",
            "sand": "sand",
            "stone_bricks": "stone_bricks",
            "tree": "tree",
            "cactus": "cactus",
        }
    )
    return BiomeCombinationPlanner(rule_engine=engine, catalog=None)


def test_all_recipes_returned():
    planner = _planner()
    recipes = planner.all_recipes()
    assert len(recipes) == 7
    names = {r.name for r in recipes}
    assert {"forest_glade", "coast_beach", "desert_dunes", "town_plaza", "dungeon_floor"} <= names


def test_recipes_for_environment():
    planner = _planner()
    town = planner.recipes_for_environment("town")
    assert len(town) >= 1
    assert all(r.environment == "town" for r in town)
    unknown = planner.recipes_for_environment("does_not_exist")
    assert unknown == ()


def test_plan_biome_area_fail_closed_without_catalog():
    planner = _planner()
    coords = [(0, 0, 7), (1, 0, 7), (0, 1, 7)]
    result = planner.plan_biome_area("wilderness", coords, "forest_glade")
    assert result.ok, result.message
    assert len(result.plans) == 3
    # No catalog -> ground_id must be None (fail-closed, never invented).
    for p in result.plans:
        assert p.ground_id is None
        assert p.ground_family == "grass"
        assert p.nature_families == ("tree", "bush", "fern", "mushroom")


def test_plan_biome_area_unknown_environment_fails():
    planner = _planner()
    result = planner.plan_biome_area("moon", [(0, 0, 7)])
    assert not result.ok
    assert result.blocker == "RME-BIOME-NO-RECIPES"


def test_plan_biome_area_empty_coords_fails():
    planner = _planner()
    result = planner.plan_biome_area("town", [])
    assert not result.ok
    assert result.blocker == "RME-BIOME-EMPTY-COORDS"


def test_compatible_with_stub():
    planner = _planner()
    a = BrushDefinition(id="grass", name="Grass", category="ground", tileset="", brush_type="ground", material_type="ground")
    b = BrushDefinition(id="sand", name="Sand", category="ground", tileset="", brush_type="ground", material_type="ground")
    assert planner.compatible_with("grass", "grass") is True
    assert planner.compatible_with("grass", "sand") is False
