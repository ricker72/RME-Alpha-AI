"""Brush tables — parity con source/brush_tables.cpp.

Upstream brush_tables.cpp (~100KB) contiene las tablas de auto-borde para
walls/carpets/tables/borders. Etapa 2: índice honesto sobre el catálogo
oficial ya cargado por RmeMaterialLoader (workspace_core/editor/
rme_material_loader.py:61), sin duplicar ni inventar IDs.
"""
from __future__ import annotations

from dataclasses import dataclass
from workspace_core.editor.rme_material_loader import RmeMaterialLoader

PARITY_STATUS = "indexed-from-official-catalog"
UPSTREAM_SOURCE = "source/brush_tables.cpp"


@dataclass(frozen=True)
class BrushTablesSummary:
    walls: int
    carpets: int
    tables: int
    borders: int
    grounds: int
    total_brushes: int


class BrushTables:
    def __init__(self) -> None:
        self._catalog = RmeMaterialLoader().load()

    def summary(self) -> BrushTablesSummary:
        counts: dict[str, int] = {}
        for definition in self._catalog.brushes:
            key = str(getattr(definition, "brush_type", "unknown")).casefold()
            counts[key] = counts.get(key, 0) + 1
        return BrushTablesSummary(
            walls=counts.get("wall", 0) + counts.get("wall decoration", 0),
            carpets=counts.get("carpet", 0),
            tables=counts.get("table", 0),
            borders=counts.get("border", 0),
            grounds=counts.get("ground", 0),
            total_brushes=len(self._catalog.brushes),
        )

    def describe(self) -> dict[str, str | int]:
        summary = self.summary()
        return {
            "status": PARITY_STATUS,
            "upstream": UPSTREAM_SOURCE,
            "total_brushes": summary.total_brushes,
            "walls": summary.walls,
            "carpets": summary.carpets,
            "tables": summary.tables,
            "borders": summary.borders,
            "grounds": summary.grounds,
        }

    def definitions_for(self, brush_type: str) -> tuple:
        """Lectura honesta por tipo (etapa 8): sin logica de borde falsa."""
        wanted = str(brush_type).casefold()
        return tuple(
            definition for definition in self._catalog.brushes
            if str(getattr(definition, "brush_type", "")).casefold() == wanted
        )

    def resolve_border(self, brush_type: str, mask: int) -> tuple[int, ...]:
        """Resuelve bordes por mascara de vecinos (etapa 13).

        Misma regla que BorderSolver._rules_for_material
        (border_solver.py:254): border_ids[i] cubre EDGE_ORDER[i % 8].
        Solo devuelve IDs declarados en el catalogo oficial; si la
        mascara es 0 o el tipo no declara bordes, devuelve ().
        """
        from workspace_core.editor.border_solver import EDGE_ORDER, MASK_BITS

        mask = int(mask)
        if mask == 0:
            return ()
        edge_by_bit = {bit: edge for edge, bit in MASK_BITS.items()}
        wanted_edges = {
            edge_by_bit[bit]
            for bit in edge_by_bit
            if mask & bit
        }
        resolved: list[int] = []
        for definition in self.definitions_for(brush_type):
            border_ids = list(getattr(definition, "border_ids", ()) or ())
            for index, border_id in enumerate(border_ids):
                if EDGE_ORDER[index % len(EDGE_ORDER)] in wanted_edges:
                    resolved.append(int(border_id))
        return tuple(dict.fromkeys(resolved))
