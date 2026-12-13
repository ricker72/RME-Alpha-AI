from workspace_core.services import _find_concrete_blueprint_fields


def test_legacy_direct_tile_fields_are_rejected():
    assert "tile_pattern" in _find_concrete_blueprint_fields({"zones": [{"tile_pattern": [123]}]})
    assert "tile" in _find_concrete_blueprint_fields({"roads": [{"tile": 123}]})
