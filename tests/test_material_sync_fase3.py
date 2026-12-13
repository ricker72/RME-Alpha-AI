"""Fase 3: brushs/ (bloques brush, semántica del loader, colocaciones)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from workspace_core.material_sync.brushs_sync import (
    BrushPlacement,
    apply_brush_placements,
    build_brush_prompt,
    diff_brushs,
    load_brush_docs,
    parse_brush_file,
    parse_brush_response,
    validate_brush_placements,
)
from workspace_core.material_sync.source import MaterialSyncError, target_root
from workspace_core.material_sync.writer import write_validated

SAMPLE = (
    "<materials>\n"
    '\t<brush name="grass" type="ground" lookid="4515">\n'
    '\t\t<item id="4515" chance="2500"/>\n'
    '\t\t<item id="9999" chance="10"/>\n'
    '\t\t<border align="outer" id="2"/>\n'
    "\t</brush>\n"
    '\t<brush name="ice" type="ground"/>\n'
    '\t<brush name="stone wall" type="wall" server_lookid="1295">\n'
    '\t\t<wall type="horizontal">\n'
    '\t\t\t<item id="1295" chance="500"/>\n'
    '\t\t\t<door id="6251" type="normal" open="false"/>\n'
    "\t\t</wall>\n"
    "\t</brush>\n"
    "</materials>\n"
)


def _sample(tmp_path, name="grounds.xml"):
    target = tmp_path / name
    target.write_text(SAMPLE, encoding="utf-8")
    return target


def test_parse_sample_semantics(tmp_path):
    doc = parse_brush_file(_sample(tmp_path))
    assert [b.name for b in doc.brushes] == ["grass", "ice", "stone wall"]
    grass = doc.brushes[0]
    assert grass.item_ids == (4515, 9999)  # ground: directos
    assert grass.border_count == 1  # otro namespace: se cuenta, no se valida
    assert grass.icon_id == 4515  # lookid
    assert doc.brushes[1].item_ids == ()
    wall = doc.brushes[2]
    assert wall.item_ids == (1295,)
    assert wall.wall_ids == (1295, 6251)
    assert wall.wall_slots == ("horizontal",)
    assert wall.icon_id == 1295  # server_lookid


def test_parse_real_tree(tmp_path):
    root = target_root("15.30")
    docs = load_brush_docs(root)
    assert len(docs) == 16
    grounds = docs["grounds.xml"]
    grass = next(b for b in grounds.brushes if b.name == "grass")
    assert grass.brush_type == "ground" and grass.border_count >= 1
    assert 4515 in grass.item_ids
    walls = docs["walls.xml"]
    stone = next(b for b in walls.brushes if b.name == "stone wall")
    assert set(stone.wall_slots) >= {"horizontal", "vertical", "corner", "pole"}
    assert not grounds.diagnostics


def test_all_real_brush_files_parse_clean():
    from workspace_core.material_sync.brushs_sync import load_brush_docs

    docs = load_brush_docs(target_root("15.30"))
    assert len(docs) == 16
    assert sum(len(d.brushes) for d in docs.values()) > 2000
    assert [n for d in docs.values() for n in d.diagnostics] == []


def test_diff_dead_empty_new(tmp_path):
    doc = parse_brush_file(_sample(tmp_path))
    diff = diff_brushs(
        [doc],
        has_id=lambda i: i in {4515, 1295, 6251},
        provider_ids={4515, 1295, 6251, 7000},
    )
    assert (str(doc.path), "grass", 9999) in diff.dead
    assert (str(doc.path), "ice") in diff.empty  # placeholder intencional
    assert diff.new_ids == [7000]
    assert diff.border_refs == 1
    assert "muertos" in diff.summary()


def test_validate_brush_placements(tmp_path):
    doc = parse_brush_file(_sample(tmp_path))
    docs = {"grounds.xml": doc}
    has_id = lambda i: i in {7000, 7001}  # noqa: E731
    valid, rejected = validate_brush_placements(
        [
            BrushPlacement("grounds.xml", "grass", [7000], chance=25),
            BrushPlacement("grounds.xml", "stone wall", [7000], chance=10),  # sin slot
            BrushPlacement("grounds.xml", "stone wall", [7000], chance=10, wall="diagonal"),
            BrushPlacement("grounds.xml", "stone wall", [7000], chance=10, wall="horizontal"),
            BrushPlacement("grounds.xml", "grass", [1234]),  # fuera del pack
            BrushPlacement("grounds.xml", "nope", [7000]),  # brush inexistente
            BrushPlacement("grounds.xml", "grass", [7000], chance=20000),  # chance
        ],
        docs, has_id, covered=set(),
    )
    assert [(p.brush, p.ids, p.chance, p.wall) for p in valid] == [
        ("grass", [7000], 25, ""),
        ("stone wall", [7000], 10, "horizontal"),
    ]
    assert len(rejected) == 5


def test_apply_ground_and_wall_slot(tmp_path):
    doc = parse_brush_file(_sample(tmp_path))
    result = apply_brush_placements(
        {"grounds.xml": doc},
        [BrushPlacement("grounds.xml", "grass", [7001, 7000], chance=25),
         BrushPlacement("grounds.xml", "stone wall", [7002], chance=500, wall="horizontal")],
    )
    text = result["grounds.xml"]
    assert text.index('id="7000"') < text.index('id="7001"') < text.index("</brush>")
    wall_block = text[text.index("stone wall"):text.index("</brush>", text.index("stone wall"))]
    assert 'id="7002"' in wall_block and wall_block.index('id="7002"') < wall_block.index("</wall>")
    assert '<border align="outer" id="2"/>' in text  # intacto
    assert text.index('id="4515"') < text.index('id="7000"')  # ordenado
    reparsed = parse_brush_file(_write(tmp_path, text))
    assert reparsed.diagnostics == []
    assert 7000 in reparsed.brushes[0].item_ids


def _write(tmp_path, text: str):
    target = tmp_path / "out.xml"
    target.write_text(text, encoding="utf-8")
    return target


def test_write_roundtrip_brush(tmp_path):
    target = _sample(tmp_path)
    result = write_validated(target, tmp_path, SAMPLE.replace('id="4515"', 'id="4516"'))
    assert result.backup.is_file()
    assert 'id="4516"' in target.read_text(encoding="utf-8")


def test_brush_prompt_and_parse():
    system, prompt = build_brush_prompt(
        [(7000, "cheese")], [("grounds.xml", "grass", "ground", 12)]
    )
    assert "```json" in system and "wall" in system
    assert "7000: cheese" in prompt
    answer = ('```json\n[{"file": "grounds.xml", "brush": "grass", '
              '"ids": [7000], "chance": 25}]\n```')
    placements = parse_brush_response(answer)
    assert [(p.file, p.brush, p.ids, p.chance) for p in placements] == [
        ("grounds.xml", "grass", [7000], 25)]
    with pytest.raises(MaterialSyncError):
        parse_brush_response("texto sin json")


def test_hud_brush_gates_offscreen():
    from PySide6.QtWidgets import QApplication

    from i18n import tr
    from panels.material_sync_hud import MaterialSyncHud

    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(target="brushs")
    hud._foreground = True  # worker en línea en tests
    assert hud._target_combo.currentData() == "brushs"
    hud._target_combo.setCurrentIndex(-1)  # sin objetivo: puerta cerrada
    hud._on_propose()
    assert hud._status.text() == tr("material_sync_propose_tiles_only")
    hud.close()
    app.processEvents()
