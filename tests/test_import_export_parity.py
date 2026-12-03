"""File > Import Monsters/NPCs + Export Minimap/Tilesets (RME parity)."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

from workspace_core.editor.creature_catalog_loader import (
    CreatureCatalogEntry,
    CreatureCatalogLoader,
    clear_session_entries,
    register_session_entry,
    session_entries,
)
from workspace_core.rendering.creature_look import (
    CreatureLookResolver,
    clear_session_looks,
    import_creature_file,
    register_session_look,
)


def _write(tmp_path, name, content):
    target = tmp_path / name
    target.write_text(content, encoding="utf-8")
    return str(target)


def test_import_monster_xml_and_lua_npc(tmp_path):
    clear_session_looks()
    clear_session_entries()
    try:
        monster = _write(
            tmp_path, "mydragon.xml",
            '<monster name="MyDragon"><look type="112" head="20"/></monster>',
        )
        npc = _write(
            tmp_path, "mynpc.lua",
            'local internalNpcName = "MyNpc"\n'
            "local npcType = Game.createNpcType(internalNpcName)\n"
            "npcConfig.outfit = { lookType = 57, }",
        )
        accepted, warnings = import_creature_file(monster, "monster")
        assert warnings == []
        assert [(n, k) for n, k, _look in accepted] == [("MyDragon", "monster")]
        for name, kind, look in accepted:
            assert register_session_look(kind, name, look) is True
            assert register_session_entry(
                CreatureCatalogEntry(name, kind, monster, "imported_session", True)
            ) is True
        accepted, warnings = import_creature_file(npc, "npc")
        assert warnings == []
        assert [(n, k) for n, k, _look in accepted] == [("MyNpc", "npc")]
        for name, kind, look in accepted:
            assert register_session_look(kind, name, look) is True
            assert register_session_entry(
                CreatureCatalogEntry(name, kind, npc, "imported_session", True)
            ) is True
        resolver = CreatureLookResolver(monster_roots=(), npc_roots=())
        assert resolver.resolve({"name": "MyDragon", "kind": "monster"}).look_type == 112
        assert resolver.resolve({"name": "MyNpc", "kind": "npc"}).look_type == 57
        snapshot = CreatureCatalogLoader().load()
        assert any(entry.name == "MyDragon" for entry in snapshot.monsters)
        assert any(entry.name == "MyNpc" for entry in snapshot.npcs)
        assert len(session_entries()) == 2
    finally:
        clear_session_looks()
        clear_session_entries()


def test_import_rejects_garbage_and_reimport_overwrites(tmp_path):
    clear_session_looks()
    clear_session_entries()
    try:
        bad = _write(tmp_path, "bad.xml", "<house></house>")
        accepted, warnings = import_creature_file(bad, "monster")
        assert accepted == [] and warnings
        first = _write(
            tmp_path, "same.xml",
            '<monster name="Same"><look type="111"/></monster>',
        )
        accepted, _warnings = import_creature_file(first, "monster")
        name, kind, look = accepted[0]
        assert register_session_look(kind, name, look) is True
        resolver = CreatureLookResolver(monster_roots=(), npc_roots=())
        assert resolver.resolve({"name": "Same", "kind": "monster"}).look_type == 111
        second = _write(
            tmp_path, "same2.xml",
            '<monster name="Same"><look type="222"/></monster>',
        )
        accepted, _warnings = import_creature_file(second, "monster")
        name, kind, look = accepted[0]
        assert register_session_look(kind, name, look) is True
        assert resolver.resolve({"name": "Same", "kind": "monster"}).look_type == 222
    finally:
        clear_session_looks()
        clear_session_entries()


def test_export_tilesets_xml_round_trip():
    from workspace_core.editor.rme_material_loader import (
        RmeMaterialLoader,
        dump_tilesets_xml,
    )
    import xml.etree.ElementTree as ET

    material_root = Path(__file__).resolve().parents[1] / "resources" / "data-15.30"
    catalog = RmeMaterialLoader(material_root).load()
    text = dump_tilesets_xml(catalog)
    root = ET.fromstring(text)
    assert root.tag == "materials"
    assert len(root.findall("tileset")) > 50
    found_4621 = False
    for tileset in root.findall("tileset"):
        for item in tileset.findall("./raw/item"):
            if "fromid" in item.attrib:
                first, last = int(item.attrib["fromid"]), int(item.attrib["toid"])
                assert last >= first
                if first <= 4621 <= last:
                    found_4621 = True
            elif int(item.attrib["id"]) == 4621:
                found_4621 = True
    assert found_4621


def test_minimap_image_encoders_signatures():
    from PySide6.QtWidgets import QApplication

    from workspace_core.editor.iominimap import export_image

    QApplication.instance() or QApplication([])
    pixels = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (0, 0, 0)]
    assert export_image(2, 2, pixels, "PNG")[:8] == b"\x89PNG\r\n\x1a\n"
    assert export_image(2, 2, pixels, "BMP")[:2] == b"BM"


def test_collect_area_pixels_with_stub_map():
    from workspace_core.editor.iominimap import collect_area_pixels

    def tile(x, y, color):
        return SimpleNamespace(coord=SimpleNamespace(x=x, y=y, z=7), items=(), ground_id=1 if color else None)

    class FakeMap:
        def get_map_chunk(self, x, y, z, w, h):
            tiles = [
                tile(x + dx, y + dy, (dx + dy) % 2 == 0)
                for dy in range(h) for dx in range(w)
            ]
            return SimpleNamespace(tiles=tiles)

    class FakeAsset:
        def get_minimap_color(self, tile_id):
            return 0 if tile_id is None else 10

    services = SimpleNamespace(map=FakeMap(), asset=FakeAsset())
    layers = collect_area_pixels(services, 0, 0, 4, 4, [7])
    assert set(layers) == {7}
    width, height, pixels = layers[7]
    assert (width, height) == (4, 4)
    assert pixels[0] != (0, 0, 0)
