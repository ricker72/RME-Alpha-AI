"""Minimap I/O parity — source/iominimap.cpp/h. Etapa 12: export PNG real."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QColor, QImage

PARITY_STATUS = "png-export-etapa-12"
UPSTREAM_SOURCE = "source/iominimap.h"

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class MinimapExport:
    scale: int = 2
    output_format: str = "png"

    def describe(self) -> dict[str, object]:
        return {"scale": self.scale, "format": self.output_format, "raster_via": "QImage"}


def export_png(width: int, height: int, pixels: list[tuple[int, int, int]]) -> bytes:
    """Exporta pixeles RGB a PNG real (etapa 12).

    Los colores los provee el llamador (p.ej. RmeMinimapModel con
    rme_minimap_color_to_rgb); aquí no se inventa mapeo RME.
    """
    width, height = int(width), int(height)
    if width <= 0 or height <= 0:
        raise ValueError("dimensiones vacias")
    if len(pixels) != width * height:
        raise ValueError(f"pixeles {len(pixels)} != {width}x{height}")
    image = QImage(width, height, QImage.Format_RGB32)
    index = 0
    for y in range(height):
        for x in range(width):
            red, green, blue = pixels[index]
            image.setPixelColor(x, y, QColor(int(red), int(green), int(blue)))
            index += 1
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        raise RuntimeError("QImage no pudo codificar PNG")
    return bytes(buffer.data())


def save_png(path: str | Path, width: int, height: int, pixels: list[tuple[int, int, int]]) -> Path:
    target = Path(path)
    target.write_bytes(export_png(width, height, pixels))
    return target


def export_image(width: int, height: int, pixels: list[tuple[int, int, int]], fmt: str = "PNG") -> bytes:
    """Encode RGB pixels as PNG or BMP (RME Export Minimap formats).

    OTMM stays out on purpose: its blocks need ground speed + walk flags
    per tile, which no certified feed provides — a fabricated one would
    corrupt client minimaps. The format choice lists it disabled instead.
    """
    kind = str(fmt or "PNG").strip().upper()
    if kind not in {"PNG", "BMP"}:
        raise ValueError(f"unsupported minimap image format: {fmt!r}")
    width, height = int(width), int(height)
    if width <= 0 or height <= 0:
        raise ValueError("dimensiones vacias")
    if len(pixels) != width * height:
        raise ValueError(f"pixeles {len(pixels)} != {width}x{height}")
    image = QImage(width, height, QImage.Format_RGB32)
    index = 0
    for y in range(height):
        for x in range(width):
            red, green, blue = pixels[index]
            image.setPixelColor(x, y, QColor(int(red), int(green), int(blue)))
            index += 1
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, kind):
        raise RuntimeError(f"QImage no pudo codificar {kind}")
    return bytes(buffer.data())


def collect_area_pixels(
    services: Any,
    x1: int, y1: int, x2: int, y2: int,
    floors: list[int],
    *,
    block: int = 256,
) -> dict[int, tuple[int, int, list[tuple[int, int, int]]]]:
    """Minimap RGB pixels per floor for a tile rectangle (RME parity).

    One pixel per tile, colors from the same minimap-color resolution as
    the viewport (RmeMinimapModel.tile_color). Floors without a single
    colored tile are skipped so exports never ship black blanks.
    """
    from workspace_core.editor.rme_minimap import (
        RmeMinimapModel,
        rme_minimap_color_to_rgb,
    )

    model = RmeMinimapModel(services)
    width = max(0, int(x2) - int(x1))
    height = max(0, int(y2) - int(y1))
    if width <= 0 or height <= 0:
        raise ValueError("area vacia")
    result: dict[int, tuple[int, int, list[tuple[int, int, int]]]] = {}
    for floor in floors:
        pixels: list[tuple[int, int, int]] = [(0, 0, 0)] * (width * height)
        painted = 0
        for by in range(int(y1), int(y2), block):
            for bx in range(int(x1), int(x2), block):
                chunk = services.map.get_map_chunk(
                    bx, by, int(floor),
                    min(block, int(x2) - bx), min(block, int(y2) - by),
                )
                for tile in chunk.tiles:
                    color_index = model.tile_color(tile)
                    if not color_index:
                        continue
                    px = int(tile.coord.x) - int(x1)
                    py = int(tile.coord.y) - int(y1)
                    if 0 <= px < width and 0 <= py < height:
                        pixels[py * width + px] = rme_minimap_color_to_rgb(color_index)
                        painted += 1
        if painted:
            result[int(floor)] = (width, height, pixels)
    return result


def describe() -> dict[str, str]:
    return {"status": PARITY_STATUS, "upstream": UPSTREAM_SOURCE}
