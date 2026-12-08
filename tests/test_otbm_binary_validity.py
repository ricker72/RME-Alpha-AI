#!/usr/bin/env python3
"""Prueba binaria estricta del serializador OTBM.

Valida que mapas generados por rme_create_new_map y exportados por
EightLayerMapCompiler usen exclusivamente el serializador certificado de
core/ (workspace_core/editor/iomap_otbm.py): cabecera \\x00\\x00\\x00\\x00,
nodo raiz 0xFE 0x00 (OTBM_ROOTV1), escaping 0xFD, y que vuelven a leerse al
100 % con el lector oficial (scripts/otbm_walk.parse) sin errores.
"""

from __future__ import annotations

import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

from mcp_operations import create_new_otbm_map, rme_create_new_map, write_otbm_map  # noqa: E402
from generators.layered_compiler import (  # noqa: E402
    EightLayerMapCompiler,
    LayoutTile,
    CompilationResult,
    export_compilation_to_otbm,
)
from workspace_core.otbm_gate import prevalidate_otbm  # noqa: E402
from otbm_walk import NODE_END, NODE_START, OTBM_ROOTV1, parse  # noqa: E402

MAGIC = b"\x00\x00\x00\x00"


def _parse_otbm(path: str):
    """Lee con el lector oficial otbm_walk.parse y devuelve (version, tiles).

    tiles: {(x, y, z): (ground_id, [item_ids, ...])}
    """
    tiles: dict[tuple[int, int, int], tuple[int | None, list[int]]] = {}

    def on_tile(x: int, y: int, z: int, ground: int | None, items: list[int]) -> None:
        tiles[(x, y, z)] = (ground, list(items))

    version = parse(path, on_tile)
    return version, tiles


class OtbmBinaryValidityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "tests", "_tmp_otbm_validity",
        )
        os.makedirs(self.tmpdir, exist_ok=True)

    def tearDown(self) -> None:
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _path(self, name: str) -> str:
        return os.path.join(self.tmpdir, name)

    # ------------------------------------------------------------------ blank
    def test_create_new_otbm_map_is_valid_structure(self):
        path = self._path("blank.otbm")
        res = create_new_otbm_map(path, width=32, height=32)
        self.assertTrue(res["ok"])
        self.assertTrue(os.path.isfile(path))

        # Cabecera oficial: identificador \\x00\\x00\\x00\\x00 + 0xFE + tipo raiz 0x00.
        data = open(path, "rb").read()
        self.assertEqual(data[0:4], MAGIC)
        self.assertEqual(data[4], NODE_START)
        self.assertEqual(data[5], OTBM_ROOTV1)

        # Pasa la puerta certificada de pre-validacion.
        gate = prevalidate_otbm(path)
        self.assertTrue(gate.ok, gate.message)

        # Vuelve a leerse sin errores (raiz + MAP_DATA vacio).
        version, tiles = _parse_otbm(path)
        self.assertEqual(version, 0)
        self.assertEqual(tiles, {})

    def test_rme_create_new_map_alias(self):
        path = self._path("alias.otbm")
        res = rme_create_new_map(path, width=16, height=16)
        self.assertTrue(res["ok"])
        gate = prevalidate_otbm(path)
        self.assertTrue(gate.ok, gate.message)

    # ----------------------------------------------------- escaping 0xFD/FE/FF
    def test_item_ids_with_reserved_bytes_round_trip(self):
        path = self._path("escapes.otbm")
        tiles = {
            (0, 0, 0): {"ground": 101, "item_ids": [253, 254, 255]},  # 0xFD/FE/FF
            (5, 5, 0): {"ground": 101, "item_ids": [1000]},
            (2, 3, 1): {"ground": None, "item_ids": [253]},  # 253 -> ground
        }
        write_otbm_map(path, width=16, height=16, tiles=tiles)

        gate = prevalidate_otbm(path)
        self.assertTrue(gate.ok, gate.message)

        version, read = _parse_otbm(path)
        self.assertEqual(version, 0)
        self.assertEqual(len(read), len(tiles))
        for coord in read:
            self.assertIn(coord, tiles)
        # ground = primer item escrito; los items restantes se conservan.
        self.assertEqual(read[(0, 0, 0)][0], 101)
        self.assertEqual(read[(0, 0, 0)][1], [253, 254, 255])  # escaping 0xFD/FE/FF
        self.assertEqual(read[(5, 5, 0)][0], 101)
        self.assertEqual(read[(5, 5, 0)][1], [1000])
        # Sin ground explicito, el primer item_id pasa a ser el ground.
        self.assertEqual(read[(2, 3, 1)][0], 253)
        self.assertEqual(read[(2, 3, 1)][1], [])

    # --------------- EightLayerMapCompiler export via serializador certificado
    def test_compiler_export_round_trip(self):
        path = self._path("compiler.otbm")
        tiles_out: dict[tuple[int, int, int], LayoutTile] = {}
        tiles_out[(10, 20, 0)] = LayoutTile(10, 20, 0, ground="grass", role="ground",
                                            properties={"item_ids": [253, 254, 255]})
        tiles_out[(10, 21, 0)] = LayoutTile(10, 21, 0, ground="rock", role="wall")
        tiles_out[(11, 20, 1)] = LayoutTile(11, 20, 1, ground="void")
        result = CompilationResult(
            graph_id="g-test",
            theme_biome="default",
            layers={},
            final_tiles=tiles_out,
            node_positions={},
            edge_paths={},
        )
        out = export_compilation_to_otbm(result, path, map_width=256, map_height=256)
        self.assertEqual(out, path)

        gate = prevalidate_otbm(path)
        self.assertTrue(gate.ok, gate.message)

        version, read = _parse_otbm(path)
        self.assertEqual(len(read), len(tiles_out))
        self.assertEqual(read[(10, 20, 0)][1], [253, 254, 255])  # escaping via compilador
        self.assertEqual(read[(10, 21, 0)][0], 2030)  # rock
        self.assertEqual(read[(11, 20, 1)][0], 0)  # void

    # -------------------------------------------------------------- EOF valido
    def test_file_ends_cleanly(self):
        path = self._path("eof.otbm")
        create_new_otbm_map(path, width=8, height=8)
        data = open(path, "rb").read()
        self.assertEqual(data[-1], NODE_END)


if __name__ == "__main__":
    unittest.main()
