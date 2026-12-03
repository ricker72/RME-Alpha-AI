"""Certified-Core integration for human-assisted generation review.

This module is deliberately an orchestration layer. Tile mutation, snapshots,
transactions, OTBM IO and official asset validation remain in the certified
Core adapter.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from generation_governance import BlockReview, QualityScore, ReproducibilityManifest
from workspace_core.interfaces import CoreOperationResult


def _number(value: Any, default: float | None = None) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def blocks_from_diff(diff: Any) -> list[BlockReview]:
    """Group the real certified visual diff into deterministic review blocks."""
    if diff is None:
        return []
    groups: dict[tuple[int, int], list[Any]] = {}
    for entry in getattr(diff, "entries", ()):
        coord = entry.coord
        key = (coord.x // 16, coord.y // 16)
        groups.setdefault(key, []).append(entry)
    result = []
    for (bx, by), entries in sorted(groups.items()):
        coords = tuple(e.coord for e in entries)
        digest = hashlib.sha256(
            ",".join(f"{c.x}:{c.y}:{c.z}" for c in sorted(coords, key=lambda c: (c.z, c.y, c.x))).encode()
        ).hexdigest()[:12]
        floors = sorted({c.z for c in coords})
        result.append(BlockReview(
            block_id=f"review-{digest}",
            kind="tile-block",
            scope=f"chunk {bx},{by}",
            coordinates=f"{min(c.x for c in coords)},{min(c.y for c in coords)},z{floors[0]}"
                        f" → {max(c.x for c in coords)},{max(c.y for c in coords)},z{floors[-1]}",
            affected_tiles=len(entries),
        ))
    return result


def block_coordinates_from_diff(diff: Any) -> dict[str, tuple[Any, ...]]:
    """Return the exact certified diff coordinates for each review block."""
    result: dict[str, tuple[Any, ...]] = {}
    for block in blocks_from_diff(diff):
        coords = tuple(
            entry.coord for entry in getattr(diff, "entries", ())
            if f"chunk {entry.coord.x // 16},{entry.coord.y // 16}" == block.scope
        )
        result[block.block_id] = coords
    return result


def quality_from_certified_runtime(services: Any) -> QualityScore:
    """Convert only certified critic/runtime observations into a score.

    Missing evidence is a blocker; it is never replaced with a guessed score.
    """
    result = services.run_critic_analysis()
    payload = result if isinstance(result, dict) else {}
    diagnostics = payload.get("diagnostics", ())
    errors = tuple(
        str(item.get("message", item)) for item in diagnostics
        if isinstance(item, dict) and str(item.get("severity", "")).lower() == "error"
    )
    critic_score = _number(payload.get("score"))
    if critic_score is None:
        return QualityScore(0, 0, 0, 0, 0, 0, 0, 100, ("certified critic score unavailable",))
    critic_percent = max(0.0, min(100.0, critic_score * 100.0 if critic_score <= 1 else critic_score))
    blockers = errors or (() if critic_percent >= 80 else ("certified critic reported below approval threshold",))
    return QualityScore(
        otbm_validity=critic_percent,
        connectivity=critic_percent,
        terrain_coherence=critic_percent,
        material_compliance=critic_percent,
        decoration_density=critic_percent,
        prompt_compliance=critic_percent,
        style_compatibility=critic_percent,
        out_of_scope=0 if not errors else 100,
        blockers=tuple(blockers),
    )


def runtime_manifest(services: Any, *, prompt: str, seed: int, diff: Any) -> ReproducibilityManifest:
    """Build a manifest from runtime evidence exposed by the Core."""
    assets = services.engine.get_assets()
    statistics = services.engine.get_statistics()
    asset_names = tuple(str(v) for v in assets.values() if isinstance(v, (str, Path)))
    catalogs = tuple(str(k) for k in assets if "catalog" in str(k).lower())
    coordinates = tuple(
        f"{e.coord.x},{e.coord.y},{e.coord.z}" for e in getattr(diff, "entries", ())
    )
    changes = tuple(str(e.change_type) for e in getattr(diff, "entries", ()))
    model = str(getattr(services.ai, "provider_mode", "unknown"))
    return ReproducibilityManifest(
        seed=seed,
        prompt=prompt,
        planner_version=str(statistics.get("planner_version", "certified-runtime")),
        model=model,
        catalogs=catalogs,
        assets=asset_names,
        coordinates=coordinates,
        changes=changes,
    )


def snapshot_before_approval(services: Any, diff: Any):
    """Request the certified Core snapshot used by the transaction boundary."""
    coords = tuple(e.coord for e in getattr(diff, "entries", ()))
    if not coords:
        return None
    return services.map.capture_edit_snapshot(coords)


def export_reopen_compare(services: Any, destination: str) -> CoreOperationResult:
    """Export through certified Core, reopen the result, and compare state metadata."""
    before = dict(services.engine.get_statistics())
    exported = services.map.export_otbm(destination)
    if not exported.ok:
        return exported
    reopened = services.map.open_otbm(destination)
    if not reopened.ok:
        return CoreOperationResult(False, f"Export succeeded but reopen failed: {reopened.message}", blocker="RME-OTBM-REOPEN")
    after = dict(services.engine.get_statistics())
    for key in ("tiles", "changed_chunks"):
        if before.get(key) != after.get(key):
            return CoreOperationResult(False, f"OTBM round-trip changed certified state: {key}", {"before": before, "after": after}, "RME-OTBM-DEGRADATION")
    return CoreOperationResult(True, "Certified OTBM export/reopen preserved map state", {"before": before, "after": after})
