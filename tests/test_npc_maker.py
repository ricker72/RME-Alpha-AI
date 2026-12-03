"""NPC Maker — paridad con ricker72/Npc-Maker (luaGenerator.js + App.jsx)."""
from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from workspace_core.npc_maker import (
    NpcData,
    NpcKeyword,
    NpcMessages,
    NpcOutfit,
    NpcShopItem,
    generate_npc_lua,
    load_mounts,
    load_outfit_colors,
    load_outfits,
    load_shop_items,
    npc_from_json,
    npc_lua_filename,
    npc_to_json,
)


def _sample_npc() -> NpcData:
    return NpcData(
        name='Rook "Trader"',
        health=150,
        maxHealth=150,
        walkInterval=2000,
        walkRadius=2,
        speed=120,
        floorChange=True,
        outfit=NpcOutfit(lookType=128, lookHead=1, lookBody=2, lookLegs=3, lookFeet=4, lookAddons=3, lookMount=368),
        messages=NpcMessages(greet="Hi |PLAYERNAME|!", farewell="Bye!", walkaway="Hey!", sell="Sold %ix %s for %i gold."),
        shop=[
            NpcShopItem(id=2160, name="crystal coin", buy=10000, sell=None, count=1),
            NpcShopItem(id=2148, name="gold coin", buy=None, sell=1, count=100),
        ],
        keywords=[NpcKeyword(keyword="job", response="I trade goods.")],
    )


def test_lua_header_outfit_flags():
    lua = generate_npc_lua(_sample_npc())
    assert 'local npcName = "Rook \\"Trader\\""' in lua
    assert "local npcType = Game.createNpcType(npcName)" in lua
    assert "npcConfig.health = 150" in lua
    assert "npcConfig.walkRadius = 2" in lua
    assert "npcConfig.speed = 120" in lua
    assert "\tlookType = 128,\n" in lua
    assert "\tlookAddons = 3,\n" in lua
    assert "\tlookMount = 368,\n" in lua
    assert "\tfloorchange = true,\n" in lua


def test_lua_omits_empty_speed_and_mount():
    npc = _sample_npc()
    npc.speed = 0
    npc.outfit.lookMount = 0
    lua = generate_npc_lua(npc)
    assert "npcConfig.speed" not in lua
    assert "lookMount" not in lua


def test_lua_shop_and_keywords():
    lua = generate_npc_lua(_sample_npc())
    assert '{ itemName = "crystal coin", clientId = 2160, buy = 10000 }' in lua
    assert '{ itemName = "gold coin", clientId = 2148, sell = 1, count = 100 }' in lua
    assert "npcType.onBuyItem" in lua
    assert "npcType.onSellItem" in lua
    assert 'keywordHandler:addKeyword({ "job" }, StdModule.say' in lua
    assert 'text = "I trade goods."' in lua
    assert "npcHandler:setCallback(CALLBACK_MESSAGE_DEFAULT, creatureSayCallback)" in lua
    assert 'if MsgContains(msg, "job") then' in lua
    assert "npcType:register(npcConfig)" in lua


def test_lua_no_shop_no_keywords():
    npc = _sample_npc()
    npc.shop = []
    npc.keywords = []
    lua = generate_npc_lua(npc)
    assert "npcConfig.shop" not in lua
    assert "onBuyItem" not in lua
    assert "addKeyword" not in lua
    assert "CALLBACK_MESSAGE_DEFAULT" not in lua
    assert "npcHandler:setCallback(CALLBACK_GREET, greetCallback)" in lua


def test_filename_sanitize():
    assert npc_lua_filename('Rook "Trader"') == "rook__trader_.lua"
    assert npc_lua_filename("") == "unnamed_npc.lua"


def test_json_roundtrip():
    npc = _sample_npc()
    restored = npc_from_json(npc_to_json(npc))
    assert json.loads(npc_to_json(restored)) == json.loads(npc_to_json(npc))


def test_catalogs_vendored():
    from pathlib import Path

    def raw(name):
        root = Path(__file__).resolve().parents[1] / "resources" / "npc_maker"
        return json.loads((root / name).read_text(encoding="utf-8"))

    colors = load_outfit_colors()
    assert len(colors) == 132
    assert colors[0] == {"id": 0, "hex": "#ffffff"}
    assert colors[-1]["id"] == 131
    # Exact registry sizes come from the JSON files: load_*() additionally
    # filters by the active .dat, so its length depends on local assets.
    assert len(raw("outfits.json")) == 275
    assert len(raw("mounts.json")) == 257
    outfits = load_outfits()
    assert any(entry["name"] == "Citizen" for entry in outfits)
    mounts = load_mounts()
    assert any(entry["name"] == "Widow Queen" for entry in mounts)
    shop_items = load_shop_items()
    assert len(shop_items) == 1958


def test_1530_outfits_and_mounts_registered(monkeypatch):
    """Summer 2026 (15.30+) lookTypes usable in NPC Maker with sourced names.

    Sources: 15.30 appearances diff (42 new category-2 ids) + the
    15.30-updated OTServ registries, corrected by the TibiaWiki Outfit IDs
    table (columns Name/male/female) for 1973/74, 1976/77 and Captain's
    1940/41 (see resources/npc_maker/ATTRIBUTION.md). Unnamed dat ids are
    deliberately absent (no invented names). Dat filtering is disabled here
    so the registry content is verified on any machine; the .dat filter
    itself is covered by test_outfits_filtered_to_client_art.
    """
    import workspace_core.npc_maker as npc_maker_module

    monkeypatch.setattr(npc_maker_module, "_dat_outfit_ids", lambda: None)
    outfits = load_outfits()
    by_look = {}
    for entry in outfits:
        by_look.setdefault(entry["lookType"], []).append(entry)
    expected_outfits = {
        1940: ("Captain", "male"),
        1941: ("Captain", "female"),
        1948: ("Vampire Noble", "male"),
        1949: ("Vampire Noble", "female"),
        1973: ("Illuminated Warrior", "male"),
        1974: ("Illuminated Warrior", "female"),
        1976: ("Moon Guardian", "male"),
        1977: ("Moon Guardian", "female"),
    }
    for look_type, (name, gender) in expected_outfits.items():
        matches = by_look.get(look_type, [])
        assert len(matches) == 1, look_type
        assert matches[0]["name"] == name
        assert matches[0]["gender"] == gender
    mounts = load_mounts()
    by_client = {entry["clientId"]: entry for entry in mounts}
    expected_mounts = {
        1945: "Vampiric Hound", 1946: "Night Hound", 1947: "Infernal Hound",
        1962: "Jaracal", 1975: "Radiant Nimbus", 1978: "Broken Moon",
    }
    for client_id, name in expected_mounts.items():
        assert by_client[client_id]["name"] == name
    from pathlib import Path as _Path

    raw_mounts = json.loads(
        (_Path(__file__).resolve().parents[1] / "resources" / "npc_maker" / "mounts.json").read_text(
            encoding="utf-8"
        )
    )
    mount_ids = [entry["id"] for entry in raw_mounts]
    assert len(set(mount_ids)) == len(mount_ids)


def test_outfits_filtered_to_client_art(synthetic_client_assets):
    from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
    from workspace_core.rendering.appearance_provider import AppearanceProvider
    import pytest

    try:
        path = resolve_appearances_file(resolve_asset_root())
    except Exception:
        path = None
    if path is None:
        pytest.skip("sin appearances-*.dat")
    valid = {appearance.appearance_id for appearance in AppearanceProvider(path).all(2)}
    outfits = load_outfits()
    assert outfits, "assets present but no outfits survived the filter"
    assert all(entry["lookType"] in valid for entry in outfits)


def test_hud_smoke(tmp_path, synthetic_client_assets):
    from PySide6.QtWidgets import QApplication

    from panels.npc_maker_hud import NpcMakerHud

    app = QApplication.instance() or QApplication([])
    hud = NpcMakerHud()
    try:
        assert hud.tabs.count() == 6
        assert hud.windowTitle() == "NPC Maker"

        npc = hud._collect()
        assert npc.health == 100 and npc.outfit.lookType == 128

        # Preview renders the default citizen with real client art.
        hud._refresh_preview()
        assert hud.preview_label.pixmap() is not None

        # Shop add/remove incl. duplicate-price validation.
        hud._shop_selected = {"id": 2160, "name": "crystal coin"}
        hud.shop_buy.setText("100")
        hud._add_shop_item()
        assert hud.shop_list.count() == 1
        hud.shop_list.setCurrentRow(0)
        hud._remove_shop_item()
        assert hud.shop_list.count() == 0

        # Keyword duplicate rejected.
        hud.keyword_edit.setText("job")
        hud.keyword_response.setText("I trade.")
        hud._add_keyword()
        hud.keyword_edit.setText("JOB")
        hud.keyword_response.setText("Other.")
        hud._add_keyword()
        assert hud.keyword_list.count() == 1
        assert "already exists" in hud.keyword_notice.text()

        # Lua preview + copy + file export.
        hud.name_edit.setText("Rook Trader")
        hud._refresh_lua_view()
        assert "Game.createNpcType" in hud.lua_view.toPlainText()
        hud._copy_lua()
        assert "Game.createNpcType" in (QApplication.clipboard().text() or "")

        target = tmp_path / "rook_trader.lua"
        target.write_text(generate_npc_lua(hud._collect()), encoding="utf-8")
        assert "npcConfig.name = npcName" in target.read_text(encoding="utf-8")

        # JSON import roundtrip through the HUD.
        hud2 = NpcMakerHud()
        try:
            hud2._apply_npc(npc_from_json(npc_to_json(hud._collect())))
            assert hud2.name_edit.text() == "Rook Trader"
            assert hud2.shop_list.count() == 0
        finally:
            hud2.close()
    finally:
        hud.close()


def test_outfit_colors_hue18_client_faithful():
    """Hue-18 column must match the real client (OTClient HSI + RME table).

    The vendored table carried mauve/maroon values here (e.g. 94 was
    #a4244f); the client computes pure red #ff0000 for 94. Triple-source
    agreement (OTClient Outfit::getColor, TemplateOutfitLookupTable,
    iconic red-94) — see resources/npc_maker/ATTRIBUTION.md.
    """
    by_id = {entry["id"]: entry["hex"] for entry in load_outfit_colors()}
    assert by_id[18] == "#ffbfbf"
    assert by_id[37] == "#bf8f8f"
    assert by_id[56] == "#bf5f5f"
    assert by_id[75] == "#bf3f3f"
    assert by_id[94] == "#ff0000"
    assert by_id[113] == "#bf0000"
