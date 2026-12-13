from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

from workspace_core.xml_guard import read_xml_guarded

# Server/shared-pack policy shared with creature_catalog_loader.
MAX_CATALOG_FILE_BYTES = 16 * 1024 * 1024


@dataclass(frozen=True)
class CreatureLook:
    """Resolved RME outfit for one placed creature/npc.

    Field names follow RME's Outfit (monster look): look_type 0 means "no
    outfit" and look_item takes precedence, exactly like BlitCreature in
    map_drawer.cpp (lookItem branch first, lookType 0 skips rendering).
    Direction uses Tibia order NORTH=0 EAST=1 SOUTH=2 WEST=3; RME brushes
    place creatures facing SOUTH.
    """

    look_type: int = 0
    look_item: int = 0
    direction: int = 2
    addon: int = 0
    head: int = 0
    body: int = 0
    legs: int = 0
    feet: int = 0


# OTServ/Crystal single-file registry attributes, verbatim from
# resources/creatures/monsters.xml + npcs.xml (<monsters>/<npcs> roots with
# look data inline on each entry — no per-file <look> child).
_REGISTRY_LOOK_ATTRS = (
    "looktype",
    "lookitem",
    "lookaddon",
    "lookhead",
    "lookbody",
    "looklegs",
    "lookfeet",
)

_REGISTRY_ROOT_TAGS = {"monsters": "monster", "npcs": "npc"}


def _bundled_creature_root() -> Path | None:
    """Workspace-bundled resources/creatures (official looktype registry)."""
    root = Path(__file__).resolve().parents[2] / "resources" / "creatures"
    return root if root.is_dir() else None


# OT XML look attributes, verbatim from MonsterType::loadFromOTXML
# (remeres-map-editor/source/monsters.cpp): type | item/lookex/typeex |
# mount | addon | head | body | legs | feet.
_XML_LOOK_ATTRS = (
    "type",
    "item",
    "lookex",
    "typeex",
    "mount",
    "addon",
    "head",
    "body",
    "legs",
    "feet",
)

# Canary Lua outfit block fields, verbatim from LuaParser::parseOutfit
# (remeres-map-editor/source/lua_parser.h): .outfit / :outfit( { ... } with
# lookType[/lookTypeEx] as the required base look.
_LUA_OUTFIT_FIELDS = (
    "lookType",
    "lookTypeEx",
    "lookHead",
    "lookBody",
    "lookLegs",
    "lookFeet",
    "lookAddons",
    "lookMount",
)


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError, AttributeError):
        return default


def _creature_field(creature: Any, *names: str) -> Any:
    if isinstance(creature, dict):
        for name in names:
            if creature.get(name) is not None:
                return creature.get(name)
        return None
    for name in names:
        value = getattr(creature, name, None)
        if value is not None:
            return value
    return None


def look_from_record(creature: Any) -> CreatureLook | None:
    """Build a look from explicit fields on the creature record.

    Accepts both the Workspace brush shape (name/kind/coords) extended with
    look keys and plain look dicts. Returns None when the record carries no
    look information at all (catalog lookup is the caller's next step).
    """
    if creature is None:
        return None
    raw_type = _creature_field(creature, "looktype", "look_type", "lookType")
    raw_item = _creature_field(creature, "lookitem", "look_item", "lookItem", "lookex", "typeex")
    if raw_type is None and raw_item is None:
        return None
    return CreatureLook(
        look_type=max(0, _int(raw_type)),
        look_item=max(0, _int(raw_item)),
        direction=_int(_creature_field(creature, "direction", "dir", "face"), 2) % 4,
        addon=max(0, _int(_creature_field(creature, "addons", "addon", "lookAddon"))),
        head=max(0, _int(_creature_field(creature, "head", "lookHead"))),
        body=max(0, _int(_creature_field(creature, "body", "lookBody"))),
        legs=max(0, _int(_creature_field(creature, "legs", "lookLegs"))),
        feet=max(0, _int(_creature_field(creature, "feet", "lookFeet"))),
    )


# Session imports (File > Import Monsters/NPCs, RME importXMLFromOT parity):
# name-keyed looks parsed from user-picked files. They live only in
# memory for this session and WIN over file roots, exactly like RME's
# in-memory monster_map/npcMap overwrite (`*current = *monsterType`).
_SESSION_LOOKS: dict[tuple[str, str], CreatureLook] = {}
_SESSION_GENERATION = 0


def register_session_look(kind: str, name: str, look: CreatureLook) -> bool:
    """Register one imported declaration for this session (RME parity).

    Requires a non-empty name and a concrete base look (look_type or
    look_item > 0); anything else is rejected like RME rejects invalid
    OT data files. Returns True when stored.
    """
    normalized_kind = "npc" if str(kind).strip().casefold() == "npc" else "monster"
    clean_name = str(name or "").strip()
    if not clean_name:
        return False
    if int(getattr(look, "look_type", 0) or 0) <= 0 and int(getattr(look, "look_item", 0) or 0) <= 0:
        return False
    _SESSION_LOOKS[(normalized_kind, clean_name.casefold())] = look
    global _SESSION_GENERATION
    _SESSION_GENERATION += 1
    return True


def session_looks() -> dict[tuple[str, str], CreatureLook]:
    return dict(_SESSION_LOOKS)


def clear_session_looks() -> None:
    global _SESSION_GENERATION
    _SESSION_LOOKS.clear()
    _SESSION_GENERATION += 1


def import_creature_file(path: str | Path, kind_hint: str) -> tuple[list[tuple[str, str, CreatureLook]], list[str]]:
    """Parse one user-picked creature file (RME importXMLFromOT parity).

    Accepts OT XML single declarations (<monster name>+<look> /
    <npc> named by file stem, same contract as the catalog loader),
    single-file <monsters>/<npcs> registries with inline looks, and
    Canary Lua types (Game.createMonsterType/Game.createNpcType with an
    outfit block). Returns ((name, kind, look)...) accepted plus warning
    strings for skipped entries — never raises on user content.
    """
    accepted: list[tuple[str, str, CreatureLook]] = []
    warnings: list[str] = []
    try:
        candidate = Path(path).expanduser()
    except (TypeError, ValueError):
        return accepted, [f"Unreadable path: {path}"]
    label = candidate.name or str(path)
    if candidate.suffix.casefold() == ".lua":
        _import_lua_file(candidate, label, kind_hint, accepted, warnings)
    elif candidate.suffix.casefold() == ".xml":
        _import_xml_file(candidate, label, kind_hint, accepted, warnings)
    else:
        warnings.append(f"{label}: expected .xml or .lua")
    return accepted, warnings


def _import_probe() -> "CreatureLookResolver":
    """Throwaway resolver that only parses the given file, never the disk."""
    return CreatureLookResolver(monster_roots=(), npc_roots=())


def _import_lua_file(candidate: Path, label: str, kind_hint: str,
                     accepted: list, warnings: list) -> None:
    try:
        content = candidate.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        warnings.append(f"{label}: unreadable ({exc})")
        return
    probe = _import_probe()
    # The create call declares its own kind; the dialog hint only picks
    # which files the user was offered, never the parse contract.
    for kind in ("monster", "npc"):
        name = probe._lua_name(candidate, kind)
        if not name:
            continue
        look = probe._look_from_lua(candidate, kind, name)
        if look is None:
            warnings.extend(probe.diagnostics())
            return
        accepted.append((name, kind, look))
        return
    warnings.append(f"{label}: no Game.createMonsterType/Game.createNpcType with outfit block")


def _import_xml_file(candidate: Path, label: str, kind_hint: str,
                     accepted: list, warnings: list) -> None:
    try:
        node = read_xml_guarded(candidate, max_bytes=MAX_CATALOG_FILE_BYTES, what="creature import")
    except (OSError, ET.ParseError) as exc:
        warnings.append(f"{label}: invalid XML ({exc})")
        return
    tag = node.tag.casefold()
    if tag in ("monsters", "npcs"):
        registry: dict[tuple[str, str], CreatureLook] = {}
        CreatureLookResolver._index_registry_file(candidate, registry)
        if not registry:
            warnings.append(f"{label}: registry without usable looks")
            return
        entry_tag = _REGISTRY_ROOT_TAGS[node.tag.casefold()]
        display: dict[str, str] = {}
        for entry in node:
            if entry.tag.casefold() != entry_tag:
                continue
            raw_name = (entry.get("name") or "").strip()
            if raw_name:
                display.setdefault(raw_name.casefold(), raw_name)
        for (kind, name_key), look in sorted(registry.items()):
            accepted.append((display.get(name_key, name_key), kind, look))
        return
    probe = _import_probe()
    # The root tag declares its own kind; the dialog hint only picks which
    # files the user was offered, never the parse contract.
    for kind in ("monster", "npc"):
        if tag != kind:
            continue
        name = probe._xml_name(candidate, kind)
        if not name:
            warnings.append(f"{label}: <{kind}> without a name")
            return
        look = probe._look_from_xml(candidate, kind, name)
        if look is None:
            warnings.extend(probe.diagnostics())
            return
        accepted.append((name, kind, look))
        return
    warnings.append(f"{label}: not a <monster>, <npc>, <monsters> or <npcs> declaration")


class CreatureLookResolver:
    """Resolve creature names to RME outfits through catalog files.

    Uses the same roots as CreatureCatalogLoader (RME_MONSTER_ROOT /
    RME_NPC_ROOT / RME_SERVER_ROOT with data-global|data/monster|npc) and the
    same per-format contracts: OT XML <monster name>+<look .../> (monsters.cpp)
    and Canary Lua Game.createMonsterType/Game.createNpcType (+ internal
    names) with .outfit/:outfit() blocks (lua_parser.h). Results are cached;
    unknown names yield None plus one diagnostic each (RME renders those as
    missing markers instead of inventing a sprite).
    """

    def __init__(
        self,
        monster_roots: tuple[Path, ...] | None = None,
        npc_roots: tuple[Path, ...] | None = None,
    ) -> None:
        if monster_roots is None or npc_roots is None:
            env_monsters, env_npcs = self._roots_from_environment()
            monster_roots = env_monsters if monster_roots is None else monster_roots
            npc_roots = env_npcs if npc_roots is None else npc_roots
        bundled = _bundled_creature_root()
        if bundled is not None:
            # Bundled official registry is the fallback: server/env data
            # wins by lookup order (file index is consulted first).
            monster_roots = tuple(monster_roots) + (bundled,)
            npc_roots = tuple(npc_roots) + (bundled,)
        self._roots = {"monster": tuple(monster_roots), "npc": tuple(npc_roots)}
        self._index: dict[tuple[str, str], Path] | None = None
        self._registry: dict[tuple[str, str], CreatureLook] | None = None
        self._look_cache: dict[tuple[str, str], CreatureLook | None] = {}
        self._diagnostics: list[str] = []
        self._reported: set[tuple[str, str]] = set()
        self._session_generation = _SESSION_GENERATION

    @staticmethod
    def _roots_from_environment() -> tuple[tuple[Path, ...], tuple[Path, ...]]:
        def paths(name: str) -> tuple[Path, ...]:
            return tuple(
                Path(part).expanduser()
                for part in os.environ.get(name, "").split(os.pathsep)
                if part.strip()
            )

        monsters = paths("RME_MONSTER_ROOT")
        npcs = paths("RME_NPC_ROOT")
        server = os.environ.get("RME_SERVER_ROOT", "").strip()
        if server:
            root = Path(server).expanduser()
            monsters += (root / "data-global" / "monster", root / "data" / "monster")
            npcs += (root / "data-global" / "npc", root / "data" / "npc")
        return monsters, npcs

    def resolve(self, creature: Any) -> CreatureLook | None:
        direct = look_from_record(creature)
        if direct is not None:
            return direct
        # Session imports invalidate cached misses/hits (new generation).
        if self._session_generation != _SESSION_GENERATION:
            self._session_generation = _SESSION_GENERATION
            self._look_cache.clear()
        name = _creature_field(creature, "name")
        if name is None or not str(name).strip():
            return None
        raw_kind = str(_creature_field(creature, "kind") or "monster").strip().casefold()
        kind = "npc" if raw_kind == "npc" else "monster"
        # OTBM/spawn XML names are user/server data.  Match upstream RME's
        # case-insensitive database lookup, but tolerate insignificant
        # whitespace introduced by XML writers or hand-edited sidecars.
        normalized_name = str(name).strip()
        key = (kind, normalized_name.casefold())
        if key not in self._look_cache:
            self._look_cache[key] = self._look_from_catalog(kind, normalized_name)
        return self._look_cache[key]

    def refresh_from_environment(self) -> None:
        """Re-read catalog roots after a Preferences Apply.

        RME's Apply re-saves the monster/npc directories and reloads assets
        (PreferencesWindow::Apply); renderers must pick the new roots without
        an app restart. Index and look caches are dropped because file paths
        may have changed; diagnostics restart so stale messages disappear.
        """
        monsters, npcs = self._roots_from_environment()
        self._roots = {"monster": monsters, "npc": npcs}
        bundled = _bundled_creature_root()
        if bundled is not None:
            self._roots["monster"] += (bundled,)
            self._roots["npc"] += (bundled,)
        self._index = None
        self._registry = None
        self._look_cache.clear()
        self._diagnostics.clear()
        self._reported.clear()
        self._session_generation = _SESSION_GENERATION

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics)

    def _report(self, key: tuple[str, str], message: str) -> None:
        if key not in self._reported:
            self._reported.add(key)
            self._diagnostics.append(message)

    def _look_from_catalog(self, kind: str, name: str) -> CreatureLook | None:
        # Session imports (File > Import Monsters/NPCs) win over file
        # roots, mirroring RME's in-memory monster_map/npcMap overwrite.
        session = _SESSION_LOOKS.get((kind, name.casefold()))
        if session is not None:
            return session
        index = self._build_index()
        path = index.get((kind, name.casefold()))
        if path is not None:
            try:
                if path.suffix.casefold() == ".lua":
                    return self._look_from_lua(path, kind, name)
                if not self._is_registry_file(path):
                    return self._look_from_xml(path, kind, name)
                # Registry files hold every look inline; fall through to the
                # registry map below instead of the per-file <look> parser.
            except OSError as exc:
                self._report((kind, name.casefold()), f"creature look unreadable for '{name}': {exc}")
                return None
        registry = self._build_registry()
        look = registry.get((kind, name.casefold()))
        if look is None:
            self._report((kind, name.casefold()), f"creature look unavailable for '{name}': no {kind} declaration found")
        return look

    @staticmethod
    def _is_registry_file(path: Path) -> bool:
        try:
            with path.open("rb") as handle:
                head = handle.read(512).lower()
            return b"<monsters" in head or b"<npcs" in head
        except OSError:
            return False

    def _build_registry(self) -> dict[tuple[str, str], CreatureLook]:
        """Parse single-file <monsters>/<npcs> registries (Crystal format).

        Entries carry the look inline as attributes; empty looks (no
        looktype and no lookitem) are skipped silently at parse time.
        """
        if self._registry is not None:
            return self._registry
        registry: dict[tuple[str, str], CreatureLook] = {}
        seen_files: set[Path] = set()
        for kind in ("monster", "npc"):
            for root in self._roots[kind]:
                try:
                    resolved = root.resolve()
                except OSError:
                    continue
                if not resolved.is_dir():
                    continue
                for path in sorted(resolved.rglob("*.xml")):
                    try:
                        canonical = path.resolve()
                    except OSError:
                        continue
                    if canonical in seen_files:
                        continue
                    seen_files.add(canonical)
                    self._index_registry_file(canonical, registry)
        self._registry = registry
        return registry

    @staticmethod
    def _index_registry_file(path: Path, registry: dict[tuple[str, str], CreatureLook]) -> None:
        try:
            root = read_xml_guarded(
                path, max_bytes=MAX_CATALOG_FILE_BYTES, what="creature registry"
            )
        except (OSError, ET.ParseError):
            return
        entry_tag = _REGISTRY_ROOT_TAGS.get(root.tag.casefold())
        if entry_tag is None:
            return
        kind = "npc" if entry_tag == "npc" else "monster"
        for entry in root:
            if entry.tag.casefold() != entry_tag:
                continue
            name = (entry.get("name") or "").strip()
            if not name:
                continue
            attrs = {key.casefold(): entry.get(key) for key in _REGISTRY_LOOK_ATTRS if entry.get(key) is not None}
            look = CreatureLook(
                look_type=max(0, _int(attrs.get("looktype"))),
                look_item=max(0, _int(attrs.get("lookitem"))),
                direction=2,
                addon=max(0, _int(attrs.get("lookaddon"))),
                head=max(0, _int(attrs.get("lookhead"))),
                body=max(0, _int(attrs.get("lookbody"))),
                legs=max(0, _int(attrs.get("looklegs"))),
                feet=max(0, _int(attrs.get("lookfeet"))),
            )
            if look.look_type <= 0 and look.look_item <= 0:
                continue
            registry.setdefault((kind, name.casefold()), look)

    def _build_index(self) -> dict[tuple[str, str], Path]:
        if self._index is not None:
            return self._index
        index: dict[tuple[str, str], Path] = {}
        for kind in ("monster", "npc"):
            for root in self._roots[kind]:
                try:
                    resolved = root.resolve()
                except OSError:
                    continue
                if not resolved.is_dir():
                    continue
                for path in sorted(resolved.rglob("*.lua")):
                    name = self._lua_name(path, kind)
                    if name:
                        index.setdefault((kind, name.casefold()), path)
                for path in sorted(resolved.rglob("*.xml")):
                    name = self._xml_name(path, kind)
                    if name:
                        index.setdefault((kind, name.casefold()), path)
        self._index = index
        return index

    @staticmethod
    def _lua_name(path: Path, kind: str) -> str:
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        create = "Game.createMonsterType" if kind == "monster" else "Game.createNpcType"
        local = "internalMonsterName" if kind == "monster" else "internalNpcName"
        return _parse_create_call(content, create) or _parse_local_string(content, local)

    @staticmethod
    def _xml_name(path: Path, kind: str) -> str:
        try:
            node = read_xml_guarded(
                path, max_bytes=MAX_CATALOG_FILE_BYTES, what=f"{kind} declaration"
            )
        except (OSError, ET.ParseError):
            return ""
        if node.tag.casefold() != kind:
            return ""
        if kind == "npc":
            # RME's XML NPC loader keys on the file name; monster XML uses the
            # declaration's name attribute (same contract as the local catalog).
            return path.stem.strip()
        return (node.get("name") or "").strip()

    def _look_from_xml(self, path: Path, kind: str, name: str) -> CreatureLook | None:
        try:
            node = read_xml_guarded(
                path, max_bytes=MAX_CATALOG_FILE_BYTES, what=f"{kind} declaration"
            )
        except ET.ParseError as exc:
            self._report((kind, name.casefold()), f"creature look unreadable for '{name}': {exc}")
            return None
        look_node = next((child for child in node if child.tag.casefold() == "look"), None)
        if look_node is None:
            self._report((kind, name.casefold()), f"creature look unavailable for '{name}': no <look> in {path.name}")
            return None
        attrs = {key.casefold(): look_node.get(key) for key in _XML_LOOK_ATTRS if look_node.get(key) is not None}
        get = lambda *keys: next((attrs[key] for key in keys if key in attrs), None)  # noqa: E731
        look = CreatureLook(
            look_type=max(0, _int(get("type"))),
            look_item=max(0, _int(get("item", "lookex", "typeex"))),
            addon=max(0, _int(get("addon"))),
            head=max(0, _int(get("head"))),
            body=max(0, _int(get("body"))),
            legs=max(0, _int(get("legs"))),
            feet=max(0, _int(get("feet"))),
        )
        if look.look_type <= 0 and look.look_item <= 0:
            self._report((kind, name.casefold()), f"creature look unavailable for '{name}': empty <look> in {path.name}")
            return None
        return look

    def _look_from_lua(self, path: Path, kind: str, name: str) -> CreatureLook | None:
        try:
            content = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            self._report((kind, name.casefold()), f"creature look unreadable for '{name}': {exc}")
            return None
        block = _outfit_block(content)
        if block is None:
            self._report((kind, name.casefold()), f"creature look unavailable for '{name}': no outfit block in {path.name}")
            return None
        look = CreatureLook(
            look_type=max(0, _lua_field(block, "lookType")),
            look_item=max(0, _lua_field(block, "lookTypeEx")),
            addon=max(0, _lua_field(block, "lookAddons")),
            head=max(0, _lua_field(block, "lookHead")),
            body=max(0, _lua_field(block, "lookBody")),
            legs=max(0, _lua_field(block, "lookLegs")),
            feet=max(0, _lua_field(block, "lookFeet")),
        )
        if look.look_type <= 0 and look.look_item <= 0:
            self._report((kind, name.casefold()), f"creature look unavailable for '{name}': no base look in {path.name}")
            return None
        return look


def _parse_create_call(content: str, function_name: str) -> str:
    position = content.find(function_name)
    if position < 0:
        return ""
    position += len(function_name)
    while position < len(content) and content[position] in " \t":
        position += 1
    if position >= len(content) or content[position] != "(":
        return ""
    position += 1
    while position < len(content) and content[position] in " \t\n\r":
        position += 1
    if position >= len(content) or content[position] != '"':
        return ""
    end = content.find('"', position + 1)
    return "" if end < 0 else content[position + 1 : end]


def _parse_local_string(content: str, variable_name: str) -> str:
    pattern = f"local {variable_name}"
    position = content.find(pattern)
    if position < 0:
        return ""
    position += len(pattern)
    while position < len(content) and content[position] in " \t":
        position += 1
    if position >= len(content) or content[position] != "=":
        return ""
    position += 1
    while position < len(content) and content[position] in " \t":
        position += 1
    if position >= len(content) or content[position] != '"':
        return ""
    end = content.find('"', position + 1)
    return "" if end < 0 else content[position + 1 : end]


def _outfit_block(content: str) -> str | None:
    position = content.find(".outfit")
    if position < 0:
        position = content.find(":outfit(")
    if position < 0:
        return None
    start = content.find("{", position)
    if start < 0:
        return None
    depth = 1
    cursor = start + 1
    while cursor < len(content) and depth > 0:
        if content[cursor] == "{":
            depth += 1
        elif content[cursor] == "}":
            depth -= 1
        cursor += 1
    if depth != 0:
        return None
    return content[start:cursor]


def _lua_field(block: str, key: str) -> int:
    cursor = 0
    while cursor < len(block):
        position = block.find(key, cursor)
        if position < 0:
            return 0
        after = position + len(key)
        if after < len(block) and (block[after].isalnum() or block[after] == "_"):
            cursor = after
            continue
        cursor = after
        while cursor < len(block) and block[cursor] in " \t":
            cursor += 1
        if cursor >= len(block) or block[cursor] != "=":
            continue
        cursor += 1
        while cursor < len(block) and block[cursor] in " \t":
            cursor += 1
        value = 0
        found = False
        while cursor < len(block) and block[cursor].isdigit():
            value = value * 10 + int(block[cursor])
            found = True
            cursor += 1
        if found:
            return value
    return 0
