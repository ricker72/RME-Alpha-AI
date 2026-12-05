"""Hybrid client-pack decoder (any appearances-*.dat version, no fixed name).

Composes the certified pieces: appearances location resolution (any
layout), :class:`AppearanceLoader` presence/fingerprint, and
``AppearanceDatFlagExtractor`` evidence over the render catalog when it
exists. Produces inventory and evidence only — never map mutations, never
invented IDs. Unknown packs are reported with file names and counts.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_pack_asset_dir(client_root: str | Path) -> Path | None:
    """Payload dir owning the single appearances-*.dat (assets/cache aware)."""
    from core.editor.appearances_location import resolve_appearances_dat

    root = Path(client_root).expanduser()
    try:
        if not root.is_dir():
            return None
    except OSError:
        return None
    dat = resolve_appearances_dat(root)
    if dat is None:
        return None
    try:
        return dat.parent if dat.is_file() else None
    except OSError:
        return None


def inventory_client_pack(client_root: str | Path) -> dict[str, Any]:
    """File-level inventory of a complete client folder (any version)."""
    from core.editor.appearances_location import resolve_appearances_dat

    root = Path(client_root).expanduser()
    asset_dir = resolve_pack_asset_dir(root)
    scope = asset_dir if asset_dir is not None else root
    try:
        appearances = (
            sorted(scope.glob("appearances-*.dat")) if scope.is_dir() else []
        )
    except OSError:
        appearances = []
    catalog = scope / "catalog-content.json" if scope.is_dir() else scope
    catalog_ok = False
    declared = 0
    if catalog.is_file():
        try:
            import json as _json

            entries = _json.loads(catalog.read_text(encoding="utf-8"))
            if isinstance(entries, list):
                catalog_ok = True
                declared = sum(
                    1
                    for entry in entries
                    if isinstance(entry, dict) and entry.get("type") == "sprite"
                )
        except (OSError, ValueError):
            catalog_ok = False
    present = 0
    static_count = 0
    map_count = 0
    if scope.is_dir():
        try:
            present = sum(1 for path in scope.glob("*.bmp.lzma") if path.is_file())
            sprites = scope / "sprites"
            if sprites.is_dir():
                present += sum(1 for path in sprites.iterdir() if path.is_file())
            static_count = sum(1 for _ in scope.glob("staticmapdata-*.dat"))
            map_count = sum(1 for _ in scope.glob("map-*.dat"))
        except OSError:
            present = static_count = map_count = 0
    dat = resolve_appearances_dat(root)
    return {
        "client_root": str(root),
        "asset_dir": str(asset_dir) if asset_dir is not None else None,
        "appearances": [path.name for path in appearances],
        "appearances_path": str(dat) if dat is not None else None,
        "catalog": str(catalog) if catalog_ok else None,
        "sprite_sheets_declared": declared,
        "sprite_files_present": present,
        "staticmapdata": static_count,
        "mapdata": map_count,
    }


def decode_client_pack(client_root: str | Path) -> dict[str, Any]:
    """Decode one client pack: fingerprint + flag evidence, fail-closed.

    Returns ``status: BLOCKED`` with a reason when the folder carries zero
    or conflicting appearances files or an unreadable catalog, instead of
    raising or guessing a version.
    """
    from core.opentibia.assets.appearance_loader import AppearanceLoader

    inventory = inventory_client_pack(client_root)
    if inventory["asset_dir"] is None or len(inventory["appearances"]) != 1:
        return {
            "status": "BLOCKED",
            "reason": "expected exactly one appearances-*.dat under the client folder",
            "inventory": inventory,
        }
    if inventory["catalog"] is None:
        return {
            "status": "BLOCKED",
            "reason": "missing catalog-content.json beside appearances-*.dat",
            "inventory": inventory,
        }
    try:
        loader = AppearanceLoader(inventory["catalog"])
        presence = loader.load()
    except (OSError, ValueError) as exc:
        return {
            "status": "BLOCKED",
            "reason": f"{type(exc).__name__}: {exc}",
            "inventory": inventory,
        }
    evidence: dict[str, Any] = {
        "status": "PASS",
        "presence": presence,
        "inventory": inventory,
        "flag_evidence": {"status": "UNAVAILABLE", "reason": "no render catalog"},
    }
    root = Path(inventory["client_root"])
    render_path = root / "APPEARANCE_RENDER_CATALOG.json"
    if render_path.is_file():
        try:
            import json as _json

            from core.opentibia.assets.appearance_dat_flags import (
                AppearanceDatFlagExtractor,
            )

            render = _json.loads(render_path.read_text(encoding="utf-8"))
            extractor = AppearanceDatFlagExtractor(
                Path(presence["source"])
            )
            flag_names: dict[str, int] = {}
            decoded = 0
            for raw_id, payload in render.items():
                if not str(raw_id).isdigit() or not isinstance(payload, dict):
                    continue
                flags = extractor.extract_from_catalog_entry(
                    int(raw_id), payload
                ).flags
                decoded += 1
                for name, value in flags.items():
                    if value:
                        flag_names[name] = flag_names.get(name, 0) + 1
            evidence["flag_evidence"] = {
                "status": "PASS",
                "entries_decoded": decoded,
                "flag_counts": flag_names,
            }
        except (OSError, ValueError) as exc:
            evidence["flag_evidence"] = {
                "status": "BLOCKED",
                "reason": f"{type(exc).__name__}: {exc}",
            }
    return evidence


__all__ = ["decode_client_pack", "inventory_client_pack", "resolve_pack_asset_dir"]
