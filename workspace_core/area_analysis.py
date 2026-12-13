"""Verified area analysis primitives used before semantic planning."""

from __future__ import annotations

from collections import Counter
from typing import Any, Iterable


def analyze_tile_records(records: Iterable[dict[str, Any]]) -> dict[str, Any]:
    rows = tuple(records)
    grounds = Counter(int(row["ground_id"]) for row in rows if row.get("ground_id") is not None)
    floors = Counter(int(row["z"]) for row in rows)
    walkable = sum(bool(row.get("walkable")) for row in rows)
    blocked = len(rows) - walkable
    occupied = sum(bool(row.get("spawn") or row.get("creature")) for row in rows)
    return {
        "status": "PASS" if rows else "BLOCKED",
        "source": "certified_workspace_map",
        "tile_count": len(rows),
        "walkable_tiles": walkable,
        "blocked_tiles": blocked,
        "occupied_tiles": occupied,
        "floor_count": len(floors),
        "floor_profiles": dict(sorted(floors.items())),
        "ground_usage": [{"id": key, "count": value} for key, value in grounds.most_common()],
        "accessibility_ratio": round(walkable / len(rows), 6) if rows else 0.0,
        "authority": "Derived from map tile state; model-provided area_analysis is not trusted.",
    }
