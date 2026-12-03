"""Fase 1: items.xml Canary (parse, diff vs appearances, generación, upsert)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

import pytest

from workspace_core.asset_versions import _workspace_resources
from workspace_core.material_sync.compare import scan_target
from workspace_core.material_sync.items_sync import (
    applicable_renames,
    apply_renames_to_text,
    appearance_name,
    build_updated_text,
    destination_path,
    diff_items,
    load_base_doc,
    parse_canary_items,
    parse_canary_items_text,
    validate_canary_items_text,
)
from workspace_core.material_sync.source import MaterialSyncError
from workspace_core.material_sync.writer import upsert_validated

BASE_ITEMS_1530 = _workspace_resources() / "data-15.30" / "items.xml"


class _FakeAppearance:
    def __init__(self, appearance_id: int, name: str = ""):
        self.appearance_id = appearance_id
        self.flags = {"name": name} if name else {}


class _FakeProvider:
    def __init__(self, entries):
        self._entries = tuple(entries)

    def all(self, category=None):
        return self._entries

    def has(self, appearance_id: int, category: int = 1) -> bool:
        return any(e.appearance_id == appearance_id for e in self._entries)


def _write_doc(tmp_path: Path, body: str) -> Path:
    target = tmp_path / "items.xml"
    target.write_text(
        '<?xml version="1.0" encoding="ISO-8859-1"?>\n<items>\n' + body + "</items>\n",
        encoding="utf-8",
    )
    return target


def test_parse_real_overlay():
    doc = parse_canary_items(BASE_ITEMS_1530)
    assert len(doc.blocks) > 17000  # multilínea + autocontenidos + rangos
    assert max(doc.entries) == 54755  # oficial 15.30 (noble bath tub kit)
    assert doc.entries[1].attrs.get("name") == "water"
    assert doc.entries[102].attrs.get("name") == "white flower"
    assert doc.entries[203].attrs.get("name") == "stone"  # rango fromid/toid


def test_real_overlay_validates_clean():
    text = BASE_ITEMS_1530.read_text(encoding="utf-8", errors="replace")
    assert validate_canary_items_text(text) == []


def test_diff_covers_all_cases(tmp_path):
    doc = parse_canary_items(_write_doc(
        tmp_path,
        '\t<item id="1" name="water"/>\n'
        '\t<item id="2" name="old-name"/>\n'
        '\t<item id="3" name="beer"/>\n',
    ))
    provider = _FakeProvider([
        _FakeAppearance(2, "wine"),   # rename
        _FakeAppearance(3, "beer"),   # igual
        _FakeAppearance(4, "mead"),   # alta
        _FakeAppearance(5),           # sin nombre → no se añade
    ])
    diff = diff_items(doc, provider)
    assert diff.additions == {4: "mead"}
    assert diff.unnamed == [5]
    assert diff.dead == []  # el 1 es fluido OTB, va a excluidos (Fase 9)
    assert diff.excluded == [1]
    assert diff.renames == [(2, "old-name", "wine")]


def test_build_inserts_sorted_and_preserves_rest(tmp_path):
    original = (
        '<?xml version="1.0" encoding="ISO-8859-1"?>\n<items>\n'
        '\t<!-- comment -->\n'
        '\t<item id="1" name="water"/>\n'
        '\t<item id="10" name="x"/>\n'
        "</items>\n"
    )
    target = tmp_path / "items.xml"
    target.write_text(original, encoding="utf-8")
    doc = parse_canary_items(target)
    assert doc.diagnostics == []
    new_text = build_updated_text(doc, {5: "mead", 2: 'a"b&c'})
    assert new_text.startswith('<?xml version="1.0" encoding="ISO-8859-1"?>\n')
    assert "\t<!-- comment -->\n" in new_text
    pos1 = new_text.index('id="1"')
    pos2 = new_text.index('id="2"')
    pos5 = new_text.index('id="5"')
    pos10 = new_text.index('id="10"')
    assert pos1 < pos2 < pos5 < pos10
    assert 'name="a&quot;b&amp;c"' in new_text  # escapado XML
    assert validate_canary_items_text(new_text) == []


def test_build_without_additions_is_identity(tmp_path):
    target = _write_doc(tmp_path, '\t<item id="1" name="water"/>\n')
    doc = parse_canary_items(target)
    assert build_updated_text(doc, {}) == target.read_text(encoding="utf-8")


def test_upsert_creates_and_overwrites(tmp_path):
    target = tmp_path / "items.xml"
    first = _write_doc(tmp_path, '\t<item id="1" name="water"/>\n').read_text(encoding="utf-8")
    target.unlink()
    created = upsert_validated(target, tmp_path, first, validator="canary")
    assert target.is_file()
    second = first.replace("</items>", '\t<item id="2" name="wine"/>\n</items>')
    overwritten = upsert_validated(target, tmp_path, second, validator="canary")
    assert overwritten.backup.is_file()  # backup del creado
    assert 'id="2"' in target.read_text(encoding="utf-8")


def test_upsert_rejects_invalid_and_cleans_up(tmp_path):
    target = tmp_path / "items.xml"
    with pytest.raises(MaterialSyncError):
        upsert_validated(target, tmp_path, "<items><item></items>", validator="canary")
    assert not target.exists()  # creado inválido → borrado


def test_upsert_rejects_outside_tree(tmp_path):
    with pytest.raises(MaterialSyncError):
        upsert_validated(tmp_path / ".." / "escape.xml", tmp_path, "<items></items>")


def test_base_and_destination_1530():
    base = load_base_doc("15.30")
    assert base.path == BASE_ITEMS_1530  # data-15.30/items.xml manda
    dest = destination_path("15.30")
    assert dest.parent.name == "data-15.30"
    assert dest.name == "items.xml"


def test_scan_items_prefers_root_over_subdir(tmp_path):
    root = tmp_path / "data-9.99"
    (root / "items").mkdir(parents=True)
    (root / "items.xml").write_text(
        '<?xml version="1.0"?>\n<items>\n\t<item id="7" name="seven"/>\n</items>\n',
        encoding="utf-8",
    )
    (root / "items" / "old.xml").write_text(
        '<?xml version="1.0"?>\n<items>\n\t<item id="9" name="nine"/>\n</items>\n',
        encoding="utf-8",
    )
    plan = scan_target(root, "items_xml", has_id=lambda i: True)
    assert [s.path for s in plan.files] == [root / "items.xml"]
    assert plan.referenced == {7}


def test_scan_items_overlay_uses_version_tag_not_dirname(tmp_path, monkeypatch):
    # Regresión: con raíz data-9.99 sin items.xml en raíz, el fallback es el
    # vendor data-9.99/items/items.xml (tag "9.99"), no data-data-9.99 ni el
    # items/old.xml local.
    import workspace_core.asset_versions as versions

    root = tmp_path / "data-9.99"
    (root / "items").mkdir(parents=True)
    (root / "items" / "old.xml").write_text(
        '<?xml version="1.0"?>\n<items>\n\t<item id="9" name="nine"/>\n</items>\n',
        encoding="utf-8",
    )
    fake_res = tmp_path / "res"
    (fake_res / "data-9.99" / "items").mkdir(parents=True)
    vendor = fake_res / "data-9.99" / "items" / "items.xml"
    vendor.write_text(
        '<?xml version="1.0"?>\n<items>\n\t<item id="7" name="seven"/>\n</items>\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(versions, "_workspace_resources", lambda: fake_res)
    plan = scan_target(root, "items_xml", has_id=lambda i: True)
    assert [s.path for s in plan.files] == [vendor]
    assert plan.referenced == {7}


def test_confirm_without_ai_proposals_is_safe_offscreen():
    from PySide6.QtWidgets import QApplication

    from i18n import tr
    from panels.material_sync_hud import MaterialSyncHud

    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="borders")
    hud._foreground = True  # worker en línea en tests
    hud._on_confirm()  # sin colocaciones de IA: nada que escribir
    assert hud._status.text() == tr("material_sync_no_additions")
    hud.close()
    app.processEvents()


def test_appearance_name_helper():
    assert appearance_name(_FakeAppearance(1, " water ")) == "water"
    assert appearance_name(_FakeAppearance(2)) == ""


def test_applicable_renames_excludes_shared_range_blocks(tmp_path):
    doc = parse_canary_items(_write_doc(
        tmp_path,
        '\t<item id="2" name="old-name"/>\n'
        '\t<item fromid="10" toid="12" name="pile of bones"/>\n',
    ))
    renames = [(2, "old-name", "wine"), (10, "pile of bones", "dead dog")]

    applicable, blocked = applicable_renames(doc, renames)

    assert applicable == [(2, "old-name", "wine")]
    assert blocked == [(10, "pile of bones", "dead dog")]


def test_apply_renames_to_text_only_touches_the_name_attribute(tmp_path):
    doc = parse_canary_items(_write_doc(
        tmp_path,
        '\t<item id="1" name="water"/>\n'
        '\t<item id="2" article="a" name="old-name">\n'
        '\t\t<attribute key="weight" value="10"/>\n'
        '\t</item>\n'
        '\t<item id="3" name="beer"/>\n',
    ))

    new_text, applied = apply_renames_to_text(doc, {2: "wine"})

    assert applied == [2]
    assert '<item id="2" article="a" name="wine">' in new_text
    # Todo lo demás -- el <attribute> hijo, el resto de items -- intacto.
    assert '<attribute key="weight" value="10"/>' in new_text
    assert '<item id="1" name="water"/>' in new_text
    assert '<item id="3" name="beer"/>' in new_text
    # Re-parsear el resultado debe quedar limpio (sin diagnósticos).
    reparsed = parse_canary_items_text(new_text, doc.path)
    assert reparsed.diagnostics == []
    assert reparsed.entries[2].attrs["name"] == "wine"


def test_apply_renames_to_text_skips_shared_range_blocks_silently(tmp_path):
    doc = parse_canary_items(_write_doc(
        tmp_path,
        '\t<item fromid="10" toid="12" name="pile of bones"/>\n',
    ))

    new_text, applied = apply_renames_to_text(doc, {10: "dead dog"})

    assert applied == []
    assert new_text == "".join(doc.lines)  # sin tocar nada


def test_apply_renames_to_text_is_noop_with_no_accepted(tmp_path):
    doc = parse_canary_items(_write_doc(tmp_path, '\t<item id="1" name="water"/>\n'))
    new_text, applied = apply_renames_to_text(doc, {})
    assert applied == []
    assert new_text == "".join(doc.lines)


def test_confirm_items_applies_only_accepted_renames_end_to_end(monkeypatch, tmp_path):
    """Checkbox marcado: renombres de bloque único se aplican y persisten;
    los de rango compartido quedan intactos. Checkbox libre: nada cambia."""
    import panels.material_sync_hud as hud_module
    from PySide6.QtWidgets import QApplication

    doc_path = tmp_path / "items.xml"
    doc_path.write_text(
        '<?xml version="1.0" encoding="ISO-8859-1"?>\n<items>\n'
        '\t<item id="2" name="old-name"/>\n'
        '\t<item fromid="10" toid="12" name="pile of bones"/>\n'
        "</items>\n",
        encoding="utf-8",
    )
    provider = SimpleNamespace(
        all=lambda category=None: (
            SimpleNamespace(appearance_id=2, flags={"name": "wine"}),
            SimpleNamespace(appearance_id=10, flags={"name": "dead dog"}),
        ),
        has=lambda i, category=1: True,
    )
    monkeypatch.setattr(hud_module, "active_client_source",
                        lambda: SimpleNamespace(root=tmp_path, appearances_dat=tmp_path / "x"))
    monkeypatch.setattr(hud_module, "make_provider", lambda dat: provider)
    monkeypatch.setattr(hud_module, "load_base_doc", lambda tag: parse_canary_items(doc_path))
    monkeypatch.setattr(hud_module, "destination_path", lambda tag: tmp_path / "out.xml")

    written: dict = {}

    def fake_upsert(path, tree, text, validator="rme"):
        written["text"] = text
        return SimpleNamespace(path=path, backup=tmp_path / "b", bytes_written=len(text))

    monkeypatch.setattr(hud_module, "upsert_validated", fake_upsert)
    app = QApplication.instance() or QApplication([])

    hud = hud_module.MaterialSyncHud(target="items_xml")
    hud._foreground = True  # worker en línea en tests
    hud._apply_renames_checkbox.setChecked(True)
    hud._on_confirm()
    assert 'name="wine"' in written["text"]
    assert 'name="pile of bones"' in written["text"]  # rango compartido: intacto
    assert "Renombres aplicados: 1." in hud._diff_view.toPlainText()
    hud.close()

    written.clear()
    hud = hud_module.MaterialSyncHud(target="items_xml")
    hud._foreground = True
    assert hud._apply_renames_checkbox.isChecked() is False  # opt-in: off por defecto
    hud._on_confirm()
    assert "text" not in written  # sin opt-in ni altas: nada que escribir
    from i18n import tr as _tr
    assert hud._status.text() == _tr("material_sync_no_additions")
    hud.close()
    app.processEvents()
    assert appearance_name(object()) == ""
