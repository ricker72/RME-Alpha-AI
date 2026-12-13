"""Compact, floor-aware visual knowledge extracted from an OTBM reference."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from core.world_generator.reference_map_corpus import ReferenceMapCorpusAnalyzer
from rme_rendering.rme_mapcolors import rme_minimap_color_to_rgb


class ReferenceVisualPackageBuilder:
    """Builds local RME-like minimaps without exporting source tile geometry."""

    def __init__(self, root: str | Path = ".") -> None:
        self.root = Path(root).resolve()

    def build(self, source: str | Path, output_dir: str | Path) -> dict[str, Any]:
        source_path = Path(source).expanduser().resolve()
        analyzer = ReferenceMapCorpusAnalyzer(self.root)
        tiles, towns = analyzer._read_tiles(source_path)
        output = Path(output_dir)
        output.mkdir(parents=True, exist_ok=True)
        floors: list[dict[str, Any]] = []
        for floor in sorted({int(tile["z"]) for tile in tiles}):
            floor_tiles = [tile for tile in tiles if int(tile["z"]) == floor]
            floors.append(self._floor(analyzer, floor, floor_tiles, output, source_path.stem))
        package = {
            "format": "rme-reference-visual-v1",
            "source_sha256": analyzer._sha256(source_path),
            "source_name": source_path.stem,
            "towns": towns,
            "floors": floors,
            "exchange": {
                "procedural": ["official_ids", "floor_grammar", "minimap_colors", "transitions", "connectors"],
                "models": ["visual_manifest", "minimap_paths", "role_counts", "uncertainty_flags"],
                "privacy": "coordinates and tile stacks remain local",
            },
        }
        path = output / f"{source_path.stem.replace(' ', '_')}.visual.json"
        path.write_text(json.dumps(package, indent=2, sort_keys=True), encoding="utf-8")
        return package | {"path": str(path)}

    @staticmethod
    def _floor(analyzer: ReferenceMapCorpusAnalyzer, floor: int, tiles: list[dict[str, Any]], output: Path, stem: str) -> dict[str, Any]:
        xs = [int(tile["x"]) for tile in tiles]
        ys = [int(tile["y"]) for tile in tiles]
        min_x, max_x, min_y, max_y = min(xs), max(xs), min(ys), max(ys)
        colors: Counter[int] = Counter()
        roles: Counter[str] = Counter()
        connectors: Counter[str] = Counter()
        for tile in tiles:
            for item_id in tile.get("items", []):
                roles.update(analyzer.category_by_item.get(int(item_id), ("unclassified",)))
                connectors.update(analyzer.vertical_connector_by_item.get(int(item_id), ()))
            color = analyzer._tile_minimap_color(tile)
            if color is not None:
                colors[int(color[0])] += 1
        scale = max(1, min(4, 1024 // max(1, max(max_x - min_x + 1, max_y - min_y + 1))))
        image = Image.new("RGB", ((max_x - min_x + 1) * scale, (max_y - min_y + 1) * scale), (0, 0, 0))
        draw = ImageDraw.Draw(image)
        for tile in tiles:
            color = analyzer._tile_minimap_color(tile)
            if color is None:
                continue
            rgb = rme_minimap_color_to_rgb(int(color[0]))
            x = (int(tile["x"]) - min_x) * scale
            y = (int(tile["y"]) - min_y) * scale
            draw.rectangle((x, y, x + scale - 1, y + scale - 1), fill=rgb)
        grid_step = max(8, 16 * scale)
        for x in range(0, image.width, grid_step):
            draw.line((x, 0, x, image.height), fill=(20, 20, 20))
        for y in range(0, image.height, grid_step):
            draw.line((0, y, image.width, y), fill=(20, 20, 20))
        image_path = output / f"{stem.replace(' ', '_')}-z{floor}-minimap.png"
        image.save(image_path)
        return {
            "floor": floor,
            "bounds": [min_x, min_y, max_x, max_y],
            "tile_count": len(tiles),
            "scale": scale,
            "minimap_path": str(image_path),
            "minimap_colors": [{"color": key, "rgb": list(rme_minimap_color_to_rgb(key)), "count": value} for key, value in colors.most_common()],
            "role_counts": dict(roles),
            "vertical_connectors": dict(connectors),
            "uncertainty_flags": ["missing_minimap_color"] if len(colors) == 0 else [],
        }


__all__ = ["ReferenceVisualPackageBuilder"]
