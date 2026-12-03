"""Fase 6: flujo Scan→Plan→Proponer→Confirmar uniforme + nombres IA items."""
from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

import pytest

import panels.material_sync_hud as hud_module
from i18n import tr
from workspace_core.material_sync import items_sync, tilesets_sync, brushs_sync, borders_sync
from workspace_core.material_sync.items_sync import (
    build_names_prompt,
    parse_canary_items,
    parse_names_response,
    validate_name_proposals,
)
from workspace_core.material_sync.source import catalog_summary, target_root


class _FakeProvider:
    def __init__(self, ids=(), names=None):
        self._ids = set(ids)
        self._names = names or {}

    def has(self, item_id: int, category: int = 1) -> bool:
        return int(item_id) in self._ids

    def all(self, category=None):
        return [SimpleNamespace(appearance_id=i, flags={"name": self._names.get(i, "")})
                for i in sorted(self._ids)]


def _fake_source(tmp_path):
    return SimpleNamespace(
        root=tmp_path, appearances_dat=tmp_path / "appearances-1.dat",
        appearances_sha256="ab" * 32, version="15.30", label="Test",
        sprite_sheets=0, objects=100,
    )


def _scan_hud(monkeypatch, tmp_path, target):
    from PySide6.QtWidgets import QApplication

    from panels.material_sync_hud import MaterialSyncHud

    monkeypatch.setattr(hud_module, "active_client_source",
                        lambda: _fake_source(tmp_path))
    monkeypatch.setattr(hud_module, "make_provider",
                        lambda dat: _FakeProvider(ids={1, 2, 3}))
    monkeypatch.setattr(hud_module, "catalog_sprite_count", lambda root: 0)
    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target=target)
    hud._foreground = True  # worker en línea en tests
    hud._tag_edit.setText("15.30")  # árbol real, solo lectura
    hud._on_scan()
    return app, hud


@pytest.mark.parametrize("target", ["items_xml", "tilesets", "brushs", "borders"])
def test_scan_all_targets_no_crash(monkeypatch, tmp_path, target):
    # Regresión del UnboundLocalError: el scan debe completarse en los 4.
    app, hud = _scan_hud(monkeypatch, tmp_path, target)
    assert hud._status.text() == tr("material_sync_plan_ready")
    view = hud._diff_view.toPlainText()
    assert tr("material_sync_plan_ready") in view
    assert "Construcción:" in view
    hud.close()
    app.processEvents()


def test_catalog_summary_fixture(tmp_path):
    catalog = tmp_path / "catalog-content.json"
    catalog.write_text(json.dumps([
        {"type": "sprite", "file": "a.spr", "firstspriteid": 1, "lastspriteid": 100},
        {"type": "sprite", "file": "b.spr", "firstspriteid": 101, "lastspriteid": 150},
        {"type": "other", "file": "x"},
    ]), encoding="utf-8")
    summary = catalog_summary(tmp_path)
    assert summary == {"sheets": 2, "first_sprite": 1, "last_sprite": 150}
    assert catalog_summary(tmp_path / "nope") == {"sheets": 0, "first_sprite": None, "last_sprite": None}


def test_describe_constructions_real():
    root = target_root("15.30")
    items_doc = items_sync.load_base_doc("15.30")
    assert "bloques <item>" in items_sync.describe_construction(items_doc)
    tiles = tilesets_sync.load_tileset_docs(root)
    assert "ficheros <tileset" in tilesets_sync.describe_construction(tiles)
    brushs = brushs_sync.load_brush_docs(root)
    assert "bloques <brush>" in brushs_sync.describe_construction(brushs)
    borders = borders_sync.load_border_docs(root)
    assert "grupos <border" in borders_sync.describe_construction(borders)


def test_names_prompt_parse_validate(tmp_path):
    system, prompt = build_names_prompt([7000, 7001], {7000: {"take": True}, 7001: {}})
    assert "```json" in system and "7000" in prompt
    answer = '```json\n[{"id": 7000, "name": "cheese"}, {"id": 7001, "name": "x"}]\n```'
    proposals = parse_names_response(answer)
    assert proposals == [(7000, "cheese"), (7001, "x")]
    with pytest.raises(Exception):
        parse_names_response("sin json")

    target = tmp_path / "items.xml"
    target.write_text('<?xml version="1.0"?>\n<items>\n\t<item id="1" name="water"/>\n</items>\n',
                      encoding="utf-8")
    doc = parse_canary_items(target)
    provider = _FakeProvider(ids={1, 7000, 7001}, names={7000: "cheese"})
    diff = items_sync.diff_items(doc, provider)
    assert diff.unnamed == [7001]
    valid, rejected = validate_name_proposals(
        [(7000, "cheese"), (7001, "ok"), (9999, "ghost"), (7000, "dup"), (7001, "")],
        diff, provider.has,
    )
    assert valid == [(7001, "ok")]
    assert len(rejected) == 4


def test_copy_paste_roundtrip_offscreen(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    from i18n import tr
    from panels.material_sync_hud import MaterialSyncHud

    target = tmp_path / "items.xml"
    target.write_text('<?xml version="1.0"?>\n<items>\n\t<item id="1" name="water"/>\n</items>\n',
                      encoding="utf-8")
    doc = parse_canary_items(target)
    monkeypatch.setattr(hud_module, "active_client_source",
                        lambda: _fake_source(tmp_path))
    monkeypatch.setattr(hud_module, "make_provider",
                        lambda dat: _FakeProvider(ids={1, 7001}))
    monkeypatch.setattr(hud_module, "load_base_doc", lambda tag: doc)

    captured: dict = {}

    def fake_chat(provider_id, model, system, prompt, api_key="", **kwargs):
        captured["system"] = system
        captured["prompt"] = prompt
        return '```json\n[{"id": 7001, "name": "cheese"}]\n```'

    from workspace_core.material_sync import providers as providers_module

    monkeypatch.setattr(providers_module, "chat", fake_chat)
    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="items_xml")
    hud._foreground = True  # worker en línea en tests
    clipboard = app.clipboard()

    hud._on_copy_plan()  # sin prompt previo
    assert hud._status.text() == tr("material_sync_copy_empty")

    hud._on_propose()  # vía Zen simulado (guarda el prompt)
    assert hud._ai_items == [(7001, "cheese")]

    hud._on_copy_plan()  # copia plan + prompt
    assert "```json" in clipboard.text() and "7001" in clipboard.text()

    # El asistente responde fuera; su JSON vuelve por el portapapeles.
    hud._ai_items = []
    clipboard.setText('```json\n[{"id": 7001, "name": "cheese"}]\n```')
    hud._on_paste()  # misma validación sin red
    assert hud._ai_items == [(7001, "cheese")]
    assert hud._confirm_button.isEnabled()

    clipboard.setText("   ")
    hud._on_paste()
    assert hud._status.text() == tr("material_sync_paste_empty")
    hud.close()
    app.processEvents()


def test_propose_button_bool_does_not_crash(monkeypatch, tmp_path):
    # Regresión: clicked(bool) de Qt llegaba como answer_text=False hasta
    # re.search → TypeError. Ahora se ignora y fluye a la IA.
    from PySide6.QtWidgets import QApplication

    from panels.material_sync_hud import MaterialSyncHud

    target = tmp_path / "items.xml"
    target.write_text('<?xml version="1.0"?>\n<items>\n\t<item id="1" name="water"/>\n</items>\n',
                      encoding="utf-8")
    doc = parse_canary_items(target)
    monkeypatch.setattr(hud_module, "active_client_source",
                        lambda: _fake_source(tmp_path))
    monkeypatch.setattr(hud_module, "make_provider",
                        lambda dat: _FakeProvider(ids={1, 7001}))
    monkeypatch.setattr(hud_module, "load_base_doc", lambda tag: doc)

    def fake_chat(provider_id, model, system, prompt, api_key="", **kwargs):
        return '```json\n[{"id": 7001, "name": "cheese"}]\n```'

    from workspace_core.material_sync import providers as providers_module

    monkeypatch.setattr(providers_module, "chat", fake_chat)
    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="items_xml")
    hud._foreground = True  # worker en línea en tests
    hud._on_propose(False)  # así lo invoca Qt: clicked(checked=False)
    assert hud._ai_items == [(7001, "cheese")]
    hud.close()
    app.processEvents()


def test_parse_names_rejects_non_string():
    from workspace_core.material_sync.items_sync import parse_names_response
    from workspace_core.material_sync.source import MaterialSyncError

    for bad in (False, True, None, 123, b"```json\n[]\n```"):
        with pytest.raises(MaterialSyncError):
            parse_names_response(bad)


def test_free_tier_403_guides_to_clipboard(monkeypatch):
    import io
    import urllib.error

    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 403, "Forbidden", {},
            io.BytesIO(b'{"error": {"message": "OpenCode\'s free tier can only be used from within OpenCode"}}'),
        )

    from workspace_core.material_sync import zen_client

    monkeypatch.setattr(zen_client.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(zen_client.ZenError, match="Copiar plan"):
        zen_client.chat(system="s", prompt="p", model="muse-spark-1.3-contributor-free",
                        api_key="k")


def test_propose_item_names_flow_offscreen(monkeypatch, tmp_path):
    from PySide6.QtWidgets import QApplication

    from panels.material_sync_hud import MaterialSyncHud

    target = tmp_path / "items.xml"
    target.write_text('<?xml version="1.0"?>\n<items>\n\t<item id="1" name="water"/>\n</items>\n',
                      encoding="utf-8")
    doc = parse_canary_items(target)
    monkeypatch.setattr(hud_module, "active_client_source",
                        lambda: _fake_source(tmp_path))
    monkeypatch.setattr(hud_module, "make_provider",
                        lambda dat: _FakeProvider(ids={1, 7001}))
    monkeypatch.setattr(hud_module, "load_base_doc", lambda tag: doc)

    def fake_chat(provider_id, model, system, prompt, api_key="", **kwargs):
        assert "```json" in system
        return '```json\n[{"id": 7001, "name": "cheese"}]\n```'

    from workspace_core.material_sync import providers as providers_module

    monkeypatch.setattr(providers_module, "chat", fake_chat)
    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="items_xml")
    hud._foreground = True  # worker en línea en tests
    hud._on_propose()  # sin red: IA simulada, sin escritura
    assert hud._ai_items == [(7001, "cheese")]
    assert hud._confirm_button.isEnabled()
    hud.close()
    app.processEvents()
