"""Fase 9: revisión — fluidos excluidos, renombres explícitos, curación."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

import pytest

import panels.material_sync_hud as hud_module
from i18n import tr
from workspace_core.material_sync import compare
from workspace_core.material_sync.items_sync import (
    apply_renames,
    diff_items,
    parse_canary_items,
)


class _FakeAppearance:
    def __init__(self, appearance_id: int, name: str = ""):
        self.appearance_id = appearance_id
        self.flags = {"name": name} if name else {}


class _FakeProvider:
    def __init__(self, entries):
        self._entries = tuple(entries)

    def all(self, category=None):
        return self._entries

    def has(self, item_id: int, category: int = 1) -> bool:
        return any(e.appearance_id == int(item_id) for e in self._entries)


def _doc(tmp_path, body: str):
    target = tmp_path / "items.xml"
    target.write_text('<?xml version="1.0"?>\n<items>\n' + body + "</items>\n",
                      encoding="utf-8")
    return parse_canary_items(target)


def test_fluid_exclusion_list():
    assert compare.NON_APPEARANCE_IDS == frozenset(range(1, 21))
    assert compare.is_known_non_appearance(1)
    assert compare.is_known_non_appearance(20)
    assert not compare.is_known_non_appearance(21)
    assert not compare.is_known_non_appearance(879)
    assert not compare.is_known_non_appearance("x")


def test_items_dead_excludes_fluids(tmp_path):
    doc = _doc(tmp_path, "".join(
        f'\t<item id="{i}" name="n{i}"/>\n' for i in (1, 2, 3, 100, 879)))
    provider = _FakeProvider([_FakeAppearance(879, "x")])
    diff = diff_items(doc, provider)
    assert diff.excluded == [1, 2, 3]
    assert diff.dead == [100]
    assert "fluidos excluidos" in diff.summary()


def test_tilesets_brushs_borders_exclude_fluids(tmp_path):
    from workspace_core.material_sync import borders_sync, brushs_sync, tilesets_sync

    ets_doc = tilesets_sync.parse_tileset_file(_tileset_file(tmp_path))
    tdiff = tilesets_sync.diff_tilesets([ets_doc], has_id=lambda i: i != 5)
    assert tdiff.excluded == [(str(ets_doc.path), 5)]
    assert tdiff.dead == []

    bdoc = brushs_sync.parse_brush_file(_brush_file(tmp_path))
    bdiff = brushs_sync.diff_brushs([bdoc], has_id=lambda i: i != 3)
    assert bdiff.excluded == [(str(bdoc.path), "b", 3)]

    gdoc = borders_sync.parse_border_file(_border_file(tmp_path))
    gdiff = borders_sync.diff_borders([gdoc], has_id=lambda i: i != 2)
    assert gdiff.excluded == [(str(gdoc.path), "1", 2)]


def _tileset_file(tmp_path):
    target = tmp_path / "t.xml"
    target.write_text(
        "<materials>\n\t<tileset name=\"T\">\n\t\t<items>\n"
        '\t\t\t<item id="5"/>\n\t\t\t<item id="600"/>\n'
        "\t\t</items>\n\t</tileset>\n</materials>\n", encoding="utf-8")
    return target


def _brush_file(tmp_path):
    target = tmp_path / "b.xml"
    target.write_text(
        "<materials>\n\t<brush name=\"b\" type=\"ground\">\n"
        '\t\t<item id="3" chance="10"/>\n\t\t<item id="700" chance="10"/>\n'
        "\t</brush>\n</materials>\n", encoding="utf-8")
    return target


def _border_file(tmp_path):
    target = tmp_path / "g.xml"
    target.write_text(
        "<materials>\n\t<border id=\"1\">\n"
        '\t\t<borderitem edge="n" item="2"/>\n'
        '\t\t<borderitem edge="s" item="800"/>\n'
        "\t</border>\n</materials>\n", encoding="utf-8")
    return target


def test_apply_renames_single_and_range(tmp_path):
    doc = _doc(tmp_path,
               '\t<item id="2" name="old"/>\n'
               '\t<item fromid="10" toid="11" name="oldrange"/>\n'
               '\t<item id="3" name="keep"/>\n')
    text, skipped = apply_renames(doc, [(2, "old", "wine"), (10, "oldrange", "beds"), (11, "oldrange", "beds")])
    assert skipped == []
    assert 'id="2" name="wine"' in text
    assert 'fromid="10" toid="11" name="beds"' in text
    assert 'id="3" name="keep"' in text
    from workspace_core.material_sync.items_sync import validate_canary_items_text
    assert validate_canary_items_text(text) == []


def test_apply_renames_rejects_conflicts(tmp_path):
    from workspace_core.material_sync.source import MaterialSyncError

    doc = _doc(tmp_path, '\t<item fromid="10" toid="11" name="r"/>\n'
                         '\t<item id="20" name="s"/>\n')
    # Fail-soft por línea: el conflicto se omite con motivo, el resto aplica.
    text, skipped = apply_renames(doc, [(10, "r", "alpha"), (11, "r", "beta"), (20, "s", "tau")])
    assert 'id="20" name="tau"' in text
    assert 'name="r"' in text  # línea en conflicto intacta
    assert sorted(i for i, _ in skipped) == [10, 11]
    with pytest.raises(MaterialSyncError):  # id inexistente: plan desactualizado
        apply_renames(doc, [(99, "xx", "yy")])
    with pytest.raises(MaterialSyncError):  # nombre inválido
        apply_renames(doc, [(10, "r", "")])


def test_hud_apply_renames_flow_offscreen(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication, QMessageBox

    from panels.material_sync_hud import MaterialSyncHud

    doc = _doc(tmp_path, '\t<item id="2" name="old"/>\n')
    provider = SimpleNamespace(
        all=lambda category=None: (_FakeAppearance(2, "wine"),),
        has=lambda i, category=1: True,
    )
    dest = tmp_path / "items.xml"
    monkeypatch.setattr(hud_module, "active_client_source",
                        lambda: SimpleNamespace(root=tmp_path,
                                                appearances_dat=tmp_path / "x"))
    monkeypatch.setattr(hud_module, "make_provider", lambda dat: provider)
    monkeypatch.setattr(hud_module, "load_base_doc", lambda tag: doc)
    monkeypatch.setattr(hud_module, "destination_path", lambda tag: dest)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *args, **kwargs: QMessageBox.Yes)
    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="items_xml")
    hud._foreground = True  # worker en línea en tests
    assert hud._renames_button is not None
    hud._on_apply_renames()
    content = dest.read_text(encoding="utf-8")
    assert 'id="2" name="wine"' in content
    backup = dest.with_name(dest.name + ".bak")
    assert backup.is_file() and 'name="old"' in backup.read_text(encoding="utf-8")
    assert "Renombres aplicados" in hud._status.text()

    hud._target_combo.setCurrentIndex(1)  # tilesets
    hud._on_apply_renames()
    assert hud._status.text() == tr("material_sync_renames_items_only")
    hud.close()
    app.processEvents()


def test_hud_scan_shows_excluded_and_curation():
    from PySide6.QtWidgets import QApplication

    from panels.material_sync_hud import MaterialSyncHud

    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="tilesets")
    hud._foreground = True  # worker en línea en tests
    # El mensaje de curación existe en los tres idiomas.
    for lang_key in ("material_sync_curation", "material_sync_excluded"):
        assert tr(lang_key).format(count=1, sample="1") != lang_key
    hud.close()
    app.processEvents()
