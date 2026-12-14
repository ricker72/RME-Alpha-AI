"""Reference-image analysis without inventing client asset IDs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def analyze_reference_image(path: str | Path, *, columns: int = 32, rows: int = 32, floor: int = 7) -> dict[str, Any]:
    """Convert a screenshot into a bounded semantic grid for certified resolution."""
    from PIL import Image, ImageStat

    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if not 0 <= int(floor) <= 15:
        raise ValueError("floor must be between 0 and 15")
    columns, rows = max(1, min(256, int(columns))), max(1, min(256, int(rows)))
    image = Image.open(source).convert("RGB")
    cell_w, cell_h = image.width / columns, image.height / rows
    cells: list[dict[str, Any]] = []
    roles = {"water": 0, "ground": 0, "stone": 0, "wood": 0, "nature": 0, "structure": 0, "unknown": 0}
    for gy in range(rows):
        for gx in range(columns):
            box = (round(gx * cell_w), round(gy * cell_h), round((gx + 1) * cell_w), round((gy + 1) * cell_h))
            stat = ImageStat.Stat(image.crop(box))
            red, green, blue = (int(value) for value in stat.mean)
            role = _classify(red, green, blue)
            roles[role] += 1
            cells.append({"grid": [gx, gy], "floor": int(floor), "role": role, "rgb": [red, green, blue]})
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    perspective = "top_down" if image.width / max(1, image.height) < 2.2 else "wide_or_perspective"
    return {
        "format": "rme-image-reference-v1", "source": str(source), "sha256": digest,
        "image": {"width": image.width, "height": image.height, "perspective": perspective},
        "grid": {"columns": columns, "rows": rows, "floor": int(floor)},
        "role_histogram": roles, "cells": cells,
        "asset_resolution": {"authority": "official client catalog and satellite index", "raw_ids_from_image": False},
    }


def build_reconstruction_prompt(analysis: dict[str, Any]) -> str:
    grid = analysis["grid"]
    roles = analysis.get("role_histogram", {})
    observed = ", ".join(
        f"{name}={int(count)} celdas"
        for name, count in sorted(roles.items())
        if int(count) > 0
    ) or "sin clasificación cromática fiable"
    return (
        f"VISUAL_REFERENCE_IMAGE={analysis['source']}\n"
        f"IMAGE_GRID_ROLES={observed}\n"
        "Reconstruye un mapa único desde esta referencia visual analizada. "
        f"Usa una cuadrícula de {grid['columns']}x{grid['rows']} en floor {grid['floor']}. "
        "HERRAMIENTAS OBLIGATORIAS: reference_scan, asset_catalog, minimap_first, "
        "biome_profile, border_solver, playability_qa, viewport_review y vision_model "
        "cuando el proveedor elegido admita imágenes. Declara cuáles se activaron y su resultado. "
        "Antes del diseño, entrega un inventario por categoría: grounds, waters, borders, "
        "nature, walls, structures, decorations y vertical_connectors. Para cada material "
        "incluye nombre oficial, ID de cliente validado, brush/plantilla, satellite disponible "
        "y fuente; si falta evidencia, marca 'no encontrado' y no inventes IDs. "
        "Conserva proporciones, costas, caminos, edificios, paredes, agua y naturaleza. "
        "Resuelve cada rol mediante appearances.dat, catalog-content.json y satellites oficiales; "
        "no inventes IDs ni copies coordenadas. Detecta perspectiva, valida floors 0-15, "
        "bordes por ground, conectividad y objetos fuera de agua o paredes. "
        "Materializa exclusivamente con el Core certificado y respeta el rectángulo de la cuadrícula. "
        "Si la imagen carece de detalle, informa la incertidumbre y diseña una variante original "
        "con objetos diferentes, manteniendo composición, floors y jugabilidad."
    )


def _classify(red: int, green: int, blue: int) -> str:
    if blue > red * 1.18 and blue > green * 1.08:
        return "water"
    if green > red * 1.08 and green > blue * 1.05:
        return "nature"
    if red > blue * 1.35 and green > blue * 1.15:
        return "wood"
    if abs(red - green) < 22 and abs(green - blue) < 22 and red < 150:
        return "stone"
    if red > 150 and green > 130 and blue < 110:
        return "ground"
    return "unknown"

