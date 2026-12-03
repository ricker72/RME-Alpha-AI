"""Live menu placement + HUD wiring inside the real main window.

Regression: the Live helper method was once named `_live_hud`, colliding
with the `self._live_hud` instance attribute, so every Live action crashed
with AttributeError on first use. Also guards the menu order (Live sits
right before About, surviving the menubar rebuild).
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


def test_live_menu_before_about():
    win = _window()
    try:
        names = [action.text() for action in win.menuBar().actions()]
        assert "&Live" in names
        assert names.index("&Live") < names.index("&About")
        # … Creator, Live, Extras, Lua, About.
        assert names.index("Lua") == names.index("&About") - 1
        assert names.index("&Live") < names.index("Extras") < names.index("Lua")
    finally:
        win.close()


def test_live_actions_work_from_window():
    win = _window()
    try:
        win._show_live_hud()
        hud = win._get_live_hud()
        assert hud.isVisible()
        hud.connect_session()
        assert hud.is_connected()
        win._toggle_live_share(True)
        assert hud.is_sharing()
        win._refresh_live_menu()
        assert "Local session" in win._act_live_status.text()
        assert not win._act_live_connect.isEnabled()
        win._live_disconnect()
        assert not hud.is_connected()
        win._refresh_live_menu()
        assert "Offline" in win._act_live_status.text()
    finally:
        win.close()
