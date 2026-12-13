"""Fase 0 del Sincronizador de Materiales: cimientos.

Motor sin Qt (source/compare/writer/zen_client) + HUD + menú Extras.
Sin red (Zen va con catálogo simulado) y sin escritura fuera de tmp_path.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest

from workspace_core.material_sync import TARGETS
from workspace_core.material_sync import zen_client
from workspace_core.material_sync.compare import (
    expand_includes,
    referenced_item_ids,
    parse_xml,
    scan_target,
)
from workspace_core.material_sync.source import (
    MaterialSyncError,
    assert_inside_tree,
    target_root,
)
from workspace_core.material_sync.writer import backup, restore, write_validated


def test_targets_registered():
    assert tuple(TARGETS) == ("items_xml", "tilesets", "brushs", "borders")


def test_target_root_real_tree():
    root = target_root("15.30")
    assert root.is_dir()
    assert (root / "borders.xml").is_file()


def test_target_root_unknown_tag_fails_closed():
    with pytest.raises(MaterialSyncError):
        target_root("99.99")


def test_assert_inside_tree_refuses_escape(tmp_path):
    with pytest.raises(MaterialSyncError):
        assert_inside_tree(tmp_path / ".." / "fuera.xml", tmp_path)


def test_scan_borders_real_tree_all_alive():
    root = target_root("15.30")
    plan = scan_target(root, "borders", has_id=lambda item_id: True, provider_ids={1, 2, 3})
    assert len(plan.files) >= 1
    assert plan.dead_refs == []
    assert plan.new_ids == [1, 2, 3]
    assert "borders" in plan.summary()


def test_scan_borders_detects_dead_refs():
    root = target_root("15.30")
    plan = scan_target(root, "borders", has_id=lambda item_id: False)
    assert len(plan.dead_refs) > 1000  # el árbol 15.24 cita miles de IDs
    assert all(isinstance(item_id, int) for _, item_id in plan.dead_refs)


def test_scan_target_never_reports_reserved_fluid_ids_as_dead(tmp_path):
    # 1..20 son fluid-types OTB (bloque "-- Liquids --" de items.xml):
    # nunca son appearances, nunca son "muertos".
    (tmp_path / "borders.xml").write_text(
        '<materials>\n'
        '\t<border id="1">\n'
        '\t\t<borderitem edge="n" item="5"/>\n'  # reservado (blood)
        '\t\t<borderitem edge="e" item="999999"/>\n'  # id real: sí muerto
        '\t</border>\n'
        '</materials>\n',
        encoding="utf-8",
    )
    # has_id siempre False: sin el filtro, ambos saldrían muertos.
    plan = scan_target(tmp_path, "borders", has_id=lambda item_id: False)

    dead_ids = {item_id for _, item_id in plan.dead_refs}
    assert 5 not in dead_ids
    assert 999999 in dead_ids


def test_expand_includes_follows_graph():
    root = target_root("15.30")
    diagnostics: list[str] = []
    files = expand_includes(root / "borders.xml", diagnostics)
    assert any(p.name == "borders.xml" and p.parent.name == "borders" for p in files)


def test_referenced_ids_from_real_file():
    root = target_root("15.30")
    diagnostics: list[str] = []
    element = parse_xml(root / "borders" / "borders.xml", diagnostics)
    assert element is not None
    ids = referenced_item_ids(element)
    assert 1100 in ids  # borderitem del extracto conocido
    assert len(ids) > 100


def test_writer_roundtrip_tmp(tmp_path):
    target = tmp_path / "tilesets.xml"
    target.write_text("<materials><include file=\"tilesets/a.xml\"/></materials>", encoding="utf-8")
    saved = backup(target, tmp_path)
    assert saved.is_file()
    result = write_validated(target, tmp_path, "<materials><!-- ok --></materials>")
    assert result.bytes_written > 0
    assert "<!-- ok -->" in target.read_text(encoding="utf-8")
    restore(target, tmp_path)
    assert "include" in target.read_text(encoding="utf-8")


def test_writer_rejects_invalid_xml_and_restores(tmp_path):
    original = "<materials><include file=\"x.xml\"/></materials>"
    target = tmp_path / "brushs.xml"
    target.write_text(original, encoding="utf-8")
    with pytest.raises(MaterialSyncError):
        write_validated(target, tmp_path, "<materials><unclosed>")
    assert target.read_text(encoding="utf-8") == original


def test_writer_refuses_outside_tree(tmp_path):
    outside = tmp_path / ".." / "escape.xml"
    with pytest.raises(MaterialSyncError):
        write_validated(outside, tmp_path, "<materials/>")


# ---- Zen (sin red: catálogo simulado) ----

_FAKE_CATALOG = {
    "data": [
        {"id": "muse-spark-1.3-contributor-free", "pricing": {"input": "Free", "output": "Free"}},
        {"id": "big-pickle", "pricing": {"input": "Free", "output": "Free"}},
        {"id": "gpt-5.5", "pricing": {"input": 5.0, "output": 30.0}},
        {"id": "jev-1.13-free", "pricing": {"input": "Free", "output": "Free"}},
    ]
}


def test_zen_lists_only_free_chat_models(monkeypatch):
    monkeypatch.setattr(zen_client, "_get", lambda url, key, timeout: _FAKE_CATALOG)
    models = zen_client.list_free_models("k")
    ids = [m.id for m in models]
    assert ids[0] == zen_client.DEFAULT_MODEL  # default primero
    assert "big-pickle" in ids
    assert "gpt-5.5" not in ids  # de pago, excluido
    assert "jev-1.13-free" not in ids  # systemone, no es chat


def test_zen_endpoint_kinds():
    assert zen_client.endpoint_kind_for("muse-spark-1.3-contributor-free") == "responses"
    assert zen_client.endpoint_kind_for("big-pickle") == "chat"
    assert zen_client.endpoint_kind_for("mimo-v2.5-free") == "chat"
    assert zen_client.endpoint_kind_for("claude-sonnet-5") == "messages"
    assert zen_client.endpoint_kind_for("claude-opus-4.5") == "messages"
    assert zen_client.endpoint_kind_for("qwen3.5-plus") == "messages"


def test_zen_key_from_env(monkeypatch):
    monkeypatch.setenv(zen_client.ENV_API_KEY, "abc")
    assert zen_client.resolve_key("") == "abc"
    monkeypatch.delenv(zen_client.ENV_API_KEY)
    with pytest.raises(zen_client.ZenError):
        zen_client.resolve_key("")


def test_zen_sends_browser_user_agent(monkeypatch):
    import io
    import json as _json
    import urllib.error

    seen: dict = {}

    class _FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return _json.dumps({"object": "list", "data": []}).encode()

    def fake_urlopen(request, timeout=None):
        seen["ua"] = request.get_header("User-agent")
        seen["auth"] = request.get_header("Authorization")
        return _FakeResponse()

    monkeypatch.setattr(zen_client.urllib.request, "urlopen", fake_urlopen)
    zen_client.list_free_models("k")
    assert seen["ua"] and "Mozilla" in seen["ua"]  # Cloudflare bloquea urllib pelado (403/1010)
    assert seen["auth"] == "Bearer k"


def test_zen_403_shows_server_body(monkeypatch):
    import io
    import urllib.error

    def fake_urlopen(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 403, "Forbidden",
            {}, io.BytesIO(b'{"error": {"message": "quota exceeded"}}'),
        )

    monkeypatch.setattr(zen_client.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(zen_client.ZenError, match="quota exceeded"):
        zen_client.list_free_models("k")


def test_hud_unexpected_error_is_visible_offscreen(monkeypatch):
    from PySide6.QtWidgets import QApplication

    import panels.material_sync_hud as hud_module
    from i18n import tr
    from panels.material_sync_hud import MaterialSyncHud

    app = QApplication.instance() or QApplication([])

    def boom(*args, **kwargs):
        raise ValueError("fallo fantasma")

    monkeypatch.setattr(hud_module, "active_client_source", boom)
    hud = MaterialSyncHud(target="items_xml")
    hud._foreground = True  # worker en línea en tests
    hud._on_scan()  # antes moría en silencio (exe sin consola)
    assert "inesperado" in hud._status.text()
    assert "ValueError" in hud._diff_view.toPlainText()
    hud.close()
    app.processEvents()


def test_zen_live_catalog_shape_filters_free(monkeypatch):
    live = {"object": "list", "data": [
        {"id": "gpt-5.5", "object": "model", "created": 1, "owned_by": "opencode"},
        {"id": "muse-spark-1.3-contributor-free", "object": "model",
         "created": 2, "owned_by": "opencode"},
        {"id": "mimo-v2.5-free", "object": "model", "created": 2, "owned_by": "opencode"},
        {"id": "deepseek-v4-flash-free", "object": "model",
         "created": 2, "owned_by": "opencode"},
        {"id": "jev-1.13-free", "object": "model", "created": 2, "owned_by": "opencode"},
    ]}
    monkeypatch.setattr(zen_client, "_get", lambda url, key, timeout: live)
    models = zen_client.list_free_models("k")
    ids = [m.id for m in models]
    assert ids[0] == zen_client.DEFAULT_MODEL
    assert "gpt-5.5" not in ids and "jev-1.13-free" not in ids
    assert len(ids) == 3


# ---- HUD (offscreen) ----

def test_hud_builds_and_gates_confirm():
    from PySide6.QtWidgets import QApplication

    from panels.material_sync_hud import MaterialSyncHud

    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="tilesets")
    hud._foreground = True  # worker en línea en tests
    assert hud._target_combo.currentData() == "tilesets"
    assert hud._model_combo.count() >= 1
    assert not hud._confirm_button.isEnabled()  # Fase 0: sin ediciones
    from workspace_core.material_sync.providers import ProviderError

    with pytest.raises(ProviderError):
        hud.ask_ai("sistema", "hola")  # sin key → error controlado
    hud.close()
    app.processEvents()


def test_extras_menu_has_sync_submenu():
    # La ventana completa es pesada (requiere engine); se verifica el
    # cableado en fuente: submenú en Extras + 4 objetivos + slot.
    source = Path("mainwindow.py").read_text(encoding="utf-8")
    assert 'QMenu(tr("material_sync_title"), extras_menu)' in source
    assert '("items_xml", "tilesets", "brushs", "borders")' in source
    assert "extras_menu.addMenu(sync_menu)" in source
    assert "def _show_material_sync(self" in source
