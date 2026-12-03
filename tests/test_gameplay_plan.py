from workspace_core.gameplay_plan import validate_gameplay_plan, validate_playability


def test_gameplay_requires_routes():
    assert validate_gameplay_plan({"routes": [("entry", "hall")]}, {})["status"] == "PASS"


def test_multifloor_requires_connector():
    result = validate_gameplay_plan({"routes": [("a", "b")]}, {"floors": 2})
    assert result["status"] == "BLOCKED"


def test_playability_rejects_density_above_capacity():
    result = validate_playability({"status": "PASS", "walkable_tiles": 2, "accessibility_ratio": 1.0},
                                  {"density_budget": {"max_monsters": 3}})
    assert result["status"] == "BLOCKED"
