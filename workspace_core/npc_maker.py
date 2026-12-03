"""NPC Maker core — NPC design model plus Canary Lua/JSON export.

Ports the behavior of https://github.com/ricker72/Npc-Maker (MIT)
src/App.jsx (DEFAULT_NPC, tabs, shop/keyword rules, JSON roundtrip) and
src/luaGenerator.js (generateNpcLua/getNpcFileName verbatim, Canary
Game.createNpcType format). No Qt here; the floating HUD lives in
panels/npc_maker_hud.py.

Outfit/mount/color catalogs are vendored under resources/npc_maker/.
"""
from __future__ import annotations

import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path


def _resource_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "resources" / "npc_maker"
    return Path(__file__).resolve().parents[1] / "resources" / "npc_maker"


@dataclass
class NpcOutfit:
    lookType: int = 128
    lookHead: int = 0
    lookBody: int = 0
    lookLegs: int = 0
    lookFeet: int = 0
    lookAddons: int = 0
    lookMount: int = 0


@dataclass
class NpcMessages:
    greet: str = "Hello |PLAYERNAME|, how can I help you?"
    farewell: str = "Good bye!"
    walkaway: str = "Hey, come back!"
    sell: str = "Sold %ix %s for %i gold."


@dataclass
class NpcShopItem:
    id: int = 0
    name: str = ""
    buy: int | None = None
    sell: int | None = None
    count: int = 1


@dataclass
class NpcKeyword:
    keyword: str = ""
    response: str = ""


@dataclass
class NpcData:
    name: str = ""
    health: int = 100
    maxHealth: int = 100
    walkInterval: int = 2000
    walkRadius: int = 2
    speed: int = 100
    floorChange: bool = False
    outfit: NpcOutfit = field(default_factory=NpcOutfit)
    messages: NpcMessages = field(default_factory=NpcMessages)
    shop: list[NpcShopItem] = field(default_factory=list)
    keywords: list[NpcKeyword] = field(default_factory=list)


def _int_or(value: object, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError, AttributeError):
        return default


def npc_from_dict(data: dict) -> NpcData:
    """Merge a plain dict (e.g. imported JSON) over the default NPC."""
    base = NpcData()
    if not isinstance(data, dict):
        return base
    outfit = data.get("outfit") if isinstance(data.get("outfit"), dict) else {}
    messages = data.get("messages") if isinstance(data.get("messages"), dict) else {}
    shop: list[NpcShopItem] = []
    for entry in data.get("shop", {}).get("items", []) if isinstance(data.get("shop"), dict) else []:
        if not isinstance(entry, dict):
            continue
        shop.append(
            NpcShopItem(
                id=_int_or(entry.get("id")),
                name=str(entry.get("name") or ""),
                buy=_int_or(entry.get("buy")) if entry.get("buy") not in (None, "") else None,
                sell=_int_or(entry.get("sell")) if entry.get("sell") not in (None, "") else None,
                count=max(1, _int_or(entry.get("count"), 1)),
            )
        )
    # Legacy shape tolerance: some exports store shop as a bare list.
    if not shop and isinstance(data.get("shop"), list):
        for entry in data["shop"]:
            if isinstance(entry, dict):
                shop.append(
                    NpcShopItem(
                        id=_int_or(entry.get("id")),
                        name=str(entry.get("name") or ""),
                        buy=_int_or(entry.get("buy")) if entry.get("buy") not in (None, "") else None,
                        sell=_int_or(entry.get("sell")) if entry.get("sell") not in (None, "") else None,
                        count=max(1, _int_or(entry.get("count"), 1)),
                    )
                )
    keywords = [
        NpcKeyword(keyword=str(entry.get("keyword") or ""), response=str(entry.get("response") or ""))
        for entry in data.get("keywords", [])
        if isinstance(entry, dict)
    ]
    return NpcData(
        name=str(data.get("name") or ""),
        health=_int_or(data.get("health"), 100),
        maxHealth=_int_or(data.get("maxHealth"), 100),
        walkInterval=_int_or(data.get("walkInterval"), 2000),
        walkRadius=_int_or(data.get("walkRadius"), 2),
        speed=_int_or(data.get("speed"), 100),
        floorChange=bool(data.get("floorChange")),
        outfit=NpcOutfit(
            lookType=_int_or(outfit.get("lookType"), 128),
            lookHead=max(0, _int_or(outfit.get("lookHead"))),
            lookBody=max(0, _int_or(outfit.get("lookBody"))),
            lookLegs=max(0, _int_or(outfit.get("lookLegs"))),
            lookFeet=max(0, _int_or(outfit.get("lookFeet"))),
            lookAddons=max(0, _int_or(outfit.get("lookAddons"))),
            lookMount=max(0, _int_or(outfit.get("lookMount"))),
        ),
        messages=NpcMessages(
            greet=str(messages.get("greet", base.messages.greet)),
            farewell=str(messages.get("farewell", base.messages.farewell)),
            walkaway=str(messages.get("walkaway", base.messages.walkaway)),
            sell=str(messages.get("sell", base.messages.sell)),
        ),
        shop=shop,
        keywords=keywords,
    )


def npc_to_dict(npc: NpcData) -> dict:
    return {
        "name": npc.name,
        "health": npc.health,
        "maxHealth": npc.maxHealth,
        "walkInterval": npc.walkInterval,
        "walkRadius": npc.walkRadius,
        "speed": npc.speed,
        "floorChange": npc.floorChange,
        "outfit": asdict(npc.outfit),
        "messages": asdict(npc.messages),
        "shop": {"items": [asdict(item) for item in npc.shop]},
        "keywords": [asdict(keyword) for keyword in npc.keywords],
    }


def npc_to_json(npc: NpcData) -> str:
    return json.dumps(npc_to_dict(npc), indent=2, ensure_ascii=False)


def npc_from_json(text: str) -> NpcData:
    return npc_from_dict(json.loads(text))


def _sanitize_name(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]", "_", name or "unnamed_npc").lower()


def npc_lua_filename(name: str) -> str:
    return f"{_sanitize_name(name)}.lua"


def _escape_lua(value: object = "") -> str:
    return str(value).replace("\\", "\\\\").replace('"', '\\"')


def generate_npc_lua(npc: NpcData) -> str:
    """Canary NPC script, verbatim port of luaGenerator.js generateNpcLua."""
    outfit = npc.outfit
    messages = npc.messages
    parts: list[str] = []
    parts.append(f'local npcName = "{_escape_lua(npc.name)}"\n\n')
    parts.append("local npcType = Game.createNpcType(npcName)\n")
    parts.append("local npcConfig = {}\n\n")
    parts.append("npcConfig.name = npcName\n")
    parts.append("npcConfig.description = npcName\n\n")
    parts.append(f"npcConfig.health = {int(npc.health)}\n")
    parts.append(f"npcConfig.maxHealth = {int(npc.maxHealth)}\n")
    parts.append(f"npcConfig.walkInterval = {int(npc.walkInterval)}\n")
    parts.append(f"npcConfig.walkRadius = {int(npc.walkRadius)}\n")
    if npc.speed:
        parts.append(f"npcConfig.speed = {int(npc.speed)}\n")
    parts.append("\n")
    parts.append("npcConfig.outfit = {\n")
    parts.append(f"\tlookType = {int(outfit.lookType)},\n")
    parts.append(f"\tlookHead = {int(outfit.lookHead)},\n")
    parts.append(f"\tlookBody = {int(outfit.lookBody)},\n")
    parts.append(f"\tlookLegs = {int(outfit.lookLegs)},\n")
    parts.append(f"\tlookFeet = {int(outfit.lookFeet)},\n")
    parts.append(f"\tlookAddons = {int(outfit.lookAddons)},\n")
    if outfit.lookMount and outfit.lookMount > 0:
        parts.append(f"\tlookMount = {int(outfit.lookMount)},\n")
    parts.append("}\n\n")
    parts.append("npcConfig.flags = {\n")
    parts.append(f"\tfloorchange = {'true' if npc.floorChange else 'false'},\n")
    parts.append("}\n\n")

    has_shop = len(npc.shop) > 0
    if has_shop:
        parts.append("-- Npc shop\n")
        parts.append("npcConfig.shop = {\n")
        lines = []
        for item in npc.shop:
            entry = f'\t{{ itemName = "{_escape_lua(item.name)}", clientId = {int(item.id)}'
            if item.buy not in (None, ""):
                entry += f", buy = {int(item.buy)}"
            if item.sell not in (None, ""):
                entry += f", sell = {int(item.sell)}"
            if item.count and int(item.count) > 1:
                entry += f", count = {int(item.count)}"
            entry += " }"
            lines.append(entry)
        parts.append(",\n".join(lines) + "\n")
        parts.append("}\n\n")

    parts.append("-- Create keywordHandler and npcHandler\n")
    parts.append("local keywordHandler = KeywordHandler:new()\n")
    parts.append("local npcHandler = NpcHandler:new(keywordHandler)\n\n")
    parts.append("-- onThink\n")
    parts.append("npcType.onThink = function(npc, interval)\n\tnpcHandler:onThink(npc, interval)\nend\n\n")
    parts.append("-- onAppear\n")
    parts.append("npcType.onAppear = function(npc, creature)\n\tnpcHandler:onAppear(npc, creature)\nend\n\n")
    parts.append("-- onDisappear\n")
    parts.append("npcType.onDisappear = function(npc, creature)\n\tnpcHandler:onDisappear(npc, creature)\nend\n\n")
    parts.append("-- onMove\n")
    parts.append(
        "npcType.onMove = function(npc, creature, fromPosition, toPosition)\n"
        "\tnpcHandler:onMove(npc, creature, fromPosition, toPosition)\nend\n\n"
    )
    parts.append("-- onSay\n")
    parts.append(
        "npcType.onSay = function(npc, creature, type, message)\n"
        "\tnpcHandler:onSay(npc, creature, type, message)\nend\n\n"
    )
    parts.append("-- onPlayerCloseChannel\n")
    parts.append("npcType.onCloseChannel = function(npc, player)\n\tnpcHandler:onCloseChannel(npc, player)\nend\n\n")

    if has_shop:
        parts.append("-- On buy npc shop message\n")
        parts.append(
            "npcType.onBuyItem = function(npc, player, itemId, subType, amount, ignore, inBackpacks, totalCost)\n"
            "\tnpc:sellItem(player, itemId, amount, subType, 0, ignore, inBackpacks)\nend\n\n"
        )
        parts.append("-- On sell npc shop message\n")
        parts.append(
            "npcType.onSellItem = function(npc, player, itemId, subtype, amount, ignore, name, totalCost)\n"
            f"\tplayer:sendTextMessage(MESSAGE_TRADE, string.format(\"{_escape_lua(messages.sell)}\", amount, name, totalCost))\nend\n\n"
        )
        parts.append("-- On check npc shop message (look item)\n")
        parts.append("npcType.onCheckItem = function(npc, player, clientId, subType) end\n\n")

    has_keywords = len(npc.keywords) > 0
    if has_keywords:
        parts.append("-- Custom keywords\n")
        for index, keyword in enumerate(npc.keywords, start=1):
            parts.append(
                f'local node{index} = keywordHandler:addKeyword({{ "{_escape_lua(keyword.keyword)}" }}, StdModule.say, {{\n'
            )
            parts.append("\tnpcHandler = npcHandler,\n")
            parts.append("\tonlyFocus = true,\n")
            parts.append(f'\ttext = "{_escape_lua(keyword.response)}",\n')
            parts.append("})\n\n")

    parts.append('-- Function called by the callback "npcHandler:setCallback(CALLBACK_GREET, greetCallback)"\n')
    parts.append("local function greetCallback(npc, player)\n")
    parts.append(f'\tnpcHandler:setMessage(MESSAGE_GREET, "{_escape_lua(messages.greet)}")\n')
    parts.append("\treturn true\n")
    parts.append("end\n\n")

    if has_keywords:
        parts.append("-- On creature say callback\n")
        parts.append("local function creatureSayCallback(npc, player, type, msg)\n")
        parts.append("\tlocal playerId = player:getId()\n")
        parts.append("\tif not npcHandler:checkInteraction(npc, player) then\n\t\treturn false\n\tend\n\n")
        for index, keyword in enumerate(npc.keywords):
            cond = "if" if index == 0 else "elseif"
            parts.append(f'\t{cond} MsgContains(msg, "{_escape_lua(keyword.keyword)}") then\n')
            parts.append(f'\t\tnpcHandler:say("{_escape_lua(keyword.response)}", npc, player)\n')
        parts.append("\tend\n")
        parts.append("\treturn true\n")
        parts.append("end\n\n")

    parts.append("-- Set callbacks\n")
    parts.append("npcHandler:setCallback(CALLBACK_GREET, greetCallback)\n")
    if has_keywords:
        parts.append("npcHandler:setCallback(CALLBACK_MESSAGE_DEFAULT, creatureSayCallback)\n")
    parts.append("\n")
    parts.append("-- Messages\n")
    parts.append(f'npcHandler:setMessage(MESSAGE_FAREWELL, "{_escape_lua(messages.farewell)}")\n')
    parts.append(f'npcHandler:setMessage(MESSAGE_WALKAWAY, "{_escape_lua(messages.walkaway)}")\n\n')
    parts.append("npcHandler:addModule(FocusModule:new(), npcConfig.name, true, true, true)\n\n")
    parts.append("-- Register npc\n")
    parts.append("npcType:register(npcConfig)\n")
    return "".join(parts)


def _load_json_list(filename: str) -> list[dict]:
    path = _resource_dir() / filename
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [entry for entry in data if isinstance(entry, dict)]


def load_outfit_colors() -> list[dict]:
    """132 outfit colors {id, r, g, b, hex}, sorted by id."""
    colors = [
        {"id": _int_or(entry.get("id")), "hex": str(entry.get("hex") or "#ffffff")}
        for entry in _load_json_list("colors.json")
    ]
    return sorted(colors, key=lambda entry: entry["id"])


def _dat_outfit_ids() -> set[int] | None:
    """lookTypes with real client art (category 2), or None without assets."""
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
        from workspace_core.rendering.appearance_provider import AppearanceProvider

        path = resolve_appearances_file(resolve_asset_root())
        if path is None:
            return None
        return {appearance.appearance_id for appearance in AppearanceProvider(path).all(2)}
    except Exception:
        return None


def load_outfits() -> list[dict]:
    """{lookType, name, gender} filtered to lookTypes present in the .dat."""
    entries = [
        {
            "lookType": _int_or(entry.get("lookType")),
            "name": str(entry.get("name") or ""),
            "gender": str(entry.get("gender") or ""),
        }
        for entry in _load_json_list("outfits.json")
        if _int_or(entry.get("lookType")) > 0
    ]
    valid = _dat_outfit_ids()
    if valid is not None:
        entries = [entry for entry in entries if entry["lookType"] in valid]
    return sorted(entries, key=lambda entry: (entry["name"].casefold(), entry["lookType"]))


def load_mounts() -> list[dict]:
    """{clientId, name} filtered to lookTypes present in the .dat."""
    entries = [
        {"clientId": _int_or(entry.get("clientId")), "name": str(entry.get("name") or "")}
        for entry in _load_json_list("mounts.json")
        if _int_or(entry.get("clientId")) > 0
    ]
    valid = _dat_outfit_ids()
    if valid is not None:
        entries = [entry for entry in entries if entry["clientId"] in valid]
    return sorted(entries, key=lambda entry: entry["name"].casefold())


def load_shop_items() -> list[dict]:
    """{id, name} shop picker catalog (Npc-Maker items.json)."""
    entries = [
        {"id": _int_or(entry.get("id")), "name": str(entry.get("name") or "")}
        for entry in _load_json_list("shop_items.json")
    ]
    return sorted(entries, key=lambda entry: (entry["name"].casefold(), entry["id"]))
