from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication


class _Chunk:
    tiles = ()


class _FakeMap:
    def get_visible_bounds(self):
        return (0, 0, 64, 64)

    def get_map_chunk(self, *args):
        return _Chunk()


class _FakeAsset:
    def get_minimap_color(self, _item):
        return 0


def _dock():
    from panels.minimap_panel import MinimapDock

    services = SimpleNamespace(map=_FakeMap(), asset=_FakeAsset())
    dock = MinimapDock(services)
    dock.show()
    return dock


def test_floor_buttons_update_dock_floor_without_callback():
    """Los botones ▲▼ deben cambiar el piso dibujado aunque la ventana
    principal no devuelva schedule_refresh (p. ej. sin mapa cargado)."""
    app = QApplication.instance() or QApplication([])
    dock = _dock()
    app.processEvents()
    emitted = []
    dock.floor_requested.connect(emitted.append)
    dock.floor_spin.stepUp()
    app.processEvents()
    assert dock.floor_spin.value() == 8
    assert dock._floor == 8
    assert emitted == [8]
    dock.refresh()
    assert dock.model.floor == 8
    dock.floor_spin.stepDown()
    dock.floor_spin.stepDown()
    app.processEvents()
    assert dock._floor == 6
    assert emitted[-1] == 6
    dock.hide()


def test_schedule_refresh_from_view_stays_in_sync():
    app = QApplication.instance() or QApplication([])
    dock = _dock()
    app.processEvents()
    emitted = []
    dock.floor_requested.connect(emitted.append)
    dock.schedule_refresh(5, (0, 0, 64, 64))
    app.processEvents()
    assert dock._floor == 5
    assert dock.floor_spin.value() == 5
    assert emitted == []
    dock.hide()
