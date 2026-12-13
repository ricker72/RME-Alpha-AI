from workspace_core.editor.placement_rules import validate_stack_placement
from workspace_core.interfaces import TileCoord, TileStack


def test_water_rejects_objects():
    result = validate_stack_placement(
        TileStack(TileCoord(1, 1, 7), ground_id=100, items=(200,), zone="water")
    )
    assert not result.ok
    assert result.blocker == "PLACEMENT-WATER-COLLISION"


def test_land_accepts_walkable_content():
    result = validate_stack_placement(
        TileStack(TileCoord(1, 1, 7), ground_id=100, items=(200,), zone="land")
    )
    assert result.ok
