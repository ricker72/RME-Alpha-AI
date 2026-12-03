from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest

from procedural_map_generator import (
    ProceduralMapGenerator,
    ProceduralParams,
    ProceduralLayer,
    ProceduralGenerationResult,
    LayerPlan,
)
from map_biome_orchestrator import ModelRole
from biome_material_combinations import BiomeCombinationPlanner
from workspace_core.editor.material_models import BrushDefinition
from workspace_core.interfaces import TileCoord, CoreOperationResult


# ---------------------------------------------------------------------------
# Stubs
# ---------------------------------------------------------------------------

@dataclass
class _StubTileStack:
    coord: TileCoord
    ground_id: int | None = None
    items: tuple[Any, ...] = ()
    protection_zone: bool = False


class _StubServices:
    def __init__(self) -> None:
        self.tiles: dict[tuple[int, int, int], _StubTileStack] = {}
        self.calls: list[str] = []

    def get_tile_stack(self, x: int, y: int, z: int) -> _StubTileStack:
        return self.tiles.get((x, y, z), _StubTileStack(TileCoord(x, y, z)))

    def replace_tile_stack(self, stack: _StubTileStack) -> CoreOperationResult:
        self.calls.append(f"replace {stack.coord.x},{stack.coord.y},{stack.coord.z}")
        self.tiles[(stack.coord.x, stack.coord.y, stack.coord.z)] = stack
        return CoreOperationResult(True, "replaced")

    def get_catalog(self):
        return None


class _StubBorderSolver:
    def __init__(self, valid: bool = True) -> None:
        self.valid = valid
        self.calls: list[Any] = []

    def create_border_proposal(self, request: Any) -> Any:
        self.calls.append(request)
        from workspace_core.editor.border_solver import BorderProposal
        return BorderProposal(
            material_id=request.material.id,
            border_group_id="stone",
            border_group_name="Stone",
            source_coord=request.source_coord,
            neighbor_coords=(),
            neighbor_mask=type("M", (), {"value": 0})(),
            selected_border_item_ids=(1, 2),
            target_ground_id=None,
            clear_only=False,
            affected_coords=(request.source_coord,),
            valid=self.valid,
            diagnostics=(),
            dirty_chunks=(),
        )

    def commit(self, proposal: Any) -> Any:
        self.calls.append(("commit", proposal.source_coord))
        return type("R", (), {"ok": True, "diagnostics": ()})()


class _StubStructuralEngine:
    def __init__(self, valid: bool = True) -> None:
        self.valid = valid
        self.calls: list[Any] = []

    def create_preview(self, request: Any) -> Any:
        self.calls.append(request)
        from workspace_core.editor.structural_brush_engine import StructuralProposal, StructuralMask
        return StructuralProposal(
            brush_definition=request.brush_definition,
            material_definition=None,
            structural_kind="wall",
            center_coord=request.center_coord,
            floor=request.floor,
            size=request.size,
            shape=request.shape,
            coords=(request.center_coord,),
            neighbor_coords=(),
            mask=StructuralMask(0, ()),
            role="wall_pole",
            proposed_item_ids=(1,),
            placements=(),
            affected_coords=(request.center_coord,),
            dirty_chunks=(),
            valid=self.valid,
            diagnostics=(),
        )

    def commit(self, proposal: Any) -> Any:
        self.calls.append(("commit", proposal.center_coord))
        return type("R", (), {"ok": True, "diagnostics": ()})()


class _StubRuleEngine:
    def family_for_material(self, material: Any) -> Any:
        if getattr(material, "id", "") == "ground_grass":
            return type("F", (), {"family": "grass"})()
        return None

    def rule_stats(self) -> dict[str, int]:
        return {"structural_rules": 0}


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

def _planner() -> BiomeCombinationPlanner:
    engine = _StubRuleEngine()
    return BiomeCombinationPlanner(rule_engine=engine, catalog=None)


def _generator(valid_borders: bool = True, valid_structures: bool = True) -> ProceduralMapGenerator:
    services = _StubServices()
    return ProceduralMapGenerator(
        services,
        rule_engine=_StubRuleEngine(),
        border_solver=_StubBorderSolver(valid=valid_borders),
        structural_engine=_StubStructuralEngine(valid=valid_structures),
    )


def test_plan_area_returns_all_layers():
    gen = _generator()
    params = ProceduralParams(seed=7, bounds=(0, 0, 10, 10), floor=7, environment="wilderness")
    result = gen.plan_area(params)
    assert result.ok, result.message
    layers = {l.layer for l in result.layers}
    assert ProceduralLayer.TERRAIN in layers
    assert ProceduralLayer.BIOME in layers
    assert ProceduralLayer.BORDERS in layers
    assert ProceduralLayer.STRUCTURES in layers
    assert ProceduralLayer.DECORATION in layers
    assert ProceduralLayer.VALIDATION in layers


def test_plan_area_deterministic_same_seed():
    gen = _generator()
    params = ProceduralParams(seed=42, bounds=(0, 0, 8, 8), floor=7, environment="forest_glade" if False else "wilderness")
    r1 = gen.plan_area(params)
    r2 = gen.plan_area(params)
    assert r1.ok and r2.ok
    # Same seed -> same tile counts per layer
    for l1, l2 in zip(r1.layers, r2.layers):
        assert l1.tile_count == l2.tile_count


def test_plan_area_different_seed_different_decoration():
    gen = _generator()
    p1 = ProceduralParams(seed=1, bounds=(0, 0, 20, 20), floor=7, environment="wilderness", density=0.5)
    p2 = ProceduralParams(seed=2, bounds=(0, 0, 20, 20), floor=7, environment="wilderness", density=0.5)
    r1 = gen.plan_area(p1)
    r2 = gen.plan_area(p2)
    assert r1.ok and r2.ok
    d1 = [l for l in r1.layers if l.layer == ProceduralLayer.DECORATION][0]
    d2 = [l for l in r2.layers if l.layer == ProceduralLayer.DECORATION][0]
    assert d1.tile_count != d2.tile_count


def test_biome_layer_uses_selected_recipe():
    gen = _generator()
    params = ProceduralParams(
        seed=3, bounds=(0, 0, 5, 5), floor=7, environment="wilderness", biome_recipe="forest_glade"
    )
    result = gen.plan_area(params)
    assert result.ok, result.message
    bio = [l for l in result.layers if l.layer == ProceduralLayer.BIOME][0]
    assert bio.tile_count > 0
    # All plans reference the chosen recipe
    for p in bio.plans:
        assert p.reason == "wilderness biome 'forest_glade'"


def test_unknown_environment_blocks_biome():
    gen = _generator()
    params = ProceduralParams(seed=1, bounds=(0, 0, 5, 5), floor=7, environment="moon")
    result = gen.plan_area(params)
    assert not result.ok
    assert result.blocker == "RME-PROC-BIOME-NO-RECIPES"


def test_apply_biome_layer_applies_tiles():
    gen = _generator()
    params = ProceduralParams(seed=1, bounds=(0, 0, 4, 4), floor=7, environment="wilderness", biome_recipe="forest_glade")
    result = gen.plan_area(params)
    assert result.ok
    applied = gen.apply_result(result)
    assert applied.ok, applied.message
    assert len(gen._services.calls) > 0


def test_model_role_mapping():
    gen = _generator()
    for layer, role in [
        (ProceduralLayer.TERRAIN, ModelRole.TERRAIN),
        (ProceduralLayer.STRUCTURES, ModelRole.STRUCTURES),
        (ProceduralLayer.DECORATION, ModelRole.DECORATION),
        (ProceduralLayer.VALIDATION, ModelRole.VALIDATION),
    ]:
        assert gen.layer_role(layer) == role
