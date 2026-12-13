"""Fase 8: cobertura total items.xml + paletas Item/RAW en lista."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

import pytest

import panels.material_sync_hud as hud_module
from panels.rme_palette_dock import (
    DEFAULT_CATALOG_VIEWS,
    LIST_VIEW_PAGES,
    clear_overlay_name_cache,
    format_palette_label,
    item_display_name,
    overlay_item_names,
)
from workspace_core.material_sync.items_sync import (
    appearance_flag_names,
    build_updated_text,
    parse_canary_items,
    validate_canary_items_text,
)


class _FakeAppearance:
    def __init__(self, appearance_id: int, name: str = "", flags=None):
        self.appearance_id = appearance_id
        self.flags = dict(flags or {})
        if name:
            self.flags["name"] = name


def _doc(tmp_path, body: str = ""):
    target = tmp_path / "items.xml"
    target.write_text('<?xml version="1.0"?>\n<items>\n' + body + "</items>\n",
                      encoding="utf-8")
    return parse_canary_items(target)


def test_nameless_entry_with_flag_comment(tmp_path):
    doc = _doc(tmp_path, '\t<item id="1" name="water"/>\n')
    text = build_updated_text(doc, {879: "", 2: "wine"}, {879: "clip,unmove", 2: "take"})
    assert '\t<item id="879"/> <!-- clip,unmove -->\n' in text
    assert '\t<item id="2" name="wine"/> <!-- take -->\n' in text
    assert '\t<item id="1" name="water"/>\n' in text  # existente intacto
    assert validate_canary_items_text(text) == []


def test_validator_accepts_nameless_but_rejects_idless():
    good = '<?xml version="1.0"?>\n<items>\n\t<item id="879"/>\n</items>\n'
    assert validate_canary_items_text(good) == []
    bad = '<?xml version="1.0"?>\n<items>\n\t<item name="x"/>\n</items>\n'
    assert validate_canary_items_text(bad) != []


def test_appearance_flag_names():
    assert appearance_flag_names(_FakeAppearance(1, "", {"clip": True, "unmove": True, "name": "x"})) == "clip,unmove"
    assert appearance_flag_names(_FakeAppearance(2)) == ""
    assert appearance_flag_names(object()) == ""


def test_list_view_pages_scope():
    assert LIST_VIEW_PAGES == {"Item Palette", "RAW Palette"}


def test_raw_palette_defaults_to_list_view():
    # Paridad RME: RAW arranca como lista "id - nombre", no como iconos.
    assert DEFAULT_CATALOG_VIEWS.get("RAW Palette") == "list"
    assert DEFAULT_CATALOG_VIEWS.get("Item Palette", "icons") == "icons"


def test_format_palette_label():
    assert format_palette_label(879, "cheese") == "879 - cheese"
    assert format_palette_label(879, "") == "879"
    assert format_palette_label(None, "x") == "x"
    assert format_palette_label(None, "") == "—"


def test_overlay_names_real_file():
    clear_overlay_name_cache()
    names = overlay_item_names()
    assert names.get(1) == "water"  # base data-15.30
    assert 879 not in names  # aún sin catalogar
    # Segunda llamada usa caché; invalidar no rompe.
    assert overlay_item_names().get(1) == "water"
    clear_overlay_name_cache()
    assert overlay_item_names().get(1) == "water"


def test_item_display_name_fallbacks(monkeypatch):
    assert item_display_name(None, "Raw item 5") == "Raw item 5"
    assert item_display_name(1, "") == "water"
    monkeypatch.setattr("panels.rme_palette_dock.overlay_item_names", lambda: {})
    monkeypatch.setattr("panels.rme_palette_dock.appearance_display_name", lambda i: "")
    assert item_display_name(999999, "Raw item 999999") == "Raw item 999999"
    assert item_display_name(999999, "") == ""


def test_confirm_items_includes_unnamed_offscreen(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    from panels.material_sync_hud import MaterialSyncHud

    doc = _doc(tmp_path)
    provider = SimpleNamespace(
        all=lambda category=None: (SimpleNamespace(appearance_id=879, flags={}),),
        has=lambda i, category=1: True,
    )
    monkeypatch.setattr(hud_module, "active_client_source",
                        lambda: SimpleNamespace(root=tmp_path,
                                                appearances_dat=tmp_path / "x"))
    monkeypatch.setattr(hud_module, "make_provider", lambda dat: provider)
    monkeypatch.setattr(hud_module, "load_base_doc", lambda tag: doc)
    monkeypatch.setattr(hud_module, "destination_path", lambda tag: tmp_path / "items.xml")

    written: dict = {}
    real_upsert = hud_module.upsert_validated

    def fake_upsert(path, tree, text, validator="rme"):
        written["text"] = text
        return SimpleNamespace(path=path, backup=tmp_path / "b", bytes_written=1)

    monkeypatch.setattr(hud_module, "upsert_validated", fake_upsert)
    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="items_xml")
    hud._foreground = True  # worker en línea en tests
    hud._on_confirm()  # 879 sin nombre entra solo con id
    assert '\t<item id="879"/>\n' in written["text"]
    assert real_upsert is not None
    hud.close()
    app.processEvents()
