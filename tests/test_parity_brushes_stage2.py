"""Paridad Brushes etapa 2 — doodad completo, zone genérico, brush_tables, database."""
from __future__ import annotations

from workspace_core.brushes import DoodadBrush, DoodadVariation, ZoneBrush, VALID_ZONE_TYPES
from workspace_core.brushes.base_brush import BaseBrush
from workspace_core.editor.brush_tables import BrushTables
from workspace_core.editor.brush_database import BrushDatabase
from workspace_core.interfaces import BrushData


def _brush_data() -> BrushData:
    return BrushData(brush_type="test", placement_mode="single")


class _FakeEngine:
    def validate_selection(self, coords):
        from workspace_core.interfaces import CoreOperationResult
        return CoreOperationResult(True, "ok")


def test_doodad_variations_mirror_upstream_api():
    brush = DoodadBrush(
        _FakeEngine(), _brush_data(),
        variations=(
            DoodadVariation(single_chance=70, composite_chance=30, single_item_ids=(1234,), thickness=1),
            DoodadVariation(single_chance=100, composite_chance=0, single_item_ids=(), thickness=0),
        ),
        draggable=True, on_blocking=False, one_size=False, do_new_borders=True,
    )
    assert isinstance(brush, BaseBrush)
    assert brush.get_max_variation() == 2
    assert brush.has_single_objects(0) is True
    assert brush.has_single_objects(1) is False
    assert brush.has_composite_objects(0) is True
    assert brush.get_thickness(0) == 1
    assert brush.can_smear() is True
    assert brush.place_on_blocking() is False
    assert brush.do_new_borders() is True


def test_zone_brush_validates_types():
    for zone_type in VALID_ZONE_TYPES:
        brush = ZoneBrush(_FakeEngine(), _brush_data(), zone_type=zone_type)
        assert brush.zone_type == zone_type
        assert brush.category == "zones"
    try:
        ZoneBrush(_FakeEngine(), _brush_data(), zone_type="invented")
    except ValueError:
        pass
    else:
        raise AssertionError("debe rechazar zone_type inventado")


def test_brush_tables_index_official_catalog():
    tables = BrushTables()
    summary = tables.summary()
    assert summary.total_brushes > 0
    assert summary.grounds >= 0
    described = tables.describe()
    assert described["upstream"] == "source/brush_tables.cpp"


def test_brush_database_covers_parity_types():
    assert "raw" in BrushDatabase.BRUSH_TYPES
    assert "doodad" in BrushDatabase.BRUSH_TYPES
    assert "zones" in BrushDatabase.BRUSH_TYPES
