"""Paridad Brushes etapa 8 — canDraw + roll determinista + resolve por catalogo."""
from __future__ import annotations

from workspace_core.brushes import DoodadBrush, DoodadVariation
from workspace_core.brushes.ground_brush import GroundBrush
from workspace_core.brushes.wall_brush import WallBrush
from workspace_core.editor.brush_tables import BrushTables
from workspace_core.interfaces import BrushData, TileCoord


def _brush_data() -> BrushData:
    return BrushData(brush_type="test", placement_mode="single")


class _State:
    def __init__(self, walkable: bool | None) -> None:
        self.walkable = walkable


class _Engine:
    def __init__(self, walkable: bool | None = None) -> None:
        self._walkable = walkable

    def get_tile_state(self, coord):
        if self._walkable is None:
            return None
        return _State(self._walkable)

    def validate_selection(self, coords):
        from workspace_core.interfaces import CoreOperationResult
        return CoreOperationResult(True, "ok")


def test_ground_can_draw_respeta_walkable():
    assert GroundBrush(_Engine(None), _brush_data()).can_draw(TileCoord(1, 2, 7)) is True
    assert GroundBrush(_Engine(True), _brush_data()).can_draw(TileCoord(1, 2, 7)) is True
    assert GroundBrush(_Engine(False), _brush_data()).can_draw(TileCoord(1, 2, 7)) is False


def test_wall_can_draw_invierte_ground():
    assert WallBrush(_Engine(None), _brush_data()).can_draw(TileCoord(1, 2, 7)) is True
    assert WallBrush(_Engine(False), _brush_data()).can_draw(TileCoord(1, 2, 7)) is True
    assert WallBrush(_Engine(True), _brush_data()).can_draw(TileCoord(1, 2, 7)) is False


def test_doodad_roll_variation_determinista():
    brush = DoodadBrush(
        _Engine(None), _brush_data(),
        variations=(
            DoodadVariation(single_chance=70, single_item_ids=(1,), thickness=1),
            DoodadVariation(single_chance=30, single_item_ids=(2,), thickness=0),
        ),
    )
    coord = TileCoord(10, 20, 7)
    assert brush.roll_variation(42, coord) == brush.roll_variation(42, coord)
    assert brush.roll_variation(42, coord) in (0, 1)
    assert DoodadBrush(_Engine(None), _brush_data()).roll_variation(1, coord) == 0


def test_brush_tables_resolve_por_catalogo():
    tables = BrushTables()
    grounds = tables.definitions_for("ground")
    assert len(grounds) == tables.summary().grounds
    assert tables.definitions_for("invented-type") == ()
