"""Previews animados de paleta + glow de luces paridad RME."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import QApplication, QGraphicsPixmapItem

from panels.rme_palette_dock import RmePaletteDock
from panels.sprite_grid import _SpriteCell
from widgets.brush_state import BrushState
from workspace_core.editor.palette_models import PaletteEntry
from workspace_core.interfaces import TileCoord, TileStack
from workspace_core.rendering.render_context import RenderContext
from workspace_core.rendering.tile_renderer import create_tile_renderer


def _app():
    return QApplication.instance() or QApplication([])


def _assets_available() -> bool:
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root

        return resolve_appearances_file(resolve_asset_root()) is not None
    except Exception:
        return False


def _renderer():
    _app()
    return create_tile_renderer()


def _luminous_item_id(renderer):
    """First category-1 appearance with real light flags in the active pack."""
    from workspace_core.rendering.appearance_provider import AppearanceProvider

    provider = renderer.appearance_provider
    if isinstance(provider, AppearanceProvider):
        candidates = provider.all(1)
    else:
        candidates = ()
    for appearance in candidates:
        try:
            if int(appearance.flags.get("light_brightness", 0) or 0) > 0:
                return int(appearance.appearance_id)
        except (TypeError, ValueError):
            continue
    return None


def test_light_strength_squares_toggle(synthetic_client_assets):
    """Show light strength draws per-item colored squares (DrawLightStrength)."""
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    import pytest

    renderer = _renderer()
    item_id = _luminous_item_id(renderer)
    if item_id is None:
        pytest.skip("el pack activo no trae items con luz")
    stack = TileStack(coord=TileCoord(11, 11, 7), ground_id=None, flags=0, items=({"id": item_id},))
    on = renderer.render(stack, RenderContext(elapsed_ms=0, show_light_strength=True)).pixmap
    off = renderer.render(stack, RenderContext(elapsed_ms=0, show_light_strength=False)).pixmap
    assert on is not None and off is not None
    assert on.toImage() != off.toImage()


def test_light_strength_absent_without_lights(synthetic_client_assets):
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    renderer = _renderer()
    stack = TileStack(coord=TileCoord(12, 12, 7), ground_id=1082, flags=0, items=())
    on = renderer.render(stack, RenderContext(elapsed_ms=0, show_light_strength=True)).pixmap
    off = renderer.render(stack, RenderContext(elapsed_ms=0, show_light_strength=False)).pixmap
    assert on is not None and off is not None
    assert on.toImage() == off.toImage()


def test_icon_frames_animated_item(synthetic_client_assets):
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    renderer = _renderer()
    frames = renderer.icon_frames_for_item(946)
    assert len(frames) == 4
    assert all(not frame.isNull() for frame in frames)


def test_icon_frames_static_and_unknown(synthetic_client_assets):
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    renderer = _renderer()
    static = renderer.icon_frames_for_item(1082)
    assert len(static) == 1
    assert renderer.icon_frames_for_item(99999999) == ()
    assert renderer.icon_frames_for_item(None) == ()


def test_light_not_baked_per_tile_anymore(synthetic_client_assets):
    # Paridad RME: la luz es UNA pasada a nivel de escena (sin cuadrados);
    # el composite por tile no incluye glow.
    if not _assets_available():
        import pytest

        pytest.skip("sin appearances-*.dat")
    renderer = _renderer()
    stack = TileStack(coord=TileCoord(10, 10, 7), ground_id=None, flags=0, items=({"id": 2112},))
    on = renderer.render(stack, RenderContext(elapsed_ms=0, show_lights=True)).pixmap
    off = renderer.render(stack, RenderContext(elapsed_ms=0, show_lights=False)).pixmap
    assert (on.width(), on.height()) == (off.width(), off.height())


def test_entry_item_key_prefers_appearance():
    entry = SimpleNamespace(appearance_id="946", item_id=100)
    assert RmePaletteDock._entry_item_key(entry) == 946
    assert RmePaletteDock._entry_item_key(SimpleNamespace(item_id="  ")) is None
    assert RmePaletteDock._entry_item_key(SimpleNamespace()) is None


def test_sprite_cell_anim_cycle():
    _app()
    entry = PaletteEntry(id="x", name="n", category="terrain", tileset="t", item_id=946)
    cell = _SpriteCell(entry, QRectF(0, 0, 48, 48), BrushState(), True)
    assert cell._frames == ()
    red = QPixmap(32, 32)
    red.fill(QColor("#ff0000"))
    blue = QPixmap(32, 32)
    blue.fill(QColor("#0000ff"))
    cell._image = QGraphicsPixmapItem(red, cell)
    cell.set_anim_frames((red, blue))
    cell.show_anim_frame(1)
    assert cell._image.pixmap().toImage().pixelColor(4, 4) == QColor("#0000ff")
    cell.show_anim_frame(2)
    assert cell._image.pixmap().toImage().pixelColor(4, 4) == QColor("#ff0000")
