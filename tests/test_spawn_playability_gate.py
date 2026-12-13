from workspace_core.gameplay_plan import validate_playability


def test_spawn_density_gate_matches_preview_contract():
    result = validate_playability(
        {"status": "PASS", "walkable_tiles": 5, "accessibility_ratio": 1.0},
        {"density_budget": {"max_monsters": 5}},
    )
    assert result["status"] == "PASS"
