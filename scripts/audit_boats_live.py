#!/usr/bin/env python3
"""
audit_boats_live.py
====================
A diferencia de diagnose_tile.py (tiles SINTETICOS), este script usa el
pipeline real end-to-end: abre el .otbm con el engine certificado,
pide chunks reales via get_map_chunk(), y por cada tile que segun el
OTBM crudo (scripts/otbm_walk.py, sin el Core) DEBERIA tener un boat,
compara contra lo que TileState/TileRenderer realmente producen.

Aisla el problema en una de dos capas:
  A) Si el item_id del boat NO aparece en state.items/ground_id del chunk
     del engine -> bug en el Core certificado (OTBM -> TileState pierde
     el item).
  B) Si SI aparece pero renderer.render(...) da pixmap vacio/None o hay
     diagnostics() -> bug en workspace_core/rendering.

Uso (desde la raiz de rme_workspace):

    python scripts/audit_boats_live.py --otbm /ruta/Naxedmap11.otbm --sample 40

Boat ids verificados 1:1 contra resources/materials/tilesets/boats.xml.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BOAT_RANGES = [
    (1748, 1748), (1751, 1771), (4881, 4990), (4929, 4946),
    (4997, 5007), (5082, 5085), (5745, 5746), (5748, 5749),
    (7213, 7231), (7262, 7263), (12037, 12038), (12054, 12055),
    (31948, 31948), (31931, 31946),
]
BOAT_IDS = frozenset(i for lo, hi in BOAT_RANGES for i in range(lo, hi + 1))


def find_boat_tiles_from_raw_otbm(otbm_path: str, limit: int) -> list[tuple[int, int, int, int, list[int]]]:
    """Fuente de verdad del .otbm crudo (scripts/otbm_walk.py, sin el Core)."""
    from scripts.build.otbm_walk import parse

    found: list[tuple[int, int, int, int, list[int]]] = []

    def visit(x, y, z, ground, items):
        if ground in BOAT_IDS or any(i in BOAT_IDS for i in items):
            found.append((x, y, z, ground, list(items)))
            if len(found) >= limit:
                raise StopIteration

    try:
        parse(otbm_path, visit)
    except StopIteration:
        pass
    return found


def _stack_item_id(value) -> int | None:
    if isinstance(value, dict):
        value = value.get("id") or value.get("item_id")
    else:
        value = getattr(value, "id", value)
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--otbm", required=True)
    parser.add_argument("--asset-root", default=None)
    parser.add_argument("--sample", type=int, default=40)
    args = parser.parse_args()

    print("1) Tiles con boats en el .otbm crudo...")
    raw_tiles = find_boat_tiles_from_raw_otbm(args.otbm, args.sample)
    print(f"   Encontrados {len(raw_tiles)} tiles con boats (muestra).")
    if not raw_tiles:
        print("   Sin boats en este mapa segun el parser crudo.")
        return

    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])

    from workspace_core.adapter import load_core_engine
    from workspace_core.rendering.render_context import RenderContext
    from workspace_core.rendering.tile_renderer import create_tile_renderer

    print("2) Abriendo con el engine certificado...")
    # Carga ansiosa del CertifiedCoreAdapter (sin warmup progresivo en
    # background: este script necesita el core listo de forma sincrona).
    os.environ["RME_WORKSPACE_EAGER_CORE"] = "1"
    engine = load_core_engine(start_progressive=False)
    result = engine.open_otbm(args.otbm)
    print(f"   open_otbm ok={result.ok} message={result.message!r}")
    if not result.ok:
        return

    renderer = create_tile_renderer(args.asset_root)
    ctx = RenderContext(elapsed_ms=0)

    print("3) Chequeo previo: boat ids crudos vs appearances cargado...")
    all_raw_boat_ids = {i for _, _, _, g, items in raw_tiles for i in ([g] + items) if i in BOAT_IDS}
    unresolvable = sorted(i for i in all_raw_boat_ids if renderer.appearance_resolver.resolve(i) is None)
    if unresolvable:
        print(f"   AVISO namespace: {len(unresolvable)} boat ids del OTBM no existen")
        print(f"   como appearance_id (server_id vs client_id?): {unresolvable[:15]}")
    else:
        print(f"   OK: los {len(all_raw_boat_ids)} boat ids resuelven como appearances.")

    core_missing = []
    render_missing = []
    ok = 0

    from collections import defaultdict

    # Agrupa por chunk: una extracción por chunk en vez de una por tile.
    by_chunk: dict[tuple[int, int, int], list] = defaultdict(list)
    for row in raw_tiles:
        x, y, z = row[0], row[1], row[2]
        by_chunk[(x - (x % 32), y - (y % 32), z)].append(row)

    for (base_x, base_y, z), rows in sorted(by_chunk.items()):
        chunk = engine.get_map_chunk(base_x, base_y, z, 32, 32)
        states = {(t.coord.x, t.coord.y, t.coord.z): t for t in chunk.tiles}
        for x, y, zz, ground_expected, items_expected in rows:
            state = states.get((x, y, zz))
            if state is None:
                core_missing.append((x, y, zz, "tile ausente del chunk del Core"))
                continue

            actual_ids = {_stack_item_id(state.ground_id)}
            actual_ids.update(_stack_item_id(v) for v in (state.items or ()))
            actual_ids.discard(None)
            expected_ids = ({ground_expected} | set(items_expected)) & BOAT_IDS
            missing_here = expected_ids - actual_ids
            if missing_here:
                core_missing.append((x, y, zz, f"boats {sorted(missing_here)} en crudo pero NO en TileState"))
                continue

            tile_result = renderer.render(state, ctx)
            if tile_result.pixmap is None or tile_result.pixmap.isNull() or tile_result.diagnostics:
                render_missing.append((x, y, zz, tuple(tile_result.diagnostics)))
                continue
            ok += 1

    print(f"\nOK (boat presente y renderiza): {ok}")
    print(f"FALLA EN CORE (item se pierde antes del renderer): {len(core_missing)}")
    for row in core_missing[:15]:
        print("   ", row)
    print(f"FALLA EN RENDERING (llega el item pero no pinta): {len(render_missing)}")
    for row in render_missing[:15]:
        print("   ", row)


if __name__ == "__main__":
    main()
