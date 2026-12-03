from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
from typing import Iterable
import xml.etree.ElementTree as ET

from workspace_core.xml_guard import read_xml_guarded

# Server/shared-pack policy: creature declarations travel with shared
# server data, so every file parses under the XML guard.
MAX_CATALOG_FILE_BYTES = 16 * 1024 * 1024
MAX_SPAWN_SIDECAR_BYTES = 8 * 1024 * 1024


# Session imports (File > Import Monsters/NPCs, RME importXMLFromOT parity):
# entries parsed from user-picked files. They live only in memory for
# this session and WIN over file roots, like RME's in-memory overwrite.
_SESSION_ENTRIES: list["CreatureCatalogEntry"] = []


def register_session_entry(entry: "CreatureCatalogEntry") -> bool:
    """Register one imported declaration for this session (RME parity).

    Re-importing the same name replaces the previous declaration, like
    RME's `*current = *monsterType` overwrite.
    """
    name = str(getattr(entry, "name", "") or "").strip()
    kind = str(getattr(entry, "kind", "") or "").strip().casefold()
    if not name or kind not in {"monster", "npc"}:
        return False
    key = (kind, name.casefold())
    for index, existing in enumerate(_SESSION_ENTRIES):
        existing_key = (
            str(getattr(existing, "kind", "") or "").strip().casefold(),
            str(getattr(existing, "name", "") or "").strip().casefold(),
        )
        if existing_key == key:
            _SESSION_ENTRIES[index] = entry
            return True
    _SESSION_ENTRIES.append(entry)
    return True


def session_entries() -> tuple["CreatureCatalogEntry", ...]:
    return tuple(_SESSION_ENTRIES)


def clear_session_entries() -> None:
    _SESSION_ENTRIES.clear()


_CREATE_CALL = {
    "monster": "Game.createMonsterType",
    "npc": "Game.createNpcType",
}
_LOCAL_NAME = {
    "monster": "internalMonsterName",
    "npc": "internalNpcName",
}
_OUTFIT_MARKERS = (".outfit", ":outfit(")
_BASE_LOOK_FIELDS = re.compile(r"\b(?:lookType|lookTypeEx)\s*=\s*\d+")


@dataclass(frozen=True)
class CreatureCatalogEntry:
    name: str
    kind: str
    source_path: str
    source_kind: str
    resolved: bool
    group: str = ""


@dataclass(frozen=True)
class CreatureCatalogSnapshot:
    monsters: tuple[CreatureCatalogEntry, ...]
    npcs: tuple[CreatureCatalogEntry, ...]
    diagnostics: tuple[str, ...]

    def entries(self, kind: str) -> tuple[CreatureCatalogEntry, ...]:
        return self.npcs if kind == "npc" else self.monsters


def _bundled_creature_root() -> Path | None:
    """Workspace-bundled resources/creatures (official looktype registry)."""
    root = Path(__file__).resolve().parents[2] / "resources" / "creatures"
    return root if root.is_dir() else None


class CreatureCatalogLoader:
    """Load the same authoritative Lua/XML creature declarations consumed by RME."""

    def __init__(
        self,
        monster_roots: Iterable[str | Path] = (),
        npc_roots: Iterable[str | Path] = (),
    ) -> None:
        explicit = {
            "monster": tuple(Path(value).expanduser() for value in monster_roots),
            "npc": tuple(Path(value).expanduser() for value in npc_roots),
        }
        # Bundled official registry is always the last fallback so palettes
        # are never empty and stock looks keep resolving: server/env data
        # wins by lookup order (explicit roots are consulted first, like
        # CreatureLookResolver). Deduped by resolved path.
        bundled = _bundled_creature_root()
        if bundled is not None:
            try:
                bundled_key = bundled.resolve()
            except OSError:
                bundled_key = None
            for kind in ("monster", "npc"):
                seen = set()
                for root in explicit[kind]:
                    try:
                        seen.add(root.resolve())
                    except OSError:
                        seen.add(root)
                if bundled_key not in seen:
                    explicit[kind] += (bundled,)
        self._explicit_roots = explicit
        self._cache: dict[tuple[str, tuple[str, ...]], tuple[CreatureCatalogEntry, ...]] = {}

    @classmethod
    def from_environment(cls) -> "CreatureCatalogLoader":
        server_root = os.environ.get("RME_SERVER_ROOT", "").strip()
        monster_roots = _environment_paths("RME_MONSTER_ROOT")
        npc_roots = _environment_paths("RME_NPC_ROOT")
        if server_root:
            root = Path(server_root).expanduser()
            monster_roots += (root / "data-global" / "monster", root / "data" / "monster")
            npc_roots += (root / "data-global" / "npc", root / "data" / "npc")
        return cls(monster_roots, npc_roots)

    def load(self, map_path: str | Path | None = None, *, refresh: bool = False) -> CreatureCatalogSnapshot:
        diagnostics: list[str] = []
        values = {
            kind: list(self._load_kind(kind, refresh=refresh, diagnostics=diagnostics))
            for kind in ("monster", "npc")
        }
        # Session imports (File > Import Monsters/NPCs) go first so the
        # resolved-wins dedup keeps them over same-named file entries —
        # RME's in-memory overwrite parity.
        session_counts = {"monster": 0, "npc": 0}
        for entry in _SESSION_ENTRIES:
            kind = str(getattr(entry, "kind", "") or "").strip().casefold()
            if kind in values:
                values[kind].insert(0, entry)
                session_counts[kind] += 1
        if session_counts["monster"] or session_counts["npc"]:
            diagnostics.append(
                f"Session imports active: {session_counts['monster']} monster(s), "
                f"{session_counts['npc']} npc(s)"
            )
        if map_path:
            self._merge_sidecar(values, Path(map_path), diagnostics)
        return CreatureCatalogSnapshot(
            monsters=_deduplicate(values["monster"]),
            npcs=_deduplicate(values["npc"]),
            diagnostics=tuple(diagnostics),
        )

    def _load_kind(
        self,
        kind: str,
        *,
        refresh: bool,
        diagnostics: list[str],
    ) -> tuple[CreatureCatalogEntry, ...]:
        roots = tuple(path.resolve() for path in self._explicit_roots[kind] if path.is_dir())
        key = (kind, tuple(str(path) for path in roots))
        if not refresh and key in self._cache:
            return self._cache[key]
        if not roots:
            diagnostics.append(
                f"No {kind} catalog configured; set RME_{kind.upper()}_ROOT or RME_SERVER_ROOT"
            )
            self._cache[key] = ()
            return ()

        entries: list[CreatureCatalogEntry] = []
        for root in roots:
            for path in sorted(root.rglob("*.lua")):
                entry = _parse_lua_type(path, root, kind)
                if entry is not None:
                    entries.append(entry)
            for path in sorted(root.rglob("*.xml")):
                entry = _parse_xml_type(path, root, kind)
                if entry is not None:
                    entries.append(entry)
                else:
                    # Single-file <monsters>/<npcs> registries (Crystal
                    # format, like the bundled official registry): one
                    # entry per child with inline look attributes.
                    entries.extend(_parse_registry_entries(path, root, kind))
        result = _deduplicate(entries)
        diagnostics.append(f"Loaded {len(result)} resolved {kind} types from {len(roots)} configured root(s)")
        self._cache[key] = result
        return result

    @staticmethod
    def _merge_sidecar(
        values: dict[str, list[CreatureCatalogEntry]],
        map_path: Path,
        diagnostics: list[str],
    ) -> None:
        for kind in ("monster", "npc"):
            sidecar = map_path.with_name(f"{map_path.stem}-{kind}.xml")
            if not sidecar.is_file():
                continue
            try:
                root = read_xml_guarded(
                    sidecar, max_bytes=MAX_SPAWN_SIDECAR_BYTES,
                    what=f"{kind} spawn sidecar",
                )
            except (OSError, ET.ParseError) as exc:
                diagnostics.append(f"Invalid {kind} spawn sidecar {sidecar.name}: {exc}")
                continue
            tag = "monster" if kind == "monster" else "npc"
            for node in root.iter(tag):
                name = (node.get("name") or "").strip()
                if name:
                    values[kind].append(
                        CreatureCatalogEntry(name, kind, str(sidecar), "map_spawn_sidecar", False)
                    )


def _environment_paths(name: str) -> tuple[Path, ...]:
    value = os.environ.get(name, "")
    return tuple(Path(part).expanduser() for part in value.split(os.pathsep) if part.strip())


def _parse_lua_type(path: Path, root: Path, kind: str) -> CreatureCatalogEntry | None:
    try:
        content = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    name = _parse_create_call(content, _CREATE_CALL[kind]) or _parse_local_string(
        content, _LOCAL_NAME[kind]
    )
    # RME rejects Lua declarations that do not expose a concrete base outfit.
    if not name or not any(marker in content for marker in _OUTFIT_MARKERS):
        return None
    if _BASE_LOOK_FIELDS.search(content) is None:
        return None
    relative = path.relative_to(root)
    group = relative.parts[0] if len(relative.parts) > 1 else ""
    return CreatureCatalogEntry(name, kind, str(path), "canary_lua_type", True, group)


def _parse_xml_type(path: Path, root: Path, kind: str) -> CreatureCatalogEntry | None:
    try:
        node = read_xml_guarded(
            path, max_bytes=MAX_CATALOG_FILE_BYTES, what=f"{kind} declaration"
        )
    except (OSError, ET.ParseError):
        return None
    if node.tag.lower() != kind:
        return None
    # RME's XML NPC loader uses wxFileName::GetName(); monster XML uses the
    # declaration's name attribute. Keep those two source contracts distinct.
    name = (path.stem if kind == "npc" else (node.get("name") or "")).strip()
    look = next((child for child in node if child.tag.lower() == "look"), None)
    if not name or look is None or not any(look.get(key) for key in ("type", "item", "lookex", "typeex")):
        return None
    relative = path.relative_to(root)
    group = relative.parts[0] if len(relative.parts) > 1 else ""
    return CreatureCatalogEntry(name, kind, str(path), "opentibia_xml_type", True, group)


def _parse_registry_entries(
    path: Path, root: Path, kind: str
) -> list[CreatureCatalogEntry]:
    """Entries from a single-file <monsters>/<npcs> registry, if applicable.

    Returns [] for any other XML shape (per-file monster/npc declarations
    are handled by _parse_xml_type). Names come from the entry attributes;
    resolved mirrors whether a concrete look rides along.
    """
    try:
        node = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        return []
    entry_tag = {"monsters": "monster", "npcs": "npc"}.get(node.tag.lower())
    if entry_tag is None:
        return []
    entry_kind = "npc" if entry_tag == "npc" else "monster"
    if entry_kind != kind:
        return []
    try:
        relative = path.relative_to(root)
        group = relative.parts[0] if len(relative.parts) > 1 else ""
    except ValueError:
        group = ""
    entries: list[CreatureCatalogEntry] = []
    for child in node:
        if child.tag.lower() != entry_tag:
            continue
        name = (child.get("name") or "").strip()
        if not name:
            continue
        resolved = any(
            child.get(key) for key in ("looktype", "lookitem", "type", "lookex", "typeex")
        )
        entries.append(
            CreatureCatalogEntry(
                name, kind, str(path), "registry_entry", bool(resolved), group
            )
        )
    return entries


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
    return _quoted_value(content, position)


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
    return _quoted_value(content, position)


def _quoted_value(content: str, position: int) -> str:
    if position >= len(content) or content[position] != '"':
        return ""
    end = content.find('"', position + 1)
    return "" if end < 0 else content[position + 1:end]


def _deduplicate(entries: Iterable[CreatureCatalogEntry]) -> tuple[CreatureCatalogEntry, ...]:
    selected: dict[tuple[str, str], CreatureCatalogEntry] = {}
    for entry in entries:
        key = (entry.kind, entry.name.casefold())
        current = selected.get(key)
        if current is None or (entry.resolved and not current.resolved):
            selected[key] = entry
    return tuple(sorted(selected.values(), key=lambda entry: entry.name.casefold()))
