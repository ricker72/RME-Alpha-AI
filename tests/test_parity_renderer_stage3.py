"""Paridad Renderer etapa 3 — gl/map_display/overlay/graphics/light/art/dcbutton."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from workspace_core.rendering.gl_compat import GLColor, GLRendererQt
from workspace_core.rendering.map_display import (
    LightDrawer, LightEntry, MapDisplay, MapOverlay, SpriteLight,
)
from workspace_core.rendering.art_provider import ArtProvider
from workspace_core.rendering.map_drawer import MapDrawer
from widgets.dc_button import DCButton


def test_gl_renderer_records_and_flushes():
    renderer = GLRendererQt()
    renderer.init()
    assert renderer.is_initialized
    renderer.setOrtho(0, 100, 0, 100)
    renderer.drawColoredQuad(1, 2, 3, 4, GLColor(255, 0, 0, 255))
    renderer.drawRect(0, 0, 10, 10, GLColor(0, 255, 0, 255))
    renderer.drawLine(0, 0, 5, 5, GLColor(0, 0, 255, 255))
    renderer.drawPolygon((0, 0, 1, 1), GLColor(255, 255, 255, 255))
    assert renderer.pending() == 4
    assert renderer.flush() == 4
    assert renderer.pending() == 0
    renderer.shutdown()
    assert not renderer.is_initialized


def test_light_drawer_formula_matches_upstream():
    drawer = LightDrawer(max_intensity=8.0)
    drawer.setGlobalLightColor(3)
    drawer.addLight(10, 10, 7, SpriteLight(color=1, intensity=5))
    assert drawer.light_count() == 1
    # distance 0 -> (-0+5)*0.2 = 1.0 clamped
    assert drawer.calculate_intensity(10, 10, LightEntry(10, 10, 1, 5)) == 1.0
    # lejos -> 0
    assert drawer.calculate_intensity(100, 100, LightEntry(10, 10, 1, 5)) == 0.0
    renderer = GLRendererQt()
    renderer.init()
    drawn = drawer.draw(0, 0, 20, 20, 0, 0, renderer)
    assert drawn == 1
    drawer.clear()
    assert drawer.light_count() == 0


def test_map_display_and_overlay_state():
    display = MapDisplay()
    assert display.set_zoom(99) == 4.0
    assert display.set_zoom(-1) == 0.25
    assert display.set_floor(99) == 15
    assert display.set_scroll(5, 6).scroll_x == 5
    overlay = MapOverlay(show_grid=True)
    described = overlay.describe()
    assert described["grid"] is True
    assert described["spawns"] is True


def test_art_provider_and_map_drawer_contract():
    art = ArtProvider()
    art.register_name(1234, "Test Sword")
    assert art.item_name(1234) == "Test Sword"
    assert "9999" in art.item_name(9999)
    drawer = MapDrawer(backend="qt")
    assert drawer.draw_chunk(object())["ok"] is True


def test_dc_button_parity():
    app = QApplication.instance() or QApplication([])
    button = DCButton("Brush")
    button.set_active(True)
    assert button.is_active() is True
    button.set_active(False)
    assert button.is_active() is False
    button.deleteLater()
    app.processEvents()
