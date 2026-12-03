"""Client version detector — appearances fingerprinting.

Tibia CDN packs carry no version string inside appearances-*.dat
(protobuf, no version field) or catalog-content.json. The detector
fingerprints a folder by the SHA-256 of its appearances file (CDN filenames
already embed it) and looks it up in resources/asset_versions.json. For a
newer, uncurated pack it also accepts the version published by the client
in package.json, but only when that catalog names the exact same .dat.
Otherwise it reports hash + content counts instead of guessing.
No Qt here; Preferences and Asset Profiles consume this.
"""
from __future__ import annotations

import hashlib
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any


def _table_path() -> Path:
    # Resuelve via _workspace_resources() para que el .exe congelado lea la
    # tabla desde sys._MEIPASS/resources (el spec la empaqueta ahi). En fuente
    # equivale a <repo>/resources/asset_versions.json.
    return _workspace_resources() / "asset_versions.json"


@lru_cache(maxsize=1)
def load_version_table() -> tuple[dict[str, str], ...]:
    """Curated fingerprints: ({appearances_sha256, version, label, source})."""
    try:
        payload = json.loads(_table_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    entries = payload.get("versions") if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return ()
    table = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        digest = str(entry.get("appearances_sha256") or "").strip().lower()
        version = str(entry.get("version") or "").strip()
        if len(digest) != 64 or not version:
            continue
        table.append(
            {
                "appearances_sha256": digest,
                "version": version,
                "label": str(entry.get("label") or version),
                "source": str(entry.get("source") or "curated"),
            }
        )
    return tuple(table)


def lookup_version(digest: str) -> dict[str, str] | None:
    normalized = str(digest or "").strip().lower()
    for entry in load_version_table():
        if entry["appearances_sha256"] == normalized:
            return dict(entry)
    return None


def declared_client_version(scope: Path, appearances_name: str) -> str | None:
    """Versión publicada por el cliente, validada contra su catálogo.

    Ni el ``.dat`` ni ``catalog-content.json`` traen versión, pero la
    instalación de Tibia la publica en ``package.json`` (o en el archivo
    plano ``package.json.version``) junto a ``assets/``. Solo se acepta si
    el catálogo apunta exactamente a ese ``appearances-*.dat``, para no
    etiquetar el pack con la versión de otra instalación cercana. Sin esa
    evidencia devuelve None: nunca inventa una versión.
    """
    try:
        entries = json.loads((scope / "catalog-content.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    declared_files = {
        str(entry.get("file"))
        for entry in entries
        if isinstance(entry, dict) and entry.get("type") == "appearances"
    }
    if appearances_name not in declared_files:
        return None
    for folder in (scope.parent, scope, scope.parent.parent):
        for name in ("package.json.version", "package.json"):
            path = folder / name
            try:
                if not path.is_file():
                    continue
                text = path.read_text(encoding="utf-8").strip()
            except (OSError, UnicodeError):
                continue
            if name == "package.json":
                try:
                    text = str(json.loads(text).get("version") or "").strip()
                except (ValueError, AttributeError):
                    continue
            if (
                0 < len(text) <= 40
                and any(char.isdigit() for char in text)
                and all(char.isalnum() or char in ".-" for char in text)
            ):
                return text
    return None


def version_material_tag(version: str | None) -> str | None:
    """'15.33.6ef2e8' -> '15.33'; anything else structured likewise."""
    parts = str(version or "").split(".")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"{parts[0]}.{parts[1]}"
    return None


def _workspace_resources() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / "resources"
    return Path(__file__).resolve().parents[1] / "resources"


def material_root_for_version(
    version: str | None, workspace_root: str | Path | None = None
) -> Path:
    """data-<tag>/ when it is a complete tree, else the default materials tree.

    The default tree is the 15.24 base and the fallback for every version,
    so unknown packs keep full brush coverage (RAW covers new ids).
    Version trees live only under data-<tag>/ (there are no materials-<tag>/
    dirs anymore); each carries its Canary layout (items/, tilesets, ...).
    """
    from workspace_core.runtime import _valid_material_root
    from workspace_core.runtime import resolve_material_root as default_root

    tag = version_material_tag(version)
    if tag:
        full_tree = _workspace_resources() / f"data-{tag}"
        try:
            if _valid_material_root(full_tree):
                return full_tree
        except OSError:
            pass
    return default_root(workspace_root)


def items_xml_for_version(version: str | None) -> Path | None:
    """Per-version items.xml (names/roles overlay), or None when absent.

    data-<tag>/items.xml wins, else the vendored Canary file
    data-<tag>/items/items.xml. There are no materials-<tag>/ dirs anymore.
    """
    tag = version_material_tag(version)
    if tag:
        for candidate in (
            _workspace_resources() / f"data-{tag}" / "items.xml",
            _workspace_resources() / f"data-{tag}" / "items" / "items.xml",
        ):
            try:
                if candidate.is_file():
                    return candidate
            except OSError:
                continue
    return None


_active_version_cache: dict[str, dict[str, Any]] = {}
_inventory_cache: dict[tuple[str, str, int, int], str] = {}


def clear_version_caches() -> None:
    _active_version_cache.clear()
    _inventory_cache.clear()


def active_asset_version() -> dict[str, Any] | None:
    """Detected version of the active asset folder, cached for the session.

    Profile switches require an app restart (tile stacks are version-bound),
    so session caching is safe; tests reset via clear_version_caches().
    """
    from workspace_core.client_assets import resolve_asset_root

    root = resolve_asset_root()
    if root is None:
        return None
    key = str(root)
    cached = _active_version_cache.get(key)
    if cached is None:
        cached = detect_asset_version(root)
        _active_version_cache[key] = cached
    return cached if cached.get("ok") else None


def active_material_root(workspace_root: str | Path | None = None) -> Path:
    """Material tree for the active client version (palettes/Planner/AI)."""
    info = active_asset_version()
    version = info.get("version") if info else None
    return material_root_for_version(version, workspace_root)


def ai_version_context() -> str:
    """Short version brief prepended to AI Studio proposals (planner/models)."""
    info = active_asset_version()
    if not info:
        return ""
    label = info.get("label") or info.get("version") or "unknown client"
    inventory = version_brush_inventory(
        info.get("version") or info.get("hybrid_hint")
    )
    return (
        f"[Active client: {label} — {info.get('objects', 0)} objects, "
        f"{info.get('outfits', 0)} outfits. "
        "Use only item ids present in this pack."
        + (f" {inventory}" if inventory else "")
        + "]"
    )


def _has_id_for_version(version: str | None) -> Any:
    """Appearance check bound to the pack owning *version* (or None).

    Any appearances-*.dat works: the active pack is used when the requested
    version is the active one (version or hybrid hint match), otherwise a
    registered asset profile owning that version/hint provides its own .dat.
    Without an owning pack there is no filtering — curated trees report
    their full version-pinned content instead of inventing a filter.
    """
    if not version:
        return None
    from workspace_core.hybrid_assets import infer_dudantas_tag

    try:
        info = active_asset_version()
    except Exception:
        info = None
    if info:
        mine = info.get("version") or info.get("hybrid_hint")
        if mine and str(mine) == str(version):
            try:
                from workspace_core.hybrid_assets import shared_appearance_check

                return shared_appearance_check()
            except Exception:
                return None
        try:
            want = infer_dudantas_tag(str(version))
            have = infer_dudantas_tag(str(mine))
            if want is not None and want == have:
                from workspace_core.hybrid_assets import shared_appearance_check

                return shared_appearance_check()
        except Exception:
            pass
    try:
        from workspace_core.client_assets import (
            find_appearances_files,
            resolve_client_asset_dir,
        )
        from workspace_core.client_assets import (
            asset_profile_roots as _profile_roots,
        )
        from workspace_core.rendering.appearance_provider import (
            AppearanceProvider as _Provider,
        )

        for folder in _profile_roots():
            try:
                probe = detect_asset_version(folder)
            except Exception:
                continue
            owner = probe.get("version") or probe.get("hybrid_hint")
            if not owner or str(owner) != str(version):
                continue
            scope = probe.get("asset_dir") or resolve_client_asset_dir(folder) or folder
            try:
                matches = find_appearances_files(Path(scope))
            except OSError:
                continue
            if len(matches) == 1:
                provider = _Provider(matches[0])
                return lambda item_id, _provider=provider: _provider.has(
                    int(item_id), 1
                )
    except Exception:
        pass
    return None


def version_brush_inventory(
    version: str | None, workspace_root: str | Path | None = None
) -> str:
    """One-line inventory of the versioned new-content palettes for models.

    Names the ``items:new-*`` tilesets and ``raw:new-items`` shipped in the
    resolved material tree (per-version ``data-<tag>/`` or the 15.24 base),
    with id counts, ranges and examples — so AI Studio and the planner
    models cite pack-present brushes and items instead of reusing only
    the frozen knowledge-DB catalog. Counts are hybrid-filtered against the
    active appearances-*.dat, so unknown packs (any dudantas tag, any
    future client) report only ids that really exist in their own pack.
    Empty when the tree carries no curated new content. Results cache by
    tree fingerprint plus the active .dat fingerprint (tag, path,
    items.xml stat, tileset count, appearances mtime/size);
    ``clear_version_caches()`` resets it.
    """
    from workspace_core.editor.rme_material_loader import RmeMaterialLoader
    from workspace_core.hybrid_assets import brush_is_visible

    tag = version_material_tag(version)
    if not tag:
        return ""
    try:
        tree = material_root_for_version(version, workspace_root)
    except OSError:
        return ""
    curated = {entry["version"] for entry in load_version_table()}
    hybrid_only = str(version) not in curated
    try:
        from workspace_core.hybrid_assets import infer_dudantas_tag

        hint = infer_dudantas_tag(str(version))
        if hint is not None:
            label = hint["tag"]
        else:
            label = tag
    except Exception:
        label = tag
    items_xml = items_xml_for_version(version)
    try:
        items_stat = items_xml.stat() if items_xml is not None else None
        tilesets_dir = tree / "tilesets"
        tileset_count = (
            len([entry for entry in tilesets_dir.iterdir()])
            if tilesets_dir.is_dir()
            else -1
        )
    except OSError:
        return ""
    try:
        from workspace_core.client_assets import (
            resolve_appearances_file,
            resolve_asset_root,
        )

        dat = resolve_appearances_file(resolve_asset_root())
        dat_stat = dat.stat() if dat is not None else None
        dat_key = (
            str(dat),
            int(getattr(dat_stat, "st_mtime_ns", 0) or 0),
            int(getattr(dat_stat, "st_size", 0) or 0),
        )
    except OSError:
        dat_key = ("", 0, 0)
    key = (
        label,
        str(tree),
        int(getattr(items_stat, "st_mtime_ns", 0) or 0),
        int(tileset_count),
        dat_key,
    )
    cached = _inventory_cache.get(key)
    if cached is not None:
        return cached
    try:
        catalog = RmeMaterialLoader(str(tree)).load()
    except Exception:  # noqa: BLE001 - inventory is advisory, never fatal
        return ""
    has_id = _has_id_for_version(str(version))
    visible = [
        brush for brush in catalog.brushes
        if brush_is_visible(brush, has_id)
    ]
    ids_by_tileset: dict[str, set[int]] = {}
    for brush in visible:
        tileset = str(getattr(brush, "tileset", "") or "")
        if tileset == "raw:new-items" or tileset.startswith("items:new-"):
            bucket = ids_by_tileset.setdefault(tileset, set())
            for item_id in getattr(brush, "item_ids", ()) or ():
                try:
                    bucket.add(int(item_id))
                except (TypeError, ValueError):
                    continue
    names = {
        str(getattr(tileset, "id", "")): str(getattr(tileset, "name", "") or "")
        for tileset in catalog.tilesets
    }
    parts: list[str] = []
    for tileset_id in sorted(ids_by_tileset):
        ids = sorted(ids_by_tileset[tileset_id])
        if not ids:
            continue
        name = names.get(tileset_id, tileset_id) or tileset_id
        examples = ", ".join(str(item) for item in ids[:3])
        parts.append(
            f"'{name}' ({len(ids)} ids {ids[0]}-{ids[-1]}, e.g. {examples})"
        )
    if parts:
        summary = (
            f"New palettes ({label}): " + "; ".join(parts) + "."
        )
    elif hybrid_only and has_id is not None:
        summary = (
            f"Hybrid pack ({label}): {len(visible)}/{len(catalog.brushes)} "
            "catalog brushes visible in this appearances-*.dat; "
            "cite only pack-present ids."
        )
    else:
        summary = ""
    _inventory_cache[key] = summary
    return summary


def dudantas_support_matrix() -> list[dict[str, str]]:
    """Dudantas OTClient tag matrix (no hashes — hybrid filter only)."""
    from workspace_core.hybrid_assets import dudantas_support_matrix as _matrix

    return _matrix()


def supported_versions() -> list[dict[str, object]]:
    """Table rows: version/label/source plus local availability.

    Availability comes from registered asset profiles: the active folder
    reports "active", other registered folders "registered", the rest
    "missing". Folders whose .dat hash is unknown are appended as
    "unidentified" rows so new packs stay visible. Dudantas OTClient tags
    (13.20-15.25) are appended as "hybrid" rows: usable via the hybrid
    filter by selecting the complete client folder — no hash invented.
    """
    from workspace_core.client_assets import asset_profile_roots

    rows: list[dict[str, object]] = []
    seen_hashes: set[str] = set()
    try:
        roots = asset_profile_roots()
    except Exception:
        roots = ()
    for position, folder in enumerate(roots):
        info = detect_asset_version(folder)
        digest = str(info.get("appearances_sha256") or "")
        if digest:
            seen_hashes.add(digest)
        rows.append(
            {
                "version": info.get("version") or "unidentified",
                "label": info.get("label") or Path(str(folder)).name,
                "source": info.get("source") or "-",
                "state": "active" if position == 0 else "registered",
                "folder": str(folder),
                "objects": info.get("objects", 0),
                "sprite_sheets": info.get("sprite_sheets", 0),
            }
        )
    for entry in load_version_table():
        if entry["appearances_sha256"] not in seen_hashes:
            rows.append(
                {
                    "version": entry["version"],
                    "label": entry["label"],
                    "source": entry["source"],
                    "state": "missing",
                    "folder": "",
                    "objects": 0,
                    "sprite_sheets": 0,
                }
            )
    try:
        from workspace_core.hybrid_assets import infer_dudantas_tag

        hinted_tags = {
            str(infer_dudantas_tag(folder).get("tag"))
            for folder in roots
            if infer_dudantas_tag(folder) is not None
        }
    except Exception:
        hinted_tags = set()
    for entry in dudantas_support_matrix():
        if entry["tag"] in hinted_tags:
            continue
        rows.append(
            {
                "version": entry["version"],
                "label": f"{entry['label']} (hybrid)",
                "source": "dudantas",
                "state": "hybrid",
                "folder": "",
                "objects": 0,
                "sprite_sheets": 0,
            }
        )
    return rows


def detect_asset_version(folder: str | Path) -> dict[str, Any]:
    """Fingerprint one asset folder: version label + content counts."""
    from workspace_core.client_assets import (
        find_appearances_files,
        find_client_appearances,
        resolve_client_asset_dir,
    )

    root = Path(folder).expanduser()
    info: dict[str, Any] = {
        "folder": str(root),
        "ok": False,
        "version": None,
        "label": root.name,
        "source": None,
        "appearances": None,
        "appearances_sha256": None,
        "objects": 0,
        "outfits": 0,
        "effects": 0,
        "missiles": 0,
        "sprite_sheets": 0,
    }
    try:
        matches = find_appearances_files(root)
        scope = root
        if len(matches) != 1:
            # Complete client folder: payload may live in assets//cache/.
            nested = resolve_client_asset_dir(root)
            if nested is not None:
                scope = nested
                matches = find_appearances_files(nested)
            if len(matches) != 1:
                ranked = find_client_appearances(root)
                if len(ranked) == 1:
                    matches = list(ranked)
                    scope = ranked[0].parent
        if len(matches) != 1:
            info["error"] = "expected exactly one appearances-*.dat"
            return info
        dat = matches[0]
        digest = hashlib.sha256(dat.read_bytes()).hexdigest()
        info["appearances"] = dat.name
        info["appearances_sha256"] = digest
        info["asset_dir"] = str(scope)
        match = lookup_version(digest)
        if match is not None:
            info["version"] = match["version"]
            info["label"] = match["label"]
            info["source"] = match["source"]
        else:
            # Unknown hash: trust the version shipped by the client itself,
            # but only if its catalog names this exact appearances-*.dat.
            # Without that evidence keep the dudantas hybrid hint and never
            # invent a version (Preferences must not show "undefined").
            declared = declared_client_version(scope, dat.name)
            if declared:
                info["version"] = declared
                info["label"] = f"Tibia Desktop {declared}"
                info["source"] = "client-package"
            else:
                try:
                    from workspace_core.hybrid_assets import infer_dudantas_tag

                    hint = infer_dudantas_tag(root.name) or (
                        infer_dudantas_tag(scope.name) if scope != root else None
                    )
                except Exception:
                    hint = None
                if hint is not None:
                    info["label"] = f"{root.name} ({hint['tag']} hybrid)"
                    info["source"] = "dudantas-hint"
                    info["hybrid_hint"] = hint["tag"]
        sheets = 0
        catalog = scope / "catalog-content.json"
        if catalog.is_file():
            try:
                entries = json.loads(catalog.read_text(encoding="utf-8"))
                sheets = sum(
                    1
                    for entry in entries
                    if isinstance(entry, dict) and entry.get("type") == "sprite"
                )
            except (OSError, ValueError):
                sheets = 0
        info["sprite_sheets"] = sheets
        from workspace_core.rendering.appearance_provider import AppearanceProvider

        stats = AppearanceProvider(dat).stats()
        categories = stats.get("categories") or {}
        info["objects"] = categories.get(1, 0)
        info["outfits"] = categories.get(2, 0)
        info["effects"] = categories.get(3, 0)
        info["missiles"] = categories.get(4, 0)
        info["ok"] = True
    except Exception as exc:  # noqa: BLE001 - detection must never raise
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info
