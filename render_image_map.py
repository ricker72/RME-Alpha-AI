#!/usr/bin/env python3
r"""Imagen -> MAPA REAL (OTBM con tus brushes) -> PNG renderizado con los sprites del cliente.

Copia este archivo a la carpeta del workspace (rme_workspace\rme_workspace) y ejecuta:

    # 1) captura del cliente (32 px = 1 tile); reasigna zonas mal detectadas si hace falta
    python render_image_map.py "C:\ruta\captura.jpg" --ppt 32 --remap "dirt=structure"
    (por defecto llama al pipeline directo: sin IA ni servidor; --via-service usa el camino de AI Studio)

    # 2) minimapa / imagen plana (1 px = 1 tile)
    python render_image_map.py "C:\ruta\minimapa.png" --ppt 1

    # 3) solo renderizar un OTBM que ya exista (por ejemplo el de AI Studio)
    python render_image_map.py --otbm exports\ai_preview_xxxx.otbm --floor 7

Requisitos: haber aplicado apply_image_reconstruction.py. Usa el mismo servicio que AI Studio
(WorkspaceAgentService.generate) y el mismo renderizador de tiles de tus audits (render_final.py),
asi que lo que ves es lo que materializa tu pipeline con tus assets.

Salida (exports\image_maps\):
    <nombre>.otbm            mapa generado
    <nombre>_z<floor>.png    mapa renderizado con sprites reales
    <nombre>_comparacion.png original | zonas detectadas | mapa real
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

MAX_SIDE_PX = 8192


def tile_bounds(tiles: dict, floor: int, margin: int = 1):
    xs = [x for (x, _y, z) in tiles if z == floor]
    ys = [y for (_x, y, z) in tiles if z == floor]
    if not xs:
        return None
    return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin


def render_floor(tiles: dict, floor: int, tile_size: int, tile_renderer, bounds=None):
    """Return (QPixmap, drawn_tiles) with every tile of one floor drawn bottom-up like the viewport."""
    from PySide6.QtGui import QColor, QPainter, QPixmap
    from workspace_core.interfaces import TileCoord, TileState
    from workspace_core.rendering.render_context import RenderContext

    bounds = bounds or tile_bounds(tiles, floor)
    if bounds is None:
        return None, 0
    x1, y1, x2, y2 = bounds
    canvas = QPixmap((x2 - x1 + 1) * tile_size, (y2 - y1 + 1) * tile_size)
    canvas.fill(QColor(0, 0, 0))
    painter = QPainter(canvas)
    context = RenderContext(floor=floor, zoom=1.0, show_grid=False)
    drawn = 0
    for y in range(y1, y2 + 1):
        for x in range(x1, x2 + 1):
            tile = tiles.get((x, y, floor))
            if tile is None:
                continue
            state = TileState(
                coord=TileCoord(x, y, floor),
                ground_sprite=None,
                item_count=len(tile.get("item_ids", [])),
                walkable=True,
                ground_id=tile.get("ground"),
                items=tuple(tile.get("item_ids", [])),
            )
            try:
                pixmap = tile_renderer.render_tile(state, context=context)
            except Exception:  # noqa: BLE001 - one bad tile must not abort the render
                pixmap = None
            if pixmap is None:
                pixmap = QPixmap(tile_size, tile_size)
                pixmap.fill(QColor(40, 40, 40))
            painter.drawPixmap((x - x1) * tile_size, (y - y1) * tile_size, pixmap)
            drawn += 1
    painter.end()
    return canvas, drawn


def load_tiles(otbm_path: Path) -> tuple[dict, int]:
    from scripts.otbm_walk import parse as otbm_parse

    tiles: dict = {}

    def on_tile(x, y, z, ground, items):
        if ground is not None or items:
            tiles[(x, y, z)] = {"ground": ground, "item_ids": list(items)}

    version = otbm_parse(str(otbm_path), on_tile)
    return tiles, version


def pil_to_qimage(image):
    from PySide6.QtGui import QImage

    rgb = image.convert("RGB")
    return QImage(rgb.tobytes("raw", "RGB"), rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()


def main() -> int:
    parser = argparse.ArgumentParser(description="Imagen -> mapa real -> PNG con sprites")
    parser.add_argument("image", nargs="?", help="imagen de referencia (png/jpg)")
    parser.add_argument("--ppt", type=int, default=32, help="pixeles por tile (32 captura del cliente, 1 minimapa)")
    parser.add_argument("--cols", type=int, default=0, help="ancho en tiles (solo si --ppt 0)")
    parser.add_argument("--rows", type=int, default=0)
    parser.add_argument("--floor", type=int, default=7)
    parser.add_argument("--origin", default="", help="esquina X,Y del mapa (por defecto centrado en 1000,1000)")
    parser.add_argument("--remap", default="", help='reasignar zonas, ej. "dirt=structure,sand=grass"')
    parser.add_argument("--otbm", help="renderizar este OTBM en lugar de generar uno")
    parser.add_argument("--tile-size", type=int, default=32)
    parser.add_argument("--via-service", action="store_true",
                        help="usar WorkspaceAgentService (como AI Studio, necesita Planner/IA); por defecto el pipeline se llama directo, sin IA")
    parser.add_argument("--no-ai", action="store_true", help="con --via-service: intenta desactivar el modelo de IA")
    parser.add_argument("--root", default=str(ROOT), help="carpeta del workspace")
    args = parser.parse_args()

    root = Path(args.root).resolve()
    out_dir = root / "exports" / "image_maps"
    out_dir.mkdir(parents=True, exist_ok=True)

    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])  # noqa: F841 - keeps Qt alive for QPixmap

    started = time.monotonic()
    original = None
    stem = "mapa"
    if args.otbm:
        otbm = Path(args.otbm).resolve()
        stem = otbm.stem
    else:
        if not args.image:
            parser.error("indica una imagen o --otbm")
        from core.world_generator.image_blueprint import parse_image_directive, parse_remap, render_preview, render_textured, segment_image
        from core.world_generator.image_reference_analyzer import analyze_reference_image, build_reconstruction_prompt

        image = Path(args.image).resolve()
        stem = f"imagen_{image.stem}"
        origin = tuple(int(v) for v in args.origin.split(",")) if args.origin else None
        analysis = analyze_reference_image(image, columns=args.cols, rows=args.rows, floor=args.floor,
                                           origin=origin, px_per_tile=args.ppt, remap=args.remap)
        grid = analysis["grid"]
        print(f"Imagen {image.name}: mapa de {grid['columns']}x{grid['rows']} tiles, floor {grid['floor']}")
        print("Zonas detectadas:", analysis["role_histogram"])
        segmentation = segment_image(image, grid["columns"], grid["rows"], px_per_tile=args.ppt, remap=parse_remap(args.remap))
        prompt = build_reconstruction_prompt(analysis)
        print("Generando el mapa con el pipeline certificado...")
        if args.via_service:
            from core.editor.workspace_agent_service import WorkspaceAgentService

            service = WorkspaceAgentService(root)
            if args.no_ai:
                try:
                    service.set_ai_mode("none")
                except Exception as exc:  # noqa: BLE001
                    print(f"(aviso) no pude desactivar la IA: {exc}")
            report = service.generate(prompt, output_name=f"{stem}.otbm")
        else:
            # Direct path: image -> blueprint -> certified brushes. No AI model, no Planner server.
            from types import SimpleNamespace

            from core.world_generator.color_first_map_pipeline import generate_color_first_map
            from core.world_generator.mapper_planner import build_mapper_plan

            plan = build_mapper_plan(city_blueprint={}, hunt_blueprint={}, semantic_plan=SimpleNamespace(objective=prompt))
            plan.policies["image_reference"] = parse_image_directive(prompt)
            report = generate_color_first_map(plan, root=root, output_name=f"{stem}.otbm")
        otbm = Path(report["output"]).resolve()
        (out_dir / f"{stem}_reporte.json").write_text(json.dumps(
            {k: report[k] for k in report if k in ("output", "status", "qa", "pre_materialization_qa", "validation")},
            indent=2, default=str), encoding="utf-8")
        original = (image, render_preview(segmentation, 6), render_textured(segmentation, 24))
    print(f"OTBM: {otbm}  ({otbm.stat().st_size:,} bytes)")

    tiles, version = load_tiles(otbm)
    floors = sorted({z for (_x, _y, z) in tiles})
    print(f"{len(tiles):,} tiles en los pisos {floors} (version OTBM {version})")
    if not tiles:
        print("El OTBM no contiene tiles: revisa exports\\PRE_MATERIALIZATION_QA.json y el log.")
        return 1

    from workspace_core.rendering.tile_renderer import create_tile_renderer

    tile_size = args.tile_size
    bounds = tile_bounds(tiles, args.floor if any(z == args.floor for (_x, _y, z) in tiles) else floors[0])
    if bounds and max(bounds[2] - bounds[0] + 1, bounds[3] - bounds[1] + 1) * tile_size > MAX_SIDE_PX:
        tile_size = max(4, MAX_SIDE_PX // max(bounds[2] - bounds[0] + 1, bounds[3] - bounds[1] + 1))
        print(f"Mapa grande: uso {tile_size}px por tile para no pasar de {MAX_SIDE_PX}px.")
    tile_renderer = create_tile_renderer(tile_size=tile_size)

    main_png = None
    for floor in floors:
        canvas, drawn = render_floor(tiles, floor, tile_size, tile_renderer)
        if canvas is None:
            continue
        path = out_dir / f"{stem}_z{floor}.png"
        canvas.save(str(path), "PNG")
        print(f"  z={floor}: {drawn:,} tiles -> {path} ({canvas.width()}x{canvas.height()}px)")
        if floor == args.floor or main_png is None:
            main_png = (path, canvas)

    if original is not None and main_png is not None:
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QColor, QPainter, QPixmap

        image_path, zones, textured = original
        panels = [QPixmap(str(image_path)), QPixmap.fromImage(pil_to_qimage(zones)), main_png[1]]
        height = 480
        scaled = [p.scaledToHeight(height, Qt.TransformationMode.SmoothTransformation) for p in panels]
        sheet = QPixmap(sum(p.width() for p in scaled) + 16 * (len(scaled) - 1), height)
        sheet.fill(QColor(20, 20, 24))
        painter = QPainter(sheet)
        x = 0
        for panel in scaled:
            painter.drawPixmap(x, 0, panel)
            x += panel.width() + 16
        painter.end()
        compare = out_dir / f"{stem}_comparacion.png"
        sheet.save(str(compare), "PNG")
        print(f"Comparacion (original | zonas | mapa real): {compare}")
    print(f"Listo en {time.monotonic() - started:.1f}s. Abre la carpeta: {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
