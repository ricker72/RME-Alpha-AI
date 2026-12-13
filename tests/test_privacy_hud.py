"""Privacy HUD (About > Privacidad): contenido y efectos."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from mainwindow import PrivacyHud


def _hud():
    app = QApplication.instance() or QApplication([])
    hud = PrivacyHud()
    hud.show()
    app.processEvents()
    return app, hud


def test_privacy_hud_content_covers_guarantees():
    app, hud = _hud()
    try:
        assert "Privacidad" in hud.windowTitle() or "Privacidad" in hud._title.text()
        html = hud.findChildren(type(hud._ticker))[0].text()
        assert html  # ticker vivo
        browsers = [c for c in hud.findChildren(object) if type(c).__name__ == "QTextBrowser"]
        assert browsers
        text = browsers[0].toPlainText().casefold()
        assert "terceros" in text
        assert "claves" in text
    finally:
        hud.close()
        app.processEvents()


def test_privacy_ticker_rotates_and_recolors():
    app, hud = _hud()
    try:
        first = hud._ticker.text()
        color_before = hud.ACCENTS[hud._accent_index]
        hud._rotate_spotlight()
        app.processEvents()
        assert hud._ticker.text() != first
        assert hud.ACCENTS[hud._accent_index] != color_before
        assert hud._fade.duration() > 0
    finally:
        hud.close()
        app.processEvents()
