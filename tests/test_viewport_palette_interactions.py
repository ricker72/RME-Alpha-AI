"""Offscreen viewport and BrushState interaction coverage."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace
import xml.etree.ElementTree as ET

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QGraphicsScene, QListWidget

from panels.rme_palette_dock import (
    RME_PALETTE_NAMES,
    RmePaletteDock,
    _sanitize_zone_import,
    format_palette_label,
    is_new_items_tileset,
)
from workspace_core.editor.palette_models import (
    ALL_RAW_TILESET_ID,
    PaletteEntry,
    TilesetDefinition,
)

from viewport.map_view import MapView
from widgets.brush_state import BrushState
from workspace_core.interfaces import SpriteEntry, TerrainCategory, TilesetEntry


def _app():
    return QApplication.instance() or QApplication([])


class _SceneStub(QGraphicsScene):
    def __init__(self):
        super().__init__()
        self.current_floor = 7
        self.calls = []
        self._selection = ()
        self._tool = "brush"

    def active_tool(self):
        return self._tool

    def set_floor(self, floor):
        self.current_floor = floor
        self.calls.append(("floor", floor))

    def set_grid_visible(self, visible):
        self.calls.append(("grid", bool(visible)))

    def refresh_visible_bounds(self, bounds=None):
        self.calls.append(("refresh", bounds))

    def set_brush_preview(self, coords):
        self.calls.append(("brush_preview", tuple(coords)))

    def clear_brush_preview(self):
        self.calls.append(("clear_brush_preview",))

    def update_brush_preview_at(self, x, y):
        self.calls.append(("update_brush_preview", x, y))

    def set_selection_overlay(self, coords):
        self._selection = tuple(coords)
        self.calls.append(("selection_overlay", self._selection))

    def clear_selection_overlay(self):
        self._selection = ()
        self.calls.append(("clear_selection",))

    def begin_selection_at(self, x, y, modifiers=None):
        self.calls.append(("begin_selection", x, y, modifiers))
        return SimpleNamespace(tile_count=1)

    def update_selection_at(self, x, y):
        self.calls.append(("update_selection", x, y))
        return SimpleNamespace(tile_count=2)

    def commit_selection(self):
        self.calls.append(("commit_selection",))
        return SimpleNamespace(tile_count=len(self._selection) or 2)

    def clear_selection(self):
        self._selection = ()
        self.calls.append(("clear_selection_state",))
        return SimpleNamespace(tile_count=0)

    def begin_move_at(self, x, y):
        self.calls.append(("begin_move", x, y))
        return "move"

    def update_move_preview_at(self, x, y):
        self.calls.append(("move_preview", x, y))
        return "preview"

    def commit_move(self):
        self.calls.append(("commit_move",))
        return SimpleNamespace(ok=True)

    def cancel_move(self):
        self.calls.append(("cancel_move",))
        return "cancelled"

    def begin_paste_preview_at(self, x, y):
        self.calls.append(("begin_paste", x, y))
        return "paste"

    def update_paste_preview_at(self, x, y):
        self.calls.append(("paste_preview", x, y))
        return "paste-preview"

    def commit_paste(self):
        self.calls.append(("commit_paste",))
        return SimpleNamespace(ok=True)

    def cancel_paste(self):
        self.calls.append(("cancel_paste",))
        return "paste-cancelled"

    def copy_selection_to_clipboard(self):
        self.calls.append(("copy",))
        return SimpleNamespace(ok=True)

    def cut_selection(self):
        self.calls.append(("cut",))
        return SimpleNamespace(ok=True)

    def select_all_current_floor(self):
        self.calls.append(("select_all",))
        return SimpleNamespace(tile_count=10)

    def preview_transform(self, mode):
        self.calls.append(("preview_transform", mode))
        return mode

    def commit_transform(self):
        self.calls.append(("commit_transform",))
        return SimpleNamespace(ok=True)

    def cancel_transform(self):
        self.calls.append(("cancel_transform",))
        return "transform-cancelled"

    def preview_delete(self, mode=None):
        self.calls.append(("preview_delete", mode))
        return mode

    def commit_delete(self):
        self.calls.append(("commit_delete",))
        return SimpleNamespace(ok=True)

    def cancel_delete(self):
        self.calls.append(("cancel_delete",))
        return "delete-cancelled"

    def set_momentary_modifiers(self, modifiers):
        self.calls.append(("modifiers", modifiers))


def test_brush_state_palette_selection_and_signals(synthetic_client_assets):
    _app()
    brush = BrushState()
    events = []
    brush.category_changed.connect(lambda value: events.append(("category", value)))
    brush.tileset_changed.connect(lambda value: events.append(("tileset", value)))
    brush.sprite_changed.connect(lambda value: events.append(("sprite", value)))

    category = TerrainCategory("terrain", "Terrain")
    tileset = TilesetEntry("grass", "Grass", "terrain")
    sprite = SpriteEntry("100", "Grass", "grass")
    brush.set_category(category)
    brush.set_tileset(tileset)
    brush.set_sprite(sprite)

    assert brush.category == category
    assert brush.tileset == tileset
    assert brush.sprite == sprite
    assert ("sprite", sprite) in events


def test_brush_state_geometry_floor_and_semantic_flags():
    _app()
    brush = BrushState()
    brush.set_brush_size(3)
    brush.set_floor(99)
    brush.set_placement_mode("circle")
    brush.set_randomization(True, "variation-a")
    brush.set_brush_thickness(True, 100)
    brush.set_semantic_context("wall")
    brush.set_validation_flags(("validated",))
    brush.set_momentary_flags(("alt", "alt"))

    data = brush.to_brush_data()
    assert data.size == 5
    assert data.z == 15
    assert data.placement_mode == "circle"
    assert data.randomize is True
    assert data.variation == "variation-a"
    assert data.validation_flags == ("validated", "alt")
    assert brush._brush_thickness == 80


def test_brush_state_entity_spawn_bounds_and_clear():
    _app()
    brush = BrushState()
    brush.set_entity_brush(
        "monster", "Rat", True, spawn_time=9999, spawn_size=0,
        spawn_density=5000, spawn_candidates=(" Rat ", "", "Cave Rat"),
    )
    data = brush.to_brush_data()
    assert data.brush_type == "spawn-monster"
    assert data.variation is not None and "time=3600" in data.variation
    assert "Rat|Cave Rat" in data.variation
    assert data.size == 1
    brush.clear_active_brush()
    assert brush.to_brush_data().tile_id is None
    assert brush.active_brush_label() == "Sin brocha"


def test_brush_palette_entry_keeps_material_definition():
    _app()
    brush = BrushState()
    entry = SimpleNamespace(
        material_id="ground-grass",
        tileset="grass",
        brush_definition=SimpleNamespace(brush_type="ground"),
        sprite=SpriteEntry("100", "Grass", "grass"),
        diagnostics=("fixture diagnostic",),
        brush_type="item",
    )
    brush.set_palette_entry(entry)
    data = brush.to_brush_data()
    assert data.material_id == "ground-grass"
    assert data.brush_type == "ground"
    assert data.brush_definition is entry.brush_definition
    assert data.tile_id == 100


def test_map_view_zoom_floor_navigation_and_view_bounds(monkeypatch):
    _app()
    scene = _SceneStub()
    view = MapView(scene)
    try:
        assert view.zoom == 1.0
        assert view.zoom_in() > 1.0
        assert view.zoom_out() <= view.zoom
        assert view.reset_zoom() == 1.0
        view.set_floor(99)
        assert view.floor == 15
        assert scene.current_floor == 15
        view.set_floor(-2)
        assert view.floor == 0
        bounds = view.visible_bounds()
        assert len(bounds) == 4
        view.set_grid_visible(True)
        assert ("grid", True) in scene.calls
    finally:
        view.suspend_visible_refresh(True)
        view.deleteLater()


def test_map_view_selection_and_overlay_forwarding():
    _app()
    scene = _SceneStub()
    view = MapView(scene)
    try:
        view.set_selection_overlay((("a",), ("b",)))
        assert scene.calls[-1][0] == "selection_overlay"
        view.begin_selection_at_tile(1, 2, {"shift": True})
        view.update_selection_at_tile(3, 4)
        committed = view.commit_selection()
        assert committed.tile_count == 2
        assert view.select_all_current_floor().tile_count == 10
        view.clear_selection()
        assert ("clear_selection_state",) in scene.calls
        assert view.input_state()["selecting"] is False
    finally:
        view.deleteLater()


def test_map_view_move_paste_transform_delete_delegation():
    _app()
    scene = _SceneStub()
    view = MapView(scene)
    try:
        assert view.begin_move_at_tile(1, 1) == "move"
        assert view.update_move_preview_at_tile(2, 2) == "preview"
        assert view.commit_move().ok
        assert view.cancel_move() == "cancelled"
        assert view.begin_paste_at_tile(4, 4) == "paste"
        assert view.update_paste_preview_at_tile(5, 5) == "paste-preview"
        assert view.commit_paste().ok
        assert view.cancel_paste() == "paste-cancelled"
        assert view.preview_transform("rotate") == "rotate"
        assert view.commit_transform().ok
        assert view.cancel_transform() == "transform-cancelled"
        assert view.preview_delete("clear_items_only") == "clear_items_only"
        assert view.commit_delete().ok
        assert view.cancel_delete() == "delete-cancelled"
        assert view.copy_selection_to_clipboard().ok
        assert view.cut_selection().ok
    finally:
        view.deleteLater()


class _DockMetadata:
    def __init__(self):
        self.records = {
            "towns": [
                {"id": 1, "town_id": 1, "name": "Thais"},
                {"id": 2, "town_id": 2, "name": "Venore"},
            ],
            "houses": [
                {"id": 10, "town_id": 1, "name": "Temple House"},
                {"id": 11, "town_id": 2, "name": "Depot House"},
            ],
            "zones": [{"id": 20, "name": "Central", "x": 10, "y": 11, "z": 7}],
        }

    def list_records(self, kind):
        return [dict(value) for value in self.records.get(kind, ())]

    def upsert_record(self, kind, value):
        record = dict(value)
        record.setdefault("id", max((row["id"] for row in self.records.get(kind, ())), default=0) + 1)
        rows = self.records.setdefault(kind, [])
        rows[:] = [row for row in rows if row.get("id") != record["id"]]
        rows.append(record)
        return SimpleNamespace(ok=True, payload=dict(record), message="saved")

    def delete_record(self, kind, record_id):
        rows = self.records.setdefault(kind, [])
        before = len(rows)
        rows[:] = [row for row in rows if row.get("id") != int(record_id)]
        return SimpleNamespace(ok=len(rows) < before, payload=None, message="deleted")


class _DockTilesetManager:
    def tilesets_for_category(self, category):
        ident = ALL_RAW_TILESET_ID if category == "raw" else f"{category}:fixture"
        return [TilesetDefinition(ident, f"{category.title()} Fixture", category, 0)]


class _DockPaletteManager:
    def __init__(self):
        self.category = None
        self.tileset = None
        self.selected = []

    def select_category(self, category):
        self.category = category
        self.tileset = None

    def select_tileset(self, tileset):
        self.tileset = tileset

    def sprite_grid(self):
        if self.category is None or self.tileset is None:
            return []
        category = self.category.id
        brush_type = "ground" if category == "terrain" else "item"
        return [
            PaletteEntry(
                id=f"{category}-entry-{index}",
                name=f"{category.title()} Entry {index}",
                category=category,
                tileset=self.tileset.id,
                brush_type=brush_type,
                sprite=SpriteEntry("100", f"{category} sprite {index}", self.tileset.id),
                tooltip=f"fixture {index}",
            )
            for index in range(35)
        ]

    def select_brush(self, brush_id, entry=None):
        self.selected.append((brush_id, entry))
        return None


class _DockServices:
    def __init__(self):
        self.metadata = _DockMetadata()
        self.editor = SimpleNamespace(
            tileset_manager=_DockTilesetManager(),
            palette_manager=_DockPaletteManager(),
            viewport_controller=SimpleNamespace(
                state=SimpleNamespace(visible_bounds=(0, 0, 64, 64))
            ),
        )
        self._waypoints = [{"id": 30, "x": 12, "y": 13, "z": 7, "name": "Temple"}]

    def get_all_waypoints(self):
        return [dict(value) for value in self._waypoints]

    def update_waypoint(self, waypoint_id, **changes):
        for value in self._waypoints:
            if value["id"] == int(waypoint_id):
                value.update(changes)
                return SimpleNamespace(ok=True, payload=dict(value))
        return SimpleNamespace(ok=False, payload=None)

    def remove_waypoint(self, waypoint_id):
        before = len(self._waypoints)
        self._waypoints = [value for value in self._waypoints if value["id"] != int(waypoint_id)]
        return SimpleNamespace(ok=len(self._waypoints) < before)

    def get_creature_catalog(self, kind):
        entry = SimpleNamespace(
            name="Cave Rat" if kind == "monster" else "Town Guard",
            resolved=True,
            source_kind="fixture",
            source_path="fixture-creatures.xml",
        )
        return SimpleNamespace(entries=lambda requested: [entry] if requested == kind else [], diagnostics=())


def test_palette_dock_lazy_pages_catalog_navigation_and_semantic_brushes():
    _app()
    services = _DockServices()
    brush = BrushState()
    dock = RmePaletteDock(services, brush)
    try:
        assert dock.palette_names() == RME_PALETTE_NAMES
        assert dock.terrain_category_names() == ("Terrain Fixture",)
        assert set(dock._palette_page_placeholders) == set(RME_PALETTE_NAMES[1:])

        dock.select_palette("Item Palette")
        controls = dock._catalog_controls["Item Palette"]
        assert len(controls["entries"]) == 35
        assert controls["grid"].count() == 30
        dock._set_catalog_view("Item Palette", True)
        assert controls["view"] == "list"
        assert controls["grid"].viewMode() == QListWidget.ListMode
        dock._set_catalog_page("Item Palette", 1)
        assert controls["page"] == 1
        assert controls["grid"].count() == 5
        dock._change_catalog_page("Item Palette", -1)
        assert controls["page"] == 0
        dock._set_catalog_view("Item Palette", False)
        assert controls["grid"].viewMode() == QListWidget.IconMode
        dock._render_next_icon()
        dock._select_catalog_item("Item Palette", controls["grid"].item(0))
        assert services.editor.palette_manager.selected
        assert brush.to_brush_data().tile_id == 100

        raw_entry = PaletteEntry(
            id="raw-fixture-entry", name="Raw Fixture", category="raw",
            tileset=ALL_RAW_TILESET_ID, brush_type="raw",
            sprite=SpriteEntry("100", "Raw Fixture", ALL_RAW_TILESET_ID),
        )
        assert dock.select_raw_entry(raw_entry)
        assert dock._current_palette == "RAW Palette"
        assert dock._catalog_controls["RAW Palette"]["view"] == "list"
        assert dock.select_ground_entry(
            PaletteEntry(
                id="ground-entry", name="Ground", category="terrain",
                tileset="terrain:fixture", brush_type="ground",
                sprite=SpriteEntry("100", "Ground", "terrain:fixture"),
            )
        )
        assert dock.select_material_entry(
            PaletteEntry(
                id="doodad-entry", name="Doodad", category="doodad",
                tileset="doodad:fixture", brush_type="doodad",
                sprite=SpriteEntry("100", "Doodad", "doodad:fixture"),
            )
        )
        assert dock._current_palette == "Doodad Palette"
        assert dock.select_material_entry(
            SimpleNamespace(
                id="fallback-entry", name="Fallback", category="other",
                tileset="terrain:fixture", brush_type="unknown",
                sprite=SpriteEntry("100", "Fallback", "terrain:fixture"),
            )
        )
        assert dock._show_catalog_entry("not-a-page", raw_entry) is False
        assert dock._show_catalog_entry("Item Palette", None) is False

        dock._set_tool("eraser")
        assert brush.brush_type == "eraser"
        dock._set_shape("Circle")
        dock._set_brush_size(5)
        dock.thickness_enabled.setChecked(True)
        dock.thickness_slider.setValue(6)
        assert brush.placement_mode == "circle"
        assert brush.brush_size == 5
        assert brush.to_brush_data().randomize is True

        dock.select_palette("House Palette")
        dock.house_town_combo.setCurrentIndex(dock.house_town_combo.findData(1))
        assert dock.house_list.count() == 1
        dock.house_list.setCurrentRow(0)
        dock._set_semantic_brush("house")
        assert brush.brush_type == "house"
        dock._remove_house()
        assert len(services.metadata.list_records("houses")) == 1

        dock.select_palette("Waypoint Palette")
        assert dock.waypoint_list.count() == 1
        waypoint_item = dock.waypoint_list.item(0)
        dock.waypoint_list.setCurrentItem(waypoint_item)
        waypoint_item.setText("Depot")
        dock._rename_waypoint(waypoint_item)
        assert services._waypoints[0]["name"] == "Depot"
        dock._select_waypoint(waypoint_item)
        assert brush.brush_type == "waypoint"
        dock._remove_waypoint()
        assert dock.waypoint_list.count() == 0

        dock.select_palette("Zone Palette")
        assert dock.zone_list.count() == 1
        dock._set_semantic_brush("zone")
        assert brush.brush_type == "zone"
        zone_item = dock.zone_list.item(0)
        dock.zone_list.setCurrentItem(zone_item)
        zone_item.setText("North Gate")
        dock._rename_zone(zone_item)
        assert services.metadata.list_records("zones")[0]["name"] == "North Gate"
        dock._remove_zone()
        assert dock.zone_list.count() == 0

        dock.select_palette("Monster Palette")
        monster_controls = dock._catalog_controls["Monster Palette"]
        assert monster_controls["list"].count() == 1
        monster_item = monster_controls["list"].item(0)
        monster_controls["list"].setCurrentItem(monster_item)
        dock._select_creature("Monster Palette", monster_item)
        assert brush.brush_type == "monster"
        monster_controls["time"].setValue(45)
        monster_controls["size"].setValue(3)
        monster_controls["spawn"].click()
        assert brush.brush_type == "spawn-monster"
        assert "time=45" in brush.to_brush_data().variation

        dock.select_palette("Npc Palette")
        npc_controls = dock._catalog_controls["Npc Palette"]
        npc_item = npc_controls["list"].item(0)
        npc_controls["list"].setCurrentItem(npc_item)
        dock._select_creature("Npc Palette", npc_item)
        npc_controls["entity"].click()
        assert brush.brush_type == "npc"
        dock.refresh_document_state()
        assert dock._entry_item_key(raw_entry) is None
    finally:
        dock._icon_timer.stop()
        dock._anim_timer.stop()
        dock.close()
        dock.deleteLater()


def test_palette_display_and_zone_import_helpers_fail_closed():
    from panels.rme_palette_dock import (
        _modern_brush_icon,
        format_palette_label,
        item_display_name,
    )

    assert format_palette_label(None, " Ground ") == "Ground"
    assert format_palette_label(100, "Grass") == "100 - Grass"
    assert format_palette_label(101, "") == "101"
    assert item_display_name(None, " fallback ") == "fallback"
    assert _modern_brush_icon("missing-test-icon").isNull()
    assert is_new_items_tileset(TilesetDefinition("raw:new-items", "New Items", "raw"))
    assert is_new_items_tileset(TilesetDefinition("items:new-weapons", "Weapons", "items"))
    assert not is_new_items_tileset(TilesetDefinition("raw:all-items", "All Items", "raw"))

    valid = _sanitize_zone_import(ET.fromstring(
        '<zone id="2" name="Central"><position x="10" y="12" z="7"/></zone>'
    ))
    assert valid == {"id": 2, "name": "Central", "x": 10, "y": 12, "z": 7}
    assert _sanitize_zone_import(ET.fromstring('<zone id="-1" name="Invalid"/>')) is None
    assert _sanitize_zone_import(ET.fromstring('<zone name=" "/>')) is None
    assert _sanitize_zone_import(ET.fromstring(
        '<zone name="Out"><position x="9999" y="0" z="7"/></zone>'
    )) is None
