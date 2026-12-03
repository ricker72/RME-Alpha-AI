"""Paridad etapa 10 — visible_bounds + bitmap preview + BatchAction."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from workspace_core.rendering.map_display import MapDisplay
from workspace_core.rendering.render_engine import CameraController
from panels.rme_extra_dialogs import BitmapToMapDialog
from workspace_core.editor.action_history import ActionQueue, BatchAction, EditorAction


def test_map_display_visible_bounds_igual_que_camera():
    display = MapDisplay()
    display.set_scroll(100, 100)
    display.set_zoom(1.0)
    bounds = display.visible_bounds(640, 480, tile_size=32)
    camera = CameraController(tile_size=32)
    camera.center_on_tile(100, 100)
    camera.set_viewport_size(640, 480)
    camera.set_zoom(1.0)
    assert bounds == camera.visible_bounds()
    assert bounds[2] > bounds[0] and bounds[3] > bounds[1]


def test_bitmap_preview_honesto_sin_conversion():
    app = QApplication.instance() or QApplication([])
    dialog = BitmapToMapDialog()
    ok = dialog.preview(10, 20, 3)
    assert ok["ok"] is True
    assert ok["tiles"] == 200
    assert dialog.preview(0, 20, 3)["ok"] is False
    dialog.deleteLater()
    app.processEvents()


def test_batch_action_atomico_en_memoria():
    queue = ActionQueue()
    assert BatchAction("empty").commit_atomic(queue).ok is False
    batch = BatchAction("terraform", [EditorAction("dig"), EditorAction("fill")])
    result = batch.commit_atomic(queue)
    assert result.ok is True
    assert queue.depth() == 2
    assert queue.undo().ok is True
