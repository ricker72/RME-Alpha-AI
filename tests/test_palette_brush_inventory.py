"""Every visible catalog brush must have an executable viewport definition."""

from workspace_core.editor.brush_database import BrushDatabase


def test_no_empty_visible_brush_definitions():
    database = BrushDatabase(None)
    empty = [
        brush
        for brush in database.all_brush_definitions()
        if brush.enabled
        and brush.brush_type in {"ground", "doodad", "wall", "wall decoration", "carpet", "table"}
        and not (brush.item_ids or brush.ground_ids or brush.wall_ids or brush.doodad_ids or brush.icon_item_id)
    ]
    assert empty == []


def test_icy_mountain_alias_uses_official_ice_material():
    database = BrushDatabase(None)
    entries = [brush for brush in database.all_brush_definitions() if brush.name == "icy mountain"]
    assert entries
    assert entries[0].ground_ids or entries[0].item_ids
