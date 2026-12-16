"""Reference-image analysis: the same segmentation that builds the map, summarised."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from core.world_generator.image_blueprint import build_directive, parse_remap, segment_image


def analyze_reference_image(
    path: str | Path,
    *,
    columns: int = 160,
    rows: int = 0,
    floor: int = 7,
    origin: tuple[int, int] | None = None,
    px_per_tile: int = 0,
    remap: str = "",
) -> dict[str, Any]:
    """Segment a reference image into terrain roles (columns x rows are MAP TILES).

    px_per_tile > 0 sizes the map from the picture (32 = Tibia client screenshot, 1 = minimap).
    remap reassigns detected roles, e.g. "dirt=structure, sand=grass".
    """
    from PIL import Image

    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source)
    if not 0 <= int(floor) <= 15:
        raise ValueError("floor must be between 0 and 15")
    with Image.open(source) as image:
        width, height = image.size
    segmentation = segment_image(source, int(columns), int(rows), px_per_tile=int(px_per_tile), remap=parse_remap(remap))
    return {
        "format": "rme-image-reference-v2",
        "source": str(source),
        "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "image": {"width": width, "height": height},
        "grid": {"columns": segmentation.cols, "rows": segmentation.rows, "floor": int(floor)},
        "origin": list(origin) if origin else None,
        "px_per_tile": int(px_per_tile),
        "remap": parse_remap(remap),
        "role_histogram": segmentation.histogram,
        "notes": segmentation.notes,
        "asset_resolution": {"authority": "official client catalog and satellite index", "raw_ids_from_image": False},
    }


def build_reconstruction_prompt(analysis: dict[str, Any]) -> str:
    """Prompt for AI Studio. The directive is machine-read; the text is for the model."""
    grid = analysis["grid"]
    origin = analysis.get("origin")
    directive = build_directive(
        analysis["source"], grid["columns"], grid["rows"], grid["floor"],
        tuple(origin) if origin else None,
        px_per_tile=int(analysis.get("px_per_tile", 0)),
        remap=",".join(f"{a}={b}" for a, b in (analysis.get("remap") or {}).items()),
    )
    observed = ", ".join(
        f"{name}={int(count)}" for name, count in sorted(analysis.get("role_histogram", {}).items()) if int(count) > 0
    ) or "sin zonas fiables"
    return (
        f"{directive} Recrea el mapa de la imagen de referencia: {grid['columns']}x{grid['rows']} tiles en el "
        f"floor {grid['floor']}. Conserva proporciones, costas, rios, caminos, montanas y zonas de suelo "
        f"(tiles detectados: {observed}). Los materiales se resuelven con el catalogo oficial; no inventes IDs."
    )
