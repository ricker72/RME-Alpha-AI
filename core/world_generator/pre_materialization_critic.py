"""Cheap spatial review before official brushes are materialized."""

from __future__ import annotations

from collections import Counter
from typing import Any

from core.world_generator.semantic_color_blueprint import BlueprintLayer, SemanticColorBlueprint


class PreMaterializationCritic:
    """Reject obviously non-human compositions before writing an OTBM."""

    def evaluate(self, blueprint: SemanticColorBlueprint) -> dict[str, Any]:
        terrain = blueprint.mask(BlueprintLayer.TERRAIN).cells
        sea = set(blueprint.mask(BlueprintLayer.SEA_FOUNDATION).cells)
        roads = set(blueprint.mask(BlueprintLayer.ROAD).cells)
        structures = set(blueprint.mask(BlueprintLayer.STRUCTURE_GROUND).cells)
        decorations = blueprint.mask(BlueprintLayer.DECORATION).cells
        boat_positions = {pos for pos, token in decorations.items() if token == "boat_template"}
        boat_on_land = sorted(pos for pos in boat_positions if pos in terrain and pos not in sea)
        disconnected_roads = sum(
            1 for x, y, z in roads
            if not any((x + dx, y + dy, z) in roads for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
        )
        structure_tokens = Counter(blueprint.mask(BlueprintLayer.STRUCTURE_GROUND).cells.values())
        # Maps rebuilt from an image only guarantee terrain: roads/nature are not invented from a picture.
        composition_layers = (
            (BlueprintLayer.TERRAIN,)
            if blueprint.metadata.get("source") == "ImageReference"
            else (BlueprintLayer.TERRAIN, BlueprintLayer.ROAD, BlueprintLayer.NATURE)
        )
        composition_counts = {
            layer.name.lower(): len(blueprint.mask(layer).cells)
            for layer in composition_layers
        }
        missing_composition_layers = [
            name for name, count in composition_counts.items() if count == 0
        ]
        checks = {
            "boat_on_water": not boat_on_land,
            "roads_have_neighbors": disconnected_roads <= max(4, len(roads) // 100),
            "structures_have_ground": all(pos in terrain or pos in structures for pos in structures),
            "has_composition_layers": all(
                count > 0 for count in composition_counts.values()
            ),
            "missing_composition_layers": missing_composition_layers,
        }
        return {
            # `missing_composition_layers` is a diagnostic list (empty == good); only booleans gate.
            "status": "PASS" if all(v for v in checks.values() if isinstance(v, bool)) else "BLOCKED",
            "checks": checks,
            "metrics": {
                "boat_positions": len(boat_positions),
                "boat_on_land": boat_on_land[:12],
                "disconnected_road_tiles": disconnected_roads,
                "structure_families": dict(structure_tokens),
                "composition_layer_cells": composition_counts,
            },
        }
