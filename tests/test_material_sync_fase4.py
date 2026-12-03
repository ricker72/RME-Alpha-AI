"""Fase 4: borders/ (grupos editoriales, validación, propuestas, sello)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json

import pytest

from workspace_core.material_sync.borders_sync import (
    BorderProposal,
    apply_border_proposals,
    brush_border_refs,
    build_border_prompt,
    diff_borders,
    ground_brushes_without_borders,
    load_border_docs,
    parse_border_file,
    parse_border_response,
    validate_border_proposals,
    write_version_stamp,
)
from workspace_core.material_sync.source import MaterialSyncError, target_root
from workspace_core.material_sync.writer import write_validated

SAMPLE = (
    "<materials>\n"
    '\t<border id="1"> -- grass border --\n'
    '\t\t<borderitem edge="n" item="4531"/>\n'
    '\t\t<borderitem edge="s" item="4533"/>\n'
    '\t\t<borderitem edge="x" item="9999"/>\n'
    "\t</border>\n"
    '\t<border id="2" group="1">\n'
    '\t\t<borderitem edge="n" item="100"/>\n'
    "\t</border>\n"
    "</materials>\n"
)


def _sample(tmp_path, name="borders.xml"):
    target = tmp_path / name
    target.write_text(SAMPLE, encoding="utf-8")
    return target


def test_parse_sample_groups(tmp_path):
    doc = parse_border_file(_sample(tmp_path))
    assert [g.id for g in doc.groups] == ["1", "2"]
    assert doc.groups[0].comment == "grass border"
    assert doc.groups[1].group_attr == "1"
    assert [(i.edge, i.item_id) for i in doc.groups[0].items] == [
        ("n", 4531), ("s", 4533), ("x", 9999)]


def test_parse_real_tree_counts():
    docs = load_border_docs(target_root("15.30"))
    total_groups = sum(len(d.groups) for d in docs.values())
    total_items = sum(len(g.items) for d in docs.values() for g in d.groups)
    assert total_groups == 201
    assert total_items == 2180
    assert [n for d in docs.values() for n in d.diagnostics] == []
    grass = next(g for d in docs.values() for g in d.groups if g.id == "2")
    assert {i.edge for i in grass.items} >= {"n", "s", "e", "w"}


def test_diff_dead_partial_no_dangling_real():
    root = target_root("15.30")
    docs = load_border_docs(root)
    refs = brush_border_refs(root)
    # 347 refs vivas a 179 grupos (grounds.xml:1639 trae otra a 133 pero
    # dentro de un comentario <!-- -->, desactivada a propósito: se excluye).
    assert len(refs) == 347 and len({r[2] for r in refs}) == 179
    diff = diff_borders(list(docs.values()), has_id=lambda i: True, refs=refs,
                        bare_grounds=ground_brushes_without_borders(root))
    assert diff.dead == []
    assert diff.dangling_refs == []  # todo resuelve hoy
    assert len(diff.partial) > 0  # hay grupos parciales legítimos
    assert len(diff.uncovered_grounds) > 0
    assert "muertos" in diff.summary()


def test_diff_detects_dead_and_dangling(tmp_path):
    doc = parse_border_file(_sample(tmp_path))
    diff = diff_borders(
        [doc], has_id=lambda i: i != 9999,
        refs=[("grounds.xml", "grass", "77")],
        bare_grounds=[("grounds.xml", "grass")],
    )
    assert diff.dead == [(str(doc.path), "1", 9999)]
    assert diff.dangling_refs == [("grounds.xml", "grass", "77")]
    assert diff.uncovered_grounds == [("grounds.xml", "grass")]
    partial = next(p for p in diff.partial if p[1] == "1")
    assert "e" in partial[2]  # faltan edges del vocabulario


def test_validate_border_proposals(tmp_path):
    docs = {"borders.xml": parse_border_file(_sample(tmp_path))}
    has_id = lambda i: i in {7000, 7001, 7002, 7003, 7004}  # noqa: E731
    valid, rejected = validate_border_proposals(
        [
            BorderProposal("9", "1", "new soil",
                           {"n": 7000, "s": 7001, "e": 7002, "w": 7003}),
            BorderProposal("1", "1", "ocupado", {"n": 7000, "s": 7001, "e": 7002, "w": 7003}),
            BorderProposal("10", "77", "sin clon", {"n": 7000, "s": 7001, "e": 7002, "w": 7003}),
            BorderProposal("11", "1", "pocos", {"n": 7000, "s": 7001}),
            BorderProposal("12", "1", "fuera", {"n": 1234, "s": 7001, "e": 7002, "w": 7003}),
            BorderProposal("13", "1", "edge malo", {"n": 7000, "s": 7001, "e": 7002, "z": 7003}),
        ],
        docs, has_id,
    )
    assert [(p.id, p.clone_from) for p in valid] == [("9", "1")]
    assert len(rejected) == 5


def test_apply_adds_block_before_close(tmp_path):
    docs = {"borders.xml": parse_border_file(_sample(tmp_path))}
    result = apply_border_proposals(
        docs, [BorderProposal("9", "1", "new soil",
                              {"n": 7000, "s": 7001, "cnw": 7002, "dse": 7003})]
    )
    text = result["borders.xml"]
    assert text.index('<border id="9">') < text.index("</materials>")
    assert text.index('edge="n"') < text.index("</materials>")
    assert SAMPLE.splitlines()[1] in text  # bloque original intacto
    target = tmp_path / "borders.xml"
    target.write_text(text, encoding="utf-8")
    reparsed = parse_border_file(target)
    assert reparsed.diagnostics == []
    assert [g.id for g in reparsed.groups] == ["1", "2", "9"]
    written = write_validated(target, tmp_path, text)
    assert written.backup.is_file()


def test_border_prompt_and_parse():
    system, prompt = build_border_prompt(
        [("grounds.xml", "ash ground")], [("1", 12), ("2", 12)]
    )
    assert "```json" in system and "clone_from" in system
    assert "ash ground" in prompt
    answer = ('```json\n[{"id": "200", "clone_from": "1", "comment": "ash", '
              '"edges": {"n": 7000, "s": 7001, "e": 7002, "w": 7003}}]\n```')
    proposals = parse_border_response(answer)
    assert [(p.id, p.clone_from, p.edges["n"]) for p in proposals] == [("200", "1", 7000)]
    with pytest.raises(MaterialSyncError):
        parse_border_response("sin json")


def test_version_stamp_tmp_tree_only(tmp_path):
    root = tmp_path / "data-9.99"
    root.mkdir()
    stamp = root / "VERSION.json"
    stamp.write_text(json.dumps({"version": "15.24", "label": "base"}), encoding="utf-8")
    preview = write_version_stamp(root, "9.99", "Test", dry_run=True)
    assert "9.99" in preview["payload"]
    assert stamp.read_text(encoding="utf-8")  # dry-run no escribe
    result = write_version_stamp(root, "9.99", "Test Pack")
    assert result["backup"].endswith(".bak")
    data = json.loads(stamp.read_text(encoding="utf-8"))
    assert data["version"] == "9.99" and data["label"] == "Test Pack"


def test_version_stamp_refuses_outside(tmp_path):
    with pytest.raises(MaterialSyncError):
        write_version_stamp(tmp_path / "nope", "9.99", "x")


def test_hud_borders_gates_offscreen():
    from PySide6.QtWidgets import QApplication

    from panels.material_sync_hud import MaterialSyncHud

    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="borders")
    hud._foreground = True  # worker en línea en tests
    assert hud._target_combo.currentData() == "borders"
    # Sin key no hay IA: error controlado, nada se escribe.
    hud._on_propose()
    assert hud._diff_view.toPlainText() == ""
    hud.close()
    app.processEvents()
