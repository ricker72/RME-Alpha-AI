#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Genera un archivo ``.otbm`` de demostración para RME Alpha AI.

El escritor de ``.otbm`` vive en :func:`mcp_operations.write_otbm_map`, que usa
el serializador certificado de ``workspace_core/editor/iomap_otbm.py``.  Este
script es solo un ejemplo de uso: crea un mapa con ground, un borde de muros y
algunas decoraciones, sin depender de rutas absolutas del sistema.

Uso::

    python scripts/generar_otbm.py
    python scripts/generar_otbm.py --output exports/generated/mi_mapa.otbm

Salida por defecto: ``exports/generated/demo_64x64.otbm`` relativa a la raíz del
workspace.
"""

from __future__ import annotations

import argparse
import os
import sys

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if WORKSPACE_ROOT not in sys.path:
    sys.path.insert(0, WORKSPACE_ROOT)

DEFAULT_OUTPUT = os.path.join(
    WORKSPACE_ROOT, "exports", "generated", "demo_64x64.otbm"
)

# IDs de ejemplo (ver GROUND_ITEM_IDS en generators/contextual_inpainter.py).
GROUND_ITEM_ID = 101      # earth / grass
WALL_ITEM_ID = 2030       # rock wall
DECORATION_ITEM_ID = 3681  # bush


def build_demo_tiles(
    width: int = 64,
    height: int = 64,
    floor_count: int = 2,
) -> dict[tuple[int, int, int], dict]:
    """Devuelve el diccionario ``tiles`` que consume ``write_otbm_map``."""
    tiles: dict[tuple[int, int, int], dict] = {}
    for z in range(floor_count):
        for y in range(height):
            for x in range(width):
                item_ids: list[int] = []
                on_border = (
                    x == 0 or x == width - 1 or y == 0 or y == height - 1
                )
                if on_border:
                    item_ids.append(WALL_ITEM_ID)
                elif x % 5 == 0 and y % 5 == 0:
                    item_ids.append(DECORATION_ITEM_ID)
                tiles[(x, y, z)] = {
                    "ground": GROUND_ITEM_ID,
                    "item_ids": item_ids,
                }
    return tiles


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Genera un mapa .otbm de demostración con el escritor certificado."
    )
    parser.add_argument(
        "--output",
        default=DEFAULT_OUTPUT,
        help="Ruta del .otbm de salida (por defecto exports/generated/demo_64x64.otbm)",
    )
    parser.add_argument("--width", type=int, default=64)
    parser.add_argument("--height", type=int, default=64)
    parser.add_argument("--floors", type=int, default=2)
    parser.add_argument(
        "--description",
        default="RME Alpha AI demo map",
        help="Descripción almacenada en el nodo MAP_DATA",
    )
    args = parser.parse_args(argv)

    if args.width <= 0 or args.height <= 0 or args.floors <= 0:
        parser.error("--width, --height y --floors deben ser positivos")

    output_path = os.path.abspath(
        args.output
        if os.path.isabs(args.output)
        else os.path.join(WORKSPACE_ROOT, args.output)
    )
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    tiles = build_demo_tiles(args.width, args.height, args.floors)

    from mcp_operations import write_otbm_map  # import tardío: evita ciclos

    write_otbm_map(
        output_path,
        width=args.width,
        height=args.height,
        tiles=tiles,
        description=args.description,
    )

    print(f"Archivo .otbm creado: {output_path}")
    print(
        f"  Dimensiones: {args.width}x{args.height}, "
        f"pisos: {args.floors}"
    )
    print(f"  Tamaño: {os.path.getsize(output_path)} bytes")
    print("\nPuedes abrirlo en el editor RME o en cualquier editor de OTBM.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
