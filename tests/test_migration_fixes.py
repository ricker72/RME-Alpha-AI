#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests de los ajustes de migración (catálogo, guardas y escritor OTBM).

Cubren los tres puntos que no estaban probados en el repositorio de destino:

1. El adaptador del catálogo enriquecido (``roles`` + ``server_attributes``)
   y la guarda que impide borrar la base de referencia del Planner.
2. La guarda de ``build_item_catalog.py`` para no sobrescribir el catálogo
   rico ``APPEARANCE_ITEM_CATALOG.json``.
3. ``scripts/generar_otbm.py`` usando el escritor certificado y produciendo
   un ``.otbm`` que el lector oficial vuelve a leer.
"""

from __future__ import annotations

import os
import sys

import pytest

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)


# ---------------------------------------------------------------------------
# 1. Catálogo enriquecido + guarda de la base de referencia
# ---------------------------------------------------------------------------
def test_learned_catalog_adapter_handles_rich_schema():
    from scripts.enrich_jsonl_to_sqlite import (
        _guard_output_database,
        normalize_catalog_entry,
    )

    rich_ground = {
        "name": "Grass",
        "roles": ["GROUND", "NATURE"],
        "server_attributes": {"primarytype": "ground"},
    }
    props = normalize_catalog_entry(rich_ground)
    assert props["role"] == "ground"
    assert props["walkable"] is True
    assert props["floorchange"] is None

    rich_wall = {"name": "Stone Wall", "roles": ["WALL"], "server_attributes": {}}
    wall = normalize_catalog_entry(rich_wall)
    assert wall["role"] == "structure_or_obstacle"
    assert wall["walkable"] is False

    rich_stairs = {
        "name": "Stairs",
        "roles": ["STAIR"],
        "server_attributes": {"floorchange": "down"},
    }
    stairs = normalize_catalog_entry(rich_stairs)
    assert stairs["floorchange"] == "down"
    assert stairs["walkable"] is False

    # Legacy flat shape is returned untouched.
    flat = {"role": "ground", "walkable": "1", "floorchange": None}
    assert normalize_catalog_entry(flat) is flat

    # Guarda: nunca borrar la base de referencia del Planner.
    with pytest.raises(RuntimeError):
        _guard_output_database(
            os.path.join(WORKSPACE_ROOT, "exports", "planner_knowledge",
                         "RME_PLANNER_KNOWLEDGE.sqlite3")
        )
    # La base del corpus aprendido sí está permitida.
    _guard_output_database(
        os.path.join(WORKSPACE_ROOT, "exports", "planner_knowledge",
                     "RME_PLANNER_LEARNED.sqlite3")
    )


# ---------------------------------------------------------------------------
# 2. build_item_catalog no debe pisar el catálogo rico
# ---------------------------------------------------------------------------
def test_build_item_catalog_refuses_rich_catalog_overwrite(tmp_path):
    import scripts.build_item_catalog as build_item_catalog

    destination = tmp_path / "APPEARANCE_ITEM_CATALOG.json"
    with pytest.raises(SystemExit) as exc:
        build_item_catalog.main(["--out", str(destination)])
    assert exc.value.code == 2
    assert not destination.exists()


# ---------------------------------------------------------------------------
# 3. generar_otbm usa el escritor certificado
# ---------------------------------------------------------------------------
def test_generar_otbm_uses_certified_writer(tmp_path):
    import scripts.generar_otbm as generar_otbm
    from scripts.otbm_walk import parse

    output = tmp_path / "demo.otbm"
    rc = generar_otbm.main([
        "--output", str(output),
        "--width", "8",
        "--height", "8",
        "--floors", "1",
    ])
    assert rc == 0
    assert output.is_file()

    data = output.read_bytes()
    # Identificador oficial y nodo raíz OTBM_ROOTV1 (0x00).
    assert data[0:4] == b"\x00\x00\x00\x00"
    assert data[4] == 0xFE
    assert data[5] == 0x00

    tiles: dict[tuple[int, int, int], tuple[int | None, list[int]]] = {}

    def on_tile(x, y, z, ground, items):
        tiles[(x, y, z)] = (ground, list(items))

    parse(str(output), on_tile)
    assert len(tiles) == 8 * 8
    assert all(ground == 101 for ground, _ in tiles.values())
    # El perímetro lleva el muro (2030) además del ground.
    assert 2030 in tiles[(0, 0, 0)][1]
    assert 2030 in tiles[(7, 7, 0)][1]
    assert 2030 not in tiles[(3, 3, 0)][1]


# ---------------------------------------------------------------------------
# 4. El esquema MCP usa `output_path` y el adaptador lo traduce a la firma
#    de `create_new_otbm_map` (que además conserva `path` como alias).
# ---------------------------------------------------------------------------
def test_mcp_registry_adapter_accepts_output_path():
    from mcp_tools_registry import get_tool_registry

    target_dir = os.path.join(WORKSPACE_ROOT, "tests", "_tmp_migration_adapter")
    target = os.path.join(target_dir, "adapter.otbm")
    os.makedirs(target_dir, exist_ok=True)
    try:
        tool = get_tool_registry().get("rme_create_new_map")
        assert tool is not None
        result = tool.handler(
            {
                "output_path": target,
                "width": 8,
                "height": 8,
                "load_into_editor": False,
                "create_empty_sidecars": False,
            },
            None,
        )
        assert result["ok"], result
        assert os.path.isfile(target)
    finally:
        for name in os.listdir(target_dir):
            os.remove(os.path.join(target_dir, name))
        os.rmdir(target_dir)

