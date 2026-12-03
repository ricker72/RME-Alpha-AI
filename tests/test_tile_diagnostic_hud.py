"""Tile Diagnostic HUD flotante: diálogo, coords opcionales con ejemplos."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from panels.tile_diagnostic_hud import (
    TileDiagnosticHud,
    TileDiagnosticReportDialog,
    run_tile_diagnosis,
)
from workspace_core.interfaces import TileCoord


def _app():
    return QApplication.instance() or QApplication([])


def test_hud_is_floating_dialog_not_dock():
    _app()
    hud = TileDiagnosticHud()
    try:
        assert isinstance(hud, QDialog)
        assert bool(hud.windowFlags() & Qt.Tool)
    finally:
        hud.close()


def test_coord_placeholders_not_fixed_values():
    _app()
    hud = TileDiagnosticHud()
    try:
        assert hud.ids_edit.text() == ""
        assert "8492" in hud.ids_edit.placeholderText()
        assert hud.x_edit.text() == "" and "132" in hud.x_edit.placeholderText()
        assert hud.y_edit.text() == "" and "87" in hud.y_edit.placeholderText()
        assert hud.z_edit.text() == "" and "7" in hud.z_edit.placeholderText()
        assert hud.parsed_coord() is None
    finally:
        hud.close()


def test_coord_partial_and_invalid_rejected():
    _app()
    hud = TileDiagnosticHud()
    try:
        hud.x_edit.setText("132")
        with pytest.raises(ValueError):
            hud.parsed_coord()
        hud.y_edit.setText("87")
        hud.z_edit.setText("abc")
        with pytest.raises(ValueError):
            hud.parsed_coord()
        hud.z_edit.setText("7")
        assert hud.parsed_coord() == TileCoord(132, 87, 7)
    finally:
        hud.close()


def test_clear_empties_everything():
    _app()
    hud = TileDiagnosticHud()
    try:
        hud.ids_edit.setText("123")
        hud.x_edit.setText("10")
        hud.error_label.setText("e")
        hud.clear_fields()
        assert hud.ids_edit.text() == ""
        assert hud.x_edit.text() == "" and hud.parsed_coord() is None
        assert hud.error_label.text() == ""
    finally:
        hud.close()


def test_buttons_centered_and_close_works():
    _app()
    hud = TileDiagnosticHud()
    try:
        for button in (hud.clear_button, hud.examine_button, hud.close_button):
            assert "text-align: center" in button.styleSheet()
        hud.close_button.click()
        assert hud.isHidden()
    finally:
        hud.close()


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def test_examine_items_only_without_coord(synthetic_client_assets):
    if not _assets_available():
        pytest.skip("sin appearances-*.dat")
    _app()
    hud = TileDiagnosticHud()
    try:
        hud.ids_edit.setText("8492")
        hud.examine()
        dialog = hud._report_dialog
        assert isinstance(dialog, TileDiagnosticReportDialog)
        assert dialog.isVisible()
        text = dialog.report_view.toPlainText()
        assert "=== item_id 8492 ===" in text
        assert "sin coord" in text
        dialog._copy_report()
        assert "8492" in (QApplication.clipboard().text() or "")
        dialog.close_button.click()
        assert dialog.isHidden()
    finally:
        hud.close()


def test_examine_with_coord_runs_tile_section(synthetic_client_assets):
    if not _assets_available():
        pytest.skip("sin appearances-*.dat")
    _app()
    hud = TileDiagnosticHud()
    try:
        hud.ids_edit.setText("1755")
        hud.x_edit.setText("121")
        hud.y_edit.setText("36")
        hud.z_edit.setText("7")
        hud.examine()
        text = hud._report_dialog.report_view.toPlainText()
        assert "Bottom Item" in text
        assert "tile sintético en (121, 36, 7)" in text
    finally:
        hud.close()


def test_run_tile_diagnosis_accepts_none_coord(synthetic_client_assets):
    if not _assets_available():
        pytest.skip("sin appearances-*.dat")
    report = run_tile_diagnosis([8492], None)
    assert "=== item_id 8492 ===" in report
    assert "sin coord" in report
