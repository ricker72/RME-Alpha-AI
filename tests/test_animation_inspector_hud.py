"""Animation Appearance Inspector: HUD flotante con Examinar/Close y reporte copiable."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QDialog

from panels.animation_inspector_hud import (
    AnimationInspectorHud,
    AnimationInspectorReportDialog,
    scan_appearances,
)


def _app():
    return QApplication.instance() or QApplication([])


def test_hud_is_floating_dialog_not_dock():
    _app()
    hud = AnimationInspectorHud()
    try:
        assert isinstance(hud, QDialog)
        assert bool(hud.windowFlags() & Qt.Tool)
    finally:
        hud.close()


def test_ids_placeholder_and_empty_by_default():
    _app()
    hud = AnimationInspectorHud()
    try:
        assert hud.ids_edit.text() == ""
        assert "946" in hud.ids_edit.placeholderText()
        assert hud.parsed_ids() == []
    finally:
        hud.close()


def test_invalid_ids_rejected():
    _app()
    hud = AnimationInspectorHud()
    try:
        hud.ids_edit.setText("946 abc")
        with pytest.raises(ValueError):
            hud.parsed_ids()
        hud.ids_edit.setText("946, 5064 946")
        assert hud.parsed_ids() == [946, 5064]
    finally:
        hud.close()


def test_buttons_centered_and_close_works():
    _app()
    hud = AnimationInspectorHud()
    try:
        for button in (hud.examine_button, hud.close_button):
            assert "text-align: center" in button.styleSheet()
        assert hud.examine_button.text() == "Examinar"
        assert hud.close_button.text() == "Close"
        hud.close_button.click()
        assert hud.isHidden()
    finally:
        hud.close()


def test_report_dialog_copy_and_close():
    _app()
    dialog = AnimationInspectorReportDialog("=== appearance 946 ===\n  sprites: 4/4 OK")
    try:
        assert "text-align: center" in dialog.copy_button.styleSheet()
        assert "text-align: center" in dialog.close_button.styleSheet()
        dialog._copy_report()
        assert "946" in (QApplication.clipboard().text() or "")
        dialog.close_button.click()
        assert dialog.isHidden()
    finally:
        dialog.close()


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def test_scan_known_item_resolves():
    if not _assets_available():
        pytest.skip("sin appearances-*.dat")
    _app()
    report, scans = scan_appearances([946])
    assert len(scans) == 1 and scans[0].resolved
    assert "=== appearance 946 ===" in report
    assert "=== RESUMEN ===" in report
    assert scans[0].probed_sprites > 0


def test_scan_unknown_item_reported_not_raised():
    if not _assets_available():
        pytest.skip("sin appearances-*.dat")
    _app()
    report, scans = scan_appearances([99999999])
    assert len(scans) == 1 and not scans[0].resolved
    assert "NO RESUELVE" in report
