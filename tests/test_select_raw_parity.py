"""Select RAW parity: aggregate RAW palette and actionable field selection."""
from __future__ import annotations

import os
from dataclasses import replace
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QComboBox

from panels.rme_palette_dock import RmePaletteDock
from viewport.map_scene import MapScene
from workspace_core.editor.brush_database import BrushDatabase
from workspace_core.editor.material_models import BrushDefinition
from workspace_core.editor.palette_models import (
    ALL_RAW_TILESET_ID,
    TilesetDefinition,
)


def _definition(item_id: int, tileset: str) -> BrushDefinition:
    return BrushDefinition(
        id=f"{tileset}:raw-{item_id}",
        name=f"Raw item {item_id}",
        category="raw",
        tileset=tileset,
        brush_type="raw",
        material_type="raw",
        item_ids=(item_id,),
        icon_item_id=item_id,
        appearance_id=item_id,
        parameters={"item_ids": (item_id,)},
    )


def _database() -> BrushDatabase:
    db = BrushDatabase.__new__(BrushDatabase)
    items_definition = _definition(100, "items:valuables")
    db._catalog = SimpleNamespace(brushes=(items_definition,), tilesets=(), pages=())
    db._hybrid_visible_brush_ids = frozenset({items_definition.id})
    db._hybrid_has_id = lambda item_id: item_id in (100, 200)
    # ids read from the certified appearances-*.dat object namespace
    db._hybrid_item_ids = (200, 300)
    db._raw_brush_by_item_id = {100: items_definition}
    db._extra_raw_definitions = {}
    db._all_raw_definitions_cache = None
    db._all_raw_entries_cache = None
    db._sprite_ref_for_appearance = lambda item_id: None
    db._int_or_none = lambda value: int(value) if value else None
    db._tooltip = lambda *args: "tooltip"
    db._category_from_tileset = lambda tileset_id: "raw"
    db.entry_from_brush = lambda definition: SimpleNamespace(
        id=definition.id,
        name=definition.name,
        tileset=definition.tileset,
        diagnostics=definition.diagnostics,
    )
    return db


def test_r1_aggregate_includes_non_raw_tilesets_and_pack_ids() -> None:
    definitions = _database().all_raw_brush_definitions()
    by_id = {definition.icon_item_id: definition for definition in definitions}
    assert by_id[100].tileset == "items:valuables"
    assert by_id[200].tileset == ALL_RAW_TILESET_ID
    assert by_id[300].tileset == ALL_RAW_TILESET_ID
    assert by_id[300].diagnostics == ("synthetic raw entry verified in active pack",)


def test_r2_aggregate_grid_exposes_every_raw_id() -> None:
    db = _database()
    entries = db.entries_for_tileset(ALL_RAW_TILESET_ID, "raw")
    assert {entry.item_id for entry in entries} == {100, 200, 300}
    assert all(entry.is_raw_item for entry in entries)
    assert all(entry.tileset == ALL_RAW_TILESET_ID for entry in entries)


def test_r3_raw_entry_outside_raw_tileset_is_revealed() -> None:
    app = QApplication.instance() or QApplication([])  # noqa: F841
    db = _database()
    entry = replace(
        db._raw_entry_from_definition(_definition(100, "items:valuables")),
        tileset="items:valuables",
    )
    combo = QComboBox()
    combo.addItem("Borders", TilesetDefinition("raw:borders", "Borders", "raw"))
    combo.addItem(
        "All RAW items",
        TilesetDefinition(ALL_RAW_TILESET_ID, "All RAW items", "raw"),
    )
    dock = RmePaletteDock.__new__(RmePaletteDock)
    dock._palette_page_placeholders = {}
    dock._catalog_controls = {"RAW Palette": {"combo": combo}}
    dock._selected_entry_ids = {}
    dock._current_palette = "RAW Palette"
    dock.select_palette = lambda name: None
    dock._activate_catalog = lambda name: None

    assert dock._show_catalog_entry("RAW Palette", entry) is True
    assert combo.currentIndex() == 1
    assert dock._selected_entry_ids["RAW Palette"] == entry.id


def test_r5_select_raw_materializes_lazy_raw_page() -> None:
    """Select RAW must open a lazily built page, as RME SelectPage does."""
    app = QApplication.instance() or QApplication([])  # noqa: F841
    raw = SimpleNamespace(
        id="raw:synthetic-5757",
        name="Raw item 5757",
        tileset=ALL_RAW_TILESET_ID,
        item_id=5757,
        appearance_id=5757,
        icon_ref=None,
        tooltip="raw",
        enabled=True,
    )
    tileset = TilesetDefinition(ALL_RAW_TILESET_ID, "All RAW items", "raw")
    services = SimpleNamespace(
        editor=SimpleNamespace(
            tileset_manager=SimpleNamespace(
                tilesets_for_category=lambda category: [tileset]
            ),
            palette_manager=SimpleNamespace(
                sprite_grid=lambda: [raw],
                select_category=lambda category: None,
                select_tileset=lambda value: None,
                select_brush=lambda brush_id, entry: None,
            ),
        )
    )
    brush_state = SimpleNamespace(
        brush_size=1,
        set_category=lambda category: None,
        set_tileset=lambda value: None,
        set_palette_entry=lambda entry: None,
        set_brush_type=lambda value: None,
        set_brush_size=lambda value: None,
    )
    dock = RmePaletteDock(services, brush_state)
    # The constructor only materializes Terrain Palette; RAW is still a
    # placeholder, exactly the state that made Select RAW a no-op.
    assert "RAW Palette" not in dock._catalog_controls

    assert dock.select_raw_entry(raw) is True
    assert "RAW Palette" in dock._catalog_controls
    combo = dock._catalog_controls["RAW Palette"]["combo"]
    assert combo.count() == 1
    assert getattr(combo.itemData(0), "id", None) == ALL_RAW_TILESET_ID
    assert dock._selected_entry_ids["RAW Palette"] == raw.id


def test_r4_field_select_raw_accepts_on_map_id_outside_pack() -> None:
    db = _database()
    assert db.raw_entry_for_item_id(999) is None
    forced = db.raw_entry_for_item_id(999, allow_unknown=True)
    assert forced.id == "raw:synthetic-999"
    assert forced.tileset == ALL_RAW_TILESET_ID
    assert forced.diagnostics == (
        "synthetic raw entry outside active appearance pack",
    )

    scene = MapScene.__new__(MapScene)
    scene._services = SimpleNamespace(editor=SimpleNamespace(brush_database=db))
    assert scene.can_select_raw_item(999) is True
