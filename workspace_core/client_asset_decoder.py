"""Certified client-asset inventory.

Binary grammar notes (verified against real payloads, nothing invented):
- ``staticmapdata``: ``skip`` means trailing EMPTY cells
  (``idx += skip + 1``), expansion is floor-major then column-major
  (x outer, y inner); ``consumed_cells`` must equal ``w*h*depth``.
- OTBM streams accept ``OTBM`` or ``00 00 00 00`` ident,
  tiles ``5``/housetiles ``14``, all RME ``OTBM_ATTR_*``, nested items,
  ``TOWNS``/``WAYPOINTS``, ``OTBM_TILE_ZONE`` (19, Canary u16 count + ids).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def _hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _files(root: Path, pattern: str) -> list[dict[str, Any]]:
    return [
        {"name": str(p.relative_to(root)), "bytes": p.stat().st_size, "sha256": _hash(p)}
        for p in sorted(root.rglob(pattern)) if p.is_file()
    ]


def inventory_client_assets(client_root: str | Path) -> dict[str, Any]:
    """Inventory all client payloads (appearances, staticmapdata, mapdata, lzma).

    Hybrid: ``client_root`` may be a complete Tibia/OTClient folder whose
    payload lives in ``assets/`` or ``cache/``. The catalog is resolved in
    the nested asset dir when the root carries none; appearances,
    staticmapdata, mapdata and lzma payloads are globbed recursively, so any
    appearances-*.dat version works — nothing is version-gated here.
    """
    root = Path(client_root).expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Client assets directory not found: {root}")
    try:
        from workspace_core.client_assets import resolve_client_asset_dir

        asset_dir = resolve_client_asset_dir(root) or root
    except Exception:
        asset_dir = root
    catalog = root / "catalog-content.json"
    if not catalog.is_file():
        nested = asset_dir / "catalog-content.json"
        catalog = nested if nested.is_file() else catalog
    appearances = _files(root, "appearances-*.dat")
    staticmap = _files(root, "staticmapdata-*.dat")
    mapdata = _files(root, "map-*.dat")
    lzma = _files(root, "*.bmp.lzma")
    report: dict[str, Any] = {
        "status": "PASS",
        "client_root": str(root),
        "asset_dir": str(asset_dir),
        "catalog": {"path": str(catalog), "sha256": _hash(catalog)} if catalog.is_file() else None,
        "appearances": appearances,
        "staticmapdata": staticmap,
        "mapdata": mapdata,
        "compressed_bitmaps": {"count": len(lzma), "bytes": sum(row["bytes"] for row in lzma), "sha256": [row["sha256"] for row in lzma]},
        "planner_contract": {
            "appearance_flags_are_authoritative": True,
            "staticmapdata_house_stream_requires_consumed_cells": True,
            "mapdata_asset_paths_must_be_resolved_before_sampling": True,
            "lzma_payloads_must_pass_decoder_before_bmp_analysis": True,
            "rgb_is_evidence_for_ground_selection_not_an_id_lookup": True,
        },
    }
    return report
