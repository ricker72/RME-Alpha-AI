from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterable

from workspace_core.editor.material_models import BrushDefinition
from workspace_core.interfaces import CoreOperationResult, TileCoord


OFFSETS = (
    (-1, -1), (0, -1), (1, -1), (-1, 0),
    (1, 0), (-1, 1), (0, 1), (1, 1),
)

# Orden de los 12 alineamientos de borde en source/brush_enums.h:21-37,
# usado por CarpetBrush::getRandomCarpet como último fallback
# (source/carpet_brush.cpp:296-305).
CARPET_FALLBACK_ORDER = (
    "n", "e", "s", "w", "cnw", "cne", "csw", "cse",
    "dnw", "dne", "dse", "dsw",
)

SYMBOL_TO_ALIGNMENT = {
    "TABLE_ALONE": "alone", "TABLE_VERTICAL": "vertical",
    "TABLE_HORIZONTAL": "horizontal", "TABLE_NORTH_END": "north",
    "TABLE_SOUTH_END": "south", "TABLE_EAST_END": "east",
    "TABLE_WEST_END": "west",
    "CARPET_CENTER": "center", "NORTH_HORIZONTAL": "n",
    "EAST_HORIZONTAL": "e", "SOUTH_HORIZONTAL": "s",
    "WEST_HORIZONTAL": "w", "NORTHWEST_CORNER": "cnw",
    "NORTHEAST_CORNER": "cne", "SOUTHEAST_CORNER": "cse",
    "SOUTHWEST_CORNER": "csw", "NORTHWEST_DIAGONAL": "dnw",
    "NORTHEAST_DIAGONAL": "dne", "SOUTHEAST_DIAGONAL": "dse",
    "SOUTHWEST_DIAGONAL": "dsw",
}


class ConnectedItemBrushEngine:
    """Exact RME TableBrush/CarpetBrush neighbor orientation pass."""

    def __init__(self, services: Any) -> None:
        self._services = services
        path = Path(__file__).resolve().parents[1] / "data" / "rme_connected_item_tables.json"
        payload = json.loads(path.read_text(encoding="ascii"))
        self._tables = {
            kind: {int(mask): symbol for mask, symbol in payload[kind].items()}
            for kind in ("table", "carpet")
        }

    def postprocess(
        self,
        definition: BrushDefinition,
        coords: Iterable[TileCoord],
    ) -> CoreOperationResult:
        kind = definition.brush_type
        if kind not in self._tables:
            return CoreOperationResult(False, f"Unsupported connected item brush: {kind}")
        alignments = self._alignments(definition)
        if not alignments:
            return CoreOperationResult(False, f"{kind} brush has no parsed alignment grammar")
        changed: list[TileCoord] = []
        for coord in tuple(dict.fromkeys(coords)):
            stack = self._services.map.get_tile_stack(coord.x, coord.y, coord.z)
            if stack is None or not self._owns(stack.items, definition.id, kind):
                continue
            mask = 0
            for bit, (dx, dy) in enumerate(OFFSETS):
                neighbor = self._services.map.get_tile_stack(coord.x + dx, coord.y + dy, coord.z)
                if neighbor is not None and self._owns(neighbor.items, definition.id, kind):
                    mask |= 1 << bit
            symbol = self._tables[kind][mask]
            alignment = SYMBOL_TO_ALIGNMENT[symbol]
            candidates = self._candidates_for(alignments, kind, alignment)
            if not candidates:
                if kind == "table":
                    # RME TableBrush omite el tile cuando la alineación no
                    # tiene item (source/table_brush.cpp:243-247); no revierte
                    # el gesto completo.
                    continue
                return CoreOperationResult(
                    False,
                    f"{kind} brush {definition.name} lacks alignment {alignment}",
                    blocker="RME-CONNECTED-ITEM-ALIGNMENT",
                )
            item_id = self._weighted_choice(candidates, coord, definition.id)
            asset_provider = getattr(getattr(self._services, "engine", None), "asset_provider", None)
            sprite_resolver = getattr(asset_provider, "sprite_ref_for_tile_id", None)
            sprite_ref = sprite_resolver(item_id) if callable(sprite_resolver) else None
            items = tuple(
                ({**item, "id": item_id, "alignment": alignment, "sprite_ref": sprite_ref}
                 if isinstance(item, dict)
                 and item.get("source") == definition.id
                 and item.get("role") == kind else item)
                for item in stack.items
            )
            replacement = replace(stack, items=items)
            if replacement != stack:
                result = self._services.map.replace_tile_stack(replacement)
                if not result.ok:
                    return result
                changed.append(coord)
        return CoreOperationResult(
            True,
            f"RME {kind} orientation applied to {len(changed)} tile(s)",
            {"affected_coords": tuple(changed), "diagnostics": (f"{kind}_mask_table=256",)},
        )

    @staticmethod
    def _candidates_for(
        alignments: dict[str, tuple[tuple[int, int], ...]],
        kind: str,
        alignment: str,
    ) -> tuple[tuple[int, int], ...]:
        """Resuelve items con el fallback en cascada de RME.

        CarpetBrush (source/carpet_brush.cpp:271-306): alineación exacta ->
        CARPET_CENTER -> cualquiera de los 12 alineamientos de borde. Muchos
        brushes carpet XML (p. ej. ``terracota (tiny)``) no definen ``center``
        y antes abortaban con rollback atómico en cada máscara ``CARPET_CENTER``.
        """
        candidates = alignments.get(alignment)
        if candidates:
            return candidates
        if kind == "carpet":
            if alignment != "center":
                candidates = alignments.get("center")
                if candidates:
                    return candidates
            for fallback in CARPET_FALLBACK_ORDER:
                candidates = alignments.get(fallback)
                if candidates:
                    return candidates
        return ()

    @staticmethod
    def _owns(items: tuple[Any, ...], source: str, role: str) -> bool:
        return any(
            isinstance(item, dict)
            and item.get("source") == source
            and item.get("role") == role
            for item in items
        )

    @staticmethod
    def _alignments(definition: BrushDefinition) -> dict[str, tuple[tuple[int, int], ...]]:
        grammar = definition.parameters.get("rme_grammar", {}) if definition.parameters else {}
        result: dict[str, list[tuple[int, int]]] = {}
        for node in grammar.get("alignments", ()):
            attributes = node.get("attributes", {})
            alignment = str(attributes.get("align", ""))
            candidates: list[tuple[int, int]] = []
            if attributes.get("id") is not None:
                candidates.append((int(attributes["id"]), 1))
            for child in node.get("children", ()):
                child_attributes = child.get("attributes", {})
                if child_attributes.get("id") is not None:
                    candidates.append((int(child_attributes["id"]), max(1, int(child_attributes.get("chance", 1)))))
            if candidates:
                result.setdefault(alignment, []).extend(candidates)
        return {key: tuple(value) for key, value in result.items()}

    @staticmethod
    def _weighted_choice(candidates: tuple[tuple[int, int], ...], coord: TileCoord, source: str) -> int:
        total = sum(weight for _item_id, weight in candidates)
        seed = (coord.x * 73856093) ^ (coord.y * 19349663) ^ (coord.z * 83492791)
        seed ^= sum((index + 1) * ord(char) for index, char in enumerate(source))
        roll = abs(seed) % total
        for item_id, weight in candidates:
            if roll < weight:
                return item_id
            roll -= weight
        return candidates[-1][0]
