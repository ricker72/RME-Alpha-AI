"""Lua directories (Preferences) as looktype source + precedence over registry."""
from __future__ import annotations

from pathlib import Path

from workspace_core.rendering.creature_look import CreatureLookResolver

MONSTER_LUA = """local mType = Game.createMonsterType("Test Crab")
local monster = {}
monster.outfit = {
	lookType = 451,
	lookHead = 1,
	lookBody = 2,
	lookLegs = 3,
	lookFeet = 4,
	lookAddons = 1,
}
mType:register(monster)
"""

NPC_LUA = """local internalNpcName = "Test Banker"
local npcType = Game.createNpcType(internalNpcName)
local npcConfig = {}
npcConfig.outfit = {
	lookType = 132,
	lookHead = 10,
	lookBody = 20,
	lookLegs = 30,
	lookFeet = 40,
	lookAddons = 2,
}
npcType:register(npcConfig)
"""

EMPTY_OUTFIT_LUA = """local mType = Game.createMonsterType("Wild Test Magic")
local monster = {}
monster.outfit = {
	lookType = 0,
}
mType:register(monster)
"""


def _write_tree(tmp_path: Path) -> tuple[Path, Path]:
    monsters = tmp_path / "monster"
    npcs = tmp_path / "npc"
    monsters.mkdir()
    npcs.mkdir()
    (monsters / "test_crab.lua").write_text(MONSTER_LUA, encoding="utf-8")
    (monsters / "wild_test_magic.lua").write_text(EMPTY_OUTFIT_LUA, encoding="utf-8")
    (npcs / "test_banker.lua").write_text(NPC_LUA, encoding="utf-8")
    return monsters, npcs


def test_lua_monster_name_and_looktype(tmp_path):
    monsters, npcs = _write_tree(tmp_path)
    look = CreatureLookResolver(monster_roots=(monsters,), npc_roots=(npcs,)).resolve(
        {"name": "Test Crab", "kind": "monster"}
    )
    assert look is not None
    assert (look.look_type, look.head, look.body, look.legs, look.feet, look.addon) == (451, 1, 2, 3, 4, 1)


def test_lua_monster_name_ignores_outer_whitespace(tmp_path):
    monsters, npcs = _write_tree(tmp_path)
    look = CreatureLookResolver(monster_roots=(monsters,), npc_roots=(npcs,)).resolve(
        {"name": "  Test Crab  ", "kind": " monster "}
    )
    assert look is not None and look.look_type == 451


def test_lua_npc_internal_name_and_looktype(tmp_path):
    monsters, npcs = _write_tree(tmp_path)
    look = CreatureLookResolver(monster_roots=(monsters,), npc_roots=(npcs,)).resolve(
        {"name": "Test Banker", "kind": "npc"}
    )
    assert look is not None
    assert (look.look_type, look.head, look.body, look.legs, look.feet, look.addon) == (132, 10, 20, 30, 40, 2)


def test_lua_empty_outfit_resolves_none(tmp_path):
    monsters, npcs = _write_tree(tmp_path)
    assert CreatureLookResolver(monster_roots=(monsters,), npc_roots=(npcs,)).resolve(
        {"name": "Wild Test Magic", "kind": "monster"}
    ) is None


def test_lua_file_beats_bundled_registry(tmp_path):
    monsters, npcs = _write_tree(tmp_path)
    override = monsters / "greedy.lua"
    override.write_text(
        MONSTER_LUA.replace("Test Crab", "A Greedy Eye").replace("lookType = 451", "lookType = 111"),
        encoding="utf-8",
    )
    look = CreatureLookResolver(monster_roots=(monsters,), npc_roots=(npcs,)).resolve(
        {"name": "A Greedy Eye", "kind": "monster"}
    )
    assert look is not None and look.look_type == 111


def test_registry_files_inside_roots_do_not_crash(tmp_path):
    # Regression: _is_registry_file received bytes and raised AttributeError.
    monsters, npcs = _write_tree(tmp_path)
    import shutil

    shutil.copy(
        Path("resources/creatures/monsters.xml"), monsters / "monsters.xml"
    )
    resolver = CreatureLookResolver(monster_roots=(monsters,), npc_roots=(npcs,))
    look = resolver.resolve({"name": "A Greedy Eye", "kind": "monster"})
    assert look is not None and look.look_type == 925
