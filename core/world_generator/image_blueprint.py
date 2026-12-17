"""Recreate a map from a reference image (minimap, screenshot or art).

The image is resampled to a tile grid, every tile is classified into a terrain role,
the result is cleaned (noise, speckles, thin paths) and rasterised into a
SemanticColorBlueprint, which the existing color-first pipeline materialises with the
certified brushes. Asset IDs are never read from the image.
"""

from __future__ import annotations

import colorsys
import re
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
N8 = N4 + ((1, 1), (1, -1), (-1, 1), (-1, -1))

MIN_TILES, MAX_TILES = 24, 512

# role -> semantic token of the official palette (see SemanticColorPalette.official_defaults)
ROLE_TOKEN = {
    "water": "sea",
    "grass": "grass",
    "swamp": "swamp",
    "sand": "sand",
    "dirt": "krailos_dirt",
    "mountain": "mountain",
    "lava": "krailos_orange",
    "purple": "krailos_purple",
    "yellow": "krailos_yellow",
}
ROLE_PREVIEW_RGB = {
    "water": (40, 90, 220), "grass": (60, 170, 70), "swamp": (70, 110, 90), "sand": (235, 220, 150),
    "dirt": (150, 105, 60), "mountain": (140, 140, 140), "lava": (230, 90, 40),
    "purple": (150, 90, 190), "yellow": (230, 200, 60), "road": (200, 170, 110),
    "structure": (210, 150, 90), "wall": (120, 70, 50),
}
# roles that are voted per tile but are not terrain by themselves
STRUCTURE_ROLES = ("wood", "building", "structure")


# --------------------------------------------------------------------------- directive
_DIRECTIVE = re.compile(r"\[\[RME_IMAGE\s+(.*?)\]\]", re.S)
_KEYVAL = re.compile(r'(\w+)=(?:"([^"]*)"|(\S+))')
_LEGACY = re.compile(r'VISUAL_REFERENCE_IMAGE=(?:"([^"]+)"|(.+?))(?=\s+IMAGE_GRID_ROLES=|\s+Reconstruye|\n|$)')


VALID_ROLES = ("water", "grass", "swamp", "sand", "dirt", "mountain", "lava", "purple", "yellow", "structure", "stone")


def parse_remap(text: str) -> dict[str, str]:
    """'dirt=structure, sand=grass' -> {'dirt': 'structure', 'sand': 'grass'} (valid roles only)."""
    result: dict[str, str] = {}
    for part in re.split(r"[,;]", str(text or "")):
        if "=" in part:
            a, b = (value.strip().lower() for value in part.split("=", 1))
            if a in VALID_ROLES and b in VALID_ROLES:
                result[a] = b
    return result


def build_directive(path: str | Path, cols: int, rows: int, floor: int = 7, origin: tuple[int, int] | None = None,
                    px_per_tile: int = 0, remap: str = "") -> str:
    """One-line machine directive that survives whitespace normalisation of the prompt."""
    parts = [f'path="{Path(path)}"', f"cols={int(cols)}", f"rows={int(rows)}", f"floor={int(floor)}"]
    if px_per_tile:
        parts.append(f"ppt={int(px_per_tile)}")
    if parse_remap(remap):
        parts.append('remap="' + ",".join(f"{a}={b}" for a, b in parse_remap(remap).items()) + '"')
    if origin:
        parts.append(f"origin={int(origin[0])},{int(origin[1])}")
    return "[[RME_IMAGE " + " ".join(parts) + "]]"


def parse_image_directive(text: str) -> dict[str, Any] | None:
    """Return the image reference of an objective (new directive or legacy line), or None."""
    text = str(text or "")
    match = _DIRECTIVE.search(text)
    fields: dict[str, str] = {}
    if match:
        fields = {k: (q if q else b) for k, q, b in _KEYVAL.findall(match.group(1))}
    else:
        legacy = _LEGACY.search(text)
        if legacy:
            fields = {"path": (legacy.group(1) or legacy.group(2) or "").strip()}
    path = fields.get("path", "").strip()
    if not path:
        return None
    source = Path(path).expanduser()
    if not source.is_file():
        return None

    def number(key: str, default: int, low: int, high: int) -> int:
        try:
            return max(low, min(high, int(float(fields.get(key, default)))))
        except (TypeError, ValueError):
            return default

    reference: dict[str, Any] = {
        "path": str(source),
        "cols": number("cols", 160, 1, MAX_TILES),
        "rows": number("rows", 0, 0, MAX_TILES),
        "floor": number("floor", 7, 0, 15),
    }
    if "ppt" in fields:
        reference["px_per_tile"] = number("ppt", 0, 0, 256)
    if parse_remap(fields.get("remap", "")):
        reference["remap"] = parse_remap(fields["remap"])
    origin = fields.get("origin", "")
    if re.fullmatch(r"-?\d+,-?\d+", origin):
        reference["origin"] = [int(v) for v in origin.split(",")]
    return reference


# --------------------------------------------------------------------------- classification
def classify_rgb(red: int, green: int, blue: int) -> str:
    """Terrain role of one colour (Tibia minimaps, client screenshots and art).

    Calibrated on real client screenshots: grass is an olive green (h~75-100, v~0.35-0.5),
    earth is saturated brown, paved roads/plazas are warm greys, rock is neutral grey and
    wooden floors / plaster walls are the light browns and creams of the buildings.
    """
    h, s, v = colorsys.rgb_to_hsv(red / 255, green / 255, blue / 255)
    h *= 360
    if v < 0.12:
        return "shade"                               # outlines, shadows, black void
    if s < 0.10:
        if v > 0.88:
            return "sand"                            # snow / white
        return "mountain" if v >= 0.25 else "shade"  # neutral grey = rock
    if 195 <= h < 265 and s >= 0.25:
        return "water"
    if 160 <= h < 195:
        return "water" if v >= 0.45 else "swamp"
    if (h < 25 or h >= 340) and s > 0.6 and v > 0.55:
        return "lava"
    if 64 <= h < 160 and s >= 0.22:
        return "shade" if v < 0.20 else "grass"     # very dark green = tree canopy / shadow
    if 265 <= h < 335 and s >= 0.25:
        return "purple"
    if 38 <= h < 64 and s >= 0.60 and v > 0.6:
        return "yellow"
    if 38 <= h < 64 and s >= 0.35 and v >= 0.75:
        return "sand"
    if 15 <= h < 64:
        if (s >= 0.45 and v < 0.50) or (s >= 0.55 and v < 0.75):
            return "dirt"                            # saturated brown earth (client and minimap)
        if s >= 0.30 and v >= 0.50:
            return "wood"                            # wooden floors / roofs
        if s < 0.30 and v >= 0.62 and 38 <= h < 62:
            return "building"                        # cream plaster / pale walls
        if s < 0.30:
            return "stone"                           # paved road, plaza, cobble
        return "dirt" if v < 0.55 else "wood"
    return "dirt" if v < 0.5 else "stone"


@dataclass
class Segmentation:
    cols: int
    rows: int
    grid: list[list[str]]                      # role per tile ("" = none)
    roads: set[tuple[int, int]] = field(default_factory=set)
    histogram: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    structures: set[tuple[int, int]] = field(default_factory=set)
    paved: set[tuple[int, int]] = field(default_factory=set)


def _resample(path: str | Path, cols: int, rows: int):
    from PIL import Image

    image = Image.open(path).convert("RGB")
    # Flat, low-colour art (Tibia minimaps) must keep exact colours; photos are area-averaged.
    small = image.copy()
    small.thumbnail((256, 256))
    flat = len(small.getcolors(maxcolors=70) or ()) > 0
    method = Image.NEAREST if (flat and (image.width <= cols * 2 or image.height <= rows * 2)) else Image.BOX
    if image.width < cols or image.height < rows:
        method = Image.NEAREST
    return image.resize((cols, rows), method), image.width, image.height, flat


def _mode_filter(grid: list[list[str]], passes: int = 2) -> None:
    rows, cols = len(grid), len(grid[0])
    for _ in range(passes):
        source = [row[:] for row in grid]
        for y in range(rows):
            for x in range(cols):
                counts: Counter[str] = Counter()
                for dx, dy in N8:
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < cols and 0 <= ny < rows:
                        counts[source[ny][nx]] += 1
                role, n = counts.most_common(1)[0]
                if role != source[y][x] and n >= 5:
                    grid[y][x] = role


def _components(grid: list[list[str]]) -> list[tuple[str, list[tuple[int, int]]]]:
    rows, cols = len(grid), len(grid[0])
    seen = [[False] * cols for _ in range(rows)]
    result = []
    for y in range(rows):
        for x in range(cols):
            if seen[y][x] or not grid[y][x]:
                continue
            role, cells, queue = grid[y][x], [], deque([(x, y)])
            seen[y][x] = True
            while queue:
                cx, cy = queue.popleft()
                cells.append((cx, cy))
                for dx, dy in N4:
                    nx, ny = cx + dx, cy + dy
                    if 0 <= nx < cols and 0 <= ny < rows and not seen[ny][nx] and grid[ny][nx] == role:
                        seen[ny][nx] = True
                        queue.append((nx, ny))
            result.append((role, cells))
    return result


def _neighbour_role(grid: list[list[str]], cells: list[tuple[int, int]], skip: set[str] | None = None) -> str:
    rows, cols = len(grid), len(grid[0])
    members = set(cells)
    counts: Counter[str] = Counter()
    for x, y in cells:
        for dx, dy in N4:
            nx, ny = x + dx, y + dy
            if 0 <= nx < cols and 0 <= ny < rows and (nx, ny) not in members:
                role = grid[ny][nx]
                if role and not (skip and role in skip):
                    counts[role] += 1
    return counts.most_common(1)[0][0] if counts else ""


def _absorb_small(grid: list[list[str]], min_area: int) -> int:
    absorbed = 0
    for role, cells in sorted(_components(grid), key=lambda item: len(item[1])):
        if len(cells) < min_area:
            target = _neighbour_role(grid, cells)
            if target and target != role:
                for x, y in cells:
                    grid[y][x] = target
                absorbed += len(cells)
    return absorbed


def _shift(cells: set[tuple[int, int]], radius: int, grow: bool) -> set[tuple[int, int]]:
    offsets = [(dx, dy) for dx in range(-radius, radius + 1) for dy in range(-radius, radius + 1)]
    if grow:
        return {(x + dx, y + dy) for x, y in cells for dx, dy in offsets}
    return {c for c in cells if all((c[0] + dx, c[1] + dy) in cells for dx, dy in offsets)}


def _thin_cells(cells: set[tuple[int, int]], radius: int = 2) -> set[tuple[int, int]]:
    """Cells of strips up to 2*radius wide: the part removed by a morphological opening."""
    opened = _shift(_shift(cells, radius, grow=False), radius, grow=True) & cells
    return cells - opened


def _detect_roads(grid: list[list[str]], roles: tuple[str, ...] = ("dirt", "sand", "mountain")) -> set[tuple[int, int]]:
    """Thin dirt/sand/grey strips inside another terrain are paths, not ground."""
    rows, cols = len(grid), len(grid[0])
    roads: set[tuple[int, int]] = set()
    for role in roles:
        cells = {(x, y) for y in range(rows) for x in range(cols) if grid[y][x] == role}
        if not cells:
            continue
        thin = _thin_cells(cells, 1 if role == "mountain" else 2)
        thin_grid = [[role if (x, y) in thin else "" for x in range(cols)] for y in range(rows)]
        for _, comp in _components(thin_grid):
            xs, ys = [c[0] for c in comp], [c[1] for c in comp]
            longest = max(max(xs) - min(xs), max(ys) - min(ys)) + 1
            if len(comp) >= 8 and longest >= 6 and len(comp) / longest <= 4.2:
                members = set(comp)
                wet = sum(
                    1 for x, y in comp for dx, dy in N4
                    if 0 <= y + dy < rows and 0 <= x + dx < cols and (x + dx, y + dy) not in members
                    and grid[y + dy][x + dx] == "water"
                )
                if wet / len(comp) <= 0.25:      # a strip hugging the water is a beach/shore, not a road
                    roads.update(comp)
    for x, y in roads:
        counts = Counter(
            grid[y + dy][x + dx] for dx, dy in N4
            if 0 <= y + dy < rows and 0 <= x + dx < cols and (x + dx, y + dy) not in roads
            and grid[y + dy][x + dx] not in ("dirt", "sand", "mountain", "water", "structure", "")
        )
        base = counts.most_common(1)[0][0] if counts else None
        if base is None:
            counts = Counter(
                grid[y + dy][x + dx] for dx, dy in N8
                if 0 <= y + dy < rows and 0 <= x + dx < cols and (x + dx, y + dy) not in roads
                and grid[y + dy][x + dx] not in ("water", "structure", "")
            )
            base = counts.most_common(1)[0][0] if counts else "grass"
        grid[y][x] = base
    return roads


_VOTE_WEIGHT = {"shade": 0.12, "lava": 2.5, "water": 1.2}


def _vote_tiles(path: str | Path, cols: int, rows: int):
    """Classify source pixels and let every tile take a weighted majority (robust to sprite texture)."""
    from PIL import Image

    image = Image.open(path).convert("RGB")
    tile_w, tile_h = image.width / cols, image.height / rows
    stride_x, stride_y = max(1, int(tile_w // 8)), max(1, int(tile_h // 8))
    pixels = image.load()
    cache: dict[tuple[int, int, int], str] = {}
    grid: list[list[str]] = []
    for ty in range(rows):
        line = []
        y0, y1 = int(ty * tile_h), max(int(ty * tile_h) + 1, int((ty + 1) * tile_h))
        for tx in range(cols):
            x0, x1 = int(tx * tile_w), max(int(tx * tile_w) + 1, int((tx + 1) * tile_w))
            votes: Counter[str] = Counter()
            for y in range(y0, min(y1, image.height), stride_y):
                for x in range(x0, min(x1, image.width), stride_x):
                    rgb = pixels[x, y]
                    key = (rgb[0] >> 2, rgb[1] >> 2, rgb[2] >> 2)
                    role = cache.get(key)
                    if role is None:
                        role = cache[key] = classify_rgb(*rgb)
                    votes[role] += _VOTE_WEIGHT.get(role, 1.0)
            line.append(max(votes.items(), key=lambda kv: kv[1])[0] if votes else "shade")
        grid.append(line)
    return grid, image.width, image.height


def _fill_shade(grid: list[list[str]]) -> None:
    """Tiles that are only outline/shadow take the role of their neighbours."""
    for _ in range(3):
        changed = False
        for y, line in enumerate(grid):
            for x, role in enumerate(line):
                if role == "shade":
                    counts = Counter(
                        grid[y + dy][x + dx] for dx, dy in N8
                        if 0 <= y + dy < len(grid) and 0 <= x + dx < len(line) and grid[y + dy][x + dx] != "shade"
                    )
                    if counts:
                        line[x] = counts.most_common(1)[0][0]
                        changed = True
        if not changed:
            break
    for line in grid:
        for x, role in enumerate(line):
            if role == "shade":
                line[x] = "mountain"


def _remove_boats(grid: list[list[str]]) -> int:
    """Small elongated masses without vegetation, floating in water, are vessels (items), not land."""
    rows, cols = len(grid), len(grid[0])
    land = [[("" if grid[y][x] == "water" else "land") for x in range(cols)] for y in range(rows)]
    removed = 0
    for _, comp in _components(land):
        roles = {grid[y][x] for x, y in comp}
        xs, ys = [c[0] for c in comp], [c[1] for c in comp]
        width, height = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
        touches_edge = min(xs) == 0 or min(ys) == 0 or max(xs) == cols - 1 or max(ys) == rows - 1
        elongated = max(width, height) >= 1.6 * min(width, height) and min(width, height) >= 2
        if (not touches_edge and 6 <= len(comp) <= 90 and elongated
                and not roles & {"grass", "swamp", "mountain", "lava"}):
            for x, y in comp:
                grid[y][x] = "water"
            removed += len(comp)
    return removed


def _merge_structures(grid: list[list[str]]) -> tuple[set[tuple[int, int]], int]:
    """wood/building tiles become one 'structure' role; tiny ones are noise."""
    for line in grid:
        for x, role in enumerate(line):
            if role in STRUCTURE_ROLES:
                line[x] = "structure"
    cells: set[tuple[int, int]] = set()
    dropped = 0
    for role, comp in _components(grid):
        if role != "structure":
            continue
        if len(comp) < 6:
            target = _neighbour_role(grid, comp, skip={"structure"}) or "grass"
            for x, y in comp:
                grid[y][x] = target
            dropped += len(comp)
        else:
            cells.update(comp)
    return cells, dropped


def segment_image(path: str | Path, cols: int, rows: int = 0, *, detect_roads: bool = True, px_per_tile: int = 0,
                  remap: dict[str, str] | None = None) -> Segmentation:
    """Segment an image into terrain roles. `px_per_tile` > 0 sizes the map from the image (32 = client screenshot)."""
    from PIL import Image

    with Image.open(path) as probe:
        width, height = probe.size
    if px_per_tile and px_per_tile > 0:
        cols, rows = round(width / px_per_tile), round(height / px_per_tile)
    cols = max(1, min(MAX_TILES, int(cols)))
    rows = int(rows) if rows else round(cols * height / max(1, width))
    rows = max(1, min(MAX_TILES, rows))
    small = cols < MIN_TILES or rows < MIN_TILES
    notes = [f"source {width}x{height}px -> {cols}x{rows} tiles"
             + (f" ({px_per_tile}px per tile)" if px_per_tile else "")]
    flat = False
    if small or (px_per_tile and px_per_tile > 1):
        grid, _, _ = _vote_tiles(path, cols, rows)
        notes.append("client screenshot (per-pixel vote per tile)")
    else:
        image, _, _, flat = _resample(path, max(MIN_TILES, cols), max(MIN_TILES, rows))
        cols, rows = image.size
        pixels = image.load()
        cache: dict[tuple[int, int, int], str] = {}
        grid = []
        for y in range(rows):
            line = []
            for x in range(cols):
                rgb = pixels[x, y]
                key = (rgb[0] >> 2, rgb[1] >> 2, rgb[2] >> 2)
                role = cache.get(key)
                if role is None:
                    role = cache[key] = classify_rgb(*rgb)
                line.append(role)
            grid.append(line)
        notes.append("flat-colour art" if flat else "photo/art (area averaged)")
    _fill_shade(grid)
    if remap:
        applied = {a: b for a, b in remap.items() if a != b}
        for line in grid:
            for x, role in enumerate(line):
                if role in applied:
                    line[x] = applied[role]
        notes.append("remap " + ",".join(f"{a}->{b}" for a, b in applied.items()))
    if not small and not px_per_tile:
        _mode_filter(grid, 1 if flat else 2)
    absorbed = _absorb_small(grid, 2 if (small or px_per_tile) else (6 if flat else 12))
    boats = _remove_boats(grid)
    structures, dropped = _merge_structures(grid)
    roads: set[tuple[int, int]] = set()
    stone = {(x, y) for y in range(rows) for x in range(cols) if grid[y][x] == "stone"}
    if stone:                                        # paved ground is always a road/plaza
        roads |= stone
        for x, y in stone:
            grid[y][x] = _neighbour_role(grid, [(x, y)], skip={"stone", "structure"}) or "grass"
    if detect_roads:
        roads |= _detect_roads(grid)
    if absorbed:
        notes.append(f"{absorbed} speckle tiles absorbed")
    if boats:
        notes.append(f"{boats} boat/ship tiles turned into water")
    if structures:
        notes.append(f"{len(structures)} building tiles")
    if roads:
        notes.append(f"{len(roads)} road/plaza tiles")
    histogram: Counter[str] = Counter(role for line in grid for role in line if role != "structure")
    if structures:
        histogram["structure"] = len(structures)
    if roads:
        histogram["road"] = len(roads)
    return Segmentation(cols, rows, grid, roads, dict(histogram), notes, structures, stone)


def render_preview(seg: Segmentation, scale: int = 3):
    """PIL image of the segmentation (used by the dialog and by tests)."""
    from PIL import Image

    img = Image.new("RGB", (seg.cols * scale, seg.rows * scale))
    px = img.load()
    for y in range(seg.rows):
        for x in range(seg.cols):
            if (x, y) in seg.structures:
                edge = any((x + dx, y + dy) not in seg.structures for dx, dy in N4)
                color = ROLE_PREVIEW_RGB["wall" if edge else "structure"]
            elif (x, y) in seg.roads:
                color = ROLE_PREVIEW_RGB["road"]
            else:
                color = ROLE_PREVIEW_RGB.get(seg.grid[y][x], (0, 0, 0))
            for a in range(scale):
                for b in range(scale):
                    px[x * scale + a, y * scale + b] = color
    return img


# --------------------------------------------------------------------------- blueprint
def image_reference_to_blueprint(reference: dict[str, Any], palette: Any = None, *, name: str = "image-reference", sea_margin: int = 12):
    """Rasterise an image reference into a SemanticColorBlueprint (layers like MapperPlanner)."""
    from core.world_generator.semantic_color_blueprint import BlueprintLayer, SemanticColorBlueprint

    seg = segment_image(reference["path"], int(reference.get("cols", 160)), int(reference.get("rows", 0)),
                        px_per_tile=int(reference.get("px_per_tile", 0)), remap=reference.get("remap"))
    z = int(reference.get("floor", 7))
    ox, oy = reference.get("origin") or (1000 - seg.cols // 2, 1000 - seg.rows // 2)
    known: set[str] | None = None
    if palette is not None:
        known = set(getattr(palette, "tokens", {}) or {})

    def token_for_raw(token: str, fallback: str) -> str:
        return token if known is None or token in known else fallback

    def token_for(role: str, fallback: str) -> str:
        token = ROLE_TOKEN.get(role, fallback)
        return token if known is None or token in known else fallback

    blueprint = SemanticColorBlueprint(
        name=name,
        prompt=f"image reference {Path(reference['path']).name}",
        metadata={
            "source": "ImageReference",
            "construction_order": [layer.name for layer in BlueprintLayer],
            "effective_water_margin": sea_margin,
            "plan_scale": "image",
            "objective": f"image reference {Path(reference['path']).name}",
            "designed_floors": [z],
            "image_reference": {
                "file": Path(reference["path"]).name, "tiles": [seg.cols, seg.rows], "floor": z,
                "origin": [ox, oy], "histogram": seg.histogram, "notes": seg.notes,
            },
        },
    )
    x_min, y_min = ox - sea_margin, oy - sea_margin
    x_max, y_max = ox + seg.cols - 1 + sea_margin, oy + seg.rows - 1 + sea_margin
    blueprint.paint(BlueprintLayer.SEA_FOUNDATION,
                    ((x, y, z) for x in range(x_min, x_max + 1) for y in range(y_min, y_max + 1)), "sea")

    by_token: dict[str, list[tuple[int, int, int]]] = {}
    land: list[tuple[int, int]] = []
    base_of: dict[tuple[int, int], str] = {}
    for role, comp in _components(seg.grid):
        if role == "structure":
            base = _neighbour_role(seg.grid, comp, skip={"structure", "water"}) or "grass"
            base_of.update({c: base for c in comp})
    for y in range(seg.rows):
        for x in range(seg.cols):
            role = base_of.get((x, y), seg.grid[y][x])
            if role == "water" or not role:
                continue
            by_token.setdefault(token_for(role, "grass"), []).append((ox + x, oy + y, z))
            land.append((ox + x, oy + y))
    for token, cells in by_token.items():
        blueprint.paint(BlueprintLayer.TERRAIN, cells, token)

    mountain = set(by_token.get(token_for("mountain", "mountain"), ()))
    edge = [c for c in mountain if any((c[0] + dx, c[1] + dy, z) not in mountain for dx, dy in N4)]
    if edge:
        blueprint.paint(BlueprintLayer.TERRAIN_BORDER, edge, "terrain_border")

    if seg.structures:
        interior = [(ox + x, oy + y, z) for x, y in seg.structures]
        walls = [(ox + x, oy + y, z) for x, y in seg.structures
                 if any((x + dx, y + dy) not in seg.structures for dx, dy in N4)]
        floor_token = str(reference.get("floor_token", "interior"))
        wall_token = str(reference.get("wall_token", "wall"))
        blueprint.paint(BlueprintLayer.STRUCTURE_GROUND, interior, token_for_raw(floor_token, "interior"))
        blueprint.paint(BlueprintLayer.WALL, walls, token_for_raw(wall_token, "wall"))

    if seg.roads:
        road_cells: dict[str, list[tuple[int, int, int]]] = {}
        for x, y in seg.roads:
            base = seg.grid[y][x]
            if (x, y) in seg.paved:
                token = "city_road"
            else:
                token = "dark_path" if base == "mountain" else ("dry_path" if base in ("sand", "swamp") else "road")
            if known is not None and token not in known:
                token = "road"
            road_cells.setdefault(token, []).append((ox + x, oy + y, z))
        for token, cells in road_cells.items():
            blueprint.paint(BlueprintLayer.ROAD, cells, token)

    if land:  # a player spawn on the land tile closest to the centre of the biggest land mass
        cx, cy = ox + seg.cols // 2, oy + seg.rows // 2
        spawn = min(land, key=lambda c: abs(c[0] - cx) + abs(c[1] - cy))
        blueprint.paint(BlueprintLayer.GAMEPLAY, [(spawn[0], spawn[1], z)], "spawn")
    blueprint.metadata["image_reference"]["land_tiles"] = len(land)
    return blueprint


# --------------------------------------------------------------------------- textured preview
def _hash01(x: int, y: int, salt: int = 0) -> float:
    value = (x * 374761393 + y * 668265263 + salt * 2147483647) & 0xFFFFFFFF
    value = ((value ^ (value >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((value ^ (value >> 16)) & 0xFFFF) / 65535.0


def render_textured(seg: Segmentation, tile: int = 32, trees: bool = True):
    """Approximate top-down 'traced map' (procedural textures, shores, walls, cobbles).

    It is an illustration of what the blueprint contains, NOT the final map: the real one is
    materialised with the certified brushes and the client's own sprites.
    """
    from PIL import Image, ImageDraw

    cols, rows = seg.cols, seg.rows
    img = Image.new("RGB", (cols * tile, rows * tile), (38, 75, 164))
    draw = ImageDraw.Draw(img)

    def role_at(x: int, y: int) -> str:
        if not (0 <= x < cols and 0 <= y < rows):
            return "water"
        if (x, y) in seg.structures:
            return "structure"
        if (x, y) in seg.paved:
            return "paved"
        if (x, y) in seg.roads:
            return "path"
        return seg.grid[y][x]

    def shade(color, delta):
        return tuple(max(0, min(255, c + delta)) for c in color)

    base_color = {
        "water": (38, 75, 164), "grass": (88, 112, 45), "sand": (206, 184, 120), "dirt": (110, 76, 48),
        "mountain": (125, 122, 118), "swamp": (66, 84, 60), "lava": (200, 70, 20), "purple": (110, 70, 140),
        "yellow": (200, 170, 60), "path": (140, 100, 62), "paved": (150, 140, 125),
        "structure": (150, 108, 64),
    }
    for y in range(rows):
        for x in range(cols):
            role = role_at(x, y)
            px, py = x * tile, y * tile
            base = base_color.get(role, (90, 90, 90))
            draw.rectangle([px, py, px + tile - 1, py + tile - 1], fill=base)
            n = int(tile * tile / 18)
            for i in range(n):                                   # per-pixel grain
                gx, gy = int(_hash01(x, y, i) * tile), int(_hash01(y, x, i + 977) * tile)
                d = int((_hash01(x + i, y, 31) - 0.5) * (46 if role != "water" else 30))
                draw.point((px + gx, py + gy), fill=shade(base, d))
            if role == "water":
                for i in range(3):
                    wx, wy = int(_hash01(x, y, 50 + i) * (tile - 8)), int(_hash01(y, x, 60 + i) * tile)
                    draw.line([(px + wx, py + wy), (px + wx + 6, py + wy)], fill=(120, 160, 230), width=1)
            elif role == "paved":
                step = tile // 4
                for gy in range(0, tile, step):
                    draw.line([(px, py + gy), (px + tile, py + gy)], fill=(96, 88, 78))
                    off = step if (gy // step) % 2 else 0
                    for gx in range(off, tile, step * 2):
                        draw.line([(px + gx, py + gy), (px + gx, py + gy + step)], fill=(96, 88, 78))
            elif role == "structure":
                for gy in range(0, tile, tile // 4):
                    draw.line([(px, py + gy), (px + tile, py + gy)], fill=(110, 76, 44))
            elif role == "mountain":
                for i in range(2):
                    rx, ry = int(_hash01(x, y, 80 + i) * (tile - 10)), int(_hash01(y, x, 90 + i) * (tile - 10))
                    draw.ellipse([px + rx, py + ry, px + rx + 9, py + ry + 7], outline=(88, 86, 82))
            elif role == "lava":
                for i in range(3):
                    rx, ry = int(_hash01(x, y, 70 + i) * (tile - 10)), int(_hash01(y, x, 71 + i) * (tile - 10))
                    draw.ellipse([px + rx, py + ry, px + rx + 9, py + ry + 7], fill=(255, 190, 40))

    water_like = {"water"}
    # shores and cliff/edge lines: foam on the water side, dark edge on the land side
    for y in range(rows):
        for x in range(cols):
            role = role_at(x, y)
            for dx, dy, edge in ((0, -1, "n"), (0, 1, "s"), (-1, 0, "w"), (1, 0, "e")):
                other = role_at(x + dx, y + dy)
                px, py = x * tile, y * tile
                box = {"n": [px, py, px + tile - 1, py + 2], "s": [px, py + tile - 3, px + tile - 1, py + tile - 1],
                       "w": [px, py, px + 2, py + tile - 1], "e": [px + tile - 3, py, px + tile - 1, py + tile - 1]}[edge]
                if role in water_like and other not in water_like:
                    draw.rectangle(box, fill=(160, 195, 235))          # foam
                elif role == "mountain" and other != "mountain" and other != "water":
                    draw.rectangle(box, fill=(70, 68, 64))              # rock face
                elif role == "structure" and other != "structure":
                    draw.rectangle(box, fill=(224, 206, 166))           # plaster wall
                    inner = {"n": [box[0], box[1] + 3, box[2], box[1] + 3], "s": [box[0], box[3] - 3, box[2], box[3] - 3],
                             "w": [box[0] + 3, box[1], box[0] + 3, box[3]], "e": [box[2] - 3, box[1], box[2] - 3, box[3]]}[edge]
                    draw.line(inner, fill=(120, 90, 60))
                elif role in ("grass", "sand", "dirt") and other in water_like:
                    draw.rectangle(box, fill=shade(base_color[role], -34))  # wet shore
                elif role == "grass" and other in ("dirt", "path", "sand"):
                    for k in range(0, tile, 4):
                        if _hash01(x, y, k + ord(edge)) > 0.4:
                            bx = box[0] + (k if edge in "ns" else 0)
                            by = box[1] + (k if edge in "we" else 0)
                            draw.rectangle([bx, by, bx + 3, by + 3], fill=(70, 96, 36))
    if trees:
        for y in range(rows):
            for x in range(cols):
                if role_at(x, y) == "grass" and _hash01(x, y, 5) < 0.14 and not any(
                    role_at(x + dx, y + dy) in ("water", "structure", "path", "paved") for dx, dy in N8
                ):
                    cx, cy = x * tile + tile // 2, y * tile + tile // 2
                    r = int(tile * (0.30 + 0.12 * _hash01(x, y, 6)))
                    draw.ellipse([cx - r, cy - r + 3, cx + r, cy + r + 3], fill=(28, 52, 22))
                    draw.ellipse([cx - r + 2, cy - r, cx + r - 2, cy + r - 3], fill=(46, 84, 34))
                    draw.ellipse([cx - r // 2, cy - r + 1, cx, cy - r // 2 + 1], fill=(74, 118, 54))
    return img
