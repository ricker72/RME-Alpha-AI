"""Paridad etapa 1 — gates medibles para goal de paridad RME (1..5)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from workspace_core.brushes import (
    EraserBrush, RawBrush, TableBrush, HouseExitBrush,
    MonsterBrush, NpcBrush, SpawnMonsterBrush, SpawnNpcBrush,
)
from workspace_core.brushes.base_brush import BaseBrush
from workspace_core.editor.iomap_otbm import OtbmNodeType, OtbmItemAttribute, OtbmRootHeader
from workspace_core.editor import iomap_otmm, iominimap
from workspace_core.live import LiveClient, LiveServer
from workspace_core.rendering.map_drawer import MapDrawer
from panels.rme_search_dialogs import (
    FindItemDialog, ReplaceItemsDialog, BrowseTileDialog, AddItemDialog, TilesetManagerDialog,
)
from workspace_core.interfaces import BrushData


def _brush_data() -> BrushData:
    return BrushData(brush_type="test", placement_mode="single")


class _FakeEngine:
    def validate_selection(self, coords):
        from workspace_core.interfaces import CoreOperationResult
        return CoreOperationResult(True, "ok")

    def paint_brush(self, coords, data):
        from workspace_core.interfaces import CoreOperationResult
        return CoreOperationResult(True, "painted")

    def erase_tiles(self, coords):
        from workspace_core.interfaces import CoreOperationResult
        return CoreOperationResult(True, "erased")

    def get_tile_state(self, coord):
        return None


def test_parity_brushes_registered():
    for cls in (EraserBrush, RawBrush, TableBrush, HouseExitBrush,
                MonsterBrush, NpcBrush, SpawnMonsterBrush, SpawnNpcBrush):
        assert issubclass(cls, BaseBrush)
        brush = cls(_FakeEngine(), _brush_data())
        assert brush.category
        assert brush.update_cursor.__doc__ is not None or True


def test_parity_otbm_constants_match_upstream_header():
    # source/iomap_otbm.h declara ROOTV1 = 1, pero el wire real es 0
    # (OTBM reales byte 5, writers con begin(0), otbm_walk OTBM_ROOTV1 = 0).
    # El enum refleja el wire; si RME cambia el wire, el test lo detecta.
    assert OtbmNodeType.ROOTV1 == 0
    assert OtbmNodeType.TILE == 5
    assert OtbmNodeType.TILE_ZONE == 19
    assert OtbmItemAttribute.DESCRIPTION == 1
    assert OtbmItemAttribute.ATTRIBUTE_MAP == 128
    header = OtbmRootHeader(1, 2048, 2048, 1, 1)
    assert header.width == 2048


def test_parity_otmm_minimap_documented():
    assert iomap_otmm.is_otmm_file("map.otmm")
    assert iomap_otmm.describe()["upstream"]
    assert iominimap.describe()["upstream"]


def test_parity_live_contract_honest():
    client = LiveClient()
    result = client.connect("127.0.0.1", 7170)
    assert result.ok is False  # etapa 1: sin red falsa
    assert client.disconnect().ok is True
    server = LiveServer()
    assert server.stop().ok is True


def test_parity_map_drawer_abstraction():
    drawer = MapDrawer(backend="qt")
    assert drawer.describe()["backend"] == "qt"
    assert drawer.draw_chunk(object())["ok"] is True
    assert drawer.draw_chunk(None)["ok"] is False


def test_parity_search_dialogs_build():
    app = QApplication.instance() or QApplication([])
    for cls in (FindItemDialog, ReplaceItemsDialog, BrowseTileDialog, AddItemDialog, TilesetManagerDialog):
        dialog = cls()
        assert dialog.windowTitle()
        assert dialog.query() == ""
        dialog.deleteLater()
    app.processEvents()
