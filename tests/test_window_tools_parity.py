"""Window tools parity: SQLite Materials Inspector (read-only) + New Palette."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from panels.sqlite_materials_inspector import (
    brush_details,
    list_brushes,
    list_tilesets,
    resolve_materials_db,
    summarize_database,
    tileset_details,
)


def _db():
    path = resolve_materials_db()
    assert path is not None, "bundled materials.db missing"
    return path


def test_resolve_and_summary():
    info = summarize_database(_db())
    assert info["ok"] is True, info
    assert info["schema_version"] == 6
    assert info["counts"]["brushes"] > 2000
    assert info["counts"]["tilesets"] > 50
    assert info["counts"]["tileset_brush_entries"] > 1000
    assert "ground" in info["brush_types"] or "wall" in info["brush_types"]


def test_brush_list_and_details():
    path = _db()
    brushes = list_brushes(path, "ground")
    assert brushes, "no ground brushes"
    first = brushes[0]
    assert first["id"] and first["name"]
    details = brush_details(path, int(first["id"]))
    assert details["brush"]["name"] == first["name"]
    assert isinstance(details["related"], dict)


def test_tilesets_and_details():
    path = _db()
    tilesets = list_tilesets(path)
    assert len(tilesets) > 50
    first = tilesets[0]
    details = tileset_details(path, int(first["id"]))
    assert details["sections"], "tileset without sections"


def test_inspector_dialog_builds_offscreen():
    from PySide6.QtWidgets import QApplication

    from panels.sqlite_materials_inspector import SqliteMaterialsInspectorDialog

    QApplication.instance() or QApplication([])
    dialog = SqliteMaterialsInspectorDialog()
    try:
        assert dialog.windowTitle() == "SQLite Materials Inspector"
        assert "schema version" in dialog._summary.toPlainText().casefold()
    finally:
        dialog.close()
