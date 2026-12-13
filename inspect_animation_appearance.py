#!/usr/bin/env python3
"""
inspect_animation_appearance.py
===============================
Escanea appearances contra el appearances-*.dat real y reporta, por cada
item: composición (dimensiones, patrón, capas, sprites, flags), familia /
materials (brushes del materials.xml que lo referencian), animaciones
(frames, fases, loop, sync + muestreo fino de frame_at) y fallos de
parseo de sprites (missing vs decode failed).

Ejecutar DESDE la raíz de rme_workspace:

    python inspect_animation_appearance.py --items 946 5064 5066
    python inspect_animation_appearance.py --range 5060 5070 --fail-only
    python inspect_animation_appearance.py --items 946 --output reporte.txt

Códigos de salida: 0 sin fallos, 1 con fallos de resolve/sprites,
2 error fatal (sin renderer/assets).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# QPixmap (usado al probar sprites) exige una QGuiApplication viva.
# En headless se usa offscreen para no abrir ventana.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def ensure_qapp() -> None:
    try:
        from PySide6.QtWidgets import QApplication

        if QApplication.instance() is None:
            QApplication([])
    except Exception as exc:  # noqa: BLE001 - el reporte igual se genera
        print(f"  AVISO: sin QApplication ({exc}); el probe de sprites puede fallar.",
              file=sys.stderr)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--items", nargs="+", type=int,
                       help="IDs a escanear (ej: --items 946 5064 5066)")
    group.add_argument("--range", nargs=2, type=int, metavar=("START", "END"),
                       help="Rango inclusivo a escanear (ej: --range 5060 5070)")
    parser.add_argument("--sprite-cap", type=int, default=64,
                        help="Máx. sprites probados por appearance (def: 64)")
    parser.add_argument("--fail-only", action="store_true",
                        help="Mostrar solo items con fallos + resumen")
    parser.add_argument("--output", type=Path, default=None,
                        help="Guardar el reporte en un archivo")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001 - consola Windows (cp1252) sin UTF-8
        pass
    if args.range is not None:
        start, end = args.range
        if end < start:
            print(f"[ERROR] rango inválido: {start}..{end} (END < START)",
                  file=sys.stderr)
            return 2
        item_ids = list(range(start, end + 1))
    else:
        item_ids = list(dict.fromkeys(args.items or ()))
    if not item_ids:
        print("[ERROR] sin IDs que escanear.", file=sys.stderr)
        return 2

    ensure_qapp()

    from panels.animation_inspector_hud import scan_appearances

    report, scans = scan_appearances(item_ids, sprite_cap=max(0, args.sprite_cap))
    if args.fail_only and scans:
        failing = [s for s in scans if not s.resolved or s.failing_sprites]
        keep = {s.item_id for s in failing}
        blocks = [
            block for block in report.split("\n\n")
            if not block.startswith("=== appearance ")
            or any(block.startswith(f"=== appearance {item_id} ")
                   or block.startswith(f"=== appearance {item_id}\n")
                   for item_id in keep)
        ]
        report = "\n\n".join(blocks)

    print(report)
    if args.output is not None:
        args.output.write_text(report, encoding="utf-8")
        print(f"\nReporte guardado en: {args.output}")

    if not scans:
        return 2
    has_failures = any(not s.resolved or s.failing_sprites for s in scans)
    return 1 if has_failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
