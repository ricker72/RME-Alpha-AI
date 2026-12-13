"""Hybrid client support — appearances-driven palettes without invented ids.

Call path (certified, no invented data):
  UI (Asset Profiles / Preferences / SetupDialog)
    -> workspace_core.startup.AssetValidator (validates user-selected folder)
    -> workspace_core.client_assets (owns appearances-*.dat location)
    -> workspace_core.rendering.appearance_provider.AppearanceProvider
       (protobuf parse of the real appearances-*.dat, categories 1-4)
    -> workspace_core.editor.brush_database / tileset_manager
       (filter materials to ids present in that .dat)

Dudantas matrix (https://github.com/dudantas/tibia-client/releases + /tags):
releases/tags observed 2026-09-30 are full OTClient builds, not hashes.
No appearances_sha256 is curated for them here on purpose: hashes must come
from the user's own client folder fingerprint (asset_versions.detect_*).
Each entry only maps tag -> material fallback tag. Filtering is always
dynamic against the selected appearances-*.dat (permissive: a brush stays
visible when at least one of its item ids exists; tilesets with zero visible
brushes are hidden).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable


# ---------------------------------------------------------------- dudantas
# Evidence: releases page lists these 10 tags (page 1; tags page confirms
# commits/dates). PR refs come from release notes text.
DUDANTAS_RELEASES: tuple[dict[str, str], ...] = (
    {"tag": "15.25.0a00a0", "version": "15.25", "label": "dudantas 15.25 OTClient",
     "note": "fix: preserve official asset payload bytes; latest 2026-07-03"},
    {"tag": "15.13.02dfc3", "version": "15.13", "label": "dudantas 15.13 OTClient",
     "note": "feat: client 15.13 #18; canary #3845-era; 2026-07-01"},
    {"tag": "15.11.c9d1cf", "version": "15.11", "label": "dudantas 15.11 OTClient",
     "note": "canary #3845 test; cache/ read-only; 2026-05-21"},
    {"tag": "15.00.249ccc", "version": "15.00", "label": "dudantas 15.00 OTClient",
     "note": "canary #3794 test; cache/ read-only; 2026-02-13"},
    {"tag": "14.12.95abf3", "version": "14.12", "label": "dudantas 14.12 OTClient",
     "note": "canary #3524 test; 2025-06-08"},
    {"tag": "14.05.70ce66", "version": "14.05", "label": "dudantas 14.05 OTClient",
     "note": "canary #3164 test; 2024-12-02"},
    {"tag": "13.40.93b0a1", "version": "13.40", "label": "dudantas 13.40 OTClient",
     "note": "canary #2802 test; 2024-11-22"},
    {"tag": "13.32.14520", "version": "13.32", "label": "dudantas 13.32 OTClient",
     "note": "canary #2110 test; 2024-01-22"},
    {"tag": "13.21.13839", "version": "13.21", "label": "dudantas 13.21 OTClient",
     "note": "canary #1523 test; 2023-09-12"},
    {"tag": "13.20.13560", "version": "13.20", "label": "dudantas 13.20 OTClient",
     "note": "canary #1269 test; 2023-07-20"},
)

_DUDANTAS_BY_TAG = {entry["tag"]: entry for entry in DUDANTAS_RELEASES}
_DUDANTAS_BY_VERSION = {entry["version"]: entry for entry in DUDANTAS_RELEASES}


def dudantas_support_matrix() -> list[dict[str, str]]:
    """Static tag table: no hashes, no ids — fallback mapping only."""
    from workspace_core.asset_versions import version_material_tag

    rows: list[dict[str, str]] = []
    for entry in DUDANTAS_RELEASES:
        tag = version_material_tag(entry["version"])
        rows.append(
            {
                "tag": entry["tag"],
                "version": entry["version"],
                "label": entry["label"],
                "source": "dudantas",
                "material_tag": tag or entry["version"],
                "material_fallback": "resources/materials (15.24 base) + hybrid filter",
                "note": entry["note"],
            }
        )
    return rows


def infer_dudantas_tag(folder: str | Path) -> dict[str, str] | None:
    """Best-effort tag hint from a folder name; never a version claim.

    Matches a full tag (``15.25.0a00a0``) or a bare ``major.minor``
    (``13.40``) inside the folder name. Returns the matrix entry or None.
    The authoritative version still comes from the .dat fingerprint.
    """
    name = str(folder).lower()
    for entry in DUDANTAS_RELEASES:
        if entry["tag"].lower() in name:
            return dict(entry)
    for entry in DUDANTAS_RELEASES:
        if entry["version"].lower() in name:
            return dict(entry)
    return None


# ------------------------------------------------------------ client scan
#: Subfolders searched (in order) before falling back to a full recursive
#: glob. Covers CipSoft ``assets/`` and OTClient ``cache/`` layouts in a
#: complete client folder selected by the user.
CLIENT_SCAN_SUBDIRS: tuple[str, ...] = ("assets", "cache", "content", "packages")


def find_client_appearances(client_root: str | Path) -> tuple[Path, ...]:
    """Every appearances-*.dat under a complete client folder, sorted."""
    from workspace_core.client_assets import find_client_appearances as _find

    root = Path(client_root).expanduser()
    return _find(root)


def resolve_client_asset_dir(client_root: str | Path) -> Path | None:
    """Asset dir owning the single appearances-*.dat for a client folder."""
    from workspace_core.client_assets import resolve_client_asset_dir as _resolve

    return _resolve(Path(client_root).expanduser())


@dataclass(frozen=True)
class HybridClientInventory:
    """File-level inventory of a user-selected complete client folder."""

    client_root: str
    asset_dir: str | None
    appearances: tuple[str, ...]
    catalog_found: bool
    sprite_sheets_declared: int
    sprite_files_present: int
    staticmapdata: int
    mapdata: int
    dudantas_hint: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "client_root": self.client_root,
            "asset_dir": self.asset_dir,
            "appearances": list(self.appearances),
            "catalog_found": self.catalog_found,
            "sprite_sheets_declared": self.sprite_sheets_declared,
            "sprite_files_present": self.sprite_files_present,
            "staticmapdata": self.staticmapdata,
            "mapdata": self.mapdata,
            "dudantas_hint": self.dudantas_hint,
        }


def scan_client_folder(client_root: str | Path) -> HybridClientInventory:
    """Inventory appearances/catalog/sprites/maps without parsing protobuf."""
    from workspace_core.client_assets import find_appearances_files

    root = Path(client_root).expanduser()
    asset_dir = resolve_client_asset_dir(root)
    scope = asset_dir if asset_dir is not None else root
    direct = list(find_appearances_files(scope)) if scope.is_dir() else []
    recursive = list(find_client_appearances(root))
    # Display names relative to the selected root when possible.
    names: list[str] = []
    for match in recursive:
        try:
            names.append(str(match.relative_to(root)))
        except (OSError, ValueError):
            names.append(match.name)
    catalog = (scope / "catalog-content.json") if scope.is_dir() else None
    declared = 0
    if catalog is not None and catalog.is_file():
        import json as _json

        try:
            entries = _json.loads(catalog.read_text(encoding="utf-8"))
            declared = sum(
                1 for entry in entries
                if isinstance(entry, dict) and entry.get("type") == "sprite"
            )
        except (OSError, ValueError):
            declared = 0
    present = 0
    static_count = 0
    map_count = 0
    if scope.is_dir():
        try:
            present = sum(
                1 for path in scope.glob("*.bmp.lzma") if path.is_file()
            ) + sum(
                1 for path in (scope / "sprites").glob("*")
                if path.is_file()
            ) if (scope / "sprites").is_dir() else sum(
                1 for path in scope.glob("*.bmp.lzma") if path.is_file()
            )
        except OSError:
            present = 0
        try:
            static_count = sum(1 for _ in scope.glob("staticmapdata-*.dat"))
            map_count = sum(1 for _ in scope.glob("map-*.dat"))
        except OSError:
            static_count = map_count = 0
    hint = infer_dudantas_tag(root.name)
    _ = direct  # resolved scope already accounts for the direct hit.
    return HybridClientInventory(
        client_root=str(root),
        asset_dir=str(asset_dir) if asset_dir is not None else None,
        appearances=tuple(sorted(names)),
        catalog_found=bool(catalog is not None and catalog.is_file()),
        sprite_sheets_declared=declared,
        sprite_files_present=present,
        staticmapdata=static_count,
        mapdata=map_count,
        dudantas_hint=(hint["tag"] if hint else None),
    )


# ------------------------------------------------------------ id filtering
#: Brush types without item ids are never filtered (metadata/creature tools).
NON_ITEM_BRUSH_TYPES: frozenset[str] = frozenset(
    {"house", "waypoint", "zone", "creature", "npc", "spawn"}
)


def brush_item_ids(brush: Any) -> tuple[int, ...]:
    """Every item-like id a brush paints (grounds, walls, doodads, icon)."""
    ids: list[int] = []
    for attr in ("item_ids", "ground_ids", "wall_ids", "doodad_ids"):
        try:
            values = getattr(brush, attr, ()) or ()
        except Exception:
            continue
        for value in values:
            try:
                number = int(value)
            except (TypeError, ValueError):
                continue
            if number > 0:
                ids.append(number)
    try:
        icon = getattr(brush, "icon_item_id", None)
        if icon is not None and int(icon) > 0:
            ids.append(int(icon))
    except (TypeError, ValueError):
        pass
    return tuple(dict.fromkeys(ids))


def brush_is_visible(
    brush: Any, has_id: Callable[[int], bool] | None
) -> bool:
    """Permissive hybrid rule: visible when >=1 item id exists in the .dat.

    Brushes without item ids (houses/waypoints/zones/creatures) always stay.
    Without client assets (has_id None) everything stays (best-effort).
    """
    if has_id is None:
        return True
    try:
        brush_type = str(getattr(brush, "brush_type", "") or "").lower()
    except Exception:
        brush_type = ""
    if brush_type in NON_ITEM_BRUSH_TYPES:
        return True
    ids = brush_item_ids(brush)
    if not ids:
        return True
    for item_id in ids:
        try:
            if bool(has_id(int(item_id))):
                return True
        except Exception:
            return True
    return False


def shared_appearance_check() -> Callable[[int], bool] | None:
    """Single AppearanceProvider has() check for the active client pack."""
    try:
        from workspace_core.client_assets import (
            resolve_appearances_file,
            resolve_asset_root,
        )
        from workspace_core.rendering.appearance_provider import (
            AppearanceProvider,
        )

        appearances_path = resolve_appearances_file(resolve_asset_root())
        if appearances_path is None:
            return None
        provider = AppearanceProvider(appearances_path)
        return lambda item_id: provider.has(int(item_id), 1)
    except Exception:
        return None


def shared_appearance_item_ids() -> tuple[int, ...]:
    """Object-category ids present in the active appearances-*.dat.

    Mirrors ``shared_appearance_check`` but returns the certified namespace
    instead of a predicate, so R1 can build the RAW palette from the same
    pack without inventing ids. Returns () when no pack is configured.
    """
    try:
        from workspace_core.client_assets import (
            resolve_appearances_file,
            resolve_asset_root,
        )
        from workspace_core.rendering.appearance_provider import (
            AppearanceProvider,
        )

        appearances_path = resolve_appearances_file(resolve_asset_root())
        if appearances_path is None:
            return ()
        provider = AppearanceProvider(appearances_path)
        return tuple(sorted(int(appearance.appearance_id) for appearance in provider.all(1)))
    except Exception:
        return ()


def filter_brushes(
    brushes: Iterable[Any], has_id: Callable[[int], bool] | None = None
) -> tuple[list[Any], list[Any]]:
    """Split brushes into (visible, hidden-by-hybrid-filter)."""
    check = shared_appearance_check() if has_id is None else has_id
    # shared_appearance_check() returns None when no pack is configured;
    # an explicit None caller also means "no filtering".
    if check is None and has_id is None:
        brushes = list(brushes)
        return brushes, []
    visible: list[Any] = []
    hidden: list[Any] = []
    for brush in brushes or ():
        (visible if brush_is_visible(brush, check) else hidden).append(brush)
    return visible, hidden


def visible_tilesets(
    tilesets: Iterable[Any], visible_brushes: Iterable[Any]
) -> list[Any]:
    """Tilesets keeping >=1 visible brush; empty ones are hidden."""
    brush_tilesets = {getattr(brush, "tileset", None) for brush in visible_brushes or ()}
    return [tileset for tileset in tilesets or ()
            if getattr(tileset, "id", None) in brush_tilesets]


def hybrid_summary(
    total_brushes: int,
    visible_brushes: int,
    total_tilesets: int,
    visible_tilesets_count: int,
    label: str | None = None,
) -> str:
    hidden_brushes = max(0, total_brushes - visible_brushes)
    hidden_tilesets = max(0, total_tilesets - visible_tilesets_count)
    scope = label or "active client"
    return (
        f"Hybrid filter ({scope}): {visible_brushes}/{total_brushes} brushes, "
        f"{visible_tilesets_count}/{total_tilesets} tilesets "
        f"({hidden_brushes} brushes, {hidden_tilesets} tilesets hidden — "
        "no ids invented)"
    )
