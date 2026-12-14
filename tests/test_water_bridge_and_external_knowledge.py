from types import SimpleNamespace

from core.world_generator.mapper_planner import build_mapper_plan, mapper_plan_to_color_blueprint
from pathlib import Path
from core.world_generator.rme_materials_necro_v5 import classify_items, load_material_catalog
from core.world_generator.rme_brush_engine import RMEBrushEngine
from core.world_generator.semantic_color_blueprint.palette import SemanticColorPalette
from core.world_generator.semantic_color_blueprint import BlueprintLayer


def test_bridge_and_nautical_requests_are_recorded():
    plan = build_mapper_plan(
        city_blueprint={}, hunt_blueprint={},
        semantic_plan=SimpleNamespace(objective="river with bridge and boat"),
    )
    blueprint = mapper_plan_to_color_blueprint(plan)
    assert blueprint.metadata["bridge_crossings"]
    assert blueprint.metadata["nautical_request"]["requested"] is True


def test_requested_area_preserves_road_layer_on_requested_floor():
    plan = build_mapper_plan(
        city_blueprint={}, hunt_blueprint={},
        semantic_plan=SimpleNamespace(objective="small nature island, 64x64 area, floor=7"),
    )
    blueprint = mapper_plan_to_color_blueprint(plan)
    roads = blueprint.mask(BlueprintLayer.ROAD).cells

    assert roads
    assert {position[2] for position in roads} == {7}
    bounds = blueprint.metadata["requested_bounds"]
    assert all(
        bounds["min_x"] <= x <= bounds["max_x"]
        and bounds["min_y"] <= y <= bounds["max_y"]
        for x, y, _z in roads
    )


def test_boat_template_resolves_to_official_composite():
    classification = classify_items(load_material_catalog(Path(".")))
    engine = RMEBrushEngine.load(".", classification)
    palette = SemanticColorPalette.official_defaults().bind_rme_brush_engine(engine)
    token = palette.get("boat_template")
    assert token.brush_name == "boat template"
    assert token.composites
    assert token.resolved

