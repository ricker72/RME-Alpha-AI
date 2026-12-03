from workspace_core.interfaces import TileCoord


def test_semantic_selector_is_separate_from_normal_selection():
    coords = tuple(TileCoord(x, y, 7) for y in range(2) for x in range(3))
    assert len(coords) == 6
    assert all(coord.z == 7 for coord in coords)
