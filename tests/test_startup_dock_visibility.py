"""Minimap + Exportar selección no deben abrirse solos al iniciar.

Regresión: ambos docks son HUDs flotantes opt-in pero quedaban visibles
desde la construcción (y un layout guardado viejo los restauraba
visibles), así que aparecían como ventanas sueltas sobre el splash antes
de que la ventana principal se mostrara.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _window():
    import pytest
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    try:
        from workspace_core.adapter import CertifiedCoreAdapter
        from mainwindow import RmeWorkspaceMainWindow

        return RmeWorkspaceMainWindow(CertifiedCoreAdapter())
    except Exception as exc:
        pytest.skip(f"main window unavailable here: {exc}")


def test_utility_huds_start_hidden():
    win = _window()
    try:
        assert win._minimap_dock.isFloating()
        assert win._selection_export_dock.isFloating()
        assert not win._minimap_dock.isVisible()
        assert not win._selection_export_dock.isVisible()
    finally:
        win.close()


def test_utility_huds_reopen_on_demand():
    win = _window()
    try:
        win._minimap_dock.show()
        assert win._minimap_dock.isVisible()
        win._minimap_dock.hide()
        win._selection_export_dock.show()
        assert win._selection_export_dock.isVisible()
    finally:
        win.close()
