#!/usr/bin/env python3
"""
diagnose_tile.py
=================
Diagnóstico puntual usando el TileRenderer/AppearanceResolver reales de
RME Alpha AI. Ejecutar DESDE la raíz de rme_workspace:

    python diagnose_tile.py --items 8492 8493 --coord 132 87 7

Qué hace:
1. Resuelve cada item_id contra tu appearances.dat real (categoría 1).
   Si sale "NO RESUELVE", ese id no existe como appearance_id en el
   appearances-*.dat cargado (cliente 11.00 / Canary) -> el bug es de
   mapeo de IDs (catálogos APPEARANCE_* / OTBM del core certificado),
   NO de rendering. Este proyecto no usa Tibia.dat clásico ni 10.98.
2. Si resuelve, imprime sus flags crudos (top/bottom/unpass/unmove/
   animation_frames/etc.) y en qué capa de DRAW_ORDER caería
   (_item_draw_layer), para detectar mala clasificación (ej: un boat
   cayendo en "Stack Item" tapado por algo de capa superior).
3. Si tiene animation_frames > 1, imprime frame_at() en 3 timestamps
   distintos para confirmar que el frame realmente cambia.
4. Si se pasa --coord, construye un TileStack sintético con esos items
   sobre esa coord y llama a draw_commands()/render() reales, mostrando
   diagnostics() acumulados (missing sprite, missing appearance, etc.).

Esto reemplaza la adivinanza: te da el motivo exacto para ese id/mapa.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# QPixmap (usado por TileRenderer.render) exige una QGuiApplication viva.
# En headless se usa offscreen para no abrir ventana.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from workspace_core.rendering.tile_renderer import create_tile_renderer
from workspace_core.rendering.render_context import RenderContext
from workspace_core.interfaces import TileCoord, TileStack


def ensure_qapp() -> None:
    try:
        from PySide6.QtWidgets import QApplication

        if QApplication.instance() is None:
            QApplication([])
    except Exception as exc:  # noqa: BLE001 - diagnóstico debe seguir sin pixmap
        print(f"  AVISO: sin QApplication ({exc}); render() puede fallar.", file=sys.stderr)


def describe_item(renderer, item_id: int) -> None:
    print(f"\n=== item_id {item_id} ===")
    appearance = renderer.appearance_resolver.resolve(item_id)
    if appearance is None:
        print("  NO RESUELVE como appearance_id categoria=1 (objetos).")
        print("  -> Ese id no existe en el appearances-*.dat cargado.")
        print("     Revisa la versión del asset (CLIENT_VERSION 1100) y los")
        print("     catálogos APPEARANCE_ITEM/RENDER del core certificado;")
        print("     este proyecto no usa Tibia.dat clásico, .spr ni items.otb.")
        return

    layer = renderer._item_draw_layer(item_id)
    flags = appearance.flags
    print(f"  layer asignada       : {layer}")
    print(f"  animation_frames     : {appearance.animation_frames}")
    print(f"  pattern (x,y,z)      : {appearance.pattern_x},{appearance.pattern_y},{appearance.pattern_z}")
    print(f"  layers               : {appearance.layers}")
    print(f"  sprite_ids (n={len(appearance.sprite_ids)})")
    interesting = (
        "top", "top_effect", "bottom", "unpass", "unmove", "unsight",
        "hangable", "hook_south", "hook_east", "stackable", "splash",
        "fluid_container", "elevation", "draw_offset_x", "draw_offset_y",
        "light_brightness", "light_color",
    )
    for key in interesting:
        if key in flags:
            print(f"  flag[{key:<16}] = {flags[key]}")

    if appearance.animation_frames > 1:
        print("  --- muestreo de animation_resolver.frame_at ---")
        for t in (0, 500, 1500):
            frame = renderer.animation_resolver.frame_at(appearance, elapsed_ms=t, seed=0)
            print(f"    elapsed_ms={t:>5} -> frame={frame}")
        if len({renderer.animation_resolver.frame_at(appearance, elapsed_ms=t, seed=0) for t in (0, 500, 1500)}) == 1:
            print("  *** ALERTA: el frame NO cambia entre timestamps. ***")
            print("      Revisa animation_phases/duration_ms para este id")
            print("      (puede que las fases vengan vacías o en 0ms).")


def describe_tile(renderer, coord: TileCoord, item_ids: list[int]) -> None:
    print(f"\n=== tile sintético en {coord} con items {item_ids} ===")
    items = [{"id": item_id} for item_id in item_ids]
    stack = TileStack(coord=coord, ground_id=None, flags=0, items=tuple(items))
    context = RenderContext(elapsed_ms=0)
    commands = renderer.draw_commands(stack, context)
    if not commands:
        print("  draw_commands() devolvió 0 comandos -> nada que pintar.")
    for command in commands:
        print(f"  layer={command.layer:<12} appearance_id={command.appearance_id:<6} "
              f"sprites={len(command.sprite_ids)} animated={command.animated} frame={command.frame}")

    result = renderer.render(stack, context)
    print(f"\n  render() -> pixmap_none={result.pixmap is None} stack_height={result.stack_height}")
    if result.diagnostics:
        print("  diagnostics de este render:")
        for line in result.diagnostics:
            print(f"    - {line}")

    print("\n  diagnostics acumulados del renderer (missing sprite/appearance):")
    for line in renderer.diagnostics():
        print(f"    - {line}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-root", default=None, help="Carpeta con appearances-*.dat (si no, autodetecta)")
    parser.add_argument("--items", nargs="+", type=int, required=True, help="item_id(s) a inspeccionar")
    parser.add_argument("--coord", nargs=3, type=int, metavar=("X", "Y", "Z"),
                         help="Si se pasa, arma un tile sintético con --items en esa coord")
    args = parser.parse_args()

    ensure_qapp()
    renderer = create_tile_renderer(args.asset_root)

    for item_id in args.items:
        describe_item(renderer, item_id)

    if args.coord:
        coord = TileCoord(*args.coord)
        describe_tile(renderer, coord, args.items)


if __name__ == "__main__":
    main()
