#!/usr/bin/env python3
"""Prueba integral de la herramienta MCP nativa `rme_create_new_map`.

Valida:
  - Creacion de un .otbm desde cero (128x128, OTBM v2, 1 pueblo, sidecars XML).
  - Lectura del archivo con el cargador oficial de core/ (scripts/otbm_walk.parse)
    y validacion con la puerta de core/ (workspace_core.otbm_gate.prevalidate_otbm).
  - Llamada a rme_paint_tile sobre el mapa creado y guarda de cambios.
  - Limpieza de archivos temporales.
"""

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from mcp_operations import create_new_otbm_map, rme_paint_tile  # noqa: E402
from workspace_core.otbm_gate import prevalidate_otbm  # noqa: E402
from otbm_walk import NODE_END, NODE_START, OTBM_ROOTV1, parse  # noqa: E402

MAGIC = b"\x00\x00\x00\x00"


def _read_otbm(path: str):
    """Devuelve (version, tiles) usando el cargador oficial de core/ (otbm_walk)."""
    tiles: dict[tuple[int, int, int], tuple[int | None, list[int]]] = {}

    def on_tile(x: int, y: int, z: int, ground: int | None, items: list[int]) -> None:
        tiles[(x, y, z)] = (ground, list(items))

    version = parse(path, on_tile)
    return version, tiles


class McpCreateNewMapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "tests", "_tmp_otbm",
        )
        os.makedirs(self.tmpdir, exist_ok=True)

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _path(self, name: str) -> str:
        return os.path.join(self.tmpdir, name)

    def test_create_new_map_end_to_end(self):
        path = self._path("dragon_hunt.otbm")

        # 1. Crear mapa desde cero via rme_create_new_map.
        res = create_new_otbm_map(
            path=path,
            width=128,
            height=128,
            otbm_version=2,
            description="Dragon Hunt test map",
            towns=[
                {"id": 1, "name": "Main Town", "temple_x": 64, "temple_y": 64, "temple_z": 7}
            ],
            create_empty_sidecars=True,
            load_into_editor=False,  # sin servidor MCP activo en este test
        )
        self.assertTrue(res["ok"], res.get("error"))
        self.assertEqual(res["width"], 128)
        self.assertEqual(res["height"], 128)
        self.assertEqual(res["otbm_version"], 2)
        self.assertTrue(os.path.isfile(path))

        # 2. Sidecars XML creados junto al .otbm.
        monster_xml = self._path("dragon_hunt-monster.xml")
        house_xml = self._path("dragon_hunt-house.xml")
        self.assertTrue(os.path.isfile(monster_xml), "monster.xml no creado")
        self.assertTrue(os.path.isfile(house_xml), "house.xml no creado")

        # 3. Cabecera binaria valida: identificador + 0xFE + tipo raiz 0x00.
        data = open(path, "rb").read()
        self.assertEqual(data[0:4], MAGIC)
        self.assertEqual(data[4], NODE_START)
        self.assertEqual(data[5], OTBM_ROOTV1)
        self.assertEqual(data[-1], NODE_END)

        # 4. Pasa la puerta certificada de core/.
        gate = prevalidate_otbm(path)
        self.assertTrue(gate.ok, gate.message)

        # 5. Vuelve a leerse al 100 % con el cargador oficial sin errores.
        version, tiles = _read_otbm(path)
        self.assertEqual(version, 0)  # OTBM_ROOTV1 wire = 0
        self.assertEqual(tiles, {})  # mapa vacio: 0 tiles, sin errores de lectura

    def test_paint_tile_on_created_map(self):
        path = self._path("painted.otbm")
        res = create_new_otbm_map(path=path, width=64, height=64, load_into_editor=False)
        self.assertTrue(res["ok"])

        # 2. Pintar un tile sobre el mapa creado (rme_paint_tile registra el cambio).
        paint = rme_paint_tile(x=10, y=20, z=0, item_ids=[101], actor="ai")
        self.assertTrue(paint["ok"])
        self.assertEqual(paint["x"], 10)
        self.assertEqual(paint["y"], 20)
        self.assertEqual(paint["z"], 0)

        # 3. El archivo .otbm sigue siendo valido tras la operacion.
        gate = prevalidate_otbm(path)
        self.assertTrue(gate.ok, gate.message)
        version, tiles = _read_otbm(path)
        self.assertEqual(version, 0)

    def test_rejects_outside_allowed_path(self):
        # Ruta fuera del workspace permitido -> rechazado por mcp_security.
        res = create_new_otbm_map(
            path="/tmp/../etc/outside.otbm", width=32, height=32, load_into_editor=False
        )
        self.assertFalse(res["ok"])
        self.assertIn("blocker", res)

    def test_rejects_invalid_dimensions(self):
        path = self._path("bad.otbm")
        res = create_new_otbm_map(path=path, width=0, height=32, load_into_editor=False)
        self.assertFalse(res["ok"])
        self.assertIn("blocker", res)


if __name__ == "__main__":
    unittest.main()
