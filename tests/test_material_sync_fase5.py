"""Fase 5: recarga del árbol con los loaders certificados (sin reinicio)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from workspace_core.material_sync.refresh import RefreshReport, refresh_materials
from workspace_core.material_sync.source import MaterialSyncError, target_root


def test_refresh_real_tree_counts():
    report = refresh_materials(target_root("15.30"))
    assert isinstance(report, RefreshReport)
    assert report.brushes > 10000  # catálogo completo, no solo brushs/
    assert report.pages == 9  # terrain/doodad/items/houses/creatures/npc/waypoints/zones/raw
    assert report.border_groups >= 200
    assert "data-15.30" in report.summary()


def test_refresh_invalid_root_fails_closed():
    with pytest.raises(MaterialSyncError):
        refresh_materials(target_root("15.30") / "nope")


def test_refresh_empty_tree_fails(tmp_path):
    (tmp_path / "materials.xml").write_text("<materials/>", encoding="utf-8")
    with pytest.raises(MaterialSyncError):
        refresh_materials(tmp_path)


def test_refresh_is_read_only():
    root = target_root("15.30")
    before = {p for p in root.rglob("*.bak")}
    refresh_materials(root)
    assert {p for p in root.rglob("*.bak")} == before


def test_hud_reload_button_offscreen():
    from PySide6.QtWidgets import QApplication

    from i18n import tr
    from panels.material_sync_hud import MaterialSyncHud

    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="tilesets")
    hud._foreground = True  # worker en línea en tests
    assert hud._reload_button is not None
    hud._tag_edit.setText("15.30")
    hud._on_reload()  # solo lectura: recarga real sin escribir
    assert tr("material_sync_restart_note") in hud._diff_view.toPlainText()
    hud._tag_edit.setText("9.99")
    hud._on_reload()  # fail-closed, sin excepción
    assert "9.99" in hud._status.text()
    hud.close()
    app.processEvents()
