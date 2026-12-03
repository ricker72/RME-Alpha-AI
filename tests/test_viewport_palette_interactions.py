"""Offscreen viewport and BrushState interaction coverage."""
from __future__ import annotations

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QGraphicsScene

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
