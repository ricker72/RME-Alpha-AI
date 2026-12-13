"""Creature catalog: bundled fallback feeds the Monster/NPC palettes.

Regression: CreatureCatalogLoader.from_environment() returned zero entries
without RME_*_ROOT set, so the Monster/NPC palette pages were empty even
though resources/creatures ships 1834 monsters + 1080 npcs (the renderer
already fell back to it via CreatureLookResolver).
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from workspace_core.editor.creature_catalog_loader import CreatureCatalogLoader


def _snapshot():
    return CreatureCatalogLoader.from_environment().load()


def test_bundled_catalog_feeds_both_palettes():
    snapshot = _snapshot()
    assert len(snapshot.monsters) >= 1834
    assert len(snapshot.npcs) >= 1080


def test_bundled_cobra_is_resolved():
    snapshot = _snapshot()
    cobra = next(e for e in snapshot.monsters if e.name == "Cobra Assassin")
    assert cobra.kind == "monster" and cobra.resolved


def test_registry_format_entries_parse():
    from workspace_core.editor.creature_catalog_loader import _parse_registry_entries
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "monsters.xml"
        path.write_text(
            "<monsters>"
            '<monster name="Rat" looktype="32"/>'
            '<monster name="  "/>'
            '<monster name="Ghost" />'
            "</monsters>",
            encoding="utf-8",
        )
        parsed = _parse_registry_entries(path, Path(folder), "monster")
    by_name = {entry.name: entry for entry in parsed}
    assert by_name["Rat"].resolved is True
    assert by_name["Ghost"].resolved is False
    assert "" not in by_name


def test_explicit_roots_keep_working_without_bundled(tmp_path):
    root = tmp_path / "mobs"
    root.mkdir()
    (root / "rat.xml").write_text(
        '<monster name="Rat"><look type="32" head="0" body="0" legs="0" feet="0"/></monster>',
        encoding="utf-8",
    )
    loader = CreatureCatalogLoader(monster_roots=(root,), npc_roots=())
    snapshot = loader.load()
    assert any(entry.name == "Rat" for entry in snapshot.monsters)


def test_explicit_roots_keep_bundled_fallback(tmp_path):
    """Configured server dirs must not hide the stock registry.

    Regression: configure_creature_catalog() rebuilt the loader with explicit
    roots only, so setting Preferences paths emptied stock creatures from
    the palettes (the renderer always kept the bundled fallback).
    """
    root = tmp_path / "mobs"
    root.mkdir()
    (root / "dragon.lua").write_text(
        'local mType = Game.createMonsterType("Dragon")\n'
        "local monster = {}\n"
        "monster.outfit = {\n"
        "\tlookType = 34,\n"
        "\tlookHead = 0,\n"
        "\tlookBody = 0,\n"
        "\tlookLegs = 0,\n"
        "\tlookFeet = 0,\n"
        "\tlookAddons = 0,\n"
        "\tlookMount = 0,\n"
        "}\n",
        encoding="utf-8",
    )
    snapshot = CreatureCatalogLoader(monster_roots=(root,), npc_roots=()).load()
    assert any(e.name == "Dragon" and e.resolved for e in snapshot.monsters)
    assert any(e.name == "Cobra Assassin" for e in snapshot.monsters)


def test_canary_lua_outfit_parses(tmp_path):
    from workspace_core.rendering.creature_look import CreatureLookResolver

    root = tmp_path / "mobs"
    root.mkdir()
    (root / "dragon.lua").write_text(
        'local mType = Game.createMonsterType("Dragon")\n'
        "local monster = {}\n"
        "monster.outfit = {\n"
        "\tlookType = 34,\n"
        "\tlookHead = 1,\n"
        "\tlookBody = 2,\n"
        "\tlookLegs = 3,\n"
        "\tlookFeet = 4,\n"
        "\tlookAddons = 0,\n"
        "\tlookMount = 0,\n"
        "}\n",
        encoding="utf-8",
    )
    resolver = CreatureLookResolver(monster_roots=(root,), npc_roots=())
    look = resolver.resolve({"name": "Dragon", "kind": "monster"})
    assert look is not None
    assert (look.look_type, look.head, look.body, look.legs, look.feet) == (34, 1, 2, 3, 4)
