"""Version-aware evidence decoders for Planner knowledge.

This module composes the existing protobuf appearances reader and the certified
OTBM walker. It produces analysis, never map mutations. Unknown fields and
unknown item IDs are retained as diagnostics instead of guessed classifications.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from workspace_core.rendering.appearance_provider import AppearanceProvider


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def decode_appearances(path: str | Path) -> dict[str, Any]:
    """Decode any appearances file accepted by the active protobuf parser."""
    source = Path(path).expanduser().resolve()
    provider = AppearanceProvider(source)
    provider.load()
    records = list(provider._appearances.values())  # certified parser output; read-only
    flag_counts: Counter[str] = Counter()
    categories: Counter[int] = Counter()
    for appearance in records:
        categories[int(appearance.category)] += 1
        flag_counts.update(str(k) for k, value in appearance.flags.items() if value)
    return {
        "status": "PASS",
        "format": "appearances-protobuf-as-parsed-by-workspace",
        "appearance_count": len(records),
        "category_counts": dict(sorted(categories.items())),
        "flag_counts": dict(flag_counts.most_common()),
        "animation_count": sum(1 for row in records if row.animation_frames > 1),
        "max_sprite_id": max((max(row.sprite_ids, default=0) for row in records), default=0),
        "source": {"path": str(source), "bytes": source.stat().st_size, "sha256": _sha256(source)},
        "policy": "IDs and flags are evidence only; Planner resolves placement through official materials/catalogs.",
    }


def analyze_world_otbm(path: str | Path, catalog: dict[int, dict[str, Any]] | None = None) -> dict[str, Any]:
    """Extract playable-map evidence without retaining absolute geometry."""
    source = Path(path).expanduser().resolve()
    from scripts.build.otbm_walk import parse

    catalog = catalog or {}
    item_counts: Counter[int] = Counter()
    ground_counts: Counter[int] = Counter()
    floor_tiles: Counter[int] = Counter()
    stack_sizes: Counter[int] = Counter()
    house_tiles = 0
    bounds: dict[int, list[int]] = {}
    adjacency: Counter[tuple[int, int]] = Counter()
    previous_by_floor: dict[int, int] = {}

    def visit(x: int, y: int, z: int, ground: int | None, items: list[int]) -> None:
        nonlocal house_tiles
        floor_tiles[z] += 1
        stack_sizes[len(items) + (1 if ground is not None else 0)] += 1
        ids = ([ground] if ground is not None else []) + list(items)
        item_counts.update(ids)
        if ground is not None:
            ground_counts[ground] += 1
        if len(ids) > 0 and (z not in bounds):
            bounds[z] = [x, y, x, y]
        elif ids:
            bounds[z] = [min(bounds[z][0], x), min(bounds[z][1], y), max(bounds[z][2], x), max(bounds[z][3], y)]
        for item in ids:
            if int(item) in catalog and catalog[int(item)].get("house_id") is not None:
                house_tiles += 1
        if ground is not None and z in previous_by_floor:
            adjacency[(previous_by_floor[z], ground)] += 1
        if ground is not None:
            previous_by_floor[z] = ground

    version = parse(str(source), visit)
    role_counts: Counter[str] = Counter()
    for item, count in item_counts.items():
        for role in catalog.get(item, {}).get("roles", ()):
            role_counts[str(role)] += count
    return {
        "status": "PASS",
        "format": "otbm",
        "otbm_version": version,
        "tile_count": sum(floor_tiles.values()),
        "floor_profiles": {str(z): {"tiles": count, "bounds": bounds.get(z)} for z, count in sorted(floor_tiles.items())},
        "stack_size_distribution": dict(sorted(stack_sizes.items())),
        "ground_ids": [{"id": i, "count": c} for i, c in ground_counts.most_common()],
        "item_ids": [{"id": i, "count": c} for i, c in item_counts.most_common()],
        "role_usage": dict(role_counts.most_common()),
        "house_evidence_tiles": house_tiles,
        "ground_adjacency": [{"from": a, "to": b, "count": c} for (a, b), c in adjacency.most_common(256)],
        "planner_guidance": {
            "construction_order": ["terrain color/material", "ground", "borders/walls", "vertical connectors", "doodads", "gameplay metadata"],
            "playability": ["preserve walkable routes", "connect stairs/ramps/ladders between floors", "place monsters from biome and requested level, then validate reachability"],
            "minimap": "use certified minimap-color metadata when available; never infer an item ID from RGB alone",
        },
        "provenance": {"path": str(source), "bytes": source.stat().st_size, "sha256": _sha256(source)},
    }


def decode_client_pack(client_root: str | Path) -> dict[str, Any]:
    """Hybrid decode of a complete client folder (any appearances-*.dat).

    Resolves the payload dir (``assets/``/``cache/`` aware), decodes the
    single appearances-*.dat inside it and attaches the file inventory plus
    the dudantas tag hint (folder-name only, never a version claim).
    Returns ``status: BLOCKED`` with a reason instead of raising when the
    folder carries zero or conflicting appearances files.
    """
    from workspace_core.client_assets import resolve_client_asset_dir
    from workspace_core.hybrid_assets import infer_dudantas_tag, scan_client_folder

    root = Path(client_root).expanduser()
    inventory = scan_client_folder(root).to_dict()
    asset_dir = resolve_client_asset_dir(root)
    if asset_dir is None:
        return {
            "status": "BLOCKED",
            "reason": "expected exactly one appearances-*.dat under the client folder",
            "inventory": inventory,
        }
    matches = sorted(asset_dir.glob("appearances-*.dat"))
    if len(matches) != 1:
        return {
            "status": "BLOCKED",
            "reason": "expected exactly one appearances-*.dat under the client folder",
            "inventory": inventory,
        }
    decoded = decode_appearances(matches[0])
    hint = infer_dudantas_tag(root.name)
    decoded["client_root"] = str(root)
    decoded["asset_dir"] = str(asset_dir)
    decoded["dudantas_hint"] = hint["tag"] if hint else None
    decoded["inventory"] = inventory
    return decoded
