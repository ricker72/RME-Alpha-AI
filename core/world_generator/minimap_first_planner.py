"""Official minimap-first contract for procedural map decisions."""

from __future__ import annotations

from collections import Counter
from typing import Any

from .semantic_color_blueprint import SemanticColorBlueprint


def trace_official_minimap(blueprint: SemanticColorBlueprint, palette: Any) -> dict[str, Any]:
    """Trace the variable silhouette before brush materialization."""
    cells: dict[str, dict[str, Any]] = {}
    colors: Counter[int] = Counter()
    for layer, mask in sorted(blueprint.layers.items()):
        for position, token_id in mask.cells.items():
            token = palette.get(token_id, layer)
            key = ":".join(str(value) for value in position)
            cells[key] = {"color": int(token.mapcolor), "role": token.role, "layer": layer.name, "token": token_id}
            colors[int(token.mapcolor)] += 1
    return {
        "status": "PASS" if cells else "BLOCKED",
        "contract": "official minimap colors first; certified brushes second",
        "bounds": blueprint.bounds,
        "cell_count": len(cells),
        "distinct_colors": len(colors),
        "color_counts": dict(colors),
        "cells": cells,
        "shape_signature": tuple(sorted(cells)),
    }
