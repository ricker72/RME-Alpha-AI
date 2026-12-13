from types import SimpleNamespace

from core.world_generator.mapper_planner import build_mapper_plan


def _plan(prompt: str):
    return build_mapper_plan(
        city_blueprint={},
        hunt_blueprint={},
        semantic_plan=SimpleNamespace(objective=prompt),
    )


def test_identical_prompt_reproduces_layout():
    prompt = "Diseña una isla Krailos con templo y playa; town Ikkaro"
    first = _plan(prompt)
    second = _plan(prompt)
    assert first.policies["objective_seed"] == second.policies["objective_seed"]
    assert first.to_report()["regions"] == second.to_report()["regions"]


def test_prompt_changes_layout_variant_and_geometry():
    first = _plan("Diseña una isla Krailos con templo y playa; town Ikkaro")
    second = _plan("Diseña una isla Krailos con depot y montaña; town Numa")
    assert first.policies["objective_seed"] != second.policies["objective_seed"]
    assert first.to_report()["regions"] != second.to_report()["regions"]

