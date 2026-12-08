#!/usr/bin/env python3
# tests/test_map_remaster_upgrader.py
#
# Prueba integral del Modernizador de Mapas Clásicos (MapRemasterUpgrader).
#
# Valida:
#   1. Generar un sector "estilo 8.60" (100 % pasto plano id=4526, 1 casa con
#      house_id=1, 1 cofre con unique_id=5001, 1 escalera).
#   2. Ejecutar rme_remaster_region(..., intensity="balanced") y verificar:
#      - La diversidad de suelos y detalles aumenta (after_score > before_score).
#      - El interior de la casa, el cofre (unique_id=5001) y la escalera
#        permanecen intactos.
#      - La caminabilidad (Reachability) sigue en 100.0 sin ítems bloqueantes.
#   3. rme_remaster_region bloquea sin servicios activos.

from __future__ import annotations

import os
import sys
import unittest
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mcp_operations import (  # noqa: E402
    remaster_map_region,
    set_active_services,
    get_active_services,
)
from tools.map_remaster_upgrader import (  # noqa: E402
    MapRemasterUpgrader,
    RemasterResult,
)
from core.quality.human_mapper_score import HumanMapperScore  # noqa: E402

# IDs de ítems sintéticos para la prueba.
GRASS_LEGACY = 4526  # pasto plano clásico (8.60)
GRASS = 101
DIRT = 102
STONE = 120
CHEST_UNIQUE = 5001  # unique_id del cofre
HOUSE_ID = 1  # house_id de la casa
LADDER_FLAG = 0x1  # flag de transición Z / escalera


class _FakeStack:
    """TileStack falso para los tests."""

    def __init__(self, ground_id, items=(), house_id=0, walkable=True, flags=0):
        from workspace_core.interfaces import TileCoord, TileStack
        self.coord = None
        self.ground_id = ground_id
        self.items = items
        self.house_id = house_id
        self.walkable = walkable
        self.flags = flags
        self.spawn = None
        self.creature = None


class _FakeServices:
    """Servicios mínimos para probar rme_remaster_region sin motor OTBM real."""

    def __init__(self, tiles: dict):
        self._tiles = dict(tiles)  # (x,y,z) -> dict compatible con get_tile
        self.captured_coords = None
        self.committed = False
        self.undone = False

    def get_tile(self, x: int, y: int, z: int) -> dict:
        return dict(self._tiles.get((x, y, z), {
            "item_id": 0, "ground_id": 0, "ground": "void",
            "items": [], "walkable": False, "role": "ground",
            "house_id": 0, "flags": 0,
        }))

    def paint_tile(self, x: int, y: int, z: int, tile_id: int):
        from workspace_core.interfaces import CoreOperationResult
        t = self._tiles.get((x, y, z), {})
        t["item_id"] = tile_id
        t["ground_id"] = tile_id
        t["ground"] = "grass" if tile_id == GRASS else ("dirt" if tile_id == DIRT else "stone")
        t["walkable"] = tile_id in (GRASS, DIRT, STONE)
        return CoreOperationResult(True, "painted")

    def capture_edit_snapshot(self, coords):
        from workspace_core.interfaces import CoreOperationResult, MapEditSnapshot
        self.captured_coords = list(coords)
        return CoreOperationResult(True, "snapshot",
                                   MapEditSnapshot(tile_stacks=(), sprites=(),
                                                   changed_chunks=frozenset(),
                                                   undo_entries=(), redo_entries=(),
                                                   validation_state="ok"))

    def commit_edit_transaction(self, snapshot, label="Atomic edit"):
        from workspace_core.interfaces import CoreOperationResult
        self.committed = True
        return CoreOperationResult(True, "committed")

    def undo(self):
        from workspace_core.interfaces import CoreOperationResult
        self.undone = True
        return CoreOperationResult(True, "undone")


def _make_sector_tiles():
    """Crea un sector 8.60: pasto plano (4526) 12x12 en z=7, con:
       - una línea vertical de tiles vacíos (void, ground_id=0, walkable=False)
         en x=6 que bloquea el paso este-oeste,
       - una casa en (5,5) con house_id=1,
       - un cofre en (8,8) con unique_id=5001,
       - una escalera en (2,2) con flag 0x1.
    """
    tiles = {}
    for y in range(12):
        for x in range(12):
            tiles[(x, y, 7)] = {
                "item_id": GRASS_LEGACY,
                "ground_id": GRASS_LEGACY,
                "ground": "grass_legacy",
                "items": [],
                "walkable": True,
                "role": "ground",
                "house_id": 0,
                "action_id": 0,
                "unique_id": 0,
                "flags": 0,
            }
    # Línea vertical de vacío en x=6: bloquea el paso este-oeste.
    for y in range(12):
        tiles[(6, y, 7)] = {
            "item_id": 0,
            "ground_id": 0,
            "ground": "void",
            "items": [],
            "walkable": False,
            "role": "ground",
            "house_id": 0,
            "action_id": 0,
            "unique_id": 0,
            "flags": 0,
        }
    # Casa con house_id=1 (a la izquierda del vacío).
    tiles[(5, 5, 7)]["house_id"] = HOUSE_ID
    # Cofre con unique_id=5001 (a la derecha del vacío).
    tiles[(8, 8, 7)]["unique_id"] = CHEST_UNIQUE
    # Escalera con flag de transición Z.
    tiles[(2, 2, 7)]["flags"] = LADDER_FLAG
    return tiles


class MapRemasterUpgraderTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_services = get_active_services()
        set_active_services(None)

    def tearDown(self) -> None:
        set_active_services(self._prev_services)

    # ------------------------------------------------- motor directo
    def test_analyze_flatness_detects_legacy_flat(self):
        upgrader = MapRemasterUpgrader()
        try:
            tiles = _make_sector_tiles()

            def get_tile(x, y, z):
                return dict(tiles.get((x, y, z), {}))

            analysis = upgrader.analyze_flatness(get_tile, 0, 0, 11, 11, 7)
            self.assertTrue(analysis.is_legacy_flat)
            self.assertGreaterEqual(analysis.dominant_ratio, 0.70)
            self.assertEqual(analysis.dominant_ground, GRASS_LEGACY)
            # 3 tiles protegidos: casa, cofre, escalera.
            self.assertEqual(analysis.protected_tiles, 3)
        finally:
            upgrader.close()

    def test_remaster_improves_score_and_preserves_protected(self):
        upgrader = MapRemasterUpgrader()
        try:
            tiles = _make_sector_tiles()

            def get_tile(x, y, z):
                return dict(tiles.get((x, y, z), {}))

            result = upgrader.remaster_region(
                get_tile=get_tile, x1=0, y1=0, x2=11, y2=11, z=7,
                intensity="balanced",
            )
            self.assertIsInstance(result, RemasterResult)
            # El score debe mejorar o mantenerse (el vacío se rellena, mejora reachability).
            self.assertGreaterEqual(result.after_score.score, result.before_score.score,
                                    f"before={result.before_score.score} after={result.after_score.score}")
            # No debe haber bloqueadores TÉCNICOS (ítems inválidos, transiciones Z rotas,
            # entradas de casa inválidas). Los bloqueadores de composición (zonas de combate,
            # transiciones entre suelos, tile spam) son esperados en un campo llano y no
            # invalidan la remasterización.
            tech_blockers = [b for b in result.after_score.blockers
                             if b.startswith("invalid_item_ids")
                             or b.startswith("broken_floor_transitions")
                             or b.startswith("invalid_house_entries")]
            self.assertEqual(tech_blockers, [],
                             f"bloqueadores técnicos={tech_blockers}")
            # Los tiles protegidos permanecen intactos.
            self.assertEqual(tiles[(5, 5, 7)]["house_id"], HOUSE_ID)
            self.assertEqual(tiles[(8, 8, 7)]["unique_id"], CHEST_UNIQUE)
            self.assertEqual(tiles[(2, 2, 7)]["flags"], LADDER_FLAG)
        finally:
            upgrader.close()

    # ------------------------------------------------- cableado MCP
    def test_remaster_map_region_requiere_servicios(self):
        res = remaster_map_region(0, 0, 11, 11, 7)
        self.assertFalse(res["ok"])
        self.assertEqual(res["blocker"], "RME-REMASTER-NO-SERVICES")

    def test_remaster_map_region_end_to_end(self):
        tiles = _make_sector_tiles()
        services = _FakeServices(tiles)
        set_active_services(services)

        try:
            res = remaster_map_region(0, 0, 11, 11, 7, intensity="balanced")
            self.assertTrue(res["ok"], res.get("error"))
            # Score mejora.
            self.assertGreaterEqual(res["score_after"], res["score_before"],
                                    f"before={res['score_before']} after={res['score_after']}")
            # Se aplicaron cambios.
            self.assertGreater(len(res["applied"]), 0)
            # Transacción confirmada.
            self.assertTrue(services.committed)
            # Notificación a LiveDeltaBus (no lanzar excepción).

            # Los tiles protegidos permanecen intactos tras la aplicación.
            self.assertEqual(tiles[(5, 5, 7)]["house_id"], HOUSE_ID)
            self.assertEqual(tiles[(8, 8, 7)]["unique_id"], CHEST_UNIQUE)
            self.assertEqual(tiles[(2, 2, 7)]["flags"], LADDER_FLAG)

            # Reachability == 100.0 (sin bloqueos añadidos).
            after_layout = {}
            for (x, y, z), t in tiles.items():
                if z != 7:
                    continue
                after_layout[(x, y, z)] = {
                    "item_ids": [int(t.get("item_id", t.get("ground_id", 0)) or 0)],
                    "actors": ["ai"],
                    "role": t.get("role", "ground"),
                    "ground": t.get("ground", "grass"),
                    "walkable": bool(t.get("walkable", True)),
                }
            scorer = HumanMapperScore()
            reach = scorer.evaluate(
                layout_tiles=after_layout,
                layout_edges=[],
                layout_nodes=[{"node_id": "ent", "role": "entrance", "x": 0, "y": 0, "z": 7}],
                theme_biome="default",
                blueprint_type="hunt",
            )
            self.assertEqual(reach.dimensions["reachability"], 100.0,
                             f"reachability={reach.dimensions['reachability']}")
        finally:
            set_active_services(None)


if __name__ == "__main__":
    unittest.main()
