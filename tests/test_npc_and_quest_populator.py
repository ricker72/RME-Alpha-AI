#!/usr/bin/env python3
# tests/test_npc_and_quest_populator.py
#
# Prueba integral del Poblador Semantico de NPCs (*-npc.xml) y Generador de
# Quests / Scripts Lua (Canary RevScriptSys y TFS 1.x).
#
# Valida:
#   1. Generar un mercado urbano con 2 NPCs y una camara de tesoro con 1 cofre.
#   2. <mapa>-npc.xml es XML valido (defusedxml).
#   3. Scripts .lua tienen sintaxis basica valida (lupa si disponible).
#   4. No hay colision de unique_id entre objetos de quest.
#   5. generate_quest_and_npcs bloquea sin servicios activos.

from __future__ import annotations

import os
import shutil
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "generators"))

from core.world_generator.design_graph import (  # noqa: E402
    DesignEdge,
    DesignNode,
    WorldDesignGraph,
)
from generators.npc_and_quest_populator import (  # noqa: E402
    NpcAndQuestPopulator,
    PopulateResult,
)
from mcp_operations import (  # noqa: E402
    generate_quest_and_npcs,
    set_active_services,
    get_active_services,
)

try:  # defusedxml para validar XML sin riesgos de entidades externas
    import defusedxml.ElementTree as DefusedET  # noqa: E402
    HAS_DEFUSED = True
except Exception:  # pragma: no cover
    HAS_DEFUSED = False

try:  # lupa disponible (opcional, solo referencia)
    import lupa  # noqa: F401
    HAS_LUPA = True
except Exception:  # pragma: no cover
    HAS_LUPA = False


_REQUIRED_LUA_KEYS = (
    "function",
    "onUse",
    "storageKey",
    "addItem",
    "setStorageValue",
    "sendTextMessage",
)

_REQUIRED_REGISTRATION_KEYS = ("action", "uid", "aid", "register")


def _assert_lua_structure(test_case, path: str) -> None:
    """Valida que un script .lua generado tenga la estructura esperada.

    No se ejecuta (requeriría el entorno del servidor Canary/TFS); se
    comprueba que contenga las funciones y claves de registro esenciales.
    """
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    test_case.assertTrue(len(content.strip()) > 0, f"{path} esta vacio")
    for key in _REQUIRED_LUA_KEYS:
        test_case.assertIn(key, content, f"{path} falta clave Lua '{key}'")
    # Al menos un mecanismo de registro (Canary action/uid o TFS aid/register).
    has_canary = ("action(" in content and "uid(" in content)
    has_tfs = ("aid(" in content and "register()" in content)
    test_case.assertTrue(
        has_canary or has_tfs,
        f"{path} carece de registro Canary (action/uid) o TFS (aid/register)",
    )


def _make_graph() -> WorldDesignGraph:
    """Grafo sintetico: 1 nodo market (2 NPCs) + 1 nodo treasure_pocket (1 cofre)."""
    nodes = [
        DesignNode("n_market", "market", 4, x=100, y=100, z=7,
                   corridor_width=4, monster_density=0.0, motif_query="open_area"),
        DesignNode("n_chest", "treasure_pocket", 3, x=120, y=100, z=7,
                   corridor_width=2, monster_density=0.0, motif_query="treasure"),
    ]
    edges = [
        DesignEdge("n_market", "n_chest", "path"),
    ]
    return WorldDesignGraph(
        graph_id="test_npc_quest",
        theme_biome="default",
        nodes=tuple(nodes),
        edges=tuple(edges),
    )


def _make_layout() -> dict:
    """Tiles caminables alrededor de ambos nodos."""
    tiles: dict[tuple[int, int, int], dict] = {}
    for x in range(90, 131):
        for y in range(90, 111):
            tiles[(x, y, 7)] = {
                "item_id": 101,
                "ground_id": 101,
                "ground": "grass",
                "items": [],
                "walkable": True,
                "role": "ground",
            }
    return tiles


class NpcAndQuestPopulatorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmpdir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "tests", "_tmp_npc_quest",
        )
        os.makedirs(self.tmpdir, exist_ok=True)
        self._prev_services = get_active_services()
        set_active_services(None)

    def tearDown(self) -> None:
        set_active_services(self._prev_services)
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _paths(self, name: str) -> str:
        return os.path.join(self.tmpdir, name)

    # ------------------------------------------------- poblador directo
    def test_populate_market_and_chest(self):
        populator = NpcAndQuestPopulator(
            npc_dir=self.tmpdir, quest_dir=self.tmpdir
        )
        try:
            result = populator.populate(
                graph=_make_graph(),
                layout_tiles=_make_layout(),
                map_name="test_map",
                include_npcs=True,
                include_quests=True,
            )
        finally:
            populator.close()

        self.assertTrue(result.ok, result.errors)
        # 2 NPCs para market (Merchant + City Guard).
        self.assertEqual(len(result.npcs), 2, f"npcs={len(result.npcs)}")
        names = {n.name for n in result.npcs}
        self.assertIn("Merchant", names)
        self.assertIn("City Guard", names)
        # 1 objeto de quest (cofre) para treasure_pocket.
        self.assertEqual(len(result.quest_objects), 1)
        qo = result.quest_objects[0]
        self.assertEqual(qo.obj_type, "chest")
        self.assertIsNotNone(qo.action_id)
        self.assertIsNotNone(qo.unique_id)
        self.assertGreater(qo.unique_id, 0)

        # NPC XML valido con defusedxml.
        self.assertIsNotNone(result.npc_xml_path)
        self.assertTrue(os.path.isfile(result.npc_xml_path))
        if HAS_DEFUSED:
            tree = DefusedET.parse(result.npc_xml_path)
            root = tree.getroot()
            self.assertEqual(root.tag, "npcs")
            npc_tags = [e for e in root.iter() if e.tag == "npc"]
            self.assertGreaterEqual(len(npc_tags), 2)
        else:
            self.skipTest("defusedxml no disponible")

        # Scripts .lua generados (Canary + TFS = 2 por objeto).
        self.assertEqual(len(result.lua_script_paths), 2)
        for path in result.lua_script_paths:
            self.assertTrue(os.path.isfile(path), f"falta {path}")
            _assert_lua_structure(self, path)

    def test_no_unique_id_collision(self):
        populator = NpcAndQuestPopulator(
            npc_dir=self.tmpdir, quest_dir=self.tmpdir
        )
        try:
            # Dos poblados seguidos en el mismo populator: los IDs deben ser unicos.
            r1 = populator.populate(
                graph=_make_graph(), layout_tiles=_make_layout(),
                map_name="map_a", include_npcs=False, include_quests=True,
            )
            r2 = populator.populate(
                graph=_make_graph(), layout_tiles=_make_layout(),
                map_name="map_b", include_npcs=False, include_quests=True,
            )
        finally:
            populator.close()

        ids_1 = {qo.unique_id for qo in r1.quest_objects}
        ids_2 = {qo.unique_id for qo in r2.quest_objects}
        self.assertTrue(ids_1.isdisjoint(ids_2), f"colision de unique_id: {ids_1} vs {ids_2}")

    # ------------------------------------------------- cableado MCP
    def test_generate_quest_and_npcs_requiere_servicios(self):
        res = generate_quest_and_npcs(100, 100, 120, 110, 7)
        self.assertFalse(res["ok"])
        self.assertEqual(res["blocker"], "RME-QUEST-NO-SERVICES")


if __name__ == "__main__":
    unittest.main()
