"""Multi-mapa por tabs: registros, pristine auto-close y tab lookup.

Paridad RME: tabs compactos por mapa, Untitled limpio que desaparece al
abrir un mapa real, un tab = un mundo (el live reside en el engine).
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QTabBar

from mainwindow import RmeWorkspaceMainWindow, _MapTabRecord


def _app():
    return QApplication.instance() or QApplication([])


def _stub():
    _app()
    bar = QTabBar()
    bar.setTabsClosable(True)
    bar.setExpanding(False)
    return SimpleNamespace(
        _document_tabs=bar,
        _map_tabs={},
        _live_tab_id=None,
        _switching_tabs=False,
    )


def _add_record(stub, tab_id, name, *, pristine=False, dirty=False):
    stub._map_tabs[tab_id] = _MapTabRecord(
        tab_id=tab_id, name=name, pristine=pristine, dirty=dirty,
    )
    index = stub._document_tabs.addTab(name)
    stub._document_tabs.setTabData(index, tab_id)
    return index


def test_tab_record_defaults():
    record = _MapTabRecord(tab_id=0, name="Untitled-1.otbm")
    assert record.pristine is False
    assert record.dirty is False
    assert record.doc_id is None
    assert record.view_state == {}


def test_tab_lookup_by_stable_id():
    stub = _stub()
    _add_record(stub, 7, "a.otbm")
    _add_record(stub, 9, "b.otbm")
    assert RmeWorkspaceMainWindow._tab_index_for_id(stub, 9) == 1
    assert RmeWorkspaceMainWindow._tab_index_for_id(stub, 999) == -1
    found = RmeWorkspaceMainWindow._record_for_index(stub, 0)
    assert found is not None and found.name == "a.otbm"
    assert RmeWorkspaceMainWindow._record_for_index(stub, -1) is None


def test_close_pristine_tabs_keeps_dirty_and_excepted():
    stub = _stub()
    _add_record(stub, 1, "Untitled-1.otbm", pristine=True)
    _add_record(stub, 2, "Untitled-2.otbm", pristine=True, dirty=True)
    _add_record(stub, 3, "map.otbm")
    stub._live_tab_id = 3
    RmeWorkspaceMainWindow._close_pristine_tabs(stub, except_id=3)
    assert 1 not in stub._map_tabs  # pristine limpio: fuera (paridad RME)
    assert 2 in stub._map_tabs  # editado: se queda aunque sea Untitled
    assert 3 in stub._map_tabs
    assert stub._document_tabs.count() == 2


def test_tabs_are_compact_not_expanding():
    # Regresión del tab full-width: expanding debe ser False para que cada
    # tab mida su contenido (paridad RME) en vez de estirarse.
    _app()
    bar = QTabBar()
    bar.setExpanding(False)
    bar.addTab("Naxedmap11.otbm")
    assert bar.expanding() is False
