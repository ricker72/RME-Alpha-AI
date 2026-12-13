from workspace_core.area_analysis import analyze_tile_records


def test_area_analysis_uses_verified_tile_facts():
    result = analyze_tile_records([
        {"z": 7, "ground_id": 100, "walkable": True, "spawn": None, "creature": None},
        {"z": 7, "ground_id": 200, "walkable": False, "spawn": None, "creature": None},
    ])
    assert result["source"] == "certified_workspace_map"
    assert result["walkable_tiles"] == 1
    assert result["blocked_tiles"] == 1
