"""Paridad UI etapa 5 — dialogos/tabs/settings/updater honestos."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from panels.rme_extra_dialogs import (
    BitmapToMapDialog, ContainerPropertiesDialog, DatDebugDialog,
    MinimapWindowDialog, NumberTextDialog, OldPropertiesDialog,
    PositionDialog, ResultDialog, TilesetWindowDialog, WelcomeDialog,
)
from panels.rme_search_dialogs import (
    AddItemDialog, BrowseTileDialog, FindItemDialog, ReplaceItemsDialog,
    TilesetManagerDialog,
)
from workspace_core.editor.map_tabs import MapTabManager, PaletteWindowModel
from workspace_core.settings_store import RmeSettingsStore, RmeUpdater


def test_extra_dialogs_build():
    app = QApplication.instance() or QApplication([])
    for cls in (ContainerPropertiesDialog, OldPropertiesDialog, DatDebugDialog,
                BitmapToMapDialog, MinimapWindowDialog, TilesetWindowDialog, WelcomeDialog):
        dialog = cls()
        assert dialog.windowTitle()
        dialog.deleteLater()
    for cls in (FindItemDialog, ReplaceItemsDialog, BrowseTileDialog, AddItemDialog, TilesetManagerDialog):
        dialog = cls()
        assert dialog.windowTitle()
        dialog.deleteLater()
    result = ResultDialog("done")
    assert result.message() == "done"
    number = NumberTextDialog(value=5, minimum=0, maximum=10)
    assert number.value() == 5
    position = PositionDialog(x=100, y=200, z=7)
    assert position.position() == (100, 200, 7)
    app.processEvents()


def test_map_tabs_lifecycle():
    manager = MapTabManager()
    first = manager.open_tab("city.otbm", "/maps/city.otbm")
    assert manager.count() == 1
    assert manager.current() == first
    assert manager.mark_dirty(0, True) is True
    assert manager.current().dirty is True
    assert manager.close_tab(0) is True
    assert manager.count() == 0
    assert manager.close_tab(0) is False


def test_palette_window_pages():
    model = PaletteWindowModel()
    assert "terrain" in model.pages()
    assert "zones" in model.pages()
    assert model.select("houses") == "houses"
    try:
        model.select("invented")
    except ValueError:
        pass
    else:
        raise AssertionError("debe rechazar pagina inventada")


def test_settings_and_updater_honest():
    store = RmeSettingsStore()
    store.set("editor/border_automagic", "true")
    assert store.get("editor/border_automagic") == "true"
    updater = RmeUpdater("Alpha")
    assert updater.check().ok is False
