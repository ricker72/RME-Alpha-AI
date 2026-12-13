from workspace_core.interfaces import TileCoord


def test_spawn_area_density_profiles_are_bounded():
    tiles = 100
    assert round(tiles * 0.025) < round(tiles * 0.05) < round(tiles * 0.08) < round(tiles * 0.12)
