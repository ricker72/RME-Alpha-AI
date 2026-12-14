"""
workspace_core/adapter.py
================
PMX-05 adapter boundary between the Qt Workspace and the certified Agente RME
Core. This is the only Workspace module allowed to import certified Core
packages. UI modules talk to ICoreEngine and never mutate OTBM/Lua/Core
internals directly.
"""

from __future__ import annotations

import json
import sqlite3
import logging
import os
import sys
import threading
import time
import uuid
import copy
from dataclasses import dataclass, field, replace
from pathlib import Path
import xml.etree.ElementTree as ET
from typing import Any, Iterable, Optional

from workspace_core.asset_constants import PMX07_ASSET_BLOCKER
from workspace_core.client_assets import (
    resolve_appearances_file,
    resolve_asset_root as resolve_client_asset_root,
)
from workspace_core.interfaces import (
    AiProposal,
    ActionHistoryEntry,
    BrushData,
    CoreOperationResult,
    CoreStatus,
    ICoreEngine,
    IExplorationProvider,
    IPathHandler,
    IWorldGenerationLayer,
    LayerState,
    MapEditSnapshot,
    MapChunk,
    MapMetadata,
    SelectionProperties,
    SpriteEntry,
    TerrainCategory,
    TileCoord,
    TileStack,
    TileState,
    TilesetEntry,
)
from workspace_core.rendering.appearance_provider import AppearanceProvider
from workspace_core.rendering.sprite_sheet_resolver import SpriteSheetResolver
from workspace_core.runtime import (
    allow_null_core,
    resolve_asset_root,
    resolve_certified_core_root,
    resolve_planner_data_root,
)
from workspace_core.editor.certified_map_mutation_bridge import CertifiedMapMutationBridge
from workspace_core.editor.spawn_sidecar_loader import merge_file_spawn
from workspace_core.otbm_gate import OpenRateLimiter

logger = logging.getLogger("rme_workspace.workspace_core.adapter")


WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
try:
    CERTIFIED_CORE_ROOT = resolve_certified_core_root(WORKSPACE_ROOT)
except RuntimeError:
    # Keep module imports usable for setup dialogs and isolated unit tests.
    CERTIFIED_CORE_ROOT = Path(os.environ.get("RME_AGENT_CORE_PATH", "")).expanduser()
try:
    ASSET_ROOT = resolve_asset_root(WORKSPACE_ROOT)
except RuntimeError:
    ASSET_ROOT = Path(os.environ.get("RME_AGENT_ASSET_PATH", "")).expanduser()


def _default_workspace_asset_root() -> Path:
    """Resolve client assets without requiring the certified Core checkout."""
    try:
        configured = resolve_client_asset_root()
    except (OSError, RuntimeError):
        configured = None
    return Path(configured).expanduser() if configured else WORKSPACE_ROOT / "assets"
CORE_HF_01_MESSAGE = (
    "CORE-HF-01: core/world_engine/world_builder.py calls "
    "collision.validate without z."
)


_text_attributes_cache: tuple[str, dict[int, dict[str, Any]]] | None = None


def _text_attributes_for(item_id: int) -> dict[str, Any]:
    """Text capabilities from the versioned items.xml (RME parity).

    Covers writeable/readable/allowDistRead/maxTextLen/writeOnceItemId,
    which appearances.proto does not carry (RME reads them from OTB/XML
    item types instead). Keys are casefolded; fromid/toid ranges expand.
    Cached per items.xml path; empty when the file is absent.
    """
    global _text_attributes_cache
    try:
        from workspace_core.asset_versions import (
            active_asset_version,
            items_xml_for_version,
        )

        info = active_asset_version() or {}
        path = items_xml_for_version(info.get("version"))
        key = str(path) if path is not None else ""
    except Exception:
        key = ""
    if isinstance(_text_attributes_cache, tuple) and _text_attributes_cache[0] == key:
        return _text_attributes_cache[1].get(int(item_id), {})
    table: dict[int, dict[str, Any]] = {}
    if key:
        try:
            import xml.etree.ElementTree as _ET

            root = _ET.parse(key).getroot()
            for element in root.iter("item"):
                sources: list[int] = []
                try:
                    single = int(element.get("id", 0) or 0)
                except (TypeError, ValueError):
                    single = 0
                if single > 0:
                    sources.append(single)
                else:
                    try:
                        start = int(element.get("fromid", 0) or 0)
                        end = int(element.get("toid", 0) or 0)
                    except (TypeError, ValueError):
                        start = end = 0
                    if start > 0 and end >= start:
                        sources.extend(range(start, min(end, start + 512) + 1))
                if not sources:
                    continue
                record: dict[str, Any] = {}
                for attribute in element.findall("attribute"):
                    name = str(attribute.get("key") or "").casefold()
                    raw = str(attribute.get("value") or "").strip().casefold()
                    if name in {"writeable", "readable", "allowdistread"}:
                        record[name] = raw in {"1", "true", "yes"}
                    elif name in {"maxtextlen", "writeonceitemid"}:
                        try:
                            record[name] = int(raw or 0)
                        except (TypeError, ValueError):
                            continue
                if record:
                    for source in sources:
                        table.setdefault(source, {}).update(record)
        except Exception:
            table = {}
    _text_attributes_cache = (key, table)
    return table.get(int(item_id), {})


class AssetProvider:
    """Reads the real project asset catalog without duplicating asset data."""

    def __init__(self, asset_root: Path | None = None, max_sprites_per_tileset: int = 48):
        self.asset_root = (
            Path(asset_root).expanduser()
            if asset_root is not None
            else _default_workspace_asset_root()
        )
        self.max_sprites_per_tileset = max_sprites_per_tileset
        self.catalog_path = self.asset_root / "catalog-content.json"
        # Preferences-owned location (client_assets): persisted StartupConfig,
        # else process override, else the single appearances-*.dat discovery.
        self.appearances_path = resolve_appearances_file(self.asset_root) or self.asset_root
        self._catalog: list[dict[str, Any]] = []
        self._sprite_entries: list[dict[str, Any]] = []
        self._appearance_provider = AppearanceProvider(self.appearances_path)
        self._sheet_resolver = SpriteSheetResolver(self.asset_root)
        self._minimap_colors: dict[int, int] | None = None
        self._load_catalog()

    def _load_catalog(self) -> None:
        if not self.catalog_path.exists():
            return
        with self.catalog_path.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
        self._catalog = [entry for entry in data if isinstance(entry, dict)]
        self._sprite_entries = [
            entry
            for entry in self._catalog
            if entry.get("type") == "sprite" and entry.get("file")
        ]

    def refresh(self) -> None:
        """Re-resolve roots and reload catalogs after a profile switch.

        In-place so every consumer holding this provider binds the new pack
        without a restart. Tile stacks keep numeric ids (version-agnostic);
        only their rendering/catalog data changes.
        """
        self.asset_root = _default_workspace_asset_root()
        self.catalog_path = self.asset_root / "catalog-content.json"
        self.appearances_path = resolve_appearances_file(self.asset_root) or self.asset_root
        self._catalog = []
        self._sprite_entries = []
        self._appearance_provider = AppearanceProvider(self.appearances_path)
        self._sheet_resolver = SpriteSheetResolver(self.asset_root)
        self._minimap_colors = None
        self._load_catalog()

    def available(self) -> bool:
        return self.catalog_path.exists() and self.appearances_path.exists()

    def official_appearances_available(self) -> bool:
        return self.appearances_path.is_file()

    def manifest(self) -> dict[str, Any]:
        official_appearances = self.official_appearances_available()
        sheet_stats = self._sheet_resolver.stats()
        return {
            "asset_root": str(self.asset_root),
            "catalog": str(self.catalog_path),
            "appearances": str(self.appearances_path),
            "active_appearance_database": self.appearances_path.name,
        "catalog_entries": len(self._catalog),
            "sprite_sheets": len(self._sprite_entries),
            "sprite_pack_complete": bool(sheet_stats.get("complete")),
            "missing_sprite_files": sheet_stats.get("missing_files", []),
            "available": self.available(),
            "official_appearances": official_appearances,
            "sprite_decoding": "official",
            "sprite_blocker": None,
            "appearance": self._appearance_provider.stats(load=False) if official_appearances else {},
            "asset_blocker": None if official_appearances else PMX07_ASSET_BLOCKER,
        }

    def categories(self) -> list[TerrainCategory]:
        if self.appearances_path.exists():
            stats = self._appearance_provider.stats()
            categories = sorted(int(category) for category in stats.get("categories", {}))
            if categories:
                return [
                    TerrainCategory(f"appearance_category_{category}", f"Appearance category {category}")
                    for category in categories
                ]
        if not self._sprite_entries:
            return []
        types = sorted({int(entry.get("spritetype", 0)) for entry in self._sprite_entries})
        return [
            TerrainCategory(f"sprite_type_{sprite_type}", f"Sprites type {sprite_type}")
            for sprite_type in types
        ]

    def tilesets(self, category_id: str | None = None) -> list[TilesetEntry]:
        if category_id and category_id.startswith("appearance_category_"):
            category = int(category_id.removeprefix("appearance_category_"))
            appearances = [a for a in self._appearance_provider.all(category) if a.sprite_ids]
            pages = (len(appearances) + self.max_sprites_per_tileset - 1) // self.max_sprites_per_tileset
            return [
                TilesetEntry(f"appearance_page_{category}_{page}", f"Appearances {category} / {page + 1}", category_id)
                for page in range(min(pages, 16))
            ]
        entries = self._sprite_entries
        if category_id and category_id.startswith("sprite_type_"):
            wanted = int(category_id.removeprefix("sprite_type_"))
            entries = [entry for entry in entries if int(entry.get("spritetype", 0)) == wanted]
        tilesets: list[TilesetEntry] = []
        for index, entry in enumerate(entries[:16]):
            first_id = int(entry.get("firstspriteid", 0))
            last_id = int(entry.get("lastspriteid", first_id))
            sprite_type = int(entry.get("spritetype", 0))
            tilesets.append(
                TilesetEntry(
                    id=f"catalog_sheet_{index}_{first_id}_{last_id}",
                    label=f"Sheet {index} ({first_id}-{last_id})",
                    category_id=f"sprite_type_{sprite_type}",
                )
            )
        return tilesets

    def sprites(self, tileset_id: str) -> list[SpriteEntry]:
        if tileset_id.startswith("appearance_page_"):
            _prefix, _page_word, category_text, page_text = tileset_id.split("_", 3)
            category = int(category_text)
            page = int(page_text)
            appearances = [a for a in self._appearance_provider.all(category) if a.sprite_ids]
            start = page * self.max_sprites_per_tileset
            sprites: list[SpriteEntry] = []
            for appearance in appearances[start : start + self.max_sprites_per_tileset]:
                sprite_ref = self.sprite_ref_for_tile_id(appearance.appearance_id)
                if sprite_ref is None:
                    continue
                sprites.append(
                    SpriteEntry(
                        id=str(appearance.appearance_id),
                        label=f"Item {appearance.appearance_id}",
                        tileset_id=tileset_id,
                        sprite_ref=sprite_ref,
                    )
                )
            return sprites
        tilesets = self.tilesets(None)
        by_id = {tileset.id: idx for idx, tileset in enumerate(tilesets)}
        sheet_index = by_id.get(tileset_id)
        if sheet_index is None or sheet_index >= len(self._sprite_entries):
            return []
        sheet = self._sprite_entries[sheet_index]
        first_id = int(sheet.get("firstspriteid", 0))
        last_id = int(sheet.get("lastspriteid", first_id))
        upper = min(last_id, first_id + self.max_sprites_per_tileset - 1)
        sprites: list[SpriteEntry] = []
        for sprite_id in range(first_id, upper + 1):
            sprites.append(
                SpriteEntry(
                    id=str(sprite_id),
                    label=f"Sprite {sprite_id}",
                    tileset_id=tileset_id,
                    sprite_ref={
                        "asset_root": str(self.asset_root),
                        "file": sheet["file"],
                        "firstspriteid": first_id,
                        "lastspriteid": last_id,
                        "sprite_id": sprite_id,
                        "spritetype": int(sheet.get("spritetype", 0)),
                    },
                )
            )
        return sprites

    def sprite_ref_for_tile_id(self, tile_id: int) -> dict[str, Any] | None:
        appearance = self._appearance_provider.get(tile_id)
        if appearance is None or not appearance.sprite_ids:
            return None
        sheet = self._sheet_resolver.resolve(appearance.sprite_ids[0])
        if sheet is None:
            return None
        return {
            "asset_root": sheet.asset_root,
            "file": sheet.file,
            "firstspriteid": sheet.first_sprite_id,
            "lastspriteid": sheet.last_sprite_id,
            "sprite_id": sheet.sprite_id,
            "spritetype": sheet.sprite_type,
            "appearance_id": tile_id,
            "sprite_ids": appearance.sprite_ids,
            "category": appearance.category,
            "width": appearance.width,
            "height": appearance.height,
            "animation_frames": appearance.animation_frames,
        }

    def minimap_color_for_tile_id(self, tile_id: int) -> int:
        if self._minimap_colors is None:
            self._minimap_colors = self._load_minimap_colors()
        return int(self._minimap_colors.get(int(tile_id), 0))

    def _load_minimap_colors(self) -> dict[int, int]:
        """Load exact automap.color flags through the independent rendering library."""
        roots: list[Path] = []
        for candidate in (
            resolve_planner_data_root(WORKSPACE_ROOT),
            CERTIFIED_CORE_ROOT,
            WORKSPACE_ROOT,
            self.asset_root.parent,
        ):
            if candidate and candidate not in roots:
                roots.append(candidate)
        for root in roots:
            planner_db = root / "exports" / "planner_knowledge" / "RME_PLANNER_KNOWLEDGE.sqlite3"
            cached = self._load_minimap_colors_from_database(planner_db)
            if cached:
                return cached
        catalog_root = next(
            (
                root
                for root in roots
                if (root / "APPEARANCE_RENDER_CATALOG.json").is_file()
                and (root / "APPEARANCE_ITEM_CATALOG.json").is_file()
            ),
            None,
        )
        if catalog_root is None or not self.appearances_path.is_file():
            return {}
        render_path = catalog_root / "APPEARANCE_RENDER_CATALOG.json"
        item_path = catalog_root / "APPEARANCE_ITEM_CATALOG.json"
        try:
            from rme_rendering.appearance_dat_flags import AppearanceDatFlagExtractor

            render = json.loads(render_path.read_text(encoding="utf-8"))
            items = json.loads(item_path.read_text(encoding="utf-8"))
            extractor = AppearanceDatFlagExtractor(self.appearances_path)
            by_appearance: dict[int, int] = {}
            for raw_id, entry in render.items():
                if not str(raw_id).isdigit() or not isinstance(entry, dict):
                    continue
                color = extractor.extract_from_catalog_entry(int(raw_id), entry).flags.get("automap_color")
                if color:
                    by_appearance[int(raw_id)] = int(color)
            colors = dict(by_appearance)
            for raw_id, item in items.items():
                if not str(raw_id).isdigit() or not isinstance(item, dict):
                    continue
                candidates = (
                    item.get("appearance_id"), item.get("client_id"),
                    item.get("lookid"), item.get("id"), raw_id,
                )
                color = next((by_appearance.get(int(value)) for value in candidates if str(value).isdigit()), None)
                if color:
                    colors[int(raw_id)] = int(color)
            return colors
        except (OSError, ValueError, TypeError, ImportError, json.JSONDecodeError) as exc:
            self._appearance_provider._diagnostics.append(f"minimap colors unavailable: {exc}")
            return {}

    @staticmethod
    def _load_minimap_colors_from_database(path: Path) -> dict[int, int]:
        if not path.is_file():
            return {}
        try:
            with sqlite3.connect(path) as connection:
                rows = connection.execute(
                    "SELECT i.item_id, af.automap_color "
                    "FROM items i JOIN appearance_flags af ON af.appearance_id = i.appearance_id "
                    "WHERE af.automap_color IS NOT NULL AND af.automap_color != 0"
                )
                return {int(item_id): int(color) for item_id, color in rows}
        except sqlite3.Error:
            return {}


class _WorkspaceEP(IExplorationProvider):
    def __init__(self, engine: "BaseWorkspaceEngine") -> None:
        self._engine = engine

    def get_terrain_categories(self):
        return self._engine._get_categories()

    def get_tilesets(self, category_id: str):
        return self._engine.get_tilesets(category_id)

    def get_sprites(self, tileset_id: str):
        return self._engine.get_sprite_grid(tileset_id)

    def get_sprite_grid(self, tileset_id: str):
        return self._engine.get_sprite_grid(tileset_id)

    def get_tile_state(self, coord: TileCoord):
        return self._engine._tile_state(coord)

    def get_map_chunk(self, x: int, y: int, z: int, width: int, height: int):
        return self._engine.get_map_chunk(x, y, z, width, height)

    def get_map_bounds(self):
        return self._engine.get_map_bounds()


class _WorkspaceWGL(IWorldGenerationLayer):
    def __init__(self, engine: "BaseWorkspaceEngine") -> None:
        self._engine = engine

    def apply_sprite(self, coord, sprite) -> bool:
        return self._engine.paint_tiles([coord], sprite).ok

    def clear_tile(self, coord) -> bool:
        return self._engine.erase_tiles([coord]).ok

    def apply_brush_area(self, coords, sprite, brush_size) -> bool:
        return self._engine.paint_tiles(coords, sprite).ok

    def erase_tiles(self, coords) -> bool:
        return self._engine.erase_tiles(coords).ok


class _WorkspacePH(IPathHandler):
    def __init__(self, engine: "BaseWorkspaceEngine") -> None:
        self._engine = engine

    def is_placement_valid(self, coord, sprite) -> bool:
        return self._engine.validate_selection([coord]).ok

    def is_walkable(self, coord) -> bool:
        state = self._engine._tile_state(coord)
        return True if state is None else state.walkable

    def find_path(self, start, end):
        return [start, end]


DEFAULT_OTBM_MAP_SIZE = 2048


@dataclass
class _EngineDocumentState:
    """Mundo editable + historial de UN documento (soporte multi-doc).

    El engine certificado es single-world en vivo: solo el documento activo
    reside en los atributos del engine; los aparcados viven aquí. Todo se
    copia profundo al aparcar, salvo el lector OTBM indexado (se conserva
    por referencia con su fichero abierto y se reacopla al restaurar).
    """

    tiles: dict = field(default_factory=dict)
    tile_stacks: dict = field(default_factory=dict)
    tile_stack_access: dict = field(default_factory=dict)
    access_clock: int = 0
    loaded_regions: list = field(default_factory=list)
    world_model: Any = None
    current_world_model: Any = None
    world_dict: dict = field(default_factory=dict)
    otbm_index: dict = field(default_factory=dict)
    otbm_section_index: Any = None
    otbm_reader: Any = None
    metadata: Any = None
    bounds: tuple = (0, 0, DEFAULT_OTBM_MAP_SIZE, DEFAULT_OTBM_MAP_SIZE)
    visible_bounds: tuple = (0, 0, DEFAULT_OTBM_MAP_SIZE, DEFAULT_OTBM_MAP_SIZE)
    floor: int = 7
    undo: list = field(default_factory=list)
    redo: list = field(default_factory=list)
    changed_chunks: set = field(default_factory=set)
    pending_mutation_coords: set = field(default_factory=set)
    validation_state: str = "not run"
    export_state: str = "idle"
    project_path: Any = None
    editor_metadata: Any = None
    chunks_loaded: int = 0


class BaseWorkspaceEngine(ICoreEngine):
    mode = "Null"

    def __init__(self, asset_provider: AssetProvider | None = None) -> None:
        self.asset_provider = asset_provider or AssetProvider()
        self.ep = _WorkspaceEP(self)
        self.wgl = _WorkspaceWGL(self)
        self.ph = _WorkspacePH(self)
        self._floor = 7
        self._bounds = (0, 0, DEFAULT_OTBM_MAP_SIZE, DEFAULT_OTBM_MAP_SIZE)
        self._tiles: dict[tuple[int, int, int], SpriteEntry] = {}
        self._tile_stacks: dict[tuple[int, int, int], TileStack] = {}
        self._tile_stack_access: dict[tuple[int, int, int], int] = {}
        self._tile_stack_access_clock = 0
        self._tile_stack_cache_limit = 100_000
        self._otbm_reader = None
        # File-spawn overlay (<map>-monster.xml / <map>-npc.xml sidecars,
        # upstream IOMapOTBM::loadSpawnsMonster/loadSpawnsNpc): {(x,y,z): spawn}.
        # Merged into tiles on chunk/index load; in-session placements win.
        self._file_spawns: dict[tuple[int, int, int], dict[str, Any]] = {}
        self._file_spawns_path: str | None = None
        # Anti-hammering budget shared by every open path (UI, MCP, batch).
        self._open_rate_limiter = OpenRateLimiter()        # Sparse OTBM maps do not materialize empty coordinates. Remembering
        # loaded rectangles prevents every neighbor lookup on an empty tile
        # from reopening and reparsing the source file.
        self._loaded_tile_regions: list[tuple[int, int, int, int, int]] = []
        self._world_model = None
        self._world_dict: dict[str, Any] = {}
        self._metadata = MapMetadata(
            DEFAULT_OTBM_MAP_SIZE,
            DEFAULT_OTBM_MAP_SIZE,
            0,
            15,
            self._floor,
            validation_state="not run",
        )
        self._undo: list[tuple[str, list[tuple[TileCoord, SpriteEntry | None]]]] = []
        self._redo: list[tuple[str, list[tuple[TileCoord, SpriteEntry | None]]]] = []
        self._clipboard: list[TileStack] = []
        self._proposals: dict[str, AiProposal] = {}
        self._validation_state = "not run"
        self._ai_state = "idle"
        self._export_state = "idle"
        self._chunks_loaded = 0
        self._changed_chunks: set[tuple[int, int, int]] = set()
        self._editor_metadata: dict[str, Any] | None = None
        self._visible_bounds = self._bounds
        self._layers: dict[str, LayerState] = {
            name: LayerState(
                name,
                visible=name not in {
                    "Collision/Walkability overlay",
                    "Validation overlay",
                },
            )
            for name in (
                "Ground",
                "Borders",
                "Items",
                "Monsters",
                "NPCs",
                "Monster Spawns",
                "NPC Spawns",
                "Houses",
                "Waypoints",
                "Zones",
                "Collision/Walkability overlay",
                "Validation overlay",
            )
        }
        self._diagnostics: list[str] = ["PMX-06 adapter initialized"]
        self._diagnostics.append(f"Active Appearance Database: {self.asset_provider.appearances_path.name}")
        self._last_blocker: str | None = None
        self._project_path: str | None = None
        self._pending_mutation_coords: set[tuple[int, int, int]] = set()
        # Soporte multi-doc (paridad RME: un tab = un documento vivo con su
        # propio mundo + historial undo/redo). Solo el documento activo
        # reside en los atributos del engine; los aparcados viven en
        # _documents con snapshots profundos (ver _EngineDocumentState).
        self._documents: dict[str, _EngineDocumentState] = {}
        self._active_doc_id: str | None = None
        self._doc_seq = 0
        self._doc_mru: list[str] = []

    def get_item_type_info(self, item_id: int) -> dict[str, Any]:
        return {
            "item_id": int(item_id),
            "name": "",
            "readable": False,
            "writeable": False,
            "allow_dist_read": False,
            "max_text_length": 0,
            "write_once_item_id": 0,
            "unpassable": False,
            "flag_source": "unknown",
        }

    def is_ready(self) -> bool:
        return True

    def engine_info(self) -> str:
        return "Core DEMO (NullCoreEngine) - Core certificado no cargado"

    def refresh_asset_profile(self) -> dict[str, Any]:
        """Bind the active asset profile without restarting (live switch).

        Re-resolves the provider roots (env/prefs already point at the new
        pack) and drops the cached item catalog so it reloads lazily with
        the new appearances + version materials. Numeric tile stacks are
        version-agnostic and stay untouched.
        """
        self.asset_provider.refresh()
        if getattr(self, "_item_type_catalog", None) is not None:
            self._item_type_catalog = None
        self._rebind_planner_material_root()
        self._diagnostics.append(
            f"Active Appearance Database: {self.asset_provider.appearances_path.name}"
        )
        return self.asset_provider.manifest()

    def _rebind_planner_material_root(self) -> None:
        """Point the certified planner at the new version tree + drop caches.

        The agent service snapshots ``material_root`` at construction and its
        planner bridge caches material query rows without any version key, so
        without this a profile switch leaves AI Studio generating against the
        previous pack (stale ids, invisible new 15.30/15.33 content). Engines
        without an agent service (Null/test) skip silently.
        """
        agent = getattr(self, "_agent_service", None)
        if agent is None:
            return
        try:
            resolve = getattr(self, "_versioned_material_root", None)
            new_root = resolve() if callable(resolve) else None
        except Exception as exc:  # noqa: BLE001 - never break a profile switch
            self._diagnostics.append(f"AI planner rebind skipped: {exc}")
            return
        if new_root is not None:
            rebind = getattr(agent, "rebind_materials", None)
            if callable(rebind):
                try:
                    report = rebind(
                        new_root,
                        getattr(self.asset_provider, "asset_root", None),
                    )
                    self._diagnostics.append(f"AI planner rebound: {report}")
                    return
                except Exception as exc:  # noqa: BLE001 - fall through to legacy path
                    self._diagnostics.append(f"AI planner rebind_materials failed: {exc}")
            try:
                agent.material_root = Path(new_root).resolve()
            except (OSError, ValueError) as exc:
                self._diagnostics.append(f"AI planner rebind skipped: {exc}")
                return
        cleared: list[str] = []
        planner = getattr(agent, "planner", None)
        for attr in ("_query_cache",):
            cache = getattr(planner, attr, None)
            if hasattr(cache, "clear"):
                try:
                    cache.clear()
                    cleared.append(attr)
                except Exception:  # noqa: BLE001 - best effort
                    pass
        if hasattr(planner, "_memory_cache"):
            try:
                planner._memory_cache = None
                cleared.append("_memory_cache")
            except Exception:  # noqa: BLE001 - best effort
                pass
        self._diagnostics.append(
            f"AI planner rebound to {new_root} (caches cleared: {cleared or 'none'})"
        )

    def get_status(self) -> CoreStatus:
        min_x, min_y, max_x, max_y = self._bounds
        return CoreStatus(
            mode=self.mode,  # type: ignore[arg-type]
            ready=self.is_ready(),
            validation_state=self._validation_state,
            ai_state=self._ai_state,
            export_state=self._export_state,
            map_size=(max_x - min_x, max_y - min_y),
            chunks_loaded=self._chunks_loaded,
            blocker=self._last_blocker,
        )

    def _get_categories(self) -> list[TerrainCategory]:
        categories = self.asset_provider.categories()
        if categories:
            return categories
        return [
            TerrainCategory("grass", "Pastizal"),
            TerrainCategory("mountain", "Montana"),
            TerrainCategory("water", "Agua"),
            TerrainCategory("desert", "Desierto"),
        ]

    def load_project(self, path: str | None = None) -> CoreOperationResult:
        self._project_path = path
        self._diagnostics.append(f"Project loaded: {path or '<memory>'}")
        return CoreOperationResult(True, "Project loaded")

    def open_otbm(self, path: str) -> CoreOperationResult:
        self._project_path = path
        self._diagnostics.append(f"Null/Test map open requested: {path}")
        payload = self.get_map_metadata()
        return CoreOperationResult(True, "Null/Test map opened", payload)

    def get_map_metadata(self) -> MapMetadata:
        return self._metadata

    def set_editor_metadata(self, metadata: dict[str, Any]) -> None:
        self._editor_metadata = copy.deepcopy(metadata)

    def get_world_info(self) -> MapMetadata:
        return self.get_map_metadata()

    def save_project(self, path: str | None = None) -> CoreOperationResult:
        self._project_path = path or self._project_path
        self._diagnostics.append(f"Project save requested: {self._project_path or '<memory>'}")
        return CoreOperationResult(True, "Workspace project state saved in adapter memory")

    def set_active_document_path(self, path: str | None) -> None:
        """Update document identity after Save As without performing I/O."""
        self._project_path = path
        if hasattr(self, "_metadata"):
            self._metadata = replace(self._metadata, source_path=path)

    def close_document(self) -> CoreOperationResult:
        """Release all map-owned state while keeping assets and services alive."""
        self._close_otbm_reader()
        self._tiles.clear()
        self._tile_stacks.clear()
        self._tile_stack_access.clear()
        self._tile_stack_access_clock = 0
        self._loaded_tile_regions.clear()
        self._world_dict.clear()
        self._undo.clear()
        self._redo.clear()
        self._changed_chunks.clear()
        self._pending_mutation_coords.clear()
        self._world_model = None
        if hasattr(self, "_current_world_model"):
            self._current_world_model = None
        for name in ("_otbm_index", "_otbm_section_index"):
            value = getattr(self, name, None)
            if hasattr(value, "clear"):
                value.clear()
        self._project_path = None
        self._validation_state = "not run"
        self._export_state = "idle"
        self._metadata = MapMetadata(
            DEFAULT_OTBM_MAP_SIZE,
            DEFAULT_OTBM_MAP_SIZE,
            0,
            15,
            7,
            validation_state="not run",
        )
        self._bounds = (0, 0, DEFAULT_OTBM_MAP_SIZE, DEFAULT_OTBM_MAP_SIZE)
        self._visible_bounds = self._bounds
        if self._active_doc_id is not None:
            self._documents.pop(self._active_doc_id, None)
            if self._active_doc_id in self._doc_mru:
                self._doc_mru.remove(self._active_doc_id)
            self._active_doc_id = None
        self._diagnostics.append("OTBM document closed")
        return CoreOperationResult(True, "OTBM document closed")

    # -- multi-documento (paridad RME: varios mapas abiertos con undo propio)
    def _snapshot_active_document(self) -> _EngineDocumentState:
        """Fotografía profunda del mundo live (el lector se conserva por ref)."""
        return _EngineDocumentState(
            tiles=copy.deepcopy(self._tiles),
            tile_stacks=copy.deepcopy(self._tile_stacks),
            tile_stack_access=copy.deepcopy(self._tile_stack_access),
            access_clock=self._tile_stack_access_clock,
            loaded_regions=copy.deepcopy(self._loaded_tile_regions),
            world_model=copy.deepcopy(self._world_model),
            current_world_model=copy.deepcopy(getattr(self, "_current_world_model", None)),
            world_dict=copy.deepcopy(self._world_dict),
            otbm_index=copy.deepcopy(getattr(self, "_otbm_index", {})),
            otbm_section_index=copy.deepcopy(getattr(self, "_otbm_section_index", None)),
            otbm_reader=self._otbm_reader,
            metadata=copy.deepcopy(self._metadata),
            bounds=tuple(self._bounds),
            visible_bounds=tuple(self._visible_bounds),
            floor=self._floor,
            undo=copy.deepcopy(self._undo),
            redo=copy.deepcopy(self._redo),
            changed_chunks=set(self._changed_chunks),
            pending_mutation_coords=set(self._pending_mutation_coords),
            validation_state=self._validation_state,
            export_state=self._export_state,
            project_path=self._project_path,
            editor_metadata=copy.deepcopy(self._editor_metadata),
            chunks_loaded=self._chunks_loaded,
        )

    def _restore_document_state(self, state: _EngineDocumentState) -> None:
        """Activa un snapshot (semántica de movimiento: el slot queda libre)."""
        self._tiles = state.tiles
        self._tile_stacks = state.tile_stacks
        self._tile_stack_access = state.tile_stack_access
        self._tile_stack_access_clock = state.access_clock
        self._loaded_tile_regions = state.loaded_regions
        self._world_model = state.world_model
        if hasattr(self, "_current_world_model"):
            self._current_world_model = state.current_world_model
        self._world_dict = state.world_dict
        self._otbm_index = state.otbm_index
        self._otbm_section_index = state.otbm_section_index
        self._otbm_reader = state.otbm_reader
        self._metadata = state.metadata
        self._bounds = state.bounds
        self._visible_bounds = state.visible_bounds
        self._floor = state.floor
        self._undo = state.undo
        self._redo = state.redo
        self._changed_chunks = state.changed_chunks
        self._pending_mutation_coords = state.pending_mutation_coords
        self._validation_state = state.validation_state
        self._export_state = state.export_state
        self._project_path = state.project_path
        self._editor_metadata = state.editor_metadata
        self._chunks_loaded = state.chunks_loaded

    def _park_active_document(self) -> None:
        if self._active_doc_id is not None:
            self._documents[self._active_doc_id] = self._snapshot_active_document()
            self._touch_doc_mru(self._active_doc_id)

    def _touch_doc_mru(self, doc_id: str) -> None:
        if doc_id in self._doc_mru:
            self._doc_mru.remove(doc_id)
        self._doc_mru.append(doc_id)

    @staticmethod
    def _close_reader_handle(reader: Any) -> None:
        if reader is not None:
            try:
                reader.__exit__(None, None, None)
            except Exception:
                pass

    def _blank_live_state(self) -> None:
        """Vacía el mundo live SIN tocar los slots aparcados."""
        self._otbm_reader = None
        self._tiles.clear()
        self._tile_stacks.clear()
        self._tile_stack_access.clear()
        self._tile_stack_access_clock = 0
        self._loaded_tile_regions.clear()
        self._world_dict.clear()
        self._undo.clear()
        self._redo.clear()
        self._changed_chunks.clear()
        self._pending_mutation_coords.clear()
        self._world_model = None
        if hasattr(self, "_current_world_model"):
            self._current_world_model = None
        for name in ("_otbm_index", "_otbm_section_index"):
            value = getattr(self, name, None)
            if hasattr(value, "clear"):
                value.clear()
        self._project_path = None
        self._validation_state = "not run"
        self._export_state = "idle"
        self._metadata = MapMetadata(
            DEFAULT_OTBM_MAP_SIZE,
            DEFAULT_OTBM_MAP_SIZE,
            0,
            15,
            7,
            validation_state="not run",
        )
        self._bounds = (0, 0, DEFAULT_OTBM_MAP_SIZE, DEFAULT_OTBM_MAP_SIZE)
        self._visible_bounds = self._bounds

    def new_document(self) -> str:
        """Aparca el documento live y devuelve el id del nuevo documento vacío."""
        self._park_active_document()
        self._blank_live_state()
        self._doc_seq += 1
        doc_id = f"doc-{self._doc_seq}"
        self._active_doc_id = doc_id
        self._touch_doc_mru(doc_id)
        self._diagnostics.append(f"Document created: {doc_id}")
        return doc_id

    def switch_document(self, doc_id: str) -> CoreOperationResult:
        """Aparca el live y activa el documento pedido (mundo + undo propios)."""
        if doc_id == self._active_doc_id:
            return CoreOperationResult(True, f"Document already active: {doc_id}")
        if doc_id not in self._documents:
            return CoreOperationResult(False, f"Unknown document: {doc_id}")
        self._park_active_document()
        state = self._documents.pop(doc_id)
        self._restore_document_state(state)
        self._active_doc_id = doc_id
        self._touch_doc_mru(doc_id)
        return CoreOperationResult(True, f"Switched to document: {doc_id}")

    def close_document_id(self, doc_id: str) -> CoreOperationResult:
        """Descarta un documento (cierra su lector y libera su snapshot)."""
        if doc_id == self._active_doc_id:
            closer = getattr(self, "_close_otbm_reader", None)
            if callable(closer):
                closer()
            else:
                self._otbm_reader = None
            self._blank_live_state()
            self._documents.pop(doc_id, None)
            if doc_id in self._doc_mru:
                self._doc_mru.remove(doc_id)
            self._active_doc_id = None
            self._diagnostics.append(f"Active document closed: {doc_id}")
            return CoreOperationResult(True, f"Active document closed: {doc_id}")
        state = self._documents.pop(doc_id, None)
        if state is None:
            return CoreOperationResult(False, f"Unknown document: {doc_id}")
        self._close_reader_handle(state.otbm_reader)
        if doc_id in self._doc_mru:
            self._doc_mru.remove(doc_id)
        self._diagnostics.append(f"Parked document closed: {doc_id}")
        return CoreOperationResult(True, f"Parked document closed: {doc_id}")

    def list_documents(self) -> list[dict[str, Any]]:
        """Inventario de documentos (live + aparcados) sin mover el activo."""
        entries: list[dict[str, Any]] = []
        for doc_id, state in self._documents.items():
            entries.append({
                "doc_id": doc_id,
                "active": False,
                "project_path": state.project_path,
                "tiles": len(state.tiles) + len(state.tile_stacks),
                "undo_depth": len(state.undo),
            })
        if self._active_doc_id is not None:
            entries.append({
                "doc_id": self._active_doc_id,
                "active": True,
                "project_path": self._project_path,
                "tiles": len(self._tiles) + len(self._tile_stacks),
                "undo_depth": len(self._undo),
            })
        return entries

    def active_document_id(self) -> str | None:
        return self._active_doc_id

    def capture_export_state(self) -> dict[str, Any]:
        return {
            "project_path": self._project_path,
            "pending_mutation_coords": set(self._pending_mutation_coords),
            "export_state": self._export_state,
        }

    def restore_export_state(self, state: dict[str, Any]) -> None:
        self.set_active_document_path(state.get("project_path"))
        self._pending_mutation_coords = set(state.get("pending_mutation_coords", ()))
        self._export_state = str(state.get("export_state", self._export_state))

    def export_otbm(self, destination: str) -> CoreOperationResult:
        self._export_state = "blocked"
        return CoreOperationResult(
            False,
            "Export blocked in Null/Test mode; certified export is required.",
            blocker="RULE-33-C",
        )

    def get_assets(self) -> dict[str, Any]:
        return self.asset_provider.manifest()

    def get_tilesets(self, category_id: str | None = None) -> list[TilesetEntry]:
        tilesets = self.asset_provider.tilesets(category_id)
        if tilesets:
            return tilesets
        fallback = {
            "grass": [TilesetEntry("grass_flat", "Pasto liso", "grass")],
            "mountain": [TilesetEntry("mountain_rock", "Roca", "mountain")],
            "water": [TilesetEntry("water_still", "Agua quieta", "water")],
            "desert": [TilesetEntry("desert_sand", "Arena", "desert")],
        }
        return list(fallback.get(category_id or "", []))

    def get_sprite_grid(self, tileset_id: str) -> list[SpriteEntry]:
        sprites = self.asset_provider.sprites(tileset_id)
        if sprites:
            return sprites
        return [
            SpriteEntry(f"{tileset_id}_{i}", f"Test sprite {i}", tileset_id)
            for i in range(1, 13)
        ]

    def get_floor_tile_coords(self, z: int) -> tuple[TileCoord, ...]:
        keys = set(key for key in self._tile_stacks if key[2] == z)
        keys.update(key for key in self._tiles if key[2] == z)
        return tuple(TileCoord(*key) for key in sorted(keys, key=lambda value: (value[1], value[0])))

    def get_minimap_color(self, tile_id: int) -> int:
        return self.asset_provider.minimap_color_for_tile_id(tile_id)

    def replace_tile_stack(self, stack: TileStack) -> CoreOperationResult:
        if not isinstance(stack, TileStack):
            return CoreOperationResult(False, "Tile stack replacement requires TileStack")
        coord = stack.coord
        validation = self.validate_selection((coord,))
        if not validation.ok:
            return validation
        from workspace_core.editor.placement_rules import validate_stack_placement
        placement = validate_stack_placement(stack)
        if not placement.ok:
            return placement
        # Every materialized stack must be renderable by the active official
        # appearance pack.  Do this at the certified mutation boundary so AI,
        # MCP, procedural and manual edits share the same invariant.
        has_appearance = getattr(self.asset_provider, "has", None)
        sprite_for = getattr(self.asset_provider, "sprite_ref_for_tile_id", None)
        if callable(has_appearance):
            ids = ([] if stack.ground_id is None else [int(stack.ground_id)])
            ids.extend(int(item) for item in stack.items if isinstance(item, int))
            unknown = [item_id for item_id in ids if not has_appearance(item_id, 1)]
            if unknown:
                return CoreOperationResult(
                    False,
                    f"Tile stack contains asset ids absent from active appearances.dat: {unknown[:8]}",
                    blocker="RME-ASSET-ID-UNRESOLVED",
                )
        if stack.ground_id is not None and callable(sprite_for):
            if sprite_for(int(stack.ground_id)) is None:
                return CoreOperationResult(
                    False,
                    f"Ground {stack.ground_id} has no official sprite in the active asset pack",
                    blocker="RME-ASSET-SPRITE-UNRESOLVED",
                )
        key = (coord.x, coord.y, coord.z)
        self._tile_stacks[key] = copy.deepcopy(stack)
        if stack.ground_id is None:
            self._tiles.pop(key, None)
        else:
            self._tiles[key] = SpriteEntry(
                str(stack.ground_id),
                f"Tile {stack.ground_id}",
                "metadata",
                self.asset_provider.sprite_ref_for_tile_id(stack.ground_id),
            )
        self._mark_changed(coord)
        self._validation_state = "dirty"
        return CoreOperationResult(True, "Tile metadata replaced", coord)

    def get_map_chunk(self, x: int, y: int, z: int, width: int, height: int) -> MapChunk:
        self._chunks_loaded += 1
        self._visible_bounds = (x, y, x + width, y + height)
        self._diagnostics.append(f"Chunk loaded: x={x} y={y} z={z} w={width} h={height}")
        tiles: list[TileState] = []
        for iy in range(y, y + height):
            for ix in range(x, x + width):
                state = self._tile_state(TileCoord(ix, iy, z))
                if state:
                    tiles.append(state)
        return MapChunk(x, y, z, width, height, tuple(tiles))

    def get_map_bounds(self) -> tuple[int, int, int, int]:
        return self._bounds

    def get_visible_bounds(self) -> tuple[int, int, int, int]:
        return self._visible_bounds

    def get_current_floor(self) -> int:
        return self._floor

    def get_tile_stack(self, x: int, y: int, z: int) -> TileStack:
        return self._tile_stacks.get((x, y, z), TileStack(TileCoord(x, y, z)))

    def paint_tiles(self, coords: Iterable[TileCoord], sprite: SpriteEntry) -> CoreOperationResult:
        coords = list(coords)
        brush = BrushData(
            tile_id=int(sprite.id) if str(sprite.id).isdigit() else None,
            sprite_ref=sprite.sprite_ref,
            tileset_id=sprite.tileset_id,
            z=coords[0].z if coords else self._floor,
        )
        self._diagnostics.append(f"paint_requested: tiles={len(coords)} tile_id={brush.tile_id}")
        for coord in coords:
            validation = self.validate_tile_placement(coord.x, coord.y, coord.z, brush)
            if not validation.ok:
                self._diagnostics.append(f"paint_rejected: {validation.message}")
                self._diagnostics.append(f"Edit rejected: {validation.message}")
                return validation
        previous = [(coord, self._tiles.get((coord.x, coord.y, coord.z))) for coord in coords]
        for coord in coords:
            self._tiles[(coord.x, coord.y, coord.z)] = sprite
            self._tile_stacks[(coord.x, coord.y, coord.z)] = TileStack(
                coord=coord,
                ground_id=brush.tile_id,
                items=(),
                flags=0,
                walkable=True,
            )
            self._mark_changed(coord)
        self._undo.append(("paint", previous))
        self._redo.clear()
        self._validation_state = "dirty"
        self._diagnostics.append(f"dirty_chunks: {sorted(self._changed_chunks)}")
        self._diagnostics.append(f"paint_accepted: tiles={len(coords)}")
        self._diagnostics.append(f"Edit accepted: painted {len(coords)} tile(s)")
        return CoreOperationResult(True, f"Painted {len(coords)} tile(s)")

    def paint_brush(self, coords: Iterable[TileCoord], brush: BrushData) -> CoreOperationResult:
        coords = list(coords)
        if brush.tile_id is None:
            return CoreOperationResult(False, "Brush has no selected tile/item id")
        semantic_type = str(getattr(brush.brush_definition, "brush_type", brush.brush_type))
        if semantic_type == "ground":
            for coord in coords:
                validation = self.validate_tile_placement(coord.x, coord.y, coord.z, brush)
                if not validation.ok:
                    return validation
            previous = [(coord, self._tiles.get((coord.x, coord.y, coord.z))) for coord in coords]
            for coord in coords:
                key = (coord.x, coord.y, coord.z)
                stack = self.get_tile_stack(*key)
                self._tile_stacks[key] = TileStack(
                    coord=coord,
                    ground_id=brush.tile_id,
                    items=tuple(stack.items),
                    creature=stack.creature,
                    spawn=stack.spawn,
                    house_id=stack.house_id,
                    zone=stack.zone,
                    flags=stack.flags,
                    walkable=stack.walkable,
                    protection_zone=stack.protection_zone,
                )
                self._tiles[key] = SpriteEntry(
                    id=str(brush.tile_id),
                    label=f"Tile {brush.tile_id}",
                    tileset_id=brush.tileset_id or "ground",
                    sprite_ref=brush.sprite_ref,
                )
                self._mark_changed(coord)
            self._undo.append(("paint", previous))
            self._redo.clear()
            self._validation_state = "dirty"
            return CoreOperationResult(True, f"Painted {len(coords)} ground tile(s)")
        for coord in coords:
            validation = self.validate_tile_placement(coord.x, coord.y, coord.z, brush)
            if not validation.ok:
                return validation
        previous = [(coord, copy.deepcopy(self.get_tile_stack(coord.x, coord.y, coord.z))) for coord in coords]
        source = str(brush.material_id or getattr(brush.brush_definition, "id", "") or "raw")
        role = semantic_type if semantic_type not in {"item", "raw", "paint"} else "item"
        for coord in coords:
            key = (coord.x, coord.y, coord.z)
            stack = self.get_tile_stack(*key)
            item = {
                "id": int(brush.tile_id),
                "role": role,
                "source": source,
                "sprite_ref": brush.sprite_ref,
            }
            kept_items = tuple(
                value for value in stack.items
                if not (
                    isinstance(value, dict)
                    and value.get("source") == source
                    and value.get("role") == role
                )
            )
            self._tile_stacks[key] = replace(stack, items=kept_items + (item,))
            self._mark_changed(coord)
        self._undo.append(("paint_item", previous))
        self._redo.clear()
        self._validation_state = "dirty"
        return CoreOperationResult(True, f"Painted {len(coords)} {role} item(s)")

    def capture_edit_snapshot(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        keys = tuple(dict.fromkeys((coord.x, coord.y, coord.z) for coord in coords))
        try:
            # Certified maps may lazily materialize tile stacks from their OTBM index.
            for x, y, z in keys:
                self.get_tile_stack(x, y, z)
            snapshot = MapEditSnapshot(
                tile_stacks=tuple((key, copy.deepcopy(self._tile_stacks.get(key))) for key in keys),
                sprites=tuple((key, copy.deepcopy(self._tiles.get(key))) for key in keys),
                changed_chunks=frozenset(self._changed_chunks),
                undo_entries=tuple(self._undo),
                redo_entries=tuple(self._redo),
                validation_state=self._validation_state,
            )
        except Exception as exc:  # noqa: BLE001 - unknown OTBM payloads must fail closed
            message = f"Atomic edit snapshot failed: {exc}"
            self._diagnostics.append(message)
            return CoreOperationResult(False, message, blocker="RME-ATOMIC-SNAPSHOT")
        self._diagnostics.append(f"atomic_snapshot_captured: tiles={len(keys)}")
        return CoreOperationResult(True, "Atomic edit snapshot captured", snapshot)

    def restore_edit_snapshot(self, snapshot: MapEditSnapshot) -> CoreOperationResult:
        if not isinstance(snapshot, MapEditSnapshot):
            return CoreOperationResult(False, "Invalid atomic edit snapshot", blocker="RME-ATOMIC-ROLLBACK")
        try:
            self._restore_snapshot_state(snapshot, restore_history=True)
        except Exception as exc:  # noqa: BLE001 - rollback failure is an export blocker
            message = f"Atomic edit rollback failed: {exc}"
            self._last_blocker = message
            self._diagnostics.append(message)
            return CoreOperationResult(False, message, blocker="RME-ATOMIC-ROLLBACK")
        self._diagnostics.append(f"atomic_snapshot_restored: tiles={len(snapshot.tile_stacks)}")
        return CoreOperationResult(True, "Atomic edit snapshot restored")

    def commit_edit_transaction(
        self, snapshot: MapEditSnapshot, label: str = "Atomic edit"
    ) -> CoreOperationResult:
        if not isinstance(snapshot, MapEditSnapshot):
            return CoreOperationResult(False, "Invalid atomic edit snapshot", blocker="RME-ATOMIC-COMMIT")
        coords = tuple(TileCoord(*key) for key, _stack in snapshot.tile_stacks)
        after_result = self.capture_edit_snapshot(coords)
        if not after_result.ok:
            return CoreOperationResult(False, after_result.message, blocker="RME-ATOMIC-COMMIT")
        before_state = replace(snapshot, undo_entries=(), redo_entries=())
        after_state = replace(after_result.payload, undo_entries=(), redo_entries=())
        before_stacks = dict(before_state.tile_stacks)
        after_stacks = dict(after_state.tile_stacks)
        before_sprites = dict(before_state.sprites)
        after_sprites = dict(after_state.sprites)
        changed_keys = tuple(
            key
            for key in dict.fromkeys((*before_stacks, *after_stacks))
            if before_stacks.get(key) != after_stacks.get(key)
            or before_sprites.get(key) != after_sprites.get(key)
        )
        try:
            self._after_atomic_state(after_state, changed_keys)
        except Exception as exc:  # noqa: BLE001 - bridge failures block the transaction
            message = f"Certified mutation bridge failed: {exc}"
            self._diagnostics.append(message)
            return CoreOperationResult(False, message, blocker="RME-MUTATION-BRIDGE")
        self._undo = list(snapshot.undo_entries)
        self._undo.append(("atomic", before_state, after_state, str(label or "Atomic edit")))
        self._redo.clear()
        self._diagnostics.append(f"atomic_transaction_committed: tiles={len(coords)}")
        return CoreOperationResult(True, "Atomic edit transaction committed")

    def get_action_history(self) -> tuple[ActionHistoryEntry, ...]:
        timeline = [(*op, "applied") for op in self._undo]
        timeline.extend((*op, "redo") for op in reversed(self._redo))
        entries: list[ActionHistoryEntry] = []
        labels = {
            "paint": "Paint tiles", "erase": "Erase tiles", "move": "Move selection",
            "paste": "Paste selection", "transform": "Transform selection", "delete": "Delete selection",
        }
        for index, packed in enumerate(timeline):
            *op, state = packed
            operation = str(op[0])
            label = str(op[3]) if operation == "atomic" and len(op) > 3 else labels.get(operation, operation.title())
            payload = op[1] if len(op) > 1 else ()
            tile_count = len(payload.tile_stacks) if operation == "atomic" else len(payload or ())
            entries.append(ActionHistoryEntry(index, label, operation, tile_count, state))
        return tuple(entries)

    def _after_atomic_state(
        self,
        snapshot: MapEditSnapshot,
        changed_keys: tuple[tuple[int, int, int], ...],
    ) -> None:
        del snapshot, changed_keys

    def _restore_snapshot_state(self, snapshot: MapEditSnapshot, *, restore_history: bool) -> None:
        for key, stack in snapshot.tile_stacks:
            if stack is None:
                self._tile_stacks.pop(key, None)
            else:
                self._tile_stacks[key] = copy.deepcopy(stack)
        for key, sprite in snapshot.sprites:
            if sprite is None:
                self._tiles.pop(key, None)
            else:
                self._tiles[key] = copy.deepcopy(sprite)
        self._changed_chunks = set(snapshot.changed_chunks)
        self._validation_state = snapshot.validation_state
        if restore_history:
            self._undo = list(snapshot.undo_entries)
            self._redo = list(snapshot.redo_entries)

    def apply_borders(self, proposal: Any) -> CoreOperationResult:
        if not getattr(proposal, "valid", False):
            return CoreOperationResult(False, "Border proposal invalid", proposal)
        selected = tuple(getattr(proposal, "selected_border_item_ids", ()) or ())
        clear_only = bool(getattr(proposal, "clear_only", False))
        if not selected and not clear_only:
            return CoreOperationResult(False, "Border proposal has no border items", proposal)
        source_coord = getattr(proposal, "source_coord", None)
        if source_coord is None:
            return CoreOperationResult(False, "Border proposal has no source coordinate", proposal)
        affected = (source_coord,)
        diagnostics: list[str] = []
        coord = source_coord
        stack = self.get_tile_stack(coord.x, coord.y, coord.z)
        source = getattr(proposal, "material_id", "")
        kept_items = tuple(
            item for item in stack.items
            if not (isinstance(item, dict) and item.get("role") == "border" and item.get("source") == source)
        )
        border_items = tuple(
            {"id": border_id, "role": "border", "source": source}
            for border_id in selected
        )
        items = kept_items if clear_only else kept_items + border_items
        replacement = TileStack(
            coord=stack.coord,
            ground_id=stack.ground_id,
            items=items,
            creature=stack.creature,
            spawn=stack.spawn,
            house_id=stack.house_id,
            zone=stack.zone,
            flags=stack.flags,
            walkable=stack.walkable,
            protection_zone=stack.protection_zone,
        )
        if replacement != stack:
            self._tile_stacks[(coord.x, coord.y, coord.z)] = replacement
            self._mark_changed(coord)
        diagnostics.append(f"border_commit_applied: tiles={len(affected)}")
        diagnostics.append(f"border_clear_only={clear_only}")
        diagnostics.append(f"dirty_chunks: {tuple(getattr(proposal, 'dirty_chunks', ()) or ())}")
        self._diagnostics.extend(diagnostics)
        payload = {
            "affected_coords": affected,
            "dirty_chunks": tuple(getattr(proposal, "dirty_chunks", ()) or ()),
            "diagnostics": tuple(diagnostics),
        }
        return CoreOperationResult(True, "Border proposal applied", payload)

    def apply_structural_brush(self, proposal: Any) -> CoreOperationResult:
        if not getattr(proposal, "valid", False):
            return CoreOperationResult(False, "Structural proposal invalid", proposal)
        placements = tuple(getattr(proposal, "placements", ()) or ())
        if not placements:
            return CoreOperationResult(False, "Structural proposal has no placements", proposal)
        source = getattr(getattr(proposal, "brush_definition", None), "id", "")
        diagnostics: list[str] = []
        for placement in placements:
            coord = placement.coord
            stack = self.get_tile_stack(coord.x, coord.y, coord.z)
            kept_items = tuple(
                item
                for item in stack.items
                if not (
                    isinstance(item, dict)
                    and item.get("source") == source
                    and str(item.get("role", "")).startswith(("wall", "mountain"))
                )
            )
            structural_item = {
                "id": placement.item_id,
                "role": placement.role,
                "source": source,
                "structural": True,
            }
            self._tile_stacks[(coord.x, coord.y, coord.z)] = TileStack(
                coord=stack.coord,
                ground_id=stack.ground_id,
                items=kept_items + (structural_item,),
                creature=stack.creature,
                spawn=stack.spawn,
                house_id=stack.house_id,
                zone=stack.zone,
                flags=stack.flags,
                walkable=stack.walkable,
                protection_zone=stack.protection_zone,
            )
            self._mark_changed(coord)
        diagnostics.append(f"structural_commit_applied: tiles={len(placements)}")
        diagnostics.append(f"dirty_chunks: {tuple(getattr(proposal, 'dirty_chunks', ()) or ())}")
        diagnostics.append("preserved_metadata_fields=ground,items,creature,flags,house_id,spawn,zone,protection_zone")
        self._diagnostics.extend(diagnostics)
        payload = {
            "affected_coords": tuple(getattr(proposal, "affected_coords", ()) or ()),
            "dirty_chunks": tuple(getattr(proposal, "dirty_chunks", ()) or ()),
            "diagnostics": tuple(diagnostics),
        }
        return CoreOperationResult(True, "Structural proposal applied", payload)

    def apply_semantic_plan(
        self,
        plan: dict[str, Any],
        target_coords: Iterable[TileCoord] | None = None,
        brush_definitions: Iterable[Any] | None = None,
        border_solver: Any | None = None,
        structural_engine: Any | None = None,
        house_metadata: Any | None = None,
        creature_catalog: Iterable[Any] | None = None,
    ) -> CoreOperationResult:
        """Materialize only certified semantic layers on a certified selection.

        The planner supplies brush families, never item IDs.  IDs are resolved
        here from the official brush catalog and every mutation goes through
        the existing atomic snapshot/commit boundary.
        """
        coords = tuple(dict.fromkeys(target_coords or ()))
        if not coords:
            return CoreOperationResult(
                False,
                "Semantic materialization requires a certified active selection.",
                blocker="SEMANTIC-SELECTION",
            )
        definitions = tuple(brush_definitions or ())
        layers = tuple(plan.get("construction_layers") or plan.get("layers") or ("ground",))
        if not definitions and any(str(layer) != "houses" for layer in layers):
            self._diagnostics.append("semantic_materializer_catalog_unavailable")
            return CoreOperationResult(False, "Certified brush catalog is unavailable.", blocker="MATERIAL-CATALOG")
        materials = dict(plan.get("materials") or plan.get("material_plan") or {})
        if not materials and any(str(layer) != "houses" for layer in layers):
            return CoreOperationResult(False, "Semantic plan has no resolved materials.", blocker="MATERIAL-RESOLUTION")

        gameplay = plan.get("gameplay") if isinstance(plan.get("gameplay"), dict) else {}
        spawn_rows = tuple(gameplay.get("spawn_preview") or gameplay.get("spawns") or ())
        catalog_names = {
            str(getattr(entry, "name", entry.get("name", "")) if isinstance(entry, dict) else getattr(entry, "name", "" )).casefold()
            for entry in (creature_catalog or ())
        }
        if spawn_rows and not catalog_names:
            return CoreOperationResult(False, "Semantic spawns require a certified creature catalog.", blocker="MONSTER-CATALOG")
        spawn_coords: list[TileCoord] = []
        for row in spawn_rows:
            if not isinstance(row, dict) or not isinstance(row.get("coord"), (tuple, list)) or len(row["coord"]) != 3:
                return CoreOperationResult(False, "Semantic spawn preview has an invalid coordinate.", blocker="SPAWN-CONTRACT")
            name = str(row.get("monster", row.get("creature", ""))).strip()
            if not name or name.casefold() not in catalog_names:
                return CoreOperationResult(False, f"Monster is not in the certified catalog: {name}", blocker="MONSTER-CATALOG")
            spawn_coords.append(TileCoord(*(int(value) for value in row["coord"])))

        supported = {"ground", "borders", "walls", "vertical_connectors", "houses", "doodads"}
        unsupported = tuple(str(layer) for layer in layers if str(layer) not in supported)
        if unsupported:
            return CoreOperationResult(
                False,
                "Requested construction layers have no certified materializer: " + ", ".join(unsupported),
                blocker="SEMANTIC-LAYER-MATERIALIZER",
            )
        layer_aliases = {
            "ground": ("ground", "terrain"),
            "borders": ("borders", "border", "terrain"),
            "walls": ("walls", "wall"),
            "vertical_connectors": ("vertical_connectors", "connector", "stairs", "ladder"),
            "houses": ("houses", "house", "building"),
            "doodads": ("doodads", "doodad", "nature"),
        }
        resolved_layers: list[tuple[str, Any, int]] = []
        for layer in layers:
            if str(layer) == "houses":
                if house_metadata is None:
                    return CoreOperationResult(False, "Certified house metadata service is unavailable.", blocker="HOUSE-METADATA")
                if plan.get("house_id") is not None or (isinstance(plan.get("house"), dict) and plan["house"].get("house_id") is not None):
                    return CoreOperationResult(False, "House IDs must be generated by the certified core.", blocker="DIRECT-HOUSE-ID")
                resolved_layers.append(("houses", None, 0))
                continue
            names = layer_aliases.get(str(layer), (str(layer),))
            request = next((materials.get(name) for name in names if materials.get(name) is not None), None)
            if not isinstance(request, dict) or not str(request.get("family", "")).strip():
                return CoreOperationResult(False, f"Layer '{layer}' has no certified brush family.", blocker="MATERIAL-RESOLUTION")
            family = str(request["family"])
            brush = next((entry for entry in definitions if entry.enabled and entry.id == family), None)
            if brush is None:
                return CoreOperationResult(False, f"Certified brush not found for family '{family}'.", blocker="MATERIAL-RESOLUTION")
            if str(layer) == "borders":
                if border_solver is None:
                    return CoreOperationResult(False, "Certified border solver is unavailable.", blocker="BORDER-SOLVER")
                member_ids = brush.border_ids
                expected_types = {"ground"}
            elif str(layer) == "ground":
                member_ids = brush.ground_ids or (brush.item_ids if brush.brush_type == "ground" else ())
                expected_types = {"ground"}
            elif str(layer) == "walls":
                if structural_engine is None:
                    return CoreOperationResult(False, "Certified structural brush engine is unavailable.", blocker="STRUCTURAL-ENGINE")
                member_ids = brush.wall_ids or brush.item_ids
                expected_types = {"wall", "wall decoration"}
            elif str(layer) == "vertical_connectors":
                member_ids = brush.item_ids or brush.doodad_ids
                expected_types = {"item", "doodad", "raw"}
            else:
                member_ids = brush.doodad_ids or brush.item_ids
                expected_types = {"doodad", "item"}
            if brush.brush_type not in expected_types:
                return CoreOperationResult(False, f"Brush '{family}' is not valid for layer '{layer}'.", blocker="MATERIAL-RESOLUTION")
            valid_ids = tuple(int(value) for value in member_ids if int(value) > 0)
            if not valid_ids:
                return CoreOperationResult(False, f"Certified brush '{family}' has no member for layer '{layer}'.", blocker="MATERIAL-CATALOG")
            resolved_layers.append((str(layer), brush, valid_ids[0]))

        snapshot_coords = list(coords) + spawn_coords
        if any(layer in {"borders", "walls"} for layer, _brush, _id in resolved_layers):
            snapshot_coords.extend(
                TileCoord(coord.x + dx, coord.y + dy, coord.z)
                for coord in coords
                for dx, dy in ((0, -1), (0, 1), (-1, 0), (1, 0), (-1, -1), (1, -1), (-1, 1), (1, 1))
            )
        if any(layer == "houses" for layer, _brush, _id in resolved_layers):
            existing_records = tuple(house_metadata.list_records("houses") or ()) if house_metadata is not None else ()
            existing_ids: set[int] = set()
            existing_entries: set[tuple[int, int, int]] = set()
            for record in existing_records:
                try:
                    existing_ids.add(int(record.get("house_id", record.get("id", 0)) or 0))
                    if all(axis in record for axis in ("x", "y", "z")):
                        existing_entries.add((int(record["x"]), int(record["y"]), int(record["z"])))
                except (TypeError, ValueError):
                    continue
            occupied = []
            for coord in coords:
                stack = self.get_tile_stack(coord.x, coord.y, coord.z)
                if getattr(stack, "house_id", None) is not None or (coord.x, coord.y, coord.z) in existing_entries:
                    occupied.append(coord)
            if occupied:
                return CoreOperationResult(
                    False,
                    "House selection overlaps an existing certified house.",
                    {"coordinates": tuple((coord.x, coord.y, coord.z) for coord in occupied),
                     "existing_house_ids": tuple(sorted(existing_ids))},
                    blocker="HOUSE-OVERLAP",
                )

        snapshot_result = self.capture_edit_snapshot(snapshot_coords)
        if not snapshot_result.ok:
            return snapshot_result
        snapshot = snapshot_result.payload
        from workspace_core.interfaces import BrushData

        generated_house_id = None
        house_record = None
        if any(layer == "houses" for layer, _brush, _id in resolved_layers):
            house_request = plan.get("house") or plan.get("houses") or {}
            if not isinstance(house_request, dict):
                house_request = {}
            name = str(house_request.get("name", "")).strip()
            if not name:
                self.restore_edit_snapshot(snapshot)
                return CoreOperationResult(False, "House plan requires a name.", blocker="HOUSE-METADATA")
            floors = {coord.z for coord in coords}
            if len(floors) != 1:
                self.restore_edit_snapshot(snapshot)
                return CoreOperationResult(False, "A house selection must occupy exactly one floor.", blocker="HOUSE-GEOMETRY")
            min_x = min(coord.x for coord in coords)
            max_x = max(coord.x for coord in coords)
            min_y = min(coord.y for coord in coords)
            max_y = max(coord.y for coord in coords)
            boundary = tuple(
                coord for coord in coords
                if coord.x in {min_x, max_x} or coord.y in {min_y, max_y}
            )
            entrance = next(
                (coord for coord in boundary if bool(getattr(self.get_tile_state(coord), "walkable", False))),
                None,
            )
            if entrance is None:
                self.restore_edit_snapshot(snapshot)
                return CoreOperationResult(False, "House selection has no walkable entrance tile.", blocker="HOUSE-ACCESS")
            generated_house_id = int(house_metadata.services._allocate_id())
            house_record = {
                "name": name,
                "house_id": generated_house_id,
                "x": entrance.x,
                "y": entrance.y,
                "z": entrance.z,
                "min_x": min_x,
                "min_y": min_y,
                "max_x": max_x,
                "max_y": max_y,
                "rent": max(0, int(house_request.get("rent", 0) or 0)),
            }

        for layer, brush, member_id in resolved_layers:
            if layer == "houses":
                for coord in coords:
                    stack = self.get_tile_stack(coord.x, coord.y, coord.z)
                    mutation = self.replace_tile_stack(replace(stack, house_id=generated_house_id))
                    if not mutation.ok:
                        self.restore_edit_snapshot(snapshot)
                        return CoreOperationResult(False, mutation.message, blocker="SEMANTIC-MATERIALIZATION")
                continue
            if layer == "borders":
                from workspace_core.editor.border_solver import BorderRequest

                for coord in coords:
                    proposal = border_solver.create_preview(BorderRequest(material=brush, source_coord=coord))
                    mutation = self.apply_borders(proposal)
                    if not mutation.ok:
                        self.restore_edit_snapshot(snapshot)
                        return CoreOperationResult(False, mutation.message, blocker="SEMANTIC-MATERIALIZATION")
                continue
            if layer == "walls":
                from workspace_core.editor.structural_brush_engine import StructuralKind, StructuralRequest

                for coord in coords:
                    proposal = structural_engine.create_preview(
                        StructuralRequest(
                            brush_definition=brush,
                            center_coord=coord,
                            structural_kind=StructuralKind.WALL,
                            floor=coord.z,
                            size=1,
                            shape="square",
                        )
                    )
                    mutation = self.apply_structural_brush(proposal)
                    if not mutation.ok:
                        self.restore_edit_snapshot(snapshot)
                        return CoreOperationResult(False, mutation.message, blocker="SEMANTIC-MATERIALIZATION")
                continue
            if layer == "vertical_connectors":
                for coord in coords:
                    state = self.get_tile_state(coord)
                    if state is not None and not bool(getattr(state, "walkable", False)):
                        self.restore_edit_snapshot(snapshot)
                        return CoreOperationResult(
                            False,
                            f"Vertical connector requires walkable tile at {coord.x},{coord.y},{coord.z}.",
                            blocker="CONNECTOR-NON-WALKABLE",
                        )
                mutation = self.paint_brush(
                    coords,
                    BrushData(
                        tile_id=member_id,
                        sprite_ref=brush.sprite_ref,
                        brush_type=brush.brush_type,
                        tileset_id=brush.tileset,
                        z=coords[0].z,
                        placement_mode="item",
                        material_id=brush.id,
                        brush_definition=brush,
                    ),
                )
                if not mutation.ok:
                    self.restore_edit_snapshot(snapshot)
                    return CoreOperationResult(False, mutation.message, blocker="SEMANTIC-MATERIALIZATION")
                continue
            mutation = self.paint_brush(
                coords,
                BrushData(
                    tile_id=member_id,
                    sprite_ref=brush.sprite_ref,
                    brush_type=brush.brush_type,
                    tileset_id=brush.tileset,
                    z=coords[0].z,
                    placement_mode="ground" if layer == "ground" else "item",
                    material_id=brush.id,
                    brush_definition=brush,
                ),
            )
            if not mutation.ok:
                self.restore_edit_snapshot(snapshot)
                return CoreOperationResult(False, mutation.message, blocker="SEMANTIC-MATERIALIZATION")

        for row, coord in zip(spawn_rows, spawn_coords):
            state = self.get_tile_state(coord)
            stack = self.get_tile_stack(coord.x, coord.y, coord.z)
            if state is None or not bool(getattr(state, "walkable", False)) or stack is None or stack.ground_id is None:
                self.restore_edit_snapshot(snapshot)
                return CoreOperationResult(False, f"Spawn tile is not walkable at {coord.x},{coord.y},{coord.z}.", blocker="SPAWN-NON-WALKABLE")
            if stack.spawn is not None or stack.creature is not None:
                self.restore_edit_snapshot(snapshot)
                return CoreOperationResult(False, f"Spawn tile is occupied at {coord.x},{coord.y},{coord.z}.", blocker="SPAWN-OCCUPIED")
            spawn = {
                "kind": "monster", "x": coord.x, "y": coord.y, "z": coord.z,
                "radius": max(1, int(row.get("radius", 1))),
                "spawntime": max(1, min(3600, int(row.get("spawntime", 120)))),
                "candidates": (str(row.get("monster", row.get("creature"))),), "density": 100,
            }
            mutation = self.replace_tile_stack(replace(stack, spawn=spawn))
            if not mutation.ok:
                self.restore_edit_snapshot(snapshot)
                return CoreOperationResult(False, mutation.message, blocker="SEMANTIC-MATERIALIZATION")
        committed = self.commit_edit_transaction(snapshot, "Semantic plan: certified construction layers")
        if not committed.ok:
            self.restore_edit_snapshot(snapshot)
            return committed
        if house_record is not None:
            metadata_result = house_metadata.upsert_record("houses", house_record)
            if not metadata_result.ok:
                self.restore_edit_snapshot(snapshot)
                return CoreOperationResult(False, metadata_result.message, blocker="HOUSE-METADATA")
        from workspace_core.semantic_materialization_audit import audit_materialized_area

        audit = audit_materialized_area(
            coords,
            (layer for layer, _brush, _id in resolved_layers),
            (self.get_tile_stack(coord.x, coord.y, coord.z) for coord in coords),
            house_metadata.list_records("houses") if house_record is not None else (),
        )
        if audit["status"] != "PASS":
            if house_record is not None and metadata_result.payload:
                house_metadata.delete_record("houses", int(metadata_result.payload.get("id", 0) or 0))
            self.restore_edit_snapshot(snapshot)
            return CoreOperationResult(False, "Semantic post-materialization audit failed.", audit, blocker="SEMANTIC-AUDIT")
        self._diagnostics.append(
            f"semantic_materialized: layers={','.join(layer for layer, _brush, _id in resolved_layers)} tiles={len(coords)}"
        )
        return CoreOperationResult(True, "Semantic plan materialized through certified construction brushes.", {
            "layers": tuple(layer for layer, _brush, _id in resolved_layers),
            "families": {layer: brush.id for layer, brush, _id in resolved_layers if brush is not None},
            "tiles": len(coords),
            "spawns": len(spawn_rows),
            "transaction": "committed",
            "house": metadata_result.payload if house_record is not None else None,
            "audit": audit,
            "pending_otbm_coords": len(getattr(self, "_pending_mutation_coords", ()) or ()),
        })

    @staticmethod
    def _stack_item_ids(stack: Any) -> tuple[int, ...]:
        ids: list[int] = []
        for item in getattr(stack, "items", ()) or ():
            if isinstance(item, dict):
                raw = item.get("id", item.get("server_id"))
            else:
                raw = getattr(item, "item_id", getattr(item, "id", None))
            try:
                ids.append(int(raw))
            except (TypeError, ValueError):
                continue
        return tuple(ids)

    def _tile_is_blocking(self, stack: Any) -> bool:
        """RME ``Tile::isBlocking()`` via the certified item-type catalog.

        The generic ``TileStack.walkable`` flag is too coarse: it does not
        distinguish an unpassable item from a no-walk zone.  OTB ``unpassable``
        is the flag RME uses (tile.h:125-127, tile.cpp:559-560).
        """
        ids = list(self._stack_item_ids(stack))
        ground = getattr(stack, "ground_id", None)
        if ground is not None:
            try:
                ids.append(int(ground))
            except (TypeError, ValueError):
                pass
        for item_id in ids:
            try:
                info = self.get_item_type_info(item_id)
            except Exception:  # fail-open: an unavailable catalog cannot block painting
                continue
            if bool(info.get("unpassable")):
                return True
        return False

    def apply_doodad_brush(self, proposal: Any) -> CoreOperationResult:
        if not getattr(proposal, "valid", False):
            return CoreOperationResult(False, "Doodad proposal invalid", proposal)
        candidates = tuple(getattr(proposal, "candidates", ()) or ())
        if not candidates:
            return CoreOperationResult(False, "Doodad proposal has no candidates", proposal)
        definition = getattr(proposal, "brush_definition", None)
        on_blocking = bool(getattr(definition, "on_blocking", False))
        on_duplicate = bool(getattr(definition, "on_duplicate", False))
        # RME allows both gates to be forced with alt/Shift (editor.cpp:1423-1467).
        force = bool(getattr(proposal, "force_placement", False))
        doodad_ids = {
            int(item_id)
            for item_id in (getattr(definition, "doodad_ids", ()) or ())
            if item_id is not None
        }
        groups: dict[str, list[Any]] = {}
        order: list[str] = []
        for index, candidate in enumerate(candidates):
            key = getattr(candidate, "group", "") or f"single:{index}"
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(candidate)
        accepted: list[Any] = []
        skipped_blocked = 0
        skipped_duplicate = 0
        for key in order:
            group = groups[key]
            stacks = [self.get_tile_stack(c.coord.x, c.coord.y, c.coord.z) for c in group]
            if not (on_blocking or force) and any(self._tile_is_blocking(stack) for stack in stacks):
                skipped_blocked += len(group)
                continue
            if not (on_duplicate or force) and any(
                any(item_id in doodad_ids for item_id in self._stack_item_ids(stack))
                for stack in stacks
            ):
                skipped_duplicate += len(group)
                continue
            accepted.extend(group)
        for candidate in accepted:
            coord = candidate.coord
            stack = self.get_tile_stack(coord.x, coord.y, coord.z)
            item = {
                "id": candidate.item_id,
                "role": "doodad",
                "source": candidate.source_brush_id,
                "decorative": True,
            }
            self._tile_stacks[(coord.x, coord.y, coord.z)] = TileStack(
                coord=stack.coord,
                ground_id=stack.ground_id,
                items=tuple(stack.items) + (item,),
                creature=stack.creature,
                spawn=stack.spawn,
                house_id=stack.house_id,
                zone=stack.zone,
                flags=stack.flags,
                walkable=stack.walkable,
                protection_zone=stack.protection_zone,
            )
            self._mark_changed(coord)
        accepted_coords = tuple(dict.fromkeys(candidate.coord for candidate in accepted))
        diagnostics: list[str] = [
            f"doodad_commit_applied: tiles={len(accepted)}",
            (
                "doodad_gate: "
                f"on_blocking={on_blocking} on_duplicate={on_duplicate} alt={force} "
                f"skipped_blocked={skipped_blocked} skipped_duplicate={skipped_duplicate}"
            ),
            f"dirty_chunks: {tuple(getattr(proposal, 'dirty_chunks', ()) or ())}",
            "preserved_metadata_fields=ground,items,creature,flags,house_id,spawn,zone,protection_zone",
        ]
        self._diagnostics.extend(diagnostics)
        payload = {
            "affected_coords": accepted_coords,
            "dirty_chunks": tuple(getattr(proposal, "dirty_chunks", ()) or ()),
            "diagnostics": tuple(diagnostics),
        }
        return CoreOperationResult(True, "Doodad proposal applied", payload)

    def erase_tiles(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        coords = list(coords)
        previous = [(coord, self._tiles.get((coord.x, coord.y, coord.z))) for coord in coords]
        for coord in coords:
            self._tiles.pop((coord.x, coord.y, coord.z), None)
            self._tile_stacks.pop((coord.x, coord.y, coord.z), None)
            self._mark_changed(coord)
        self._undo.append(("erase", previous))
        self._redo.clear()
        self._validation_state = "dirty"
        self._diagnostics.append(f"Edit accepted: erased {len(coords)} tile(s)")
        return CoreOperationResult(True, f"Erased {len(coords)} tile(s)")

    def clear_modified_state(self) -> CoreOperationResult:
        """Clear modified-tile marks (RME Editor::clearModifiedTileState).

        Same effect as closing and reopening the map for the
        "Only show modified" view: drops the 16x16 changed-chunk marks.
        Undo history is untouched, exactly like upstream.
        """
        changed = getattr(self, "_changed_chunks", None)
        if changed is None:
            return CoreOperationResult(False, "Engine tracks no modified state")
        changed.clear()
        self._diagnostics.append("Modified tile state cleared")
        return CoreOperationResult(True, "Modified state cleared")

    def fill_area(self, bounds: tuple[int, int, int, int], z: int, brush: BrushData) -> CoreOperationResult:
        min_x, min_y, max_x, max_y = bounds
        coords = tuple(TileCoord(x, y, z) for y in range(min_y, max_y) for x in range(min_x, max_x))
        return self.paint_brush(coords, brush)

    def replace_tile(self, coord: TileCoord, brush: BrushData) -> CoreOperationResult:
        erase = self.erase_tiles((coord,))
        if not erase.ok:
            return erase
        return self.paint_brush((coord,), brush)

    def undo(self) -> CoreOperationResult:
        if not self._undo:
            return CoreOperationResult(False, "Nothing to undo")
        op = self._undo.pop()
        if op[0] == "atomic":
            before = op[1]
            after = op[2]
            changed_keys = tuple(key for key, _stack in before.tile_stacks if dict(before.tile_stacks).get(key) != dict(after.tile_stacks).get(key))
            self._restore_snapshot_state(before, restore_history=False)
            try:
                self._after_atomic_state(before, changed_keys)
            except Exception as exc:  # noqa: BLE001
                self._restore_snapshot_state(after, restore_history=False)
                self._undo.append(op)
                return CoreOperationResult(False, f"Atomic undo bridge failed: {exc}", blocker="RME-MUTATION-BRIDGE")
            self._redo.append(op)
            for key, _stack in before.tile_stacks:
                self._mark_changed(TileCoord(*key))
            self._diagnostics.append("Atomic undo completed")
            return CoreOperationResult(
                True,
                "Atomic undo completed",
                tuple(TileCoord(*key) for key in changed_keys),
            )
        redo_state = (
            op[0],
            [
                (coord, copy.deepcopy(self._tiles.get((coord.x, coord.y, coord.z))))
                for coord, _sprite in op[1]
            ],
        )
        self._restore_previous(op)
        self._redo.append(redo_state)
        for coord, _sprite in op[1]:
            self._mark_changed(coord)
        self._diagnostics.append("Undo completed")
        return CoreOperationResult(True, "Undo completed", tuple(coord for coord, _sprite in op[1]))

    def redo(self) -> CoreOperationResult:
        if self._redo and self._redo[-1][0] == "atomic":
            op = self._redo.pop()
            after = op[2]
            before = op[1]
            changed_keys = tuple(key for key, _stack in after.tile_stacks if dict(before.tile_stacks).get(key) != dict(after.tile_stacks).get(key))
            self._restore_snapshot_state(after, restore_history=False)
            try:
                self._after_atomic_state(after, changed_keys)
            except Exception as exc:  # noqa: BLE001
                self._restore_snapshot_state(before, restore_history=False)
                self._redo.append(op)
                return CoreOperationResult(False, f"Atomic redo bridge failed: {exc}", blocker="RME-MUTATION-BRIDGE")
            self._undo.append(op)
            for key, _stack in after.tile_stacks:
                self._mark_changed(TileCoord(*key))
            self._diagnostics.append("Atomic redo completed")
            return CoreOperationResult(
                True,
                "Atomic redo completed",
                tuple(TileCoord(*key) for key in changed_keys),
            )
        if not self._redo:
            return CoreOperationResult(False, "Nothing to redo")
        op = self._redo.pop()
        undo_state = (
            op[0],
            [
                (coord, copy.deepcopy(self._tiles.get((coord.x, coord.y, coord.z))))
                for coord, _sprite in op[1]
            ],
        )
        self._restore_previous(op)
        self._undo.append(undo_state)
        for coord, _sprite in op[1]:
            self._mark_changed(coord)
        self._diagnostics.append("Redo completed")
        return CoreOperationResult(True, "Redo completed", tuple(coord for coord, _sprite in op[1]))

    def change_floor(self, z: int) -> CoreOperationResult:
        requested = z
        z = max(0, min(15, z))
        self._floor = z
        self._metadata = MapMetadata(
            self._metadata.width,
            self._metadata.height,
            self._metadata.floor_min,
            self._metadata.floor_max,
            z,
            self._metadata.towns,
            self._metadata.houses,
            self._metadata.spawns,
            self._metadata.waypoints,
            self._validation_state,
            self._metadata.source_path,
        )
        if requested != z:
            self._diagnostics.append(f"Floor clamped: {requested} -> {z}")
            return CoreOperationResult(True, f"Floor clamped to {z}", z)
        self._diagnostics.append(f"Floor changed: {z}")
        return CoreOperationResult(True, f"Floor changed to {z}", z)

    def run_blueprint(self, blueprint_id: str, params: dict[str, Any] | None = None) -> CoreOperationResult:
        return CoreOperationResult(False, "Blueprint execution requires certified Core mode")

    def generate_region(self, prompt: str) -> CoreOperationResult:
        return CoreOperationResult(False, "Region generation requires certified Core mode")

    def validate_selection(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        coords = list(coords)
        min_x, min_y, max_x, max_y = self._bounds
        ok = all(min_x <= c.x < max_x and min_y <= c.y < max_y and 0 <= c.z <= 15 for c in coords)
        self._validation_state = "valid" if ok else "invalid"
        return CoreOperationResult(ok, "Selection valid" if ok else "Selection outside map bounds")

    def validate_tile_placement(self, x: int, y: int, z: int, brush: BrushData) -> CoreOperationResult:
        if brush.tile_id is None:
            self._validation_state = "invalid"
            return CoreOperationResult(False, "Invalid placement: brush has no tile/item id")
        return self.validate_selection((TileCoord(x, y, z),))

    def validate_world_region(self, bounds: tuple[int, int, int, int]) -> CoreOperationResult:
        min_x, min_y, max_x, max_y = bounds
        bmin_x, bmin_y, bmax_x, bmax_y = self._bounds
        ok = bmin_x <= min_x <= max_x <= bmax_x and bmin_y <= min_y <= max_y <= bmax_y
        self._validation_state = "valid" if ok else "invalid"
        return CoreOperationResult(ok, "World region valid" if ok else "World region outside map bounds")

    def get_validation_state(self) -> str:
        return self._validation_state

    def get_selection_properties(self, coords: Iterable[TileCoord]) -> SelectionProperties:
        return SelectionProperties(tuple(self.get_tile_stack(c.x, c.y, c.z) for c in coords))

    def move_selection(self, coords: Iterable[TileCoord], dx: int, dy: int, dz: int = 0) -> CoreOperationResult:
        coords = list(coords)
        if not coords:
            return CoreOperationResult(False, "Selection move rejected: empty selection")
        coord_keys = {(coord.x, coord.y, coord.z) for coord in coords}
        targets = [TileCoord(coord.x + dx, coord.y + dy, coord.z + dz) for coord in coords]
        for coord, target in zip(coords, targets):
            if self.get_tile_stack(coord.x, coord.y, coord.z).ground_id is None and not self.get_tile_stack(coord.x, coord.y, coord.z).items:
                return CoreOperationResult(False, "Selection move rejected: source tile is empty")
            if not self.validate_selection((target,)).ok:
                return CoreOperationResult(False, "Selection move rejected by validation")
            target_stack = self.get_tile_stack(target.x, target.y, target.z)
            occupied = target_stack.ground_id is not None or bool(target_stack.items) or target_stack.creature is not None or target_stack.spawn is not None
            if occupied and (target.x, target.y, target.z) not in coord_keys:
                return CoreOperationResult(False, "Selection move rejected: destination occupied")
        moved: list[tuple[TileCoord, TileStack]] = []
        previous: list[tuple[TileCoord, SpriteEntry | None]] = []
        for coord, target in zip(coords, targets):
            stack = self.get_tile_stack(coord.x, coord.y, coord.z)
            moved.append((target, stack))
            previous.append((coord, self._tiles.get((coord.x, coord.y, coord.z))))
            previous.append((target, self._tiles.get((target.x, target.y, target.z))))
            self._tile_stacks.pop((coord.x, coord.y, coord.z), None)
            self._tiles.pop((coord.x, coord.y, coord.z), None)
            self._mark_changed(coord)
        for target, stack in moved:
            new_stack = TileStack(
                target,
                stack.ground_id,
                stack.items,
                stack.creature,
                stack.spawn,
                stack.house_id,
                stack.zone,
                stack.flags,
                stack.walkable,
                stack.protection_zone,
            )
            self._tile_stacks[(target.x, target.y, target.z)] = new_stack
            if stack.ground_id is not None:
                self._tiles[(target.x, target.y, target.z)] = SpriteEntry(str(stack.ground_id), f"Tile {stack.ground_id}", "selection")
            self._mark_changed(target)
        self._undo.append(("move", previous))
        self._redo.clear()
        self._validation_state = "dirty"
        self._diagnostics.append(f"origin_chunk: {sorted({(coord.x // 16, coord.y // 16, coord.z) for coord in coords})}")
        self._diagnostics.append(f"destination_chunk: {sorted({(coord.x // 16, coord.y // 16, coord.z) for coord, _stack in moved})}")
        self._diagnostics.append(f"Selection moved: {len(coords)} tile(s)")
        return CoreOperationResult(True, "Selection moved", tuple(c for c, _s in moved))

    def copy_selection(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        coords = tuple(coords)
        # UN SOLO chunk bulk por piso: get_tile_stack por tile dispara una
        # extracción indexada 1x1 por tile y cada una re-escanea áreas de
        # 256x256 byte a byte -> O(n²) al copiar un rectángulo gigante o todo
        # el piso (mismo patrón que refresh_light_overlay y Clipboard.copy).
        if coords:
            by_floor: dict[int, list[TileCoord]] = {}
            for coord in coords:
                by_floor.setdefault(coord.z, []).append(coord)
            for floor, floor_coords in by_floor.items():
                floor_min_x = min(coord.x for coord in floor_coords)
                floor_min_y = min(coord.y for coord in floor_coords)
                floor_max_x = max(coord.x for coord in floor_coords)
                floor_max_y = max(coord.y for coord in floor_coords)
                try:
                    self.get_map_chunk(
                        floor_min_x,
                        floor_min_y,
                        floor,
                        floor_max_x - floor_min_x + 1,
                        floor_max_y - floor_min_y + 1,
                    )
                except Exception:
                    continue
        self._clipboard = [self.get_tile_stack(c.x, c.y, c.z) for c in coords]
        self._diagnostics.append(f"Selection copied: {len(self._clipboard)} tile(s)")
        return CoreOperationResult(True, "Selection copied", tuple(self._clipboard))

    def paste_selection(self, target: TileCoord) -> CoreOperationResult:
        if not self._clipboard:
            return CoreOperationResult(False, "Clipboard is empty")
        origin = self._clipboard[0].coord
        for stack in self._clipboard:
            coord = TileCoord(target.x + stack.coord.x - origin.x, target.y + stack.coord.y - origin.y, target.z)
            if not self.validate_selection((coord,)).ok:
                return CoreOperationResult(False, "Selection paste rejected by validation")
            pasted = TileStack(
                coord,
                stack.ground_id,
                stack.items,
                stack.creature,
                stack.spawn,
                stack.house_id,
                stack.zone,
                stack.flags,
                stack.walkable,
                stack.protection_zone,
            )
            self._tile_stacks[(coord.x, coord.y, coord.z)] = pasted
            if stack.ground_id is not None:
                self._tiles[(coord.x, coord.y, coord.z)] = SpriteEntry(str(stack.ground_id), f"Tile {stack.ground_id}", "selection")
            self._mark_changed(coord)
        self._diagnostics.append(f"Selection pasted: {len(self._clipboard)} tile(s)")
        return CoreOperationResult(True, "Selection pasted")

    def paste_tile_states(self, states: Iterable[TileState]) -> CoreOperationResult:
        states = tuple(states)
        if not states:
            return CoreOperationResult(False, "Clipboard paste rejected: no tile states")
        for state in states:
            validation = self.validate_selection((state.coord,))
            if not validation.ok:
                return CoreOperationResult(False, "Clipboard paste rejected by validation")
            stack = self.get_tile_stack(state.coord.x, state.coord.y, state.coord.z)
            occupied = stack.ground_id is not None or bool(stack.items) or stack.creature is not None or stack.spawn is not None
            if occupied:
                return CoreOperationResult(False, "Clipboard paste rejected: destination occupied")

        previous = [(state.coord, self._tiles.get((state.coord.x, state.coord.y, state.coord.z))) for state in states]
        for state in states:
            coord = state.coord
            stack = TileStack(
                coord=coord,
                ground_id=state.ground_id,
                items=tuple(state.items),
                creature=state.creature,
                spawn=state.spawn,
                house_id=state.house_id,
                flags=state.flags,
                walkable=state.walkable,
            )
            self._tile_stacks[(coord.x, coord.y, coord.z)] = stack
            if state.ground_id is not None:
                self._tiles[(coord.x, coord.y, coord.z)] = SpriteEntry(
                    str(state.ground_id),
                    f"Tile {state.ground_id}",
                    "clipboard",
                    self.asset_provider.sprite_ref_for_tile_id(state.ground_id),
                )
            else:
                self._tiles.pop((coord.x, coord.y, coord.z), None)
            self._mark_changed(coord)
        self._undo.append(("paste", previous))
        self._redo.clear()
        self._validation_state = "dirty"
        self._diagnostics.append(f"destination_chunk: {sorted({(state.coord.x // 16, state.coord.y // 16, state.coord.z) for state in states})}")
        self._diagnostics.append(f"Clipboard pasted: {len(states)} tile(s)")
        return CoreOperationResult(True, "Clipboard pasted", tuple(state.coord for state in states))

    def transform_tile_states(
        self,
        source_coords: Iterable[TileCoord],
        states: Iterable[TileState],
    ) -> CoreOperationResult:
        sources = tuple(source_coords)
        states = tuple(states)
        if not sources or not states:
            return CoreOperationResult(False, "Transform rejected: no tile states")
        source_keys = {(coord.x, coord.y, coord.z) for coord in sources}
        target_keys = {(state.coord.x, state.coord.y, state.coord.z) for state in states}
        for state in states:
            validation = self.validate_selection((state.coord,))
            if not validation.ok:
                return CoreOperationResult(False, "Transform rejected by validation")
            stack = self.get_tile_stack(state.coord.x, state.coord.y, state.coord.z)
            occupied = stack.ground_id is not None or bool(stack.items) or stack.creature is not None or stack.spawn is not None
            if occupied and (state.coord.x, state.coord.y, state.coord.z) not in source_keys:
                return CoreOperationResult(False, "Transform rejected: destination occupied")

        previous = [(coord, self._tiles.get((coord.x, coord.y, coord.z))) for coord in sources]
        previous.extend((state.coord, self._tiles.get((state.coord.x, state.coord.y, state.coord.z))) for state in states)
        for coord in sources:
            if (coord.x, coord.y, coord.z) not in target_keys:
                self._tile_stacks.pop((coord.x, coord.y, coord.z), None)
                self._tiles.pop((coord.x, coord.y, coord.z), None)
            self._mark_changed(coord)
        for state in states:
            coord = state.coord
            self._tile_stacks[(coord.x, coord.y, coord.z)] = TileStack(
                coord=coord,
                ground_id=state.ground_id,
                items=tuple(state.items),
                creature=state.creature,
                spawn=state.spawn,
                house_id=state.house_id,
                flags=state.flags,
                walkable=state.walkable,
            )
            if state.ground_id is not None:
                self._tiles[(coord.x, coord.y, coord.z)] = SpriteEntry(
                    str(state.ground_id),
                    f"Tile {state.ground_id}",
                    "transform",
                    self.asset_provider.sprite_ref_for_tile_id(state.ground_id),
                )
            else:
                self._tiles.pop((coord.x, coord.y, coord.z), None)
            self._mark_changed(coord)
        self._undo.append(("transform", previous))
        self._redo.clear()
        self._validation_state = "dirty"
        dirty = sorted(self._changed_chunks)
        self._diagnostics.append(f"dirty_chunks: {dirty}")
        self._diagnostics.append(f"Transform applied: {len(states)} tile(s)")
        return CoreOperationResult(True, "Transform applied", tuple(state.coord for state in states))

    def delete_selection(self, coords: Iterable[TileCoord], mode: str) -> CoreOperationResult:
        coords = tuple(coords)
        if not coords:
            return CoreOperationResult(False, "Delete rejected: empty selection")
        mode = "clear_tile_stack" if mode == "clear_selection" else mode
        valid_modes = {"clear_tile_stack", "clear_items_only", "clear_top_item", "clear_creatures_only"}
        if mode not in valid_modes:
            return CoreOperationResult(False, f"Delete rejected: invalid mode {mode}")
        validation = self.validate_selection(coords)
        if not validation.ok:
            return validation

        deleted: list[TileCoord] = []
        skipped: list[TileCoord] = []
        reasons: list[str] = []
        previous: list[tuple[TileCoord, SpriteEntry | None]] = []
        for coord in coords:
            stack = self.get_tile_stack(coord.x, coord.y, coord.z)
            previous.append((coord, self._tiles.get((coord.x, coord.y, coord.z))))
            if stack.protection_zone:
                skipped.append(coord)
                reasons.append(f"{coord.x},{coord.y},{coord.z}: protected")
                continue
            if stack.house_id is not None or stack.spawn is not None or stack.zone is not None:
                self._diagnostics.append(f"unsupported delete metadata preserved at {coord.x},{coord.y},{coord.z}")

            if mode == "clear_items_only":
                if not stack.items:
                    skipped.append(coord)
                    reasons.append(f"{coord.x},{coord.y},{coord.z}: no items")
                    continue
                new_stack = TileStack(
                    coord=coord,
                    ground_id=stack.ground_id,
                    items=(),
                    creature=stack.creature,
                    spawn=stack.spawn,
                    house_id=stack.house_id,
                    zone=stack.zone,
                    flags=stack.flags,
                    walkable=stack.walkable,
                    protection_zone=stack.protection_zone,
                )
            elif mode == "clear_top_item":
                if not stack.items:
                    skipped.append(coord)
                    reasons.append(f"{coord.x},{coord.y},{coord.z}: no top item")
                    continue
                new_stack = TileStack(
                    coord=coord,
                    ground_id=stack.ground_id,
                    items=tuple(stack.items[:-1]),
                    creature=stack.creature,
                    spawn=stack.spawn,
                    house_id=stack.house_id,
                    zone=stack.zone,
                    flags=stack.flags,
                    walkable=stack.walkable,
                    protection_zone=stack.protection_zone,
                )
            elif mode == "clear_creatures_only":
                if stack.creature is None:
                    skipped.append(coord)
                    reasons.append(f"{coord.x},{coord.y},{coord.z}: no creature")
                    continue
                new_stack = TileStack(
                    coord=coord,
                    ground_id=stack.ground_id,
                    items=stack.items,
                    creature=None,
                    spawn=stack.spawn,
                    house_id=stack.house_id,
                    zone=stack.zone,
                    flags=stack.flags,
                    walkable=stack.walkable,
                    protection_zone=stack.protection_zone,
                )
            else:
                if stack.ground_id is None and not stack.items and stack.creature is None:
                    skipped.append(coord)
                    reasons.append(f"{coord.x},{coord.y},{coord.z}: empty")
                    continue
                new_stack = TileStack(
                    coord=coord,
                    ground_id=None,
                    items=(),
                    creature=None,
                    spawn=stack.spawn,
                    house_id=stack.house_id,
                    zone=stack.zone,
                    flags=stack.flags,
                    walkable=True,
                    protection_zone=stack.protection_zone,
                )

            self._tile_stacks[(coord.x, coord.y, coord.z)] = new_stack
            if new_stack.ground_id is None:
                self._tiles.pop((coord.x, coord.y, coord.z), None)
            else:
                self._tiles[(coord.x, coord.y, coord.z)] = SpriteEntry(
                    str(new_stack.ground_id),
                    f"Tile {new_stack.ground_id}",
                    "delete",
                    self.asset_provider.sprite_ref_for_tile_id(new_stack.ground_id),
                )
            self._mark_changed(coord)
            deleted.append(coord)

        self._undo.append(("delete", previous))
        self._redo.clear()
        if deleted:
            self._validation_state = "dirty"
        self._diagnostics.append(f"tiles_requested: {len(coords)}")
        self._diagnostics.append(f"tiles_deleted: {len(deleted)}")
        self._diagnostics.append(f"tiles_skipped: {len(skipped)}")
        self._diagnostics.append(f"skipped_reasons: {reasons}")
        self._diagnostics.append(f"dirty_chunks: {sorted(self._changed_chunks)}")
        return CoreOperationResult(
            True,
            "Delete completed",
            {
                "deleted": tuple(deleted),
                "skipped": tuple(skipped),
                "skipped_reasons": tuple(reasons),
            },
        )

    def get_layers(self) -> tuple[LayerState, ...]:
        return tuple(self._layers.values())

    def set_layer_visible(self, layer: str, visible: bool) -> CoreOperationResult:
        current = self._layers.get(layer)
        if current is None:
            return CoreOperationResult(False, f"Unknown layer: {layer}")
        self._layers[layer] = LayerState(layer, visible, current.interactive)
        self._diagnostics.append(f"Layer visibility changed: {layer}={visible}")
        return CoreOperationResult(True, "Layer visibility updated", self._layers[layer])

    def run_critic(self) -> CoreOperationResult:
        return CoreOperationResult(True, "No certified critic in Null/Test mode")

    def query_knowledge(self, query: str) -> CoreOperationResult:
        return CoreOperationResult(False, "Knowledge query requires certified Core mode")

    def export_lua(self, destination: str) -> CoreOperationResult:
        self._export_state = "blocked"
        return CoreOperationResult(False, "Lua export blocked in Null/Test mode; certified export is required.", blocker="RULE-33-C")

    def propose_ai_changes(self, prompt: str) -> CoreOperationResult:
        proposal = AiProposal(str(uuid.uuid4()), prompt, {"prompt": prompt})
        self._proposals[proposal.id] = proposal
        self._ai_state = "proposal_ready"
        return CoreOperationResult(True, "AI proposal created in Null/Test mode", proposal)

    def approve_ai(self, proposal_id: str) -> CoreOperationResult:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            return CoreOperationResult(False, "Unknown AI proposal")
        self._proposals[proposal_id] = replace(proposal, status="approved")
        self._ai_state = "approved"
        return CoreOperationResult(True, "AI proposal approved")

    def finalize_ai_proposal(self, proposal_id: str, status: str) -> CoreOperationResult:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            return CoreOperationResult(False, "Unknown AI proposal", blocker="RME-AI-PROPOSAL-MISSING")
        if status not in {"approved", "rejected"}:
            return CoreOperationResult(False, f"Invalid AI proposal status: {status}")
        self._proposals[proposal_id] = replace(proposal, status=status)
        self._ai_state = status
        return CoreOperationResult(True, f"AI proposal {status}")

    def register_ai_proposal(self, proposal: AiProposal) -> CoreOperationResult:
        if not isinstance(proposal, AiProposal):
            return CoreOperationResult(False, "Invalid AI proposal registration")
        self._proposals[proposal.id] = proposal
        self._ai_state = "proposal_ready"
        return CoreOperationResult(True, "AI proposal registered", proposal)

    def materialize_ai_preview(self, proposal_id: str) -> CoreOperationResult:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            return CoreOperationResult(False, "Unknown AI proposal", blocker="RME-AI-PROPOSAL-MISSING")
        return CoreOperationResult(
            False,
            "AI proposal has no tile changes in Null/Test mode",
            blocker="RME-AI-DIFF-EMPTY",
        )

    def reject_ai(self, proposal_id: str) -> CoreOperationResult:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            return CoreOperationResult(False, "Unknown AI proposal")
        self._proposals[proposal_id] = replace(proposal, status="rejected")
        self._ai_state = "rejected"
        return CoreOperationResult(True, "AI proposal rejected")

    def get_statistics(self) -> dict[str, Any]:
        return {
            "tiles": len(self._tiles),
            "undo_depth": len(self._undo),
            "redo_depth": len(self._redo),
            "proposals": len(self._proposals),
            "assets": self.asset_provider.manifest(),
            "changed_chunks": sorted(self._changed_chunks),
        }

    def get_diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics)

    def _tile_state(self, coord: TileCoord) -> TileState | None:
        modified = (coord.x // 16, coord.y // 16, coord.z) in self._changed_chunks
        sprite = self._tiles.get((coord.x, coord.y, coord.z))
        if not sprite:
            stack = self._tile_stacks.get((coord.x, coord.y, coord.z))
            if stack is None:
                return None
            return TileState(
                coord=coord,
                ground_sprite=stack.ground_id,
                item_count=len(stack.items),
                walkable=stack.walkable,
                ground_id=stack.ground_id,
                items=stack.items,
                flags=stack.flags,
                house_id=stack.house_id,
                spawn=stack.spawn,
                creature=stack.creature,
                modified=modified,
                metadata=self._tile_metadata(stack),
            )
        stack = self._tile_stacks.get((coord.x, coord.y, coord.z))
        return TileState(
            coord=coord,
            ground_sprite=sprite,
            item_count=len(stack.items) if stack else 0,
            walkable=True if stack is None else stack.walkable,
            ground_id=int(sprite.id) if str(sprite.id).isdigit() else None,
            items=stack.items if stack else (),
            flags=stack.flags if stack else 0,
            house_id=stack.house_id if stack else None,
            spawn=stack.spawn if stack else None,
            creature=stack.creature if stack else None,
            modified=modified,
            metadata=self._tile_metadata(stack),
        )

    @staticmethod
    def _tile_metadata(stack: TileStack | None) -> tuple[tuple[str, Any], ...]:
        if stack is None:
            return ()
        return tuple(
            (key, value)
            for key, value in (
                ("zone", stack.zone),
                ("protection_zone", bool(stack.protection_zone)),
                ("flags", int(stack.flags)),
                ("house_id", stack.house_id),
            )
            if value is not None
        )

    def _restore_previous(self, op: tuple[str, list[tuple[TileCoord, SpriteEntry | None]]]) -> None:
        for coord, sprite in op[1]:
            key = (coord.x, coord.y, coord.z)
            if sprite is None:
                self._tiles.pop(key, None)
                self._tile_stacks.pop(key, None)
            else:
                self._tiles[key] = sprite
                self._tile_stacks[key] = TileStack(coord, int(sprite.id) if str(sprite.id).isdigit() else None)

    def _mark_changed(self, coord: TileCoord) -> None:
        self._changed_chunks.add((coord.x // 16, coord.y // 16, coord.z))


class NullCoreEngine(BaseWorkspaceEngine):
    mode = "Null"


class ProgressiveCoreEngine(BaseWorkspaceEngine):
    """Fail-closed proxy that warms the certified Core outside the Qt thread."""

    mode = "Certified"
    _OWN_PUBLIC = {
        "asset_provider", "mode",
        "start_background_initialization", "wait_for_initialization",
        "initialization_state", "is_ready", "engine_info", "get_status",
        "get_diagnostics", "get_statistics", "get_item_type_catalog",
    }
    _BLOCKED_WHILE_LOADING = {
        "load_project", "open_otbm", "save_project", "export_otbm", "export_lua",
        "replace_tile_stack", "paint_tiles", "paint_brush", "capture_edit_snapshot",
        "restore_edit_snapshot", "commit_edit_transaction", "erase_tiles", "fill_area",
        "replace_tile", "undo", "redo", "run_blueprint", "generate_region",
        "move_selection", "copy_selection", "paste_selection", "paste_tile_states",
        "transform_tile_states", "delete_selection", "propose_ai_changes", "approve_ai",
        "reject_ai", "run_critic", "query_knowledge",
        "new_document", "switch_document", "close_document_id",
    }

    def __init__(self, core_root: Path, asset_provider: AssetProvider) -> None:
        self._reserve_certified_core_namespace(core_root)
        super().__init__(asset_provider)
        self.core_root = core_root
        self._certified_target: CertifiedCoreAdapter | None = None
        self._initialization_lock = threading.RLock()
        self._initialization_done = threading.Event()
        self._initialization_thread: threading.Thread | None = None
        self._initialization_phase = "pending"
        self._initialization_error = ""
        self._initialization_started_at = 0.0
        self._initialization_elapsed_ms = 0.0
        self._diagnostics.append("Certified Core progressive initialization pending")

    @staticmethod
    def _reserve_certified_core_namespace(core_root: Path) -> None:
        """Reserve ``core`` for Agente RME before deferred UI imports can claim it."""
        resolved_root = core_root.resolve()
        loaded_core = sys.modules.get("core")
        if loaded_core is not None and getattr(loaded_core, "__file__", None):
            loaded_path = Path(loaded_core.__file__).resolve()
            if resolved_root not in loaded_path.parents:
                raise RuntimeError(
                    "Certified core package collision before warmup: 'core' is loaded from "
                    f"{loaded_path}; expected a module below {resolved_root}"
                )
        core_path = str(resolved_root)
        while core_path in sys.path:
            sys.path.remove(core_path)
        sys.path.insert(0, core_path)

    def __getattribute__(self, name: str) -> Any:
        if name.startswith("_") or name in object.__getattribute__(self, "_OWN_PUBLIC"):
            return super().__getattribute__(name)
        target = object.__getattribute__(self, "_certified_target")
        if target is not None and hasattr(target, name):
            return getattr(target, name)
        if name in object.__getattribute__(self, "_BLOCKED_WHILE_LOADING"):
            return lambda *_args, **_kwargs: CoreOperationResult(
                False,
                "Certified Core is still loading in the background",
                blocker="RME-CORE-WARMUP",
            )
        return super().__getattribute__(name)

    def __getattr__(self, name: str) -> Any:
        target = self._certified_target
        if target is not None:
            return getattr(target, name)
        raise AttributeError(name)

    def start_background_initialization(self) -> None:
        with self._initialization_lock:
            if self._initialization_thread is not None:
                return
            self._initialization_phase = "loading"
            self._initialization_started_at = time.perf_counter()
            thread = threading.Thread(
                target=self._initialize_certified_target,
                name="RMECertifiedCoreWarmup",
                daemon=True,
            )
            self._initialization_thread = thread
            thread.start()

    def _initialize_certified_target(self) -> None:
        logger.info("CORE_PROGRESSIVE_INITIALIZATION_BEGIN")
        try:
            appearance_thread = threading.Thread(
                target=self.asset_provider._appearance_provider.load,
                name="RMEAppearanceWarmup",
                daemon=True,
            )
            appearance_thread.start()
            target = CertifiedCoreAdapter(self.core_root, self.asset_provider)
            appearance_thread.join()
            elapsed = (time.perf_counter() - self._initialization_started_at) * 1000.0
            with self._initialization_lock:
                self._certified_target = target
                self._initialization_elapsed_ms = elapsed
                self._initialization_phase = "ready"
                self._diagnostics.append(f"Certified Core ready in {elapsed:.1f} ms")
            logger.info("CORE_PROGRESSIVE_INITIALIZATION_READY elapsed_ms=%.1f", elapsed)
        except Exception as exc:  # noqa: BLE001 - failure remains visible and fail-closed
            elapsed = (time.perf_counter() - self._initialization_started_at) * 1000.0
            with self._initialization_lock:
                self._initialization_elapsed_ms = elapsed
                self._initialization_phase = "error"
                self._initialization_error = f"{type(exc).__name__}: {exc}"
                self._last_blocker = "RME-CORE-INIT"
                self._diagnostics.append(f"Certified Core initialization failed: {self._initialization_error}")
            logger.exception("CORE_PROGRESSIVE_INITIALIZATION_FAILED elapsed_ms=%.1f", elapsed)
        finally:
            self._initialization_done.set()

    def wait_for_initialization(self, timeout: float | None = None) -> bool:
        return self._initialization_done.wait(timeout) and self.is_ready()

    def initialization_state(self) -> dict[str, Any]:
        with self._initialization_lock:
            return {
                "phase": self._initialization_phase,
                "ready": self._certified_target is not None,
                "error": self._initialization_error,
                "elapsed_ms": round(self._initialization_elapsed_ms, 3),
            }

    def is_ready(self) -> bool:
        return self._certified_target is not None

    def get_item_type_catalog(self):
        if not self.wait_for_initialization(180.0):
            state = self.initialization_state()
            raise RuntimeError(f"Certified ItemType catalog unavailable: {state.get('error') or state.get('phase')}")
        return self._certified_target.get_item_type_catalog()

    def engine_info(self) -> str:
        target = self._certified_target
        if target is not None:
            return target.engine_info()
        return f"Certified Core ({self._initialization_phase})"

    def get_status(self) -> CoreStatus:
        target = self._certified_target
        if target is not None:
            return target.get_status()
        base = super().get_status()
        blocker = self._last_blocker
        if self._initialization_phase in {"pending", "loading"}:
            blocker = "RME-CORE-WARMUP"
        return replace(
            base,
            mode="Certified",
            ready=False,
            validation_state=f"core {self._initialization_phase}",
            ai_state="loading" if self._initialization_phase == "loading" else "unavailable",
            blocker=blocker,
        )

    def get_diagnostics(self) -> tuple[str, ...]:
        target = self._certified_target
        if target is None:
            return tuple(self._diagnostics)
        return tuple(self._diagnostics) + tuple(target.get_diagnostics())

    def get_statistics(self) -> dict[str, Any]:
        target = self._certified_target
        stats = target.get_statistics() if target is not None else super().get_statistics()
        return {**stats, "progressive_core": self.initialization_state()}


class CertifiedCoreAdapter(BaseWorkspaceEngine):
    mode = "Certified"

    def __init__(self, core_root: Path = CERTIFIED_CORE_ROOT, asset_provider: AssetProvider | None = None) -> None:
        self.core_root = core_root
        super().__init__(asset_provider or AssetProvider())
        if not self.asset_provider.official_appearances_available():
            self._last_blocker = PMX07_ASSET_BLOCKER
            self._diagnostics.append(PMX07_ASSET_BLOCKER)
            raise RuntimeError(PMX07_ASSET_BLOCKER)
        self._planner = None
        self._agent_service = None
        self._otbm_service = None
        self._world_engine = None
        self._current_world_model = None
        self._otbm_index: dict[str, Any] = {}
        self._proposal_experiences: dict[str, str] = {}
        self._mutation_bridge: CertifiedMapMutationBridge | None = None
        self._item_type_catalog = None
        self._load_certified_core()

    def _load_certified_core(self) -> None:
        self._ensure_certified_core_importable()
        import core
        from core.editor.certified_otbm_service import CertifiedOTBMService
        from core.editor.item_type_flags import RMEItemTypeCatalog
        from core.editor.workspace_agent_service import WorkspaceAgentService
        from core.world_engine import Tile, WorldEngine

        core_file = Path(core.__file__).resolve()
        if self.core_root.resolve() not in core_file.parents:
            raise RuntimeError(f"Certified core package collision detected: {core_file}")
        self._agent_service = WorkspaceAgentService(
            self.core_root,
            asset_root=self.asset_provider.asset_root,
            material_root=self._versioned_material_root(),
            data_root=resolve_planner_data_root(WORKSPACE_ROOT),
        )
        self._planner = self._agent_service
        self._otbm_service = CertifiedOTBMService()
        self._world_engine = WorldEngine()
        self._mutation_bridge = CertifiedMapMutationBridge(Tile)
        self._item_type_catalog = self._load_item_type_catalog(RMEItemTypeCatalog)

    def _versioned_material_root(self) -> Path:
        """Material tree for the active client version (falls back to default)."""
        from workspace_core.asset_versions import active_material_root

        return active_material_root(WORKSPACE_ROOT)

    def _load_item_type_catalog(self, catalog_type):
        return catalog_type.load(
            self.core_root,
            appearances_path=self.asset_provider.appearances_path,
            material_root=self._versioned_material_root(),
        )

    def get_item_type_catalog(self):
        if self._item_type_catalog is None:
            from core.editor.item_type_flags import RMEItemTypeCatalog

            self._item_type_catalog = self._load_item_type_catalog(RMEItemTypeCatalog)
        audit = self._item_type_catalog.audit()
        if not audit.get("certified"):
            raise RuntimeError("Official appearances.dat did not produce a certified ItemType catalog")
        return self._item_type_catalog

    def get_item_type_info(self, item_id: int) -> dict[str, Any]:
        if self._item_type_catalog is None:
            from core.editor.item_type_flags import RMEItemTypeCatalog

            self._item_type_catalog = self._load_item_type_catalog(RMEItemTypeCatalog)
        item = self.get_item_type_catalog().get(int(item_id))
        text = _text_attributes_for(int(item_id))
        writeable = bool(getattr(item, "writeable", False) or text.get("writeable", False))
        readable = bool(
            getattr(item, "readable", False)
            or text.get("readable", False)
            or writeable
        )
        allow_dist_read = bool(
            getattr(item, "allow_dist_read", False) or text.get("allowdistread", False)
        )
        try:
            max_text_length = max(0, int(getattr(item, "max_text_length", 0) or 0))
        except (TypeError, ValueError):
            max_text_length = 0
        if not max_text_length:
            try:
                max_text_length = max(0, int(text.get("maxtextlen", 0) or 0))
            except (TypeError, ValueError):
                max_text_length = 0
        try:
            write_once = int(getattr(item, "write_once_item_id", 0) or 0)
        except (TypeError, ValueError):
            write_once = 0
        if not write_once:
            try:
                write_once = int(text.get("writeonceitemid", 0) or 0)
            except (TypeError, ValueError):
                write_once = 0
        return {
            "item_id": item.item_id,
            "name": item.name,
            "readable": readable,
            "writeable": writeable,
            "allow_dist_read": allow_dist_read,
            "max_text_length": max_text_length,
            "write_once_item_id": write_once,
            "unpassable": bool(getattr(item, "unpassable", False)),
            "flag_source": getattr(item, "flag_source", "unknown"),
        }

    def load_project(self, path: str | None = None) -> CoreOperationResult:
        """Create an empty certified document instead of a UI-only shell."""
        try:
            self._ensure_certified_core_importable()
            from core.world_engine import WorldModel

            world = WorldModel()
        except Exception as exc:  # noqa: BLE001 - a partial document is unsafe
            self._last_blocker = type(exc).__name__
            return CoreOperationResult(
                False,
                f"Certified project initialization failed: {type(exc).__name__}",
                blocker="RME-DOCUMENT-INIT",
            )
        self._tiles.clear()
        self._tile_stacks.clear()
        self._tile_stack_access.clear()
        self._tile_stack_access_clock = 0
        self._loaded_tile_regions.clear()
        self._world_dict.clear()
        self._undo.clear()
        self._redo.clear()
        self._changed_chunks.clear()
        self._pending_mutation_coords.clear()
        self._world_model = world
        self._current_world_model = world
        self._otbm_index.clear()
        self._project_path = path
        self._floor = 7
        self._bounds = (0, 0, DEFAULT_OTBM_MAP_SIZE, DEFAULT_OTBM_MAP_SIZE)
        self._visible_bounds = self._bounds
        self._metadata = MapMetadata(
            DEFAULT_OTBM_MAP_SIZE,
            DEFAULT_OTBM_MAP_SIZE,
            0,
            15,
            self._floor,
            validation_state="new",
            source_path=path,
        )
        self._validation_state = "new"
        self._export_state = "idle"
        self._last_blocker = None
        self._diagnostics.append(f"Certified empty document created: {path or '<memory>'}")
        return CoreOperationResult(True, "Certified project created", self._metadata)

    def _ensure_certified_core_importable(self) -> None:
        core_root = str(self.core_root)
        loaded_core = sys.modules.get("core")
        if loaded_core is not None and getattr(loaded_core, "__file__", None):
            loaded_path = Path(loaded_core.__file__).resolve()
            if self.core_root.resolve() not in loaded_path.parents:
                raise RuntimeError(
                    "Certified core package collision: 'core' is already loaded from "
                    f"{loaded_path}; expected a module below {self.core_root.resolve()}"
                )
        if core_root not in sys.path:
            sys.path.insert(0, core_root)

    def engine_info(self) -> str:
        return (
            "Certified Core - Agente RME "
            "(Mapper Planner -> Scene Graph -> RME Brush Engine -> QA -> OTBM)"
        )

    def _after_atomic_state(
        self,
        snapshot: MapEditSnapshot,
        changed_keys: tuple[tuple[int, int, int], ...],
    ) -> None:
        if not changed_keys:
            return
        world_model = self._mutation_world_model()
        if world_model is None or self._mutation_bridge is None:
            raise RuntimeError("Certified WorldModel mutation bridge is unavailable")
        stacks = dict(snapshot.tile_stacks)
        report = self._mutation_bridge.apply(
            world_model,
            ((key, stacks.get(key)) for key in changed_keys),
        )
        self._pending_mutation_coords.update(changed_keys)
        self._diagnostics.extend(report.diagnostics)
        self._diagnostics.append(f"pending_otbm_tile_patches={len(self._pending_mutation_coords)}")

    def _mutation_world_model(self):
        """Return the document model used by every certified edit transaction."""
        if self._current_world_model is not None:
            return self._current_world_model
        if self._world_model is not None:
            self._current_world_model = self._world_model
            self._diagnostics.append("certified_world_model_reference_restored")
            return self._current_world_model
        if self._project_path is not None:
            return None
        try:
            self._ensure_certified_core_importable()
            from core.world_engine import WorldModel

            self._world_model = WorldModel()
            self._current_world_model = self._world_model
            self._diagnostics.append("certified_empty_world_model_restored")
        except Exception as exc:  # noqa: BLE001 - mutation remains fail-closed
            self._diagnostics.append(
                f"certified_empty_world_model_restore_failed={type(exc).__name__}: {exc}"
            )
            return None
        return self._current_world_model

    def open_otbm(self, path: str) -> CoreOperationResult:
        # Anti-hammering first: bursts degrade to a clear error instead of
        # saturating CPU/memory/disk, even with garbage input.
        rate = self._open_rate_limiter.check()
        if not rate.ok:
            self._validation_state = "open failed"
            self._last_blocker = rate.blocker or "CORE-OTBM-RATELIMIT"
            self._diagnostics.append(f"OTBM open rate-limited: {rate.message}")
            return CoreOperationResult(False, rate.message, blocker=rate.blocker)
        # Strict pre-core gate (workspace_core/otbm_gate.py): magic + file
        # kind + size cap BEFORE the certified importer is touched. This is
        # the single choke point for UI, MCP (rme_open_map) and batch opens:
        # garbage never reaches mmap/index, no .rme-index.json sidecar is
        # written for rejected files, and error text carries no paths.
        from workspace_core.otbm_gate import prevalidate_otbm

        gate = prevalidate_otbm(path)
        if not gate.ok:
            self._validation_state = "open failed"
            self._last_blocker = gate.blocker or "CORE-OTBM-GATE"
            self._diagnostics.append(f"OTBM gate refused file: {gate.message}")
            return CoreOperationResult(False, gate.message, blocker=gate.blocker)
        try:
            self._ensure_certified_core_importable()
            from core.otbm import OTBMImporter
            from core.otbm.otbm_importer import OTBMNodeReader

            result = OTBMImporter(validate=True).import_file(path)
        except Exception as exc:  # noqa: BLE001 - certified importer owns parse/validation
            self._validation_state = "open failed"
            self._last_blocker = str(exc)
            self._diagnostics.append(f"Core blocker while opening OTBM: {exc}")
            return CoreOperationResult(False, f"Certified OTBM open failed: {exc}", blocker="CORE-OTBM-IMPORT")

        if not result.get("success"):
            message = result.get("error", "Certified OTBM import failed")
            self._validation_state = "open failed"
            self._last_blocker = str(message)
            self._diagnostics.append(f"Core blocker while opening OTBM: {message}")
            return CoreOperationResult(False, str(message), blocker="CORE-OTBM-IMPORT")

        self._project_path = path
        self._close_otbm_reader()
        try:
            self._otbm_reader = OTBMNodeReader(path)
            self._otbm_reader.__enter__()
        except Exception as exc:  # noqa: BLE001 - extraction has a safe fallback
            self._otbm_reader = None
            self._diagnostics.append(f"Persistent OTBM reader unavailable: {exc}")
        self._world_model = result.get("world_model")
        self._current_world_model = self._world_model
        self._world_dict = result.get("world_dict", {})
        self._otbm_index = self._world_dict.get("index", {}) if isinstance(self._world_dict, dict) else {}
        tile_area_count = len(self._otbm_index.get("tile_areas", ()) or ())
        self._diagnostics.append(f"otbm_index_loaded: tile_areas={tile_area_count}")
        self._diagnostics.append(f"tile_areas_detected: {tile_area_count}")
        self._reload_file_spawns(path)
        self._tiles.clear()
        self._tile_stacks.clear()
        self._loaded_tile_regions.clear()
        self._changed_chunks.clear()
        self._pending_mutation_coords.clear()
        # Indexed OTBM imports are intentionally lazy: materialising every
        # tile and resolving a sprite reference during open makes large maps
        # block before the viewport can render its first chunk. Chunks are
        # extracted on demand by get_map_chunk().
        if self._world_dict.get("rme_import_mode") != "indexed":
            self._index_world_model(self._world_model)
        else:
            self._diagnostics.append("indexed_import_lazy: world tile cache deferred to viewport chunks")
        map_info = result.get("map_info", {})
        stats = result.get("stats", {})
        self._update_metadata(path, map_info, stats)
        self._reload_file_houses(path)
        self._validation_state = "opened"
        self._diagnostics.append(f"Map opened: {path}")
        self._diagnostics.append(f"Imported tiles: {stats.get('tiles', len(self._tile_stacks))}")
        if self._world_dict.get("rme_import_mode") == "indexed":
            # Warm the block-grid area index now: building it lazily on the
            # first pan would stall the GUI exactly when fluidity matters.
            try:
                self._area_candidates(0, 0, 0, 1, 1)
                self._diagnostics.append("area_spatial_index: ready")
            except Exception as exc:
                self._diagnostics.append(f"area_spatial_index skipped: {exc}")
        sprite_blocker = self.asset_provider.manifest().get("sprite_blocker")
        if sprite_blocker:
            self._diagnostics.append(sprite_blocker)
        return CoreOperationResult(True, "Certified OTBM opened", self._metadata)

    def get_map_index_stats(self) -> dict[str, Any]:
        return dict(self._otbm_index)

    def _area_candidates(self, x: int, y: int, z: int, width: int, height: int
                         ) -> list[dict[str, Any]]:
        """Tile areas overlapping one chunk request, in index order.

        The certified reader tests every passed area in Python
        (overlaps() per entry), so handing it all 250k+ index areas costs
        ~1s per chunk request before parsing a single tile. Areas tile a
        256-px block grid (base_x/base_y always multiples of 256), hence a
        (z, block-x, block-y) bucket lookup returns a superset of the
        reader's own overlap test with identical relative order — the
        reader still applies its exact filter, so results cannot change.
        """
        areas = self._otbm_index.get("tile_areas", ()) or ()
        key = (self._project_path, len(areas))
        cached = getattr(self, "_area_spatial_key", None)
        if cached != key:
            buckets: dict[tuple[int, int, int], list[int]] = {}
            for position, area in enumerate(areas):
                try:
                    bucket = (
                        int(area.get("z", -1)),
                        int(area.get("base_x", 0)) // 256,
                        int(area.get("base_y", 0)) // 256,
                    )
                except (TypeError, ValueError, AttributeError):
                    continue
                buckets.setdefault(bucket, []).append(position)
            self._area_spatial = (list(areas), buckets)
            self._area_spatial_key = key
        entries, buckets = self._area_spatial
        positions: list[int] = []
        for bx in range((int(x) - 255) // 256, (int(x) + int(width) - 1) // 256 + 1):
            for by in range((int(y) - 255) // 256, (int(y) + int(height) - 1) // 256 + 1):
                positions.extend(buckets.get((int(z), bx, by), ()))
        positions.sort()
        return [entries[position] for position in positions]

    def get_map_chunk(self, x: int, y: int, z: int, width: int, height: int) -> MapChunk:
        if self._project_path and self._world_dict.get("rme_import_mode") == "indexed":
            # Clamp absurd chunk requests before extraction: OTBM maps top
            # out at DEFAULT_OTBM_MAP_SIZE, and downstream traversal already
            # caps nodes/bytes. Without this, a single crafted request could
            # ask for billions of tiles.
            clamped_w = max(1, min(int(width), DEFAULT_OTBM_MAP_SIZE))
            clamped_h = max(1, min(int(height), DEFAULT_OTBM_MAP_SIZE))
            if (clamped_w, clamped_h) != (int(width), int(height)):
                self._diagnostics.append(
                    f"chunk_clamped: requested={width}x{height} served={clamped_w}x{clamped_h}"
                )
            width, height = clamped_w, clamped_h
            started = time.perf_counter()
            # Multi-doc switches rebuild chunks from another file: refresh the
            # file-spawn overlay when the project changed (no-op otherwise).
            self._reload_file_spawns(self._project_path)
            self._diagnostics.append(
                f"chunk_requested: x={x} y={y} z={z} w={width} h={height} "
                "max_nodes=250000 max_bytes=32000000"
            )
            try:
                self._ensure_certified_core_importable()
                from core.otbm import OTBMImporter

                max_tiles = max(width * height, 1)
                if self._otbm_reader is not None:
                    chunk = self._otbm_reader.extract_chunk_indexed(
                        x, y, z, width, height,
                        self._area_candidates(x, y, z, width, height),
                        max_tiles=max_tiles,
                    )
                else:
                    chunk = OTBMImporter(validate=False).get_chunk(
                        self._project_path, x, y, z, width, height,
                        max_tiles=max_tiles, max_nodes=250000,
                        max_bytes=32_000_000,
                        tile_areas=self._area_candidates(x, y, z, width, height),
                    )
            except Exception as exc:  # noqa: BLE001 - adapter fallback keeps UI stable
                self._diagnostics.append(f"Certified chunk extraction failed: {exc}")
                return super().get_map_chunk(x, y, z, width, height)

            raw = chunk
            chunk = self._wrap_raw_tiles(x, y, z, width, height, raw.get("tiles", []))
            self._remember_loaded_region(x, y, z, width, height)
            self._trim_tile_stack_cache()
            elapsed_ms = round((time.perf_counter() - started) * 1000, 3)
            self._diagnostics.append(
                f"Certified chunk loaded: x={x} y={y} z={z} tiles={len(chunk.tiles)}"
            )
            self._diagnostics.append(
                f"chunk_returned: x={x} y={y} z={z} tile_count={len(chunk.tiles)} elapsed_ms={elapsed_ms}"
            )
            self._diagnostics.append(f"chunk_tile_count: {len(chunk.tiles)}")
            self._diagnostics.append(f"chunk_elapsed_ms: {elapsed_ms}")
            if isinstance(raw, dict) and raw.get("truncated"):
                self._diagnostics.append(
                    f"chunk_truncated: x={x} y={y} z={z} max_tiles={max_tiles}"
                )
            if not chunk.tiles:
                self._diagnostics.append(
                    f"Certified chunk empty: x={x} y={y} z={z} w={width} h={height}"
                )
                self._diagnostics.append(
                    f"chunk_empty: x={x} y={y} z={z} w={width} h={height}"
                )
            return chunk
        return super().get_map_chunk(x, y, z, width, height)

    def async_extract_spec(self, x: int, y: int, z: int, width: int, height: int
                           ) -> dict[str, Any] | None:
        """Job spec for background chunk extraction (GUI-thread cheap).

        Returns path + prefiltered areas + limits for a worker-owned
        OTBMNodeReader, or None when the map is not in indexed mode (the
        caller must use the synchronous path). The worker touches no
        shared state; results come back through adopt_raw_tiles on the
        GUI thread.
        """
        if not (self._project_path and self._world_dict.get("rme_import_mode") == "indexed"):
            return None
        width = max(1, min(int(width), DEFAULT_OTBM_MAP_SIZE))
        height = max(1, min(int(height), DEFAULT_OTBM_MAP_SIZE))
        return {
            "path": str(self._project_path),
            "areas": self._area_candidates(x, y, z, width, height),
            "max_tiles": max(int(width) * int(height), 1),
        }

    def adopt_raw_tiles(self, x: int, y: int, z: int, width: int, height: int,
                        raw_tiles: list[dict[str, Any]]) -> MapChunk:
        """Wrap worker-extracted tiles (GUI thread only).

        Same TileStack/TileState/file-spawn/house construction as the
        synchronous path, sharing _wrap_raw_tiles; plus region + trim
        bookkeeping the sync path performs after wrapping.
        """
        chunk = self._wrap_raw_tiles(x, y, z, width, height, raw_tiles)
        self._remember_loaded_region(x, y, z, width, height)
        self._trim_tile_stack_cache()
        self._diagnostics.append(
            f"Certified chunk adopted: x={x} y={y} z={z} tiles={len(chunk.tiles)}"
        )
        return chunk

    def _wrap_raw_tiles(self, x: int, y: int, z: int, width: int, height: int,
                        raw_tiles: list[dict[str, Any]]) -> MapChunk:
        """Build TileStacks/TileStates from certified raw tile dicts.

        GUI-thread only: mutates _tile_stacks/_tiles, merges file spawns
        and resolves house ids — shared by the synchronous chunk path and
        background adoption so both paint pixel-identical tiles.
        """
        states: list[TileState] = []
        for tile in raw_tiles:
                coord = TileCoord(int(tile["x"]), int(tile["y"]), int(tile["z"]))
                ground_id = tile.get("ground")
                stack = TileStack(
                    coord=coord,
                    ground_id=int(ground_id) if ground_id is not None else None,
                    items=tuple(tile.get("items", ()) or ()),
                    flags=int(tile.get("flags", 0) or 0),
                    walkable=True,
                )
                # Indexed chunks carry whatever the importer attached; file
                # spawns overlay only empty slots (brush work always wins).
                creature = tile.get("creature")
                spawn = tile.get("spawn")
                if creature is not None:
                    stack = replace(stack, creature=creature)
                if spawn is not None:
                    stack = replace(stack, spawn=spawn)
                house_id = tile.get("house_id")
                if house_id is not None:
                    try:
                        stack = replace(stack, house_id=int(house_id))
                    except (TypeError, ValueError):
                        pass
                stack = merge_file_spawn(stack, self._file_spawns)
                key = (coord.x, coord.y, coord.z)
                # Chunk reads are also used by visual QA during an active
                # transaction. Never let the indexed OTBM source overwrite a
                # locally mutated stack before commit/export has recorded it.
                existing = self._tile_stacks.get(key)
                dirty_chunk = (coord.x // 16, coord.y // 16, coord.z) in self._changed_chunks
                if existing is not None and dirty_chunk:
                    stack = existing
                self._tile_stacks[key] = stack
                self._touch_tile_stack(key)
                states.append(
                    TileState(
                        coord=coord,
                        ground_sprite=None,
                        item_count=len(stack.items),
                        walkable=stack.walkable,
                        ground_id=stack.ground_id,
                        items=stack.items,
                        flags=stack.flags,
                        house_id=stack.house_id,
                        creature=stack.creature,
                        spawn=stack.spawn,
                        modified=(coord.x // 16, coord.y // 16, coord.z) in self._changed_chunks,
                        metadata=self._tile_metadata(stack),
                    )
                )
        return MapChunk(x, y, z, width, height, tuple(states))

    def get_tile_stack(self, x: int, y: int, z: int) -> TileStack:
        cached = self._tile_stacks.get((x, y, z))
        if cached is not None:
            self._touch_tile_stack((x, y, z))
            return cached
        if self._coordinate_is_loaded(x, y, z):
            return TileStack(TileCoord(x, y, z))
        self.get_map_chunk(x, y, z, 1, 1)
        return self._tile_stacks.get((x, y, z), TileStack(TileCoord(x, y, z)))

    def get_tile_state(self, coord: TileCoord) -> TileState | None:
        """Expose the certified tile-state view required by semantic gates."""
        return self._tile_state(coord)

    def _touch_tile_stack(self, key: tuple[int, int, int]) -> None:
        self._tile_stack_access_clock += 1
        self._tile_stack_access[key] = self._tile_stack_access_clock

    def _trim_tile_stack_cache(self) -> None:
        if len(self._tile_stacks) <= self._tile_stack_cache_limit:
            return
        protected = {
            key for key in self._tile_stacks
            if (key[0] // 16, key[1] // 16, key[2]) in self._changed_chunks
            or key in self._pending_mutation_coords
        }
        removable = sorted(
            (self._tile_stack_access.get(key, 0), key)
            for key in self._tile_stacks
            if key not in protected
        )
        remove_count = min(len(removable), len(self._tile_stacks) - self._tile_stack_cache_limit)
        for _access, key in removable[:remove_count]:
            self._tile_stacks.pop(key, None)
            self._tiles.pop(key, None)
            self._tile_stack_access.pop(key, None)
        if remove_count:
            self._diagnostics.append(f"tile_stack_cache_evicted: count={remove_count}")

    def _reload_file_spawns(self, path: str | None) -> None:
        """(Re)load <map>-monster.xml / <map>-npc.xml spawn sidecars.

        Upstream RME attaches spawns to tiles at load (tile->spawnMonster /
        tile->spawnNpc); without this, Show monster/npc spawns has nothing to
        display. Reloads only when the project path changed, so multi-doc
        switches and chunk reloads self-heal. Never raises: a missing or
        malformed sidecar yields an empty overlay plus diagnostics.
        """
        if path is not None and path == self._file_spawns_path:
            return
        self._file_spawns = {}
        self._file_spawns_path = path
        if not path:
            return
        try:
            from workspace_core.editor.spawn_sidecar_loader import parse_spawn_sidecars

            spawns, diagnostics = parse_spawn_sidecars(path)
        except Exception as exc:  # noqa: BLE001 - spawn overlay must never block open
            self._diagnostics.append(f"file_spawns_unavailable: {type(exc).__name__}: {exc}")
            return
        self._file_spawns = spawns
        for line in diagnostics:
            self._diagnostics.append(f"file_spawns: {line}")

    def _reload_file_houses(self, path: str | None) -> None:
        """Load the OTBM companion ``<map>-house.xml`` without inventing IDs."""
        if not path:
            return
        sidecar = Path(path).with_name(f"{Path(path).stem}-house.xml")
        if not sidecar.is_file():
            return
        try:
            from workspace_core.xml_guard import read_xml_guarded
            root = read_xml_guarded(sidecar, max_bytes=16 * 1024 * 1024, what="house sidecar")
        except (OSError, ValueError, ET.ParseError) as exc:
            self._diagnostics.append(f"file_houses_unavailable: {type(exc).__name__}: {exc}")
            return
        houses: list[dict[str, Any]] = []
        def _int_attr(node: Any, name: str) -> int:
            try:
                return int(node.get(name, "0") or 0)
            except (TypeError, ValueError):
                return 0
        for node in root.findall("house"):
            try:
                house_id = int(node.get("houseid", "0") or 0)
                entry_x = int(node.get("entryx", "0") or 0)
                entry_y = int(node.get("entryy", "0") or 0)
                entry_z = int(node.get("entryz", "0") or 0)
                if house_id <= 0:
                    continue
            except (TypeError, ValueError):
                continue
            houses.append({
                "id": house_id,
                "house_id": house_id,
                "name": str(node.get("name", "")).strip() or f"House {house_id}",
                "x": entry_x, "y": entry_y, "z": entry_z,
                "rent": _int_attr(node, "rent"),
                "town_id": _int_attr(node, "townid"),
                "size": _int_attr(node, "size"),
                "source": str(sidecar),
            })
        if not houses:
            return
        existing = tuple(self._metadata.houses or ())
        by_id = {int(value.get("house_id", value.get("id", 0)) or 0): value for value in existing if isinstance(value, dict)}
        by_id.update({value["house_id"]: value for value in houses})
        self._metadata = replace(self._metadata, houses=tuple(by_id.values()))
        self._diagnostics.append(f"file_houses_loaded: count={len(houses)} source={sidecar.name}")

    def _close_otbm_reader(self) -> None:
        reader = self._otbm_reader
        self._otbm_reader = None
        if reader is not None:
            try:
                reader.__exit__(None, None, None)
            except Exception as exc:  # noqa: BLE001 - cleanup must not mask close
                self._diagnostics.append(f"Persistent OTBM reader close failed: {exc}")

    def _remember_loaded_region(self, x: int, y: int, z: int, width: int, height: int) -> None:
        region = (int(x), int(y), int(x + width), int(y + height), int(z))
        if region not in self._loaded_tile_regions:
            self._loaded_tile_regions.append(region)
            if len(self._loaded_tile_regions) > 512:
                del self._loaded_tile_regions[: len(self._loaded_tile_regions) - 512]

    def _coordinate_is_loaded(self, x: int, y: int, z: int) -> bool:
        return any(
            floor == z and min_x <= x < max_x and min_y <= y < max_y
            for min_x, min_y, max_x, max_y, floor in reversed(self._loaded_tile_regions)
        )

    def save_project(self, path: str | None = None) -> CoreOperationResult:
        self._project_path = path or self._project_path
        if self._world_model is None:
            return CoreOperationResult(False, "No certified map is open")
        self._diagnostics.append(f"Project save accepted for certified state: {self._project_path or '<memory>'}")
        return CoreOperationResult(True, "Certified project state retained by adapter", self._metadata)

    def export_otbm(self, destination: str) -> CoreOperationResult:
        if self._world_engine is None or self._current_world_model is None or self._otbm_service is None:
            self._export_state = "blocked"
            return CoreOperationResult(False, "Export blocked: no certified world model is loaded.", blocker="RULE-33-C")
        target = Path(destination)
        try:
            indexed_source = bool(
                self._project_path
                and Path(self._project_path).is_file()
                and self._world_dict.get("rme_import_mode") == "indexed"
            )
            if not indexed_source:
                self._synchronize_new_world_model_for_export()
            patches = []
            if indexed_source:
                for key in sorted(self._pending_mutation_coords):
                    stack = self._tile_stacks.get(key)
                    patches.append(
                        {
                            "x": key[0],
                            "y": key[1],
                            "z": key[2],
                            "ground_id": stack.ground_id if stack else None,
                            "items": tuple(stack.items) if stack else (),
                            "flags": int(stack.flags) if stack else 0,
                            "house_id": stack.house_id if stack else None,
                        }
                    )
            report = self._otbm_service.export(
                self._current_world_model,
                target,
                source_path=self._project_path if indexed_source else None,
                patches=patches,
                quality_validator=(
                    None if indexed_source else self._world_engine.export_pipeline.validate_quality
                ),
                metadata=self._editor_metadata,
            )
            self._diagnostics.append(
                "certified_otbm_write: "
                f"mode={report.get('mode')} patches={report.get('patch_count', 0)} "
                f"bytes={report.get('output_size', target.stat().st_size)}"
            )
        except Exception as exc:  # noqa: BLE001 - certified validators decide export readiness
            self._export_state = "blocked"
            return CoreOperationResult(
                False,
                f"Certified export blocked: {exc}",
                blocker="RULE-33-C",
            )
        try:
            self._write_monster_sidecar(target)
        except Exception as exc:  # noqa: BLE001 - sidecar is part of the certified export bundle
            self._export_state = "blocked"
            return CoreOperationResult(False, f"Certified spawn sidecar export blocked: {exc}", blocker="RULE-33-C")
        self._export_state = "exported"
        self._project_path = str(target)
        self._pending_mutation_coords.clear()
        self._diagnostics.append(f"OTBM transactional export completed: {target}")
        learning: dict[str, Any] = {}
        if self._agent_service is not None:
            try:
                learning = self._agent_service.record_workspace_export(
                    target,
                    objective=f"Workspace edited map: {target.stem}",
                )
                self._diagnostics.append(
                    f"Workspace export experience: {learning.get('experience_id')} -> {learning.get('status')}"
                )
            except Exception as exc:  # noqa: BLE001 - valid export remains available if learning is offline.
                self._diagnostics.append(f"Workspace export learning failed: {exc}")
        return CoreOperationResult(
            True,
            "Certified transactional OTBM export completed",
            {"path": str(target), "experience_learning": learning},
        )

    def _write_monster_sidecar(self, target: Path) -> None:
        """Write the official RME companion file for certified monster spawns."""
        records: dict[tuple[int, int, int], dict[str, Any]] = dict(self._file_spawns)
        for (x, y, z), stack in self._tile_stacks.items():
            spawn = stack.spawn
            if not isinstance(spawn, dict) or str(spawn.get("kind", "monster")) != "monster":
                continue
            records[(int(x), int(y), int(z))] = dict(spawn)
        root = ET.Element("monsters")
        for (x, y, z), spawn in sorted(records.items()):
            candidates = tuple(str(value).strip() for value in (spawn.get("candidates") or ()) if str(value).strip())
            if not candidates:
                continue
            outer = ET.SubElement(root, "monster", {
                "name": candidates[0], "centerx": str(x), "centery": str(y), "centerz": str(z),
                "radius": str(max(1, int(spawn.get("radius", 1) or 1))),
            })
            for name in candidates:
                ET.SubElement(outer, "monster", {
                    "name": name, "x": "0", "y": "0", "z": "0",
                    "spawntime": str(max(1, min(3600, int(spawn.get("spawntime", 60) or 60)))),
                })
        sidecar = target.with_name(f"{target.stem}-monster.xml")
        ET.ElementTree(root).write(sidecar, encoding="utf-8", xml_declaration=True)
        self._diagnostics.append(f"certified_monster_sidecar_written: count={len(root)} path={sidecar}")

    def _synchronize_new_world_model_for_export(self) -> None:
        """Make the editable stacks authoritative for newly-created OTBM files."""
        if self._current_world_model is None or self._mutation_bridge is None:
            raise RuntimeError("Certified WorldModel mutation bridge is unavailable")
        entries = tuple(
            (key, stack)
            for key, stack in sorted(self._tile_stacks.items())
        )
        report = self._mutation_bridge.apply(self._current_world_model, entries)
        world_tiles = getattr(self._current_world_model, "tiles", {})
        for key, stack in entries:
            world_tile = world_tiles.get(f"{key[0]}:{key[1]}:{key[2]}")
            if stack.ground_id is None and not stack.items:
                if world_tile is not None:
                    raise RuntimeError(f"Erased tile remained synchronized at {key}")
                continue
            if world_tile is None:
                raise RuntimeError(f"Editable tile was not synchronized at {key}")
            if int(getattr(world_tile, "flags", 0)) != int(stack.flags):
                raise RuntimeError(f"Tile flags were not synchronized at {key}")
        self._diagnostics.extend(report.diagnostics)
        self._diagnostics.append(
            f"new_world_export_synchronized={len(entries)}"
        )

    def export_lua(self, destination: str) -> CoreOperationResult:
        if self._world_engine is None or self._current_world_model is None:
            self._export_state = "blocked"
            return CoreOperationResult(False, "Export blocked: no certified world model is loaded.", blocker="RULE-33-C")
        try:
            script = self._world_engine.export(self._current_world_model)
            Path(destination).write_text(script, encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            self._export_state = "blocked"
            self._diagnostics.append(f"Lua export blocked: {exc}")
            return CoreOperationResult(False, f"Certified Lua export blocked: {exc}", blocker="RULE-33-C")
        self._export_state = "exported"
        self._diagnostics.append(f"Lua export completed: {destination}")
        return CoreOperationResult(True, "Certified Lua export completed", destination)

    def generate_region(self, prompt: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Certified Mapper Planner service unavailable")
        try:
            report = self._agent_service.generate(prompt, output_name="workspace_generated.otbm")
            opened = self.open_otbm(str(report["output"]))
            if not opened.ok:
                return opened
        except Exception as exc:  # noqa: BLE001
            self._last_blocker = str(exc)
            return CoreOperationResult(False, f"Certified generation failed: {exc}")
        self._ai_state = "generated"
        self._validation_state = "pending export validation"
        return CoreOperationResult(
            True,
            "Certified region generated",
            {
                "tile_count": int(
                    report.get("materialization", {}).get(
                        "tile_count",
                        report.get("blueprint", {}).get("positions", 0),
                    )
                ),
                "pipeline": report.get("flow", ()),
                "output": report.get("output"),
                "report": report,
            },
        )

    def propose_ai_changes(self, prompt: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Certified Mapper Planner unavailable")
        try:
            plan = self._agent_service.propose(prompt)
        except Exception as exc:  # noqa: BLE001
            return CoreOperationResult(False, f"Certified Mapper Planner failed: {exc}")
        if not isinstance(plan, dict):
            return CoreOperationResult(
                False,
                "Certified Mapper Planner returned an invalid audit payload",
                blocker="RME-AI-INVALID-AUDIT",
            )
        if str(plan.get("status", "BLOCKED")).upper() != "PASS":
            hierarchy = plan.get("hierarchy", {})
            reason = hierarchy.get("reason") if isinstance(hierarchy, dict) else None
            detail = str(reason or "hierarchical plan did not pass certified validation")
            self._ai_state = "blocked"
            blocker = str(plan.get("blocker") or "RME-AI-PLANNER-BLOCKED")
            return CoreOperationResult(
                False,
                f"Certified Mapper Planner blocked the proposal: {detail}",
                payload=plan,
                blocker=blocker,
            )
        proposal = AiProposal(str(uuid.uuid4()), prompt, plan)
        self._proposals[proposal.id] = proposal
        self._ai_state = "proposal_ready"
        return CoreOperationResult(
            True,
            "Certified Mapper Planner proposal created; approval required",
            proposal,
        )

    def ai_provider_preferences(self) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            return CoreOperationResult(True, "AI provider preference loaded", self._agent_service.ai_preferences())
        except Exception as exc:  # noqa: BLE001 - local service boundary.
            return CoreOperationResult(False, f"AI provider preference unavailable: {exc}")

    def set_ai_provider_mode(self, mode: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            payload = self._agent_service.set_ai_mode(mode)
            return CoreOperationResult(True, "AI provider mode updated", payload)
        except Exception as exc:  # noqa: BLE001 - local service boundary.
            return CoreOperationResult(False, f"AI provider mode rejected: {exc}")

    def set_ai_provider_api_key(self, provider: str, api_key: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            payload = self._agent_service.set_ai_api_key(provider, api_key)
            return CoreOperationResult(True, "AI provider API key updated", payload)
        except Exception as exc:
            return CoreOperationResult(False, f"AI provider API key rejected: {exc}")

    def get_ai_provider_api_key_status(self, provider: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            payload = self._agent_service.get_ai_api_key_status(provider)
            return CoreOperationResult(True, "AI provider API key status", payload)
        except Exception as exc:
            return CoreOperationResult(False, f"AI provider API key status failed: {exc}")

    def test_ai_provider_connection(self, provider: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            payload = self._agent_service.test_ai_api_key(provider)
            return CoreOperationResult(True, "AI provider connection test", payload)
        except Exception as exc:
            return CoreOperationResult(False, f"AI provider connection test failed: {exc}")

    def get_ai_provider_capabilities(self, provider: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            payload = self._agent_service.get_ai_provider_capabilities(provider)
            return CoreOperationResult(True, "AI provider capabilities", payload)
        except Exception as exc:
            return CoreOperationResult(False, f"AI provider capabilities failed: {exc}")

    def get_active_ai_provider(self) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            payload = self._agent_service.get_active_ai_provider()
            return CoreOperationResult(True, "Active AI provider", payload)
        except Exception as exc:
            return CoreOperationResult(False, f"Active AI provider failed: {exc}")

    def list_ai_provider_models(self, provider: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            payload = self._agent_service.list_ai_models(provider)
            return CoreOperationResult(True, "AI provider models", payload)
        except Exception as exc:  # noqa: BLE001 - local service boundary.
            return CoreOperationResult(False, f"AI provider models failed: {exc}")

    def set_ai_provider_model(self, provider: str, model: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Local AI gateway unavailable")
        try:
            payload = self._agent_service.set_ai_model(provider, model)
            return CoreOperationResult(True, "AI provider model updated", payload)
        except Exception as exc:  # noqa: BLE001 - local service boundary.
            return CoreOperationResult(False, f"AI provider model rejected: {exc}")

    def finalize_ai_proposal(self, proposal_id: str, status: str) -> CoreOperationResult:
        result = super().finalize_ai_proposal(proposal_id, status)
        if not result.ok or self._agent_service is None:
            return result
        experience_id = self._proposal_experiences.get(proposal_id)
        if not experience_id:
            return result
        verdict = "PASS" if status == "approved" else "NEEDS_REPAIR"
        try:
            learning = self._agent_service.validate_experience(
                experience_id,
                verdict,
                validator="Workspace AI visual proposal review",
                notes=f"Proposal {status} by the Workspace user.",
                gate="workspace_proposal_review",
            )
        except Exception as exc:  # noqa: BLE001 - learning must not corrupt an atomic edit.
            self._diagnostics.append(f"Experience feedback persistence failed: {exc}")
            return result
        self._diagnostics.append(
            f"Experience feedback recorded: {experience_id} -> {learning.get('status', 'UNKNOWN')}"
        )
        return CoreOperationResult(
            True,
            result.message,
            {"experience_id": experience_id, "learning": learning},
        )

    def approve_ai(self, proposal_id: str) -> CoreOperationResult:
        return self.finalize_ai_proposal(proposal_id, "approved")

    def _prefetch_tile_blocks(self, coords: Iterable[tuple[int, int, int]], block: int = 256) -> int:
        """Load each indexed 256x256 source block once before per-tile reads."""
        if not (self._project_path and self._world_dict.get("rme_import_mode") == "indexed"):
            return 0
        block = max(1, int(block))
        blocks: set[tuple[int, int, int]] = set()
        for x, y, z in coords:
            x, y, z = int(x), int(y), int(z)
            if not self._coordinate_is_loaded(x, y, z):
                blocks.add(((x // block) * block, (y // block) * block, z))
        started = time.perf_counter()
        for bx, by, bz in sorted(blocks):
            self.get_map_chunk(bx, by, bz, block, block)
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info("AI_PREFETCH_BLOCKS blocks=%s elapsed_ms=%.1f", len(blocks), elapsed_ms)
        return len(blocks)

    def materialize_ai_preview(self, proposal_id: str) -> CoreOperationResult:
        proposal = self._proposals.get(proposal_id)
        if proposal is None:
            return CoreOperationResult(False, "Unknown AI proposal", blocker="RME-AI-PROPOSAL-MISSING")
        if self._agent_service is None:
            return CoreOperationResult(False, "Certified Mapper Planner unavailable")
        output: Path | None = None
        started = time.perf_counter()
        logger.info("AI_PREVIEW_BEGIN proposal=%s prompt_chars=%s", proposal_id[:8], len(proposal.prompt))
        try:
            report = self._agent_service.generate(
                proposal.prompt,
                output_name=f"ai_preview_{proposal_id}.otbm",
            )
            logger.info("AI_PREVIEW_STAGE generate_otbm elapsed_ms=%.1f", (time.perf_counter() - started) * 1000)
            learning = report.get("experience_learning", {})
            experience_id = str(learning.get("experience_id", ""))
            if experience_id:
                self._proposal_experiences[proposal_id] = experience_id
            output = Path(str(report["output"]))
            self._ensure_certified_core_importable()
            from core.otbm import OTBMImporter

            imported = OTBMImporter(validate=True).import_file(output)
            logger.info("AI_PREVIEW_STAGE import_otbm elapsed_ms=%.1f", (time.perf_counter() - started) * 1000)
            if not imported.get("success"):
                return CoreOperationResult(
                    False,
                    str(imported.get("error", "AI preview OTBM import failed")),
                    blocker="RME-AI-PREVIEW-IMPORT",
                )
            world_model = imported.get("world_model")
            world_dict = imported.get("world_dict", {})
            indexed_tiles: list[dict[str, Any]] = []
            index = world_dict.get("index", {}) if isinstance(world_dict, dict) else {}
            tile_areas = list(index.get("tile_areas", ()) or ()) if isinstance(index, dict) else []
            if world_dict.get("rme_import_mode") == "indexed" and tile_areas:
                importer = OTBMImporter(validate=False)
                seen_areas: set[tuple[int, int, int]] = set()
                for area in tile_areas:
                    area_key = (
                        int(area.get("base_x", 0)),
                        int(area.get("base_y", 0)),
                        int(area.get("z", 7)),
                    )
                    if area_key in seen_areas:
                        continue
                    seen_areas.add(area_key)
                    chunk = importer.get_chunk(
                        output,
                        area_key[0],
                        area_key[1],
                        area_key[2],
                        256,
                        256,
                        max_tiles=65_536,
                        tile_areas=tile_areas,
                    )
                    if chunk.get("truncated"):
                        raise RuntimeError(f"AI preview tile area was truncated: {area_key}")
                    indexed_tiles.extend(chunk.get("tiles", ()) or ())
            changes: list[dict[str, Any]] = []
            seen_tiles: set[tuple[int, int, int]] = set()
            source_tiles: Any = indexed_tiles or getattr(world_model, "tiles", {}).values()
            logger.info("AI_PREVIEW_STAGE read_tiles tiles=%s elapsed_ms=%.1f", len(source_tiles), (time.perf_counter() - started) * 1000)
            self._prefetch_tile_blocks(
                (int(tile["x"]), int(tile["y"]), int(tile["z"]))
                if isinstance(tile, dict)
                else (int(tile.x), int(tile.y), int(tile.z))
                for tile in source_tiles
            )
            compare_started = time.perf_counter()
            for tile in source_tiles:
                if isinstance(tile, dict):
                    coord = TileCoord(int(tile["x"]), int(tile["y"]), int(tile["z"]))
                    ground_id = tile.get("ground")
                    items = tuple(tile.get("items", ()) or ())
                    flags = int(tile.get("flags", 0) or 0)
                    creature = tile.get("creature")
                    spawn = tile.get("spawn")
                else:
                    coord = TileCoord(int(tile.x), int(tile.y), int(tile.z))
                    ground_id = self._ground_to_id(getattr(tile, "ground", None))
                    items = tuple(getattr(tile, "items", []) or ())
                    flags = int(getattr(tile, "flags", 0) or 0)
                    creature = getattr(tile, "creature", None)
                    spawn = getattr(tile, "spawn", None)
                tile_key = (coord.x, coord.y, coord.z)
                if tile_key in seen_tiles:
                    continue
                seen_tiles.add(tile_key)
                after = TileStack(
                    coord=coord,
                    ground_id=int(ground_id) if ground_id is not None else None,
                    items=items,
                    creature=creature,
                    spawn=spawn,
                    flags=flags,
                    walkable=True,
                    protection_zone=bool(flags & 1),
                )
                before = self.get_tile_stack(coord.x, coord.y, coord.z)
                if before != after:
                    changes.append({"x": coord.x, "y": coord.y, "z": coord.z, "after": after})
            logger.info("AI_PREVIEW_STAGE compare_tiles changed=%s elapsed_ms=%.1f", len(changes), (time.perf_counter() - compare_started) * 1000)
            from workspace_core.editor.stack_normalizer import normalize_changes

            normalize_started = time.perf_counter()
            changes, normalization = normalize_changes(changes, self.get_item_type_catalog())
            logger.info("AI_PREVIEW_END changed=%s normalize_ms=%.1f total_ms=%.1f", len(changes), (time.perf_counter() - normalize_started) * 1000, (time.perf_counter() - started) * 1000)
            return CoreOperationResult(
                True,
                f"Certified AI preview materialized: {len(changes)} changed tile(s)",
                {
                    "changes": tuple(changes),
                    "normalization": normalization,
                    "report": {
                        "flow": report.get("flow", ()),
                        "experience_learning": learning,
                    },
                },
            )
        except Exception as exc:  # noqa: BLE001 - preview must never mutate the active map
            return CoreOperationResult(False, f"Certified AI preview failed: {exc}", blocker="RME-AI-PREVIEW")
        finally:
            if output is not None and output.is_file():
                try:
                    output.unlink()
                except OSError as exc:
                    self._diagnostics.append(f"AI preview cleanup failed: {exc}")
            if output is not None:
                for suffix in ("house", "monster", "npc", "zones"):
                    sidecar = output.with_name(f"{output.stem}-{suffix}.xml")
                    try:
                        sidecar.unlink(missing_ok=True)
                    except OSError as exc:
                        self._diagnostics.append(
                            f"AI preview sidecar cleanup failed ({sidecar.name}): {exc}"
                        )

    def run_critic(self) -> CoreOperationResult:
        if self._world_engine is None or self._current_world_model is None:
            return CoreOperationResult(False, "No certified world model available for critic")
        try:
            review = self._world_engine.export_pipeline.validate_quality(self._current_world_model)
        except Exception as exc:  # noqa: BLE001
            self._validation_state = "critic blocked"
            return CoreOperationResult(
                False,
                f"Certified critic blocked export: {exc}",
                blocker="RULE-33-C",
            )
        self._validation_state = "critic passed"
        return CoreOperationResult(True, "Certified critic passed", review)

    def run_blueprint(self, blueprint_id: str, params: dict[str, Any] | None = None) -> CoreOperationResult:
        if self._world_engine is None:
            return CoreOperationResult(False, "Certified WorldEngine unavailable for blueprint")
        options = dict(params or {})
        try:
            self._ensure_certified_core_importable()
            from core.blueprints.blueprint_registry import BlueprintRegistry

            registry = BlueprintRegistry()
            loaded = registry.load_all(self.core_root / "data" / "blueprints")
            if loaded <= 0:
                return CoreOperationResult(
                    False, "No certified blueprints were found", blocker="RME-BLUEPRINT-CATALOG"
                )
            blueprint = registry.get(str(blueprint_id).strip())
            if blueprint is None:
                return CoreOperationResult(
                    False,
                    f"Unknown certified blueprint: {blueprint_id}",
                    blocker="RME-BLUEPRINT-ID",
                )
            validation = registry.validate(blueprint.name)
            if validation is None or not validation.passed:
                details = (
                    "; ".join(validation.errors[:3])
                    if validation is not None
                    else "validation unavailable"
                )
                return CoreOperationResult(
                    False,
                    f"Blueprint validation failed: {details}",
                    blocker="RME-BLUEPRINT-VALIDATION",
                )
            if not blueprint.is_tile_based:
                return CoreOperationResult(
                    False,
                    "Descriptive blueprint requires certified materialization before placement",
                    blocker="RME-BLUEPRINT-MATERIALIZATION",
                )

            min_x, min_y, max_x, max_y = self._visible_bounds
            base_x = int(options.get("x", min_x + max(0, (max_x - min_x - blueprint.width) // 2)))
            base_y = int(options.get("y", min_y + max(0, (max_y - min_y - blueprint.height) // 2)))
            floor = int(options.get("z", self._floor))
            replace_existing = bool(options.get("replace_existing", False))
            placements: list[tuple[TileCoord, TileStack, SpriteEntry]] = []
            seen: set[tuple[int, int, int]] = set()
            for tile in blueprint.tiles:
                coord = TileCoord(base_x + int(tile.x), base_y + int(tile.y), floor)
                key = (coord.x, coord.y, coord.z)
                if key in seen:
                    return CoreOperationResult(
                        False,
                        f"Blueprint contains duplicate tile at {key}",
                        blocker="RME-BLUEPRINT-DUPLICATE",
                    )
                seen.add(key)
                if not self.validate_selection((coord,)).ok:
                    return CoreOperationResult(
                        False,
                        f"Blueprint tile outside map bounds: {key}",
                        blocker="RME-BLUEPRINT-BOUNDS",
                    )
                ground_id = int(tile.ground)
                ground_ref = self.asset_provider.sprite_ref_for_tile_id(ground_id)
                if ground_id <= 0 or ground_ref is None:
                    return CoreOperationResult(
                        False,
                        f"Blueprint ground is not sprite-backed: {ground_id}",
                        blocker="RME-BLUEPRINT-ASSET",
                    )
                current = self.get_tile_stack(*key)
                occupied = current.ground_id is not None or bool(current.items)
                if occupied and not replace_existing:
                    return CoreOperationResult(
                        False,
                        f"Blueprint destination is occupied: {key}",
                        blocker="RME-BLUEPRINT-COLLISION",
                    )
                item_ids = [value for value in (tile.item, tile.decoration) if value is not None]
                items: list[dict[str, int]] = []
                for raw_item_id in item_ids:
                    item_id = int(raw_item_id)
                    if item_id <= 0 or self.asset_provider.sprite_ref_for_tile_id(item_id) is None:
                        return CoreOperationResult(
                            False,
                            f"Blueprint item is not sprite-backed: {item_id}",
                            blocker="RME-BLUEPRINT-ASSET",
                        )
                    items.append({"id": item_id})
                placements.append(
                    (
                        coord,
                        TileStack(
                            coord=coord,
                            ground_id=ground_id,
                            items=tuple(items),
                            spawn=copy.deepcopy(tile.spawn),
                            walkable=True,
                        ),
                        SpriteEntry(
                            str(ground_id),
                            f"Tile {ground_id}",
                            "blueprint",
                            ground_ref,
                        ),
                    )
                )

            snapshot_result = self.capture_edit_snapshot(
                coord for coord, _stack, _sprite in placements
            )
            if not snapshot_result.ok:
                return snapshot_result
            snapshot = snapshot_result.payload
            try:
                for coord, stack, sprite in placements:
                    key = (coord.x, coord.y, coord.z)
                    self._tile_stacks[key] = stack
                    self._tiles[key] = sprite
                    self._mark_changed(coord)
                committed = self.commit_edit_transaction(snapshot, f"Blueprint: {blueprint.name}")
                if not committed.ok:
                    self.restore_edit_snapshot(snapshot)
                    return committed
            except Exception:
                self.restore_edit_snapshot(snapshot)
                raise
            result = {
                "blueprint": blueprint.name,
                "tiles": len(placements),
                "origin": {"x": base_x, "y": base_y, "z": floor},
                "warnings": tuple(validation.warnings),
            }
        except (TypeError, ValueError, OverflowError) as exc:
            return CoreOperationResult(
                False,
                f"Invalid blueprint placement parameters: {exc}",
                blocker="RME-BLUEPRINT-PARAMS",
            )
        except ImportError as exc:
            return CoreOperationResult(
                False,
                f"Blueprint Engine not available in certified Core: {exc}",
                blocker="RME-BLUEPRINT-IMPORT",
            )
        except Exception as exc:  # noqa: BLE001
            self._last_blocker = type(exc).__name__
            return CoreOperationResult(
                False,
                f"Blueprint execution failed: {type(exc).__name__}",
                blocker="RME-BLUEPRINT-EXECUTION",
            )
        self._ai_state = "blueprint_ready"
        self._diagnostics.append(f"Blueprint executed: {blueprint_id}")
        return CoreOperationResult(True, "Blueprint executed through certified adapter", result)

    def query_knowledge(self, query: str) -> CoreOperationResult:
        if self._agent_service is None:
            return CoreOperationResult(False, "Certified Planner knowledge service unavailable")
        try:
            results = self._agent_service.planner.search_materials(query, 100)
        except Exception as exc:  # noqa: BLE001
            return CoreOperationResult(False, f"Knowledge query failed: {exc}")
        self._diagnostics.append(f"Knowledge query executed: {query[:60]}...")
        return CoreOperationResult(
            True,
            "Planner material knowledge query completed",
            {"query": query, "matches": results},
        )

    def _index_world_model(self, world_model: Any) -> None:
        if world_model is None:
            return
        for tile in getattr(world_model, "tiles", {}).values():
            coord = TileCoord(int(tile.x), int(tile.y), int(tile.z))
            ground_id = self._ground_to_id(getattr(tile, "ground", None))
            stack = TileStack(
                coord=coord,
                ground_id=ground_id,
                items=tuple(getattr(tile, "items", []) or ()),
                creature=getattr(tile, "creature", None),
                spawn=getattr(tile, "spawn", None),
                flags=int(getattr(tile, "flags", 0) or 0),
                walkable="wall" not in str(getattr(tile, "ground", "")).lower(),
                protection_zone=bool(int(getattr(tile, "flags", 0) or 0) & 1),
            )
            stack = merge_file_spawn(stack, self._file_spawns)
            self._tile_stacks[(coord.x, coord.y, coord.z)] = stack
            if ground_id is not None:
                self._tiles[(coord.x, coord.y, coord.z)] = SpriteEntry(
                    str(ground_id),
                    f"Tile {ground_id}",
                    "imported",
                    self.asset_provider.sprite_ref_for_tile_id(ground_id),
                )

    def _update_metadata(self, path: str, map_info: dict[str, Any], stats: dict[str, Any]) -> None:
        coords = list(self._tile_stacks)
        if coords:
            xs = [coord[0] for coord in coords]
            ys = [coord[1] for coord in coords]
            zs = [coord[2] for coord in coords]
            min_x, min_y, max_x, max_y = min(xs), min(ys), max(xs) + 1, max(ys) + 1
            floor_min, floor_max = min(zs), max(zs)
        elif self._otbm_index.get("tile_areas"):
            areas = self._otbm_index["tile_areas"]
            min_x = min(int(area.get("base_x", 0)) for area in areas)
            min_y = min(int(area.get("base_y", 0)) for area in areas)
            max_x = max(int(area.get("base_x", 0)) + 256 for area in areas)
            max_y = max(int(area.get("base_y", 0)) + 256 for area in areas)
            floors = set(stats.get("floors_detected") or self._otbm_index.get("stats", {}).get("floors_detected") or ())
            floor_min = min(floors) if floors else 0
            floor_max = max(floors) if floors else 15
        else:
            min_x, min_y = 0, 0
            max_x = int(map_info.get("width") or 64)
            max_y = int(map_info.get("height") or 64)
            floor_min, floor_max = 0, 15
        self._bounds = (min_x, min_y, max_x, max_y)
        visible_x, visible_y = min_x, min_y
        if self._otbm_index.get("tile_areas"):
            # The index already contains the authoritative map areas. Do not
            # materialize a 256x256 tile block merely to choose an opening
            # anchor: the first viewport render is intentionally chunk-local,
            # and MainWindow will prefer the primary town when one exists.
            first_area = max(
                self._otbm_index["tile_areas"],
                key=lambda area: int(area.get("estimated_tile_count", 0) or 0),
            )
            self._floor = int(first_area.get("z", self._floor))
            visible_x = int(first_area.get("base_x", min_x))
            visible_y = int(first_area.get("base_y", min_y))
            self._diagnostics.append(
                f"initial_view_anchor_from_index: x={visible_x} y={visible_y} z={self._floor}"
            )
        visible_x = min(max(min_x, visible_x), max(min_x, max_x - 40))
        visible_y = min(max(min_y, visible_y), max(min_y, max_y - 30))
        self._visible_bounds = (
            visible_x,
            visible_y,
            min(max_x, visible_x + 40),
            min(max_y, visible_y + 30),
        )
        self._diagnostics.append(f"initial_visible_bounds: {self._visible_bounds}")
        self._diagnostics.append(f"current_floor_from_index: {self._floor}")
        width = int(map_info.get("width") or (max_x - min_x))
        height = int(map_info.get("height") or (max_y - min_y))
        towns = tuple(self._world_dict.get("cities", ()) or ())
        spawns = tuple(self._world_dict.get("spawns", ()) or ())
        waypoints = tuple(self._world_dict.get("waypoints", ()) or ())
        self._metadata = MapMetadata(
            width=width,
            height=height,
            floor_min=floor_min,
            floor_max=floor_max,
            current_floor=self._floor,
            towns=towns,
            houses=(),
            spawns=spawns,
            waypoints=waypoints,
            validation_state=self._validation_state,
            source_path=path,
        )

    @staticmethod
    def _ground_to_id(ground: Any) -> int | None:
        try:
            return int(ground)
        except (TypeError, ValueError):
            return None


def load_core_engine(
    *,
    allow_null: bool | None = None,
    progressive: bool = True,
    start_progressive: bool = True,
) -> ICoreEngine:
    """Load the certified engine, failing closed unless Null mode is explicit."""
    core_root = resolve_certified_core_root(WORKSPACE_ROOT)
    asset_provider = AssetProvider(resolve_asset_root(WORKSPACE_ROOT))
    try:
        if progressive and os.environ.get("RME_WORKSPACE_EAGER_CORE") != "1":
            engine = ProgressiveCoreEngine(core_root, asset_provider)
            if start_progressive:
                engine.start_background_initialization()
                logger.info("Core certificado iniciando progresivamente")
            else:
                logger.info("Core certificado preparado para inicio progresivo diferido")
            return engine
        engine = CertifiedCoreAdapter(core_root, asset_provider)
        logger.info("Core certificado cargado: %s", engine.engine_info())
        return engine
    except Exception as exc:  # noqa: BLE001 - intentional UI preview fallback
        null_enabled = allow_null_core() if allow_null is None else allow_null
        if not null_enabled:
            raise RuntimeError(
                "Certified Core failed to initialize. NullCoreEngine is disabled. "
                "Set RME_WORKSPACE_ALLOW_NULL_CORE=1 only for UI development. "
                f"Detail: {exc}"
            ) from exc
        logger.warning("Explicit NullCoreEngine development mode enabled. Detail: %s", exc)
        engine = NullCoreEngine(asset_provider)
        if PMX07_ASSET_BLOCKER in str(exc):
            engine._last_blocker = PMX07_ASSET_BLOCKER
            engine._diagnostics.append(PMX07_ASSET_BLOCKER)
        return engine
