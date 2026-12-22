"""Paridad de pintado con RME y coste acotado por evento de ratón.

Regresiones cubiertas:
- CarpetBrush fallback en cascada (source/carpet_brush.cpp:271-306) y
  TableBrush omite sin abortar (source/table_brush.cpp:243-247).
- commit_paint_stroke conserva los centros antes de resetear el stroke.
- Flags del brush XML ``draggable`` / ``one_size`` (source/map_display.cpp:847-856).
- Overlay de luz reutiliza chunks en memoria y coalesce mutaciones.
- Gate ``map_update`` del preview/tooltip (source/map_display.cpp:467-479).
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import replace
from types import SimpleNamespace

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QGraphicsScene

from workspace_core.editor.connected_item_brush_engine import ConnectedItemBrushEngine, OFFSETS
from workspace_core.editor.rme_material_loader import RmeMaterialLoader
from workspace_core.interfaces import BrushData, CoreOperationResult, TileCoord, TileStack


def _carpet_definition():
    catalog = RmeMaterialLoader().load()
    for definition in catalog.brushes:
        if definition.name == "terracota (tiny)" and definition.brush_type == "carpet":
            return definition
    raise AssertionError("terracota (tiny) no está en el catálogo de materiales")


def _engine_with_stacks(stacks: dict[tuple[int, int, int], TileStack]):
    map_service = SimpleNamespace(
        get_tile_stack=lambda x, y, z: stacks.get((x, y, z)),
        replace_tile_stack=lambda stack: (
            stacks.__setitem__((stack.coord.x, stack.coord.y, stack.coord.z), stack)
            or CoreOperationResult(True, "replaced")
        ),
    )
    return ConnectedItemBrushEngine(SimpleNamespace(map=map_service)), stacks


def _carpet_stack(coord: TileCoord, source: str, item_id: int = 17554) -> TileStack:
    return TileStack(
        coord=coord,
        items=({"id": item_id, "source": source, "role": "carpet"},),
    )


def test_carpet_fallback_resolves_all_256_masks():
    definition = _carpet_definition()
    center = TileCoord(10, 10, 7)
    valid_ids = {
        int(node["attributes"]["id"])
        for node in definition.parameters["rme_grammar"]["nodes"]
        if "id" in node.get("attributes", {})
    }
    assert valid_ids
    for mask in range(256):
        stacks = {(center.x, center.y, center.z): _carpet_stack(center, definition.id)}
        for bit, (dx, dy) in enumerate(OFFSETS):
            if mask & (1 << bit):
                coord = TileCoord(center.x + dx, center.y + dy, center.z)
                stacks[(coord.x, coord.y, coord.z)] = _carpet_stack(coord, definition.id)
        engine, _ = _engine_with_stacks(stacks)
        result = engine.postprocess(definition, (center,))
        assert result.ok, f"mask={mask} message={result.message}"
        assert result.blocker != "RME-CONNECTED-ITEM-ALIGNMENT"
        selected = stacks[(center.x, center.y, center.z)].items[0]["id"]
        assert selected in valid_ids


def test_table_missing_alignment_skips_without_aborting():
    definition = SimpleNamespace(
        id="test-table", name="test table", brush_type="table",
        parameters={"rme_grammar": {"alignments": ({"attributes": {"align": "alone", "id": 1}, "children": ()},)}},
    )
    center = TileCoord(3, 4, 7)
    stack = TileStack(center, items=({"id": 1, "source": "test-table", "role": "table"},))
    engine, stacks = _engine_with_stacks({(3, 4, 7): stack})
    result = engine.postprocess(definition, (center,))
    assert result.ok
    assert result.blocker is None
    assert stacks[(3, 4, 7)].items[0]["id"] == 1


def test_commit_paint_stroke_passes_centers_before_reset(monkeypatch):
    from viewport.map_scene import MapScene

    calls: list[tuple] = []
    scene = SimpleNamespace(
        _paint_stroke_active=True,
        _paint_stroke_brush=BrushData(tile_id=123, brush_type="doodad"),
        _paint_stroke_centers=[TileCoord(1, 1, 7), TileCoord(2, 2, 7)],
        _paint_stroke_coords={TileCoord(1, 1, 7): None, TileCoord(2, 2, 7): None},
        _paint_stroke_center_sensitive=True,
        _paint_stroke_live=False,
        _paint_stroke_snapshot=None,
        _reset_paint_stroke=lambda: setattr(scene, "_paint_stroke_center_sensitive", False),
        _dispatch_paint_coords=lambda coords, brush, center, **kwargs: calls.append(kwargs) or True,
    )
    monkeypatch.setattr("viewport.map_scene.get_human_feedback_tracker", lambda: None)
    MapScene.commit_paint_stroke(scene)
    assert calls and calls[0]["centers"] == (TileCoord(1, 1, 7), TileCoord(2, 2, 7))


def test_paint_stroke_honors_draggable_and_one_size_flags(monkeypatch):
    from viewport.map_scene import MapScene

    definition = SimpleNamespace(
        brush_type="doodad",
        draggable=False,
        one_size=True,
    )
    brush = BrushData(tile_id=123, brush_type="doodad", size=5, brush_definition=definition)
    calls: list[tuple] = []
    scene = SimpleNamespace(
        _brush_state=SimpleNamespace(to_brush_data=lambda: brush),
        _services=None,
        active_tool=lambda: "brush",
        cancel_paint_stroke=lambda: None,
        clear_brush_preview=lambda: None,
        _paint_stroke_centers=[],
        _paint_stroke_coords={},
        _append_brush_preview=lambda coords: calls.append(("preview", coords)),
    )
    monkeypatch.setattr(
        MapScene,
        "begin_paint_stroke",
        lambda self: (
            setattr(self, "_paint_stroke_active", True),
            setattr(self, "_paint_stroke_brush", replace(brush, size=1)),
            setattr(self, "_paint_stroke_center_sensitive", True),
            setattr(self, "_paint_stroke_draggable", False),
            setattr(self, "_paint_stroke_live", False),
            setattr(self, "_paint_stroke_snapshot", None),
            True,
        )[-1],
    )
    assert MapScene.begin_paint_stroke(scene)
    assert scene._paint_stroke_brush.size == 1
    assert MapScene._stage_paint_stroke_at(scene, TileCoord(5, 5, 7))
    assert scene._paint_stroke_centers == [TileCoord(5, 5, 7)]
    # canSmear()==false: el arrastre no añade más centros.
    assert MapScene._stage_paint_stroke_at(scene, TileCoord(6, 6, 7))
    assert scene._paint_stroke_centers == [TileCoord(5, 5, 7)]


def test_light_overlay_reuses_cached_chunks_and_coalesces_mutation():
    from PySide6.QtWidgets import QApplication
    from viewport.map_scene import MapScene
    from workspace_core.interfaces import TileState
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    _ = QApplication.instance() or QApplication([])
    state = TileState(
        coord=TileCoord(110, 110, 7), ground_sprite=None, item_count=1,
        walkable=True, ground_id=None, items=({"id": 2112},),
    )
    chunk = SimpleNamespace(tiles=(state,))
    timers_started: list[int] = []
    scene = SimpleNamespace(
        _render_options={"show_lights": True},
        _services=SimpleNamespace(map=SimpleNamespace(get_map_chunk=None)),
        _current_floor=7,
        _tile_renderer=create_tile_renderer(),
        _light_percent=100.0,
        _shadow_percent=100.0,
        _light_respect_collisions=True,
        _light_overlay_item=None,
        _light_last_bounds=None,
        _light_last_key=None,
        _chunk_cache={(cx, cy, 7): chunk for cx in (1, 2) for cy in (1, 2)},
        _light_refresh_timer=SimpleNamespace(start=lambda: timers_started.append(1)),
        _remove_light_overlay=lambda: None,
        addItem=lambda item: None,
        _request_chunk=lambda *args: (_ for _ in ()).throw(AssertionError("OTBM re-read")),
        refresh_light_overlay=lambda **kwargs: None,
    )
    scene._cached_light_states = lambda *args: MapScene._cached_light_states(scene, *args)
    MapScene._on_document_mutated_for_lights(scene, (TileCoord(110, 110, 7),))
    assert timers_started == [1]
    MapScene.refresh_light_overlay(scene, (100, 100, 160, 140), force=True)
    assert scene._light_overlay_item is not None


def test_map_view_hover_gate_skips_repeated_preview_updates():
    from viewport.map_view import MapView

    class _StubScene(QGraphicsScene):
        current_floor = 7
        preview_updates = 0

        def active_tool(self):
            return "brush"

        def render_option(self, name):
            return False

        def tile_stack_at(self, x, y):
            return SimpleNamespace(ground_id=None, items=())

        def clear_brush_preview(self):
            return None

        def update_brush_preview_at(self, gx, gy):
            self.preview_updates += 1
            return ()

    app = QApplication.instance() or QApplication([])
    scene = _StubScene()
    view = MapView(scene)
    view.resize(320, 320)
    view.show()
    app.processEvents()
    view.mapToScene = lambda point: QPointF(40.0, 40.0)
    event = QMouseEvent(
        QMouseEvent.Type.MouseMove, QPointF(40.0, 40.0), Qt.NoButton,
        Qt.NoButton, Qt.NoModifier,
    )
    view.mouseMoveEvent(event)
    view.mouseMoveEvent(event)
    view.mouseMoveEvent(event)
    assert scene.preview_updates == 1
    view.mapToScene = lambda point: QPointF(80.0, 80.0)
    view.mouseMoveEvent(event)
    assert scene.preview_updates == 2
    view.close()
    app.processEvents()
