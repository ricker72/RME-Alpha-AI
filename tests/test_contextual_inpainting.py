#!/usr/bin/env python3
# tests/test_contextual_inpainting.py
#
# Prueba integral del Pincel de Inpainting Contextual.
#
# Valida:
#   1. ContextualRegionInpainter conecta un camino oeste->este a traves del
#      interior rellenado (Reachability == 100) y deja bordes coherentes
#      (Transitions >= 85).
#   2. rme_inpaint_region requiere servicios activos (bloqueo sin mapa).
#   3. El motor es determinista y devuelve HumanMapperScoreResult valido.
#
# No requiere un motor OTBM completo: usa un proveedor de tiles sintetico
# para el motor de inpainting y comprueba el cableado de inpaint_map_region.

from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "generators"))

from mcp_operations import (  # noqa: E402
    inpaint_map_region,
    set_active_services,
    get_active_services,
)
from generators.contextual_inpainter import (  # noqa: E402
    ContextualRegionInpainter,
)

GRASS = 101
STONE = 120  # camino


def _make_get_tile():
    """Proveedor sintetico: pasto alrededor, camino piedra entrando por oeste
    (10,15,7) y saliendo por este (20,15,7); interior (11..19, 11..19, 7) vacio."""

    def get_tile(x: int, y: int, z: int) -> dict:
        if z != 7:
            return {"item_id": 0, "ground_id": 0, "ground": "void", "items": [], "walkable": False}
        # Camino oeste y este (fuera del interior 11..19).
        if (x, y) == (10, 15) or (x, y) == (20, 15):
            return {"item_id": STONE, "ground_id": STONE, "ground": "stone", "items": [], "walkable": True}
        # Interior vacio.
        if 11 <= x <= 19 and 11 <= y <= 19:
            return {"item_id": 0, "ground_id": 0, "ground": "void", "items": [], "walkable": False}
        # Resto pasto.
        return {"item_id": GRASS, "ground_id": GRASS, "ground": "grass", "items": [], "walkable": True}

    return get_tile


class ContextualInpaintingTests(unittest.TestCase):
    def setUp(self) -> None:
        self._prev_services = get_active_services()
        set_active_services(None)

    def tearDown(self) -> None:
        set_active_services(self._prev_services)

    # ------------------------------------------------- motor de inpainting
    def test_inpaint_conecta_camino_oeste_este(self):
        inpainter = ContextualRegionInpainter()
        try:
            result = inpainter.inpaint_region(
                get_tile=_make_get_tile(),
                x1=11, y1=11, x2=19, y2=19, z=7,
                prompt_hint="cruce de calle empedrada",
            )
        finally:
            inpainter.close()

        self.assertTrue(result.ok, result.message)
        self.assertEqual(result.biome, "default")
        score = result.score

        # 1. Camino conectado: Reachability == 100 (todas las casillas
        #    caminables alcanzables desde el nodo de entrada).
        self.assertEqual(score.dimensions["reachability"], 100.0,
                         f"reachability={score.dimensions['reachability']}")
        # No bloqueadores de alcanzabilidad ni tecnicos en un parche valido.
        reach_blockers = [b for b in score.blockers
                          if "reachab" in b or "hard_lock" in b or "technical" in b]
        self.assertEqual(reach_blockers, [], f"blockers de alcance/tecnicos={reach_blockers}")

        # 2. Bordes coherentes: Transitions >= 85.
        self.assertGreaterEqual(score.dimensions.get("transitions", 0), 85.0,
                                f"transitions={score.dimensions.get('transitions')}")

        # 3. El interior queda completamente rellenado (no vacios).
        for x in range(11, 20):
            for y in range(11, 20):
                t = result.tiles.get((x, y, 7))
                self.assertIsNotNone(t, f"interior sin rellenar en ({x},{y},7)")
                self.assertNotEqual(int(t.get("item_id", 0)), 0, f"interior vacio en ({x},{y},7)")

    def test_inpaint_deterministico(self):
        inpainter = ContextualRegionInpainter()
        try:
            r1 = inpainter.inpaint_region(get_tile=_make_get_tile(), x1=11, y1=11, x2=19, y2=19, z=7)
            r2 = inpainter.inpaint_region(get_tile=_make_get_tile(), x1=11, y1=11, x2=19, y2=19, z=7)
        finally:
            inpainter.close()
        self.assertEqual(r1.score.score, r2.score.score)
        self.assertEqual(set(r1.tiles.keys()), set(r2.tiles.keys()))

    # ------------------------------------------------- cableado MCP
    def test_inpaint_map_region_requiere_servicios(self):
        res = inpaint_map_region(11, 11, 19, 19, 7)
        self.assertFalse(res["ok"])
        self.assertEqual(res["blocker"], "RME-INPAINT-NO-SERVICES")


if __name__ == "__main__":
    unittest.main()
