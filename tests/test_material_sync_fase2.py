"""Fase 2: tilesets/ (parse RME, toid1, diff, colocaciones validadas)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from workspace_core.material_sync.source import MaterialSyncError, target_root
from workspace_core.material_sync.tilesets_sync import (
    Placement,
    apply_placements,
    brush_names_in_brushs,
    build_placement_prompt,
    diff_tilesets,
    fix_toid1_lines,
    load_tileset_docs,
    parse_placements_response,
    parse_tileset_file,
    validate_placements,
)
from workspace_core.material_sync.writer import write_validated

SAMPLE = (
    "<materials>\n"
    '\t<tileset name="Food">\n'
    "\t\t<items>\n"
    '\t\t\t<item id="229"/>\n'
    '\t\t\t<item fromid="836" toid1="841"/>\n'
    '\t\t\t<item fromid="100" toid="102"/>\n'
    '\t\t\t<brush name="Test Brush"/>\n'
    "\t\t</items>\n"
    "\t\t<doodad>\n"
    '\t\t\t<item id="500"/>\n'
    "\t\t</doodad>\n"
    "\t</tileset>\n"
    "</materials>\n"
)


def _sample(tmp_path, name="food.xml"):
    target = tmp_path / name
    target.write_text(SAMPLE, encoding="utf-8")
    return target


def test_parse_sample_kinds(tmp_path):
    doc = parse_tileset_file(_sample(tmp_path))
    assert doc.name == "Food"
    assert [s.tag for s in doc.sections] == ["items", "doodad"]
    kinds = [e.kind for e in doc.sections[0].entries]
    assert kinds == ["single", "toid1", "range", "brush"]
    assert doc.sections[0].entries[2].ids == (100, 101, 102)
    assert doc.sections[0].entries[3].brush_name == "Test Brush"
    assert any("toid1" in note for note in doc.diagnostics)


def test_parse_real_tree_and_food_toid1():
    root = target_root("15.30")
    docs = load_tileset_docs(root)
    # 97 base + 7 curados (new_items + 6 New - <categoría>).
    assert len(docs) == 104
    assert "new_items.xml" in docs
    food = docs["food.xml"]
    assert any(e.kind == "toid1" for s in food.sections for e in s.entries)
    assert food.sections[0].tag == "items"


def test_brush_names_from_real_brushs():
    names = brush_names_in_brushs(target_root("15.30"))
    assert len(names) > 100


def test_diff_dead_toid1_new_unknown(tmp_path):
    doc = parse_tileset_file(_sample(tmp_path))
    diff = diff_tilesets(
        [doc],
        has_id=lambda i: i in {100, 101, 102},
        provider_ids={100, 101, 102, 600, 601},
        known_brushes={"other brush"},
    )
    assert diff.dead == [(str(doc.path), 229), (str(doc.path), 500)]
    assert len(diff.toid1_fixes) == 1
    assert diff.new_ids == [600, 601]
    assert diff.unknown_brushes == [(str(doc.path), "Test Brush")]
    assert "muertos" in diff.summary()


def test_fix_toid1_preserves_rest(tmp_path):
    doc = parse_tileset_file(_sample(tmp_path))
    fixed = fix_toid1_lines(doc)
    assert "toid1=" not in fixed
    assert fixed.count('fromid="836" toid="841"') == 1
    assert fixed.count('<brush name="Test Brush"/>') == 1


def test_validate_placements(tmp_path):
    root = tmp_path / "data-9.99"
    (root / "tilesets").mkdir(parents=True)
    (root / "tilesets" / "food.xml").write_text(SAMPLE, encoding="utf-8")
    has_id = lambda i: i in {600, 601, 602}  # noqa: E731
    valid, rejected = validate_placements(
        [
            Placement("food.xml", "items", [600, 601]),
            Placement("missing.xml", "items", [600]),
            Placement("food.xml", "nope", [600]),
            Placement("food.xml", "items", [999]),
            Placement("food.xml", "items", [602, 602]),
            Placement("food.xml", "items", []),
        ],
        root, has_id, covered={602},
    )
    assert [(p.file, p.section, p.ids) for p in valid] == [("food.xml", "items", [600, 601])]
    assert len(rejected) == 5


def test_apply_placements_sorted_and_brushes_intact(tmp_path):
    doc = parse_tileset_file(_sample(tmp_path))
    result = apply_placements(
        {"food.xml": doc},
        [Placement("food.xml", "items", [901, 150]), Placement("food.xml", "doodad", [499])],
    )
    text = result["food.xml"]
    # Semántica: antes de la primera entrada totalmente mayor (doc desordenado).
    assert text.index('id="150"') < text.index('id="229"')
    assert text.index('toid="102"') < text.index('id="901"') < text.index("</items>")
    assert text.index('id="499"') < text.index('id="500"')
    assert '<brush name="Test Brush"/>' in text
    # Re-parsea: único diagnóstico esperado, el toid1 original intacto.
    reparsed = parse_tileset_file(_write(tmp_path, text))
    assert len(reparsed.diagnostics) == 1 and "toid1" in reparsed.diagnostics[0]


def _write(tmp_path, text: str):
    target = tmp_path / "out.xml"
    target.write_text(text, encoding="utf-8")
    return target


def test_write_roundtrip_tileset(tmp_path):
    target = _sample(tmp_path)
    result = write_validated(target, tmp_path, SAMPLE.replace('id="229"', 'id="230"'))
    assert result.backup.is_file()
    assert 'id="230"' in target.read_text(encoding="utf-8")


def test_placement_prompt_and_parse():
    system, prompt = build_placement_prompt(
        [(600, "cheese"), (601, "")], [("food.xml", "items", 30)]
    )
    assert "```json" in system
    assert "600: cheese" in prompt
    assert "601" not in prompt  # sin nombre no se propone
    answer = "```json\n[{\"file\": \"food.xml\", \"section\": \"items\", \"ids\": [600]}]\n```"
    placements = parse_placements_response(answer)
    assert [(p.file, p.section, p.ids) for p in placements] == [("food.xml", "items", [600])]
    with pytest.raises(MaterialSyncError):
        parse_placements_response("no hay json aquí")
    with pytest.raises(MaterialSyncError):
        parse_placements_response("```json\n[]\n```")


def test_hud_tiles_gates_offscreen():
    from PySide6.QtWidgets import QApplication

    from i18n import tr
    from panels.material_sync_hud import MaterialSyncHud

    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="tilesets")
    hud._foreground = True  # worker en línea en tests
    assert hud._propose_button is not None
    # Los tests jamás tocan resources/: tag inexistente → fail-closed
    # (target_root falla antes de cualquier escritura).
    hud._tag_edit.setText("9.99")
    hud._on_confirm()
    assert "9.99" in hud._status.text()
    hud._target_combo.setCurrentIndex(-1)  # sin objetivo: puerta cerrada
    hud._on_propose()
    assert hud._status.text() == tr("material_sync_propose_tiles_only")
    hud.close()
    app.processEvents()
