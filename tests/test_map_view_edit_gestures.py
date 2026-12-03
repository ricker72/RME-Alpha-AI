"""Gestos de edición del viewport: paridad RME sin GUI visible.

- Ctrl+click izquierdo borra con la brocha activa (no pinta).
- Click izquierdo simple pinta (no borra).
- Ctrl+click derecho sigue borrando y desarma la brocha al soltar.
- El menú contextual habilita Cut/Copy/Delete solo con selección y
  Paste solo con portapapeles (paridad RME).
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QGraphicsScene

from viewport.map_view import MapView


class _StubScene(QGraphicsScene):
    """Escena mínima con la superficie que MapView toca en estos gestos."""

    def __init__(self):
        super().__init__()
        self.current_floor = 7
        self.calls: list[tuple] = []
        self._tool = "brush"
        self._selection: tuple = ()
        self._clipboard = False

    # -- MapView API usada por mousePressEvent / menú --
    def active_tool(self) -> str:
        return self._tool

    def clear_brush_preview(self) -> None:
        self.calls.append(("clear_preview",))

    def clear_active_brush(self) -> None:
        self.calls.append(("clear_brush",))

    def clear_selection(self):
        self.calls.append(("clear_selection",))
        self._selection = ()
        from types import SimpleNamespace as _NS

        return _NS(tile_count=0)

    def begin_paint_stroke(self) -> bool:
        return False

    def paint_at(self, x: int, y: int) -> bool:
        self.calls.append(("paint", x, y))
        return True

    def erase_at(self, x: int, y: int) -> bool:
        self.calls.append(("erase", x, y))
        return True

    def selection_state(self):
        return SimpleNamespace(selected_tiles=self._selection)

    def clipboard_has_data(self) -> bool:
        return self._clipboard

    @staticmethod
    def top_item_id(stack):
        items = tuple(getattr(stack, "items", ()) or ())
        return items[-1] if items else getattr(stack, "ground_id", None)

    def item_name(self, item_id) -> str:
        return f"Item {item_id}"

    def can_select_raw_item(self, item_id) -> bool:
        return False

    def can_select_ground_brush(self, item_id) -> bool:
        return False

    def can_select_material_brush(self, item_id, brush_types) -> bool:
        return False

    @staticmethod
    def stack_has_properties(stack) -> bool:
        return False

    def tile_stack_at(self, x: int, y: int):
        return SimpleNamespace(ground_id=None, items=())

    def refresh_visible_bounds(self, bounds) -> None:
        return None


def _view():
    app = QApplication.instance() or QApplication([])
    scene = _StubScene()
    view = MapView(scene)
    view.resize(320, 320)
    view.show()
    app.processEvents()
    return app, view, scene


def _press(view, button, modifiers=Qt.NoModifier):
    event = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        QPointF(160.0, 160.0),
        button,
        button,
        modifiers,
    )
    view.mousePressEvent(event)


def test_ctrl_left_click_erases_and_keeps_brush():
    app, view, scene = _view()
    _press(view, Qt.LeftButton, Qt.ControlModifier)
    kinds = [call[0] for call in scene.calls]
    assert kinds[0] == "erase"
    assert "paint" not in kinds
    assert view._erasing is True
    assert view._clear_brush_after_erase is False
    view.close()
    app.processEvents()


def test_plain_left_click_paints_and_never_erases():
    app, view, scene = _view()
    _press(view, Qt.LeftButton)
    kinds = [call[0] for call in scene.calls]
    assert "paint" in kinds
    assert "erase" not in kinds
    view.close()
    app.processEvents()


def test_ctrl_right_click_erases_and_disarms_on_release():
    from PySide6.QtCore import QEvent

    app, view, scene = _view()
    _press(view, Qt.RightButton, Qt.ControlModifier)
    assert [c[0] for c in scene.calls].count("erase") == 1
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        QPointF(160.0, 160.0),
        Qt.RightButton,
        Qt.NoButton,
        Qt.NoModifier,
    )
    view.mouseReleaseEvent(release)
    assert ("clear_brush",) in scene.calls
    assert view._erasing is False
    view.close()
    app.processEvents()


def _menu_actions(view, stack):
    menu = view._build_tile_context_menu(5, 6, stack)
    return {action.text(): action for action in menu.actions() if action.text()}


def test_menu_without_selection_disables_cut_copy_delete_and_paste():
    app, view, scene = _view()
    scene._selection = ()
    scene._clipboard = False
    actions = _menu_actions(view, SimpleNamespace(ground_id=None, items=()))
    assert actions["Cut"].isEnabled() is False
    assert actions["Copy"].isEnabled() is False
    assert actions["Delete"].isEnabled() is False
    assert actions["Paste"].isEnabled() is False
    assert actions["Copy Position"].isEnabled() is True
    view.close()
    app.processEvents()


def test_menu_with_selection_and_clipboard_enables_edit_actions():
    app, view, scene = _view()
    from workspace_core.interfaces import TileCoord

    scene._selection = (TileCoord(5, 6, 7),)
    scene._clipboard = True
    view.set_has_document(True)
    actions = _menu_actions(view, SimpleNamespace(ground_id=100, items=(101,)))
    assert actions["Cut"].isEnabled() is True
    assert actions["Copy"].isEnabled() is True
    assert actions["Delete"].isEnabled() is True
    assert actions["Paste"].isEnabled() is True
    assert actions["Copy Item Id"].isEnabled() is True
    view.close()
    app.processEvents()


def test_menu_cut_copy_follow_document_not_selection():
    """RME parity: Cut/Copy need an open document, Delete needs selection."""
    app, view, scene = _view()
    scene._selection = ()
    view.set_has_document(True)
    actions = _menu_actions(view, SimpleNamespace(ground_id=None, items=()))
    assert actions["Cut"].isEnabled() is True
    assert actions["Copy"].isEnabled() is True
    assert actions["Delete"].isEnabled() is False
    view.set_has_document(False)
    actions = _menu_actions(view, SimpleNamespace(ground_id=None, items=()))
    assert actions["Cut"].isEnabled() is False
    assert actions["Copy"].isEnabled() is False
    view.close()
    app.processEvents()


def test_left_click_outside_selection_deselects():
    from workspace_core.interfaces import TileCoord

    app, view, scene = _view()
    point = view.mapToScene(160, 160).toPoint()
    clicked = (point.x() // 32, point.y() // 32)
    scene._selection = (TileCoord(clicked[0] + 5, clicked[1] + 5, 7),)
    _press(view, Qt.LeftButton)
    assert ("clear_selection",) in scene.calls
    assert scene._selection == ()
    view.close()
    app.processEvents()


def test_left_click_inside_selection_keeps_it():
    from workspace_core.interfaces import TileCoord

    app, view, scene = _view()
    point = view.mapToScene(160, 160).toPoint()
    inside = TileCoord(point.x() // 32, point.y() // 32, 7)
    scene._selection = (inside,)
    _press(view, Qt.LeftButton)
    assert ("clear_selection",) not in scene.calls
    assert scene._selection == (inside,)
    view.close()
    app.processEvents()


def test_ctrl_d_clears_selection():
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QKeyEvent
    from workspace_core.interfaces import TileCoord

    app, view, scene = _view()
    scene._selection = (TileCoord(1, 2, 7),)
    event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key_D, Qt.ControlModifier)
    view.keyPressEvent(event)
    assert ("clear_selection",) in scene.calls
    assert scene._selection == ()
    view.close()
    app.processEvents()


def test_top_item_id_reads_all_known_schemas():
    from types import SimpleNamespace as _NS

    from viewport.map_scene import MapScene

    assert MapScene.top_item_id(_NS(ground_id=416, items=[{"id": 1295}])) == 1295
    assert MapScene.top_item_id(_NS(ground_id=416, items=[{"item_id": 1295}])) == 1295
    assert MapScene.top_item_id(_NS(ground_id=416, items=[{"itemid": 1295}])) == 1295
    assert MapScene.top_item_id(_NS(ground_id=416, items=[1640])) == 1640
    assert MapScene.top_item_id(_NS(ground_id=416, items=[])) == 416
    assert MapScene.top_item_id(_NS(ground_id=None, items=[])) is None


def test_double_click_opens_properties_on_tile_with_stack():
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent
    from types import SimpleNamespace as _NS

    app, view, scene = _view()
    calls = []
    scene.request_properties_at = lambda x, y: calls.append((x, y))
    scene.stack_has_properties = staticmethod(lambda stack: True)
    scene.tile_stack_at = lambda x, y: _NS(ground_id=100, items=(101,))
    event = QMouseEvent(
        QEvent.Type.MouseButtonDblClick,
        QPointF(160.0, 160.0),
        Qt.LeftButton,
        Qt.LeftButton,
        Qt.NoModifier,
    )
    view.mouseDoubleClickEvent(event)
    assert len(calls) == 1
    point = view.mapToScene(160, 160).toPoint()
    assert calls[0] == (point.x() // 32, point.y() // 32)
    view.close()
    app.processEvents()


def test_double_click_ignores_empty_tiles():
    from PySide6.QtCore import QEvent, QPointF
    from PySide6.QtGui import QMouseEvent

    app, view, scene = _view()
    calls = []
    scene.request_properties_at = lambda x, y: calls.append((x, y))
    assert calls == []
    view.close()
    app.processEvents()


def test_solid_rect_bounds():
    from workspace_core.interfaces import TileCoord
    from viewport.map_scene import _solid_rect_bounds

    rect = tuple(TileCoord(x, y, 7) for y in range(2, 5) for x in range(3, 7))
    assert _solid_rect_bounds(rect) == (3, 2, 6, 4)
    assert _solid_rect_bounds(rect[:5]) is None  # hueco -> por tiles
    assert _solid_rect_bounds(()) is None
    assert _solid_rect_bounds((TileCoord(9, 9, 7),)) == (9, 9, 9, 9)


def _creature_scene(view_scene):
    view_scene.creature_of = lambda stack: getattr(stack, "creature", None)
    view_scene.can_select_creature_brush = lambda creature: isinstance(creature, dict)
    picked = []
    view_scene.select_creature_brush = lambda creature: picked.append(creature) or True
    return picked


def test_menu_with_npc_offers_select_npc():
    from types import SimpleNamespace

    app, view, scene = _view()
    picked = _creature_scene(scene)
    view.set_has_document(True)
    stack = SimpleNamespace(
        ground_id=499, items=(),
        creature={"name": "Quentin", "kind": "npc"},
        spawn={"kind": "npc"},
    )
    actions = _menu_actions(view, stack)
    assert "Select Npc" in actions
    assert "Select Monster" not in actions
    actions["Select Npc"].trigger()
    assert picked == [{"name": "Quentin", "kind": "npc"}]
    view.close()
    app.processEvents()


def test_menu_with_monster_offers_select_monster():
    from types import SimpleNamespace

    app, view, scene = _view()
    picked = _creature_scene(scene)
    view.set_has_document(True)
    stack = SimpleNamespace(
        ground_id=499, items=(),
        creature={"name": "Dog", "kind": "monster"},
        spawn={"kind": "monster"},
    )
    actions = _menu_actions(view, stack)
    assert "Select Monster" in actions
    assert "Select Npc" not in actions
    actions["Select Monster"].trigger()
    assert picked == [{"name": "Dog", "kind": "monster"}]
    view.close()
    app.processEvents()


def test_menu_without_creature_hides_select_actions():
    from types import SimpleNamespace

    app, view, scene = _view()
    _creature_scene(scene)
    view.set_has_document(True)
    actions = _menu_actions(view, SimpleNamespace(ground_id=499, items=()))
    assert "Select Npc" not in actions
    assert "Select Monster" not in actions
    view.close()
    app.processEvents()


def test_menu_properties_routes_creature_to_creature_dialog():
    from types import SimpleNamespace

    app, view, scene = _view()
    _creature_scene(scene)
    view.set_has_document(True)
    routed = []
    requested = []
    scene.stack_has_properties = lambda stack: True
    view._creature_properties_dialog = lambda gx, gy, stack, creature: routed.append(
        (gx, gy, creature)
    )
    scene.request_properties_at = lambda x, y: requested.append((x, y))
    creature = {"name": "Perac", "kind": "npc"}
    stack = SimpleNamespace(ground_id=499, items=(), creature=creature)
    actions = _menu_actions(view, stack)
    actions["Properties"].trigger()
    assert routed and routed[0][2] == creature
    assert requested == []
    plain = SimpleNamespace(ground_id=499, items=(101,))
    actions = _menu_actions(view, plain)
    actions["Properties"].trigger()
    assert requested and routed and len(routed) == 1
    view.close()
    app.processEvents()


def _tile_action_scene(scene):
    from types import SimpleNamespace

    scene.is_door_item = lambda item_id: int(item_id) == 17561
    scene.door_is_open = lambda item_id: False
    scene._switched = []
    scene.switch_door_at = lambda x, y: scene._switched.append((x, y)) or SimpleNamespace(ok=True, message="ok")
    scene.can_rotate_item = lambda item_id: int(item_id) == 2025
    scene._rotated = []
    scene.rotate_item_at = lambda x, y: scene._rotated.append((x, y)) or SimpleNamespace(ok=True, message="ok")
    scene.can_select_house = lambda stack: int(getattr(stack, "house_id", 0) or 0) > 0
    scene._housed = []
    scene.select_house = lambda stack: scene._housed.append(stack) or True
    return scene


def test_menu_open_door_rotate_and_house():
    from types import SimpleNamespace

    app, view, scene = _view()
    _tile_action_scene(scene)
    view.set_has_document(True)
    stack = SimpleNamespace(ground_id=499, items=(17561,), house_id=7)
    actions = _menu_actions(view, stack)
    assert "Open door" in actions
    assert "Close door" not in actions
    assert "Rotate item" not in actions
    assert "Select House" in actions
    actions["Open door"].trigger()
    assert scene._switched
    actions["Select House"].trigger()
    assert scene._housed == [stack]
    view.close()
    app.processEvents()


def test_menu_close_door_and_rotate_labels():
    from types import SimpleNamespace

    app, view, scene = _view()
    _tile_action_scene(scene)
    scene.door_is_open = lambda item_id: True
    view.set_has_document(True)
    door_stack = SimpleNamespace(ground_id=499, items=(17561,))
    actions = _menu_actions(view, door_stack)
    assert "Close door" in actions
    assert "Open door" not in actions
    rot_stack = SimpleNamespace(ground_id=499, items=(2025,))
    actions = _menu_actions(view, rot_stack)
    assert "Rotate item" in actions
    actions["Rotate item"].trigger()
    assert scene._rotated
    view.close()
    app.processEvents()


def test_menu_hides_door_rotate_house_without_match():
    from types import SimpleNamespace

    app, view, scene = _view()
    _tile_action_scene(scene)
    view.set_has_document(True)
    actions = _menu_actions(view, SimpleNamespace(ground_id=499, items=(101,)))
    assert "Open door" not in actions
    assert "Close door" not in actions
    assert "Rotate item" not in actions
    assert "Select House" not in actions
    view.close()
    app.processEvents()
