"""Procedural hunt layouts for the RME mapper (caves, catacombs, fortresses,
floating platforms, open ruins) with connected multi-floor stacks.

Pure Python, deterministic for a given seed, coordinate-free with respect to
reference maps: it only encodes *design grammar* (chambers, chokepoints, loops,
dead ends, vertical connectors), never copies source geometry.
"""

from __future__ import annotations

import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Iterable

Cell = tuple[int, int]
N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
N8 = N4 + ((1, 1), (1, -1), (-1, 1), (-1, -1))


# --------------------------------------------------------------------------- themes
@dataclass(frozen=True)
class HuntTheme:
    key: str
    archetype: str                      # cave | catacomb | fortress | floating | open_ruins
    lower_archetype: str = ""           # archetype for floors below the first ("" = same)
    floors: int = 3
    floor_token: str = "dark_floor"
    wall_token: str = "ruin_wall"
    path_token: str = "dark_path"
    decoration_tokens: tuple[str, ...] = ("decoration",)
    deco_density: float = 0.025
    min_loops: int = 2
    scale: float = 1.0


THEMES: dict[str, HuntTheme] = {
    "krailos": HuntTheme(
        "krailos", "open_ruins", "catacomb", 3, "krailos_floor", "ruin_wall", "road",
        ("decoration", "krailos_pot", "krailos_totem"), 0.022, 3),
    "roshamuul": HuntTheme(
        "roshamuul", "cave", "floating", 3, "dark_floor", "roshamuul_wall", "dark_path",
        ("decoration",), 0.03, 2),
    "issavi": HuntTheme(
        "issavi", "fortress", "catacomb", 3, "civic_floor", "ruin_wall", "road",
        ("decoration",), 0.02, 3),
    "cobra_bastion": HuntTheme(
        "cobra_bastion", "fortress", "catacomb", 3, "krailos_floor", "ruin_wall", "road",
        ("decoration",), 0.02, 3),
    "oramond": HuntTheme(
        "oramond", "catacomb", "", 3, "dark_floor", "ruin_wall", "dark_path",
        ("decoration",), 0.02, 3),
    "war_zone": HuntTheme(
        "war_zone", "open_ruins", "", 1, "krailos_floor", "ruin_wall", "road",
        ("decoration",), 0.015, 3),
    "catacomb": HuntTheme("catacomb", "catacomb", "", 3),
    "fortress": HuntTheme("fortress", "fortress", "catacomb", 3, "civic_floor"),
    "floating": HuntTheme("floating", "cave", "floating", 3, "dark_floor", "roshamuul_wall"),
    "ruins": HuntTheme("ruins", "open_ruins", "catacomb", 3, "krailos_floor", path_token="road"),
    "cave": HuntTheme("cave", "cave", "", 3),
}

_NAMED = (
    ("krailos", ("krailos", "ikaro")),
    ("roshamuul", ("roshamuul",)),
    ("issavi", ("issavi", "izanari")),
    ("cobra_bastion", ("cobra bastion", "cobra_bastion")),
    ("oramond", ("oramond",)),
    ("war_zone", ("war zone", "battlefield", "campo de batalla")),
)
_GENERIC = (
    ("catacomb", ("catacomb", "catacumba", "crypt", "cripta", "sewer", "alcantarilla")),
    ("fortress", ("fortress", "fortaleza", "bastion", "castle", "castillo", "temple city")),
    ("floating", ("floating", "flotante", "void", "abyss", "abismo")),
    ("ruins", ("ruins", "ruinas", "steppe", "estepa")),
    ("cave", ("cave", "cueva", "cavern", "caverna", "dungeon", "mazmorra")),
)


def detect_theme(text: str) -> HuntTheme:
    """Pick a design grammar from the user's words (named CipSoft hunts first)."""
    lowered = str(text).casefold()
    for key, words in _NAMED + _GENERIC:
        if any(word in lowered for word in words):
            return THEMES[key]
    return THEMES["cave"]


# --------------------------------------------------------------------------- model
@dataclass
class FloorLayout:
    archetype: str
    walk: set[Cell] = field(default_factory=set)     # enclosed, walkable interior
    wall: set[Cell] = field(default_factory=set)     # wall ring / ruin walls
    path: set[Cell] = field(default_factory=set)     # open-air paths (road layer)
    deco: set[Cell] = field(default_factory=set)
    open_air: bool = False

    @property
    def walkable(self) -> set[Cell]:
        return self.walk | self.path


@dataclass
class HuntLayout:
    theme: HuntTheme
    width: int
    height: int
    seed: int
    floors: list[FloorLayout]
    links: list[tuple[Cell, Cell, int]]      # (from on floor i, to on floor i+1, i)
    entrance: Cell | None
    metrics: dict


# --------------------------------------------------------------------------- helpers
def _components(cells: set[Cell]) -> list[set[Cell]]:
    remaining, result = set(cells), []
    while remaining:
        start = next(iter(remaining))
        seen, queue = {start}, deque([start])
        remaining.discard(start)
        while queue:
            x, y = queue.popleft()
            for dx, dy in N4:
                nxt = (x + dx, y + dy)
                if nxt in remaining:
                    remaining.discard(nxt)
                    seen.add(nxt)
                    queue.append(nxt)
        result.append(seen)
    return result


def _stamp(x: int, y: int, width: int) -> Iterable[Cell]:
    half = width // 2
    for ox in range(width):
        for oy in range(width):
            yield (x + ox - half, y + oy - half)


def _tunnel(rng: random.Random, a: Cell, b: Cell, width: int, jitter: float = 0.22) -> set[Cell]:
    """Meandering corridor from a to b (always terminates at b)."""
    x, y = a
    cells: set[Cell] = set()
    budget = 6 * (abs(b[0] - a[0]) + abs(b[1] - a[1])) + 40
    while (x, y) != b and budget > 0:
        budget -= 1
        cells.update(_stamp(x, y, width))
        dx, dy = b[0] - x, b[1] - y
        if rng.random() < jitter:
            if rng.random() < 0.5:
                y += rng.choice((-1, 1))
            else:
                x += rng.choice((-1, 1))
            continue
        if abs(dx) > abs(dy) or (abs(dx) == abs(dy) and rng.random() < 0.5):
            x += 1 if dx > 0 else -1
        elif dy != 0:
            y += 1 if dy > 0 else -1
        else:
            x += 1 if dx > 0 else -1
    # finish exactly on target if the budget ran out
    while (x, y) != b:
        cells.update(_stamp(x, y, width))
        if x != b[0]:
            x += 1 if b[0] > x else -1
        elif y != b[1]:
            y += 1 if b[1] > y else -1
    cells.update(_stamp(*b, width))
    return cells


def _dilate_cells(cells: set[Cell], radius: int) -> set[Cell]:
    return {(x + dx, y + dy) for x, y in cells for dx in range(-radius, radius + 1) for dy in range(-radius, radius + 1)}


def _l_corridor(rng: random.Random, a: Cell, b: Cell, width: int) -> set[Cell]:
    cells: set[Cell] = set()
    corner = (b[0], a[1]) if rng.random() < 0.5 else (a[0], b[1])
    for p, q in ((a, corner), (corner, b)):
        x, y = p
        while True:
            cells.update(_stamp(x, y, width))
            if (x, y) == q:
                break
            if x != q[0]:
                x += 1 if q[0] > x else -1
            else:
                y += 1 if q[1] > y else -1
    return cells


def _mst(centers: list[Cell]) -> list[tuple[int, int]]:
    if len(centers) < 2:
        return []
    in_tree, edges = {0}, []
    while len(in_tree) < len(centers):
        best = None
        for i in in_tree:
            for j in range(len(centers)):
                if j in in_tree:
                    continue
                d = abs(centers[i][0] - centers[j][0]) + abs(centers[i][1] - centers[j][1])
                if best is None or d < best[0]:
                    best = (d, i, j)
        _, i, j = best  # type: ignore[misc]
        edges.append((i, j))
        in_tree.add(j)
    return edges


def _extra_edges(rng: random.Random, centers: list[Cell], tree: list[tuple[int, int]], count: int) -> list[tuple[int, int]]:
    existing = {frozenset(edge) for edge in tree}
    candidates = []
    for i in range(len(centers)):
        for j in range(i + 1, len(centers)):
            if frozenset((i, j)) in existing:
                continue
            d = abs(centers[i][0] - centers[j][0]) + abs(centers[i][1] - centers[j][1])
            candidates.append((d, i, j))
    candidates.sort()
    pool = candidates[: max(count * 3, 6)]
    rng.shuffle(pool)
    return [(i, j) for _, i, j in pool[:count]]


def _poisson(rng: random.Random, w: int, h: int, count: int, min_dist: float, margin: int) -> list[Cell]:
    points: list[Cell] = []
    for _ in range(count * 60):
        if len(points) >= count:
            break
        p = (rng.randint(margin, max(margin, w - 1 - margin)), rng.randint(margin, max(margin, h - 1 - margin)))
        if all(math.hypot(p[0] - q[0], p[1] - q[1]) >= min_dist for q in points):
            points.append(p)
    return points


def _ring(x1: int, y1: int, x2: int, y2: int) -> set[Cell]:
    return {(x, y) for x in range(x1, x2 + 1) for y in range(y1, y2 + 1) if x in (x1, x2) or y in (y1, y2)}


def _rect(x1: int, y1: int, x2: int, y2: int) -> set[Cell]:
    return {(x, y) for x in range(x1, x2 + 1) for y in range(y1, y2 + 1)}


# --------------------------------------------------------------------------- generators
def _gen_cave(rng: random.Random, w: int, h: int, scale: float) -> FloorLayout:
    grid = {(x, y) for x in range(2, w - 2) for y in range(2, h - 2) if rng.random() < 0.51}
    for _ in range(5):
        grid = {
            (x, y)
            for x in range(2, w - 2)
            for y in range(2, h - 2)
            if (n := sum(((x + dx, y + dy) in grid) for dx, dy in N8)) >= 5 or ((x, y) in grid and n >= 4)
        }
    comps = sorted((c for c in _components(grid) if len(c) >= 70), key=len, reverse=True)[:7]
    if not comps:
        comps = [_rect(w // 4, h // 4, 3 * w // 4, 3 * h // 4)]
    merged = set(comps[0])
    for comp in comps[1:]:
        a = rng.choice(sorted(merged))
        b = min(sorted(comp), key=lambda c: abs(c[0] - a[0]) + abs(c[1] - a[1]))
        a = min(sorted(merged), key=lambda c: abs(c[0] - b[0]) + abs(c[1] - b[1]))
        merged |= comp | _tunnel(rng, a, b, rng.choice((2, 3)), 0.3)
    # a couple of extra tunnels create loops (kite-friendly circuits)
    pts = sorted(merged)
    for _ in range(2):
        a, b = rng.choice(pts), rng.choice(pts)
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) > 25:
            merged |= _tunnel(rng, a, b, 2, 0.35)
    merged = {c for c in merged if 2 <= c[0] < w - 2 and 2 <= c[1] < h - 2}
    # drop one-tile spurs
    merged = {c for c in merged if sum(((c[0] + dx, c[1] + dy) in merged) for dx, dy in N4) >= 2}
    comps = sorted(_components(merged), key=len, reverse=True)
    return FloorLayout("cave", walk=set(comps[0]) if comps else merged)


def _gen_rooms(rng: random.Random, w: int, h: int, *, fortress: bool, scale: float) -> FloorLayout:
    leaves: list[tuple[int, int, int, int]] = []
    min_leaf = 17 if fortress else 13

    def split(x: int, y: int, lw: int, lh: int, depth: int) -> None:
        if depth >= 5 or (lw < 2 * min_leaf and lh < 2 * min_leaf):
            leaves.append((x, y, lw, lh))
            return
        horizontal = lh > lw if abs(lh - lw) > 6 else rng.random() < 0.5
        if horizontal and lh >= 2 * min_leaf:
            cut = rng.randint(min_leaf, lh - min_leaf)
            split(x, y, lw, cut, depth + 1)
            split(x, y + cut, lw, lh - cut, depth + 1)
        elif lw >= 2 * min_leaf:
            cut = rng.randint(min_leaf, lw - min_leaf)
            split(x, y, cut, lh, depth + 1)
            split(x + cut, y, lw - cut, lh, depth + 1)
        else:
            leaves.append((x, y, lw, lh))

    split(2, 2, w - 4, h - 4, 0)
    walk: set[Cell] = set()
    centers: list[Cell] = []
    big_rooms: list[tuple[int, int, int, int]] = []
    for x, y, lw, lh in leaves:
        lo_w, lo_h = (7, 6) if fortress else (5, 5)
        rw = rng.randint(min(lo_w, lw - 4), max(min(lo_w, lw - 4), lw - 5))
        rh = rng.randint(min(lo_h, lh - 4), max(min(lo_h, lh - 4), lh - 5))
        rw, rh = max(4, rw), max(4, rh)
        rx = x + 2 + rng.randint(0, max(0, lw - 4 - rw))
        ry = y + 2 + rng.randint(0, max(0, lh - 4 - rh))
        room = _rect(rx, ry, rx + rw - 1, ry + rh - 1)
        if rw >= 8 and rh >= 8 and rng.random() < 0.65:
            cut = rng.choice((2, 3))
            for cx0, cy0 in ((rx, ry), (rx + rw - 1, ry), (rx, ry + rh - 1), (rx + rw - 1, ry + rh - 1)):
                room -= {(x, y) for x, y in room if abs(x - cx0) + abs(y - cy0) < cut}
        if rng.random() < 0.35 and rw >= 7 and rh >= 7:   # L / T shaped hall
            if rng.random() < 0.5:
                room |= _rect(rx - 2, ry + rh // 3, rx + rw // 2, ry + 2 * rh // 3)
            else:
                room |= _rect(rx + rw // 3, ry - 2, rx + 2 * rw // 3, ry + rh // 2)
        if rw >= 11 and rh >= 9:
            big_rooms.append((rx, ry, rw, rh))
        walk |= room
        centers.append((rx + rw // 2, ry + rh // 2))
    tree = _mst(centers)
    cw_lo, cw_hi = (3, 4) if fortress else (2, 3)
    for i, j in tree + _extra_edges(rng, centers, tree, max(2, len(centers) // 3)):
        walk |= _l_corridor(rng, centers[i], centers[j], rng.randint(cw_lo, cw_hi))
    # pillared halls
    for rx, ry, rw, rh in big_rooms:
        for px in range(rx + 2, rx + rw - 2, 4):
            for py in range(ry + 2, ry + rh - 2, 4):
                walk.discard((px, py))
                if fortress:
                    walk.discard((px + 1, py))
    # dead-end niches (catacomb feel)
    if not fortress:
        for _ in range(60):
            x, y = rng.choice(sorted(walk))
            dx, dy = rng.choice(N4)
            niche = {(x + dx * k + ox, y + dy * k + oy)
                     for k in range(2, 5) for ox in range(2) for oy in range(2)}
            pad = {(a + ox, b + oy) for a, b in niche for ox in (-1, 0, 1) for oy in (-1, 0, 1)}
            if not (pad & walk) - {(x + dx, y + dy)} and all(2 <= a < w - 2 and 2 <= b < h - 2 for a, b in niche):
                walk |= niche
    comps = sorted(_components(walk), key=len, reverse=True)
    return FloorLayout("fortress" if fortress else "catacomb", walk=set(comps[0]) if comps else walk)


def _gen_floating(rng: random.Random, w: int, h: int, scale: float) -> FloorLayout:
    n = max(5, int(round((w * h) / 900 * scale)))
    rmax = max(7, int(min(w, h) * 0.17))
    centers = _poisson(rng, w, h, n, rmax * 2.0 + 3, rmax + 3)
    walk: set[Cell] = set()
    for cx, cy in centers:
        r = rng.randint(max(5, rmax - 4), rmax)
        rx, ry = r * rng.uniform(0.85, 1.25), r * rng.uniform(0.85, 1.15)
        p1, p2, p3 = (rng.uniform(0, 6.28) for _ in range(3))
        for x in range(int(cx - rx * 1.4), int(cx + rx * 1.4) + 1):
            for y in range(int(cy - ry * 1.4), int(cy + ry * 1.4) + 1):
                a = math.atan2(y - cy, x - cx)
                wobble = 1 + 0.18 * math.sin(2 * a + p1) + 0.12 * math.sin(3 * a + p2) + 0.08 * math.sin(5 * a + p3)
                if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= wobble ** 2 and 2 <= x < w - 2 and 2 <= y < h - 2:
                    walk.add((x, y))
    tree = _mst(centers)
    for i, j in tree + _extra_edges(rng, centers, tree, 2):
        walk |= {c for c in _tunnel(rng, centers[i], centers[j], 2, 0.05) if 2 <= c[0] < w - 2 and 2 <= c[1] < h - 2}
    comps = sorted(_components(walk), key=len, reverse=True)
    return FloorLayout("floating", walk=set(comps[0]) if comps else walk)


def _broken(rng: random.Random, ring: set[Cell], gaps: int, gap_w: int, break_p: float) -> set[Cell]:
    cells = sorted(ring)
    walls = set(ring)
    for _ in range(gaps):
        gx, gy = rng.choice(cells)
        for ox in range(-gap_w // 2, gap_w // 2 + 1):
            for oy in range(-gap_w // 2, gap_w // 2 + 1):
                walls.discard((gx + ox, gy + oy))
    return {c for c in walls if rng.random() > break_p}


def _gen_open_ruins(rng: random.Random, w: int, h: int, scale: float) -> FloorLayout:
    n = max(6, int(round((w * h) / 520 * scale)))
    centers = _poisson(rng, w, h, n, 22, 12)
    walk: set[Cell] = set()
    wall: set[Cell] = set()
    for cx, cy in centers:
        kind = rng.choice(("hall", "temple", "hall", "tower", "colonnade"))
        if kind == "tower":
            half = rng.randint(3, 4)
            ring = _ring(cx - half, cy - half, cx + half, cy + half)
            wall |= _broken(rng, ring, 2, 2, 0.08)
            walk |= _rect(cx - half + 1, cy - half + 1, cx + half - 1, cy + half - 1)
        elif kind == "colonnade":
            length = rng.randint(10, 18)
            horizontal = rng.random() < 0.5
            for k in range(0, length, 3):
                wall |= {(cx - length // 2 + k, cy), (cx - length // 2 + k, cy + 4)} if horizontal else \
                        {(cx, cy - length // 2 + k), (cx + 4, cy - length // 2 + k)}
            walk |= {(cx - length // 2 + k, cy + j) for k in range(length) for j in range(1, 4)} if horizontal else \
                    {(cx + j, cy - length // 2 + k) for k in range(length) for j in range(1, 4)}
        else:
            hw, hh = rng.randint(5, 9), rng.randint(4, 7)
            ring = _ring(cx - hw, cy - hh, cx + hw, cy + hh)
            wall |= _broken(rng, ring, rng.randint(2, 4), 3, 0.10)
            walk |= _rect(cx - hw + 1, cy - hh + 1, cx + hw - 1, cy + hh - 1)
            if kind == "temple":
                inner = _ring(cx - hw // 2, cy - hh // 2, cx + hw // 2, cy + hh // 2)
                wall |= _broken(rng, inner, 1, 3, 0.05)
                wall.add((cx, cy))
            else:
                for px in range(cx - hw + 3, cx + hw - 2, 4):
                    for py in range(cy - hh + 3, cy + hh - 2, 4):
                        wall.add((px, py))
    walk -= wall
    # kite-friendly path network: tree plus loops
    path: set[Cell] = set()
    tree = _mst(centers)
    for i, j in tree + _extra_edges(rng, centers, tree, max(3, len(centers) // 2)):
        path |= _tunnel(rng, centers[i], centers[j], rng.choice((2, 3)), 0.3)
    path = {c for c in path if 1 <= c[0] < w - 1 and 1 <= c[1] < h - 1} - wall
    layout = FloorLayout("open_ruins", walk=walk, wall={c for c in wall if 0 <= c[0] < w and 0 <= c[1] < h},
                         path=path - walk, open_air=True)
    return layout


def _generate_floor(rng: random.Random, archetype: str, w: int, h: int, scale: float) -> FloorLayout:
    if archetype == "cave":
        return _gen_cave(rng, w, h, scale)
    if archetype == "catacomb":
        return _gen_rooms(rng, w, h, fortress=False, scale=scale)
    if archetype == "fortress":
        return _gen_rooms(rng, w, h, fortress=True, scale=scale)
    if archetype == "floating":
        return _gen_floating(rng, w, h, scale)
    return _gen_open_ruins(rng, w, h, scale)


def _finish_walls(layout: FloorLayout, openings: set[Cell]) -> None:
    """Wall ring around enclosed interiors (open-air layouts keep only explicit walls)."""
    if layout.open_air:
        layout.wall -= layout.walk
        return
    ring = {
        (x + dx, y + dy)
        for x, y in layout.walk
        for dx, dy in N8
        if (x + dx, y + dy) not in layout.walk
    }
    layout.wall = {c for c in ring if c not in openings}


# --------------------------------------------------------------------------- analysis
def _holes(cells: set[Cell], w: int, h: int, min_area: int = 6) -> int:
    """Enclosed non-walkable regions = loops a player can circle."""
    outside: set[Cell] = set()
    queue = deque()
    for x in range(-1, w + 1):
        for y in (-1, h):
            queue.append((x, y))
    for y in range(-1, h + 1):
        for x in (-1, w):
            queue.append((x, y))
    outside.update(queue)
    while queue:
        x, y = queue.popleft()
        for dx, dy in N4:
            nxt = (x + dx, y + dy)
            if -1 <= nxt[0] <= w and -1 <= nxt[1] <= h and nxt not in cells and nxt not in outside:
                outside.add(nxt)
                queue.append(nxt)
    inner = {(x, y) for x in range(w) for y in range(h)} - cells - outside
    return sum(1 for comp in _components(inner) if len(comp) >= min_area)


def _reachable(floors: list[FloorLayout], links: list[tuple[Cell, Cell, int]], start: tuple[int, Cell]) -> tuple[int, int]:
    walkable = [f.walkable for f in floors]
    total = sum(len(w) for w in walkable)
    adjacency: dict[tuple[int, Cell], list[tuple[int, Cell]]] = {}
    for a, b, i in links:
        adjacency.setdefault((i, a), []).append((i + 1, b))
        adjacency.setdefault((i + 1, b), []).append((i, a))
    seen = {start}
    queue = deque([start])
    while queue:
        f, c = queue.popleft()
        nbrs = [(f, (c[0] + dx, c[1] + dy)) for dx, dy in N4] + adjacency.get((f, c), [])
        for nf, nc in nbrs:
            if (nf, nc) not in seen and nf < len(walkable) and nc in walkable[nf]:
                seen.add((nf, nc))
                queue.append((nf, nc))
    return len(seen), total


# --------------------------------------------------------------------------- stack
def _pick_connectors(rng: random.Random, floor: FloorLayout, entrance: Cell | None, count: int, w: int, h: int) -> list[Cell]:
    candidates = [c for c in sorted(floor.walk)
                  if all((c[0] + dx, c[1] + dy) in floor.walk for dx, dy in N8)
                  and 6 <= c[0] < w - 6 and 6 <= c[1] < h - 6]
    if not candidates:
        candidates = sorted(floor.walkable)
    chosen: list[Cell] = []
    anchors = [entrance] if entrance else []
    for _ in range(count):
        if not candidates:
            break
        pool = rng.sample(candidates, min(60, len(candidates)))
        best = max(pool, key=lambda c: min([abs(c[0] - a[0]) + abs(c[1] - a[1]) for a in anchors + chosen] or [0]))
        chosen.append(best)
    return chosen


def _carve_landing(rng: random.Random, floor: FloorLayout, cell: Cell) -> None:
    """Guarantee a 5x5 landing pad on the lower floor and connect it to the rest."""
    pad = _rect(cell[0] - 2, cell[1] - 2, cell[0] + 2, cell[1] + 2)
    others = floor.walkable - pad
    floor.walk |= pad
    if others and not any((x + dx, y + dy) in others for x, y in pad for dx, dy in N4):
        target = min(sorted(others), key=lambda c: abs(c[0] - cell[0]) + abs(c[1] - cell[1]))
        floor.walk |= _tunnel(rng, cell, target, 2, 0.15)


def build_hunt_layout(
    objective: str,
    width: int,
    height: int,
    seed: int,
    *,
    entrance_hint: Cell | None = None,
    allowed: Callable[[int, int], bool] | None = None,
    theme: HuntTheme | None = None,
    attempts: int = 10,
) -> HuntLayout:
    """Generate and validate a multi-floor hunt, retrying seeds until it passes."""
    theme = theme or detect_theme(objective)
    width, height = max(48, int(width)), max(40, int(height))
    best: tuple[float, HuntLayout] | None = None
    for attempt in range(attempts):
        rng = random.Random(seed * 1000003 + attempt * 7919 + 17)
        layout = _attempt(rng, theme, width, height, seed + attempt, entrance_hint, allowed)
        m = layout.metrics
        score = (min(1.0, m["reachable_ratio"]) * 4 + min(1.0, m["loops"] / max(1, theme.min_loops))
                 + min(1.0, m["walkable_tiles"] / 900) + (1.0 if m["links"] >= theme.floors - 1 else 0.0))
        if best is None or score > best[0]:
            best = (score, layout)
        if m["passed"]:
            layout.metrics["attempts"] = attempt + 1
            return layout
    assert best is not None
    best[1].metrics["attempts"] = attempts
    return best[1]


def _attempt(rng, theme, w, h, seed, entrance_hint, allowed) -> HuntLayout:
    floors: list[FloorLayout] = []
    top = _generate_floor(rng, theme.archetype, w, h, theme.scale)
    if allowed is not None:
        top.walk = {c for c in top.walk if allowed(*c)}
        top.path = {c for c in top.path if allowed(*c)}
        top.wall = {c for c in top.wall if allowed(*c)}
        comps = sorted(_components(top.walkable), key=len, reverse=True)
        keep = set().union(*comps[:3]) if comps else set()
        top.walk &= keep
        top.path &= keep
    floors.append(top)

    # entrance: walkable cell closest to the hint (the nearest outside route)
    entrance = None
    pool = sorted(top.walkable)
    if pool:
        hint = entrance_hint or (w // 2, h - 1)
        entrance = min(pool, key=lambda c: abs(c[0] - hint[0]) + abs(c[1] - hint[1]))

    lower = theme.lower_archetype or theme.archetype
    for _ in range(1, theme.floors):
        floors.append(_generate_floor(rng, lower if lower != "open_ruins" else "catacomb", w, h, theme.scale))

    links: list[tuple[Cell, Cell, int]] = []
    for i in range(len(floors) - 1):
        count = 2 if len(floors[i].walkable) > 1200 else 1
        for cell in _pick_connectors(rng, floors[i], entrance if i == 0 else None, count, w, h):
            _carve_landing(rng, floors[i + 1], cell)
            links.append((cell, cell, i))

    openings: set[Cell] = set()
    if entrance:
        openings = {(entrance[0] + dx, entrance[1] + dy) for dx in range(-2, 3) for dy in range(-2, 3)}
    for index, floor in enumerate(floors):
        keep_comp = sorted(_components(floor.walkable), key=len, reverse=True)
        if index > 0 and keep_comp:
            floor.walk &= set().union(*keep_comp[:6])
        _finish_walls(floor, openings if index == 0 else set())
        if index == 0 and allowed is not None:
            floor.wall = {c for c in floor.wall if allowed(*c)}

    # decoration: sparse, never on connectors/entrance
    protected = {c for a, b, i in links for c in ((a, i), (b, i + 1))}
    for index, floor in enumerate(floors):
        cells = sorted(floor.walk)
        wanted = int(len(cells) * theme.deco_density)
        for c in rng.sample(cells, min(wanted, len(cells))):
            if (c, index) not in protected and c != entrance and not any((c[0] + dx, c[1] + dy) in floor.wall for dx, dy in N4):
                floor.deco.add(c)

    metrics = _metrics(theme, floors, links, entrance, w, h)
    return HuntLayout(theme, w, h, seed, floors, links, entrance, metrics)


def _metrics(theme, floors, links, entrance, w, h) -> dict:
    if entrance:
        reached, total = _reachable(floors, links, (0, entrance))
    else:
        reached, total = 0, sum(len(f.walkable) for f in floors)
    ratio = reached / total if total else 0.0
    loops = sum(_holes(f.walkable | f.wall if f.open_air else f.walkable, w, h) for f in floors[:2])
    per_floor = [len(f.walkable) for f in floors]
    passed = (
        ratio >= 0.985
        and loops >= theme.min_loops
        and per_floor[0] >= 700
        and len(links) >= theme.floors - 1
        and all(a >= 250 for a in per_floor)
    )
    return {
        "theme": theme.key, "archetype": theme.archetype, "floors": len(floors),
        "walkable_per_floor": per_floor, "walkable_tiles": sum(per_floor),
        "reachable_ratio": round(ratio, 4), "loops": loops, "links": len(links), "passed": passed,
    }


def _noise(x: int, y: int, scale: int, salt: int) -> float:
    """Smooth value noise in [0,1] (bilinear over a hashed lattice) used for ground patches."""
    def lat(ix: int, iy: int) -> float:
        v = (ix * 374761393 + iy * 668265263 + salt * 2147483647) & 0xFFFFFFFF
        v = ((v ^ (v >> 13)) * 1274126177) & 0xFFFFFFFF
        return ((v ^ (v >> 16)) & 0xFFFF) / 65535.0
    gx, gy = x / scale, y / scale
    ix, iy = math.floor(gx), math.floor(gy)
    fx, fy = gx - ix, gy - iy
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    top = lat(ix, iy) * (1 - fx) + lat(ix + 1, iy) * fx
    bottom = lat(ix, iy + 1) * (1 - fx) + lat(ix + 1, iy + 1) * fx
    return top * (1 - fy) + bottom * fy


# Human-made underground floors are mostly earth with patches of other grounds (measured on the real map:
# dirt ~45%, mixed cave floors ~37%, sand ~5%, stone ~4%, paved ~3%, ~2,700 distinct ground ids).
NATURAL_FLOOR_MIX = (("rock_soil", 0.84), ("krailos_dirt", 0.12), ("sand", 0.04))
BUILT_FLOOR_MIX = (("floor", 0.70), ("alt1", 0.18), ("alt2", 0.12))


def _pick_by_noise(value: float, mix) -> str:
    acc = 0.0
    for token, weight in mix:
        acc += weight
        if value <= acc:
            return token
    return mix[-1][0]


# --------------------------------------------------------------------------- blueprint painting
def paint_hunt_layout(
    blueprint,
    layout: HuntLayout,
    origin: Cell,
    z: int,
    token_exists: Callable[[str], bool] | None = None,
    terrain: set | None = None,
    routes: set | None = None,
) -> dict:
    """Rasterize a HuntLayout into a SemanticColorBlueprint (floor i -> z + i)."""
    from core.world_generator.semantic_color_blueprint import BlueprintLayer

    ok = token_exists or (lambda token: True)
    pick = lambda token, fallback: token if ok(token) else fallback  # noqa: E731
    floor_token = pick(layout.theme.floor_token, "dark_floor")
    wall_token = pick(layout.theme.wall_token, "ruin_wall")
    path_token = pick(layout.theme.path_token, "road")
    decos = [t for t in layout.theme.decoration_tokens if ok(t)] or ["decoration"]
    ox, oy = origin
    world = lambda cell, floor_z: (ox + cell[0], oy + cell[1], floor_z)  # noqa: E731
    links: list[dict] = []
    painted = 0
    for index, floor in enumerate(layout.floors):
        fz = z + index
        footprint = floor.walk | (floor.wall if not floor.open_air else set())
        natural = floor.archetype in ("cave", "floating") and index > 0
        salt = layout.seed * 7 + index
        if natural:
            # Rock mass (mountain) around the passages and a patchy earth floor inside, like hand-made caves.
            rock = {c for c in _dilate_cells(floor.walk, 2)} - floor.walk
            blueprint.paint(BlueprintLayer.TERRAIN, (world(c, fz) for c in rock), pick("mountain", "mountain"))
            patches: dict[str, list] = {}
            for c in floor.walk:
                token = _pick_by_noise(_noise(c[0], c[1], 13, salt), NATURAL_FLOOR_MIX)
                token = token if ok(token) else "mountain"
                patches.setdefault(token, []).append(world(c, fz))
            for token, cells in patches.items():
                blueprint.paint(BlueprintLayer.TERRAIN, cells, token)
            edge = {c for c in rock if any((c[0] + dx, c[1] + dy) in floor.walk for dx, dy in N4)}
            blueprint.paint(BlueprintLayer.TERRAIN_BORDER, (world(c, fz) for c in edge), "terrain_border")
            painted += len(rock) + len(floor.walk)
        else:
            if index > 0:
                blueprint.paint(BlueprintLayer.TERRAIN, (world(c, fz) for c in footprint), "mountain")
            variants = {"floor": floor_token, "alt1": pick("krailos_temple_floor", floor_token), "alt2": pick("civic_floor", floor_token)}
            if floor.open_air:
                blueprint.paint(BlueprintLayer.STRUCTURE_GROUND, (world(c, fz) for c in floor.walk | floor.wall), floor_token)
                blueprint.paint(BlueprintLayer.ROAD, (world(c, fz) for c in floor.path), path_token)
            else:
                groups: dict[str, list] = {}
                for c in footprint:
                    key = _pick_by_noise(_noise(c[0], c[1], 11, salt), BUILT_FLOOR_MIX)
                    groups.setdefault(variants[key], []).append(world(c, fz))
                for token, cells in groups.items():
                    blueprint.paint(BlueprintLayer.STRUCTURE_GROUND, cells, token)
            # Wall pieces with no 4-neighbour wall (pillar holes, terrain-clipped fragments) are invalid for the
            # wall brushes and fail the Roshamuul detail QA; their floor stays, only the wall piece is dropped.
            walls = {c for c in floor.wall if any((c[0] + dx, c[1] + dy) in floor.wall for dx, dy in N4)}
            blueprint.paint(BlueprintLayer.WALL, (world(c, fz) for c in walls), wall_token)
            if index > 0:
                edge = {c for c in footprint if any((c[0] + dx, c[1] + dy) not in footprint for dx, dy in N4)}
                blueprint.paint(BlueprintLayer.TERRAIN_BORDER, (world(c, fz) for c in edge), "terrain_border")
            painted += len(footprint) + len(floor.path)
        for n, cell in enumerate(sorted(floor.deco)):
            blueprint.paint(BlueprintLayer.DECORATION, [world(cell, fz)], decos[n % len(decos)])
    # connect the hunt entrance to the nearest outside route (on the surface floor only)
    linked = 0
    if layout.entrance and routes:
        e = world(layout.entrance, z)
        near = min((r for r in routes if r[2] == z), key=lambda r: abs(r[0] - e[0]) + abs(r[1] - e[1]), default=None)
        if near is not None and abs(near[0] - e[0]) + abs(near[1] - e[1]) <= 90:
            rng = random.Random(layout.seed * 31 + 7)
            top = layout.floors[0]
            blocked = {world(c, z) for c in top.wall}
            cells = {
                (x, y, z) for x, y in _l_corridor(rng, (e[0], e[1]), (near[0], near[1]), 3)
                if (x, y, z) not in blocked and (terrain is None or (x, y, z) in terrain or (x, y, z) in routes)
            }
            blueprint.paint(BlueprintLayer.ROAD, cells, path_token)
            linked = len(cells)
    stair_tokens = [t for t in ("stairs", "gray_stone_stairs", "ramp") if ok(t)] or ["stairs"]
    for n, (a, b, i) in enumerate(layout.links):
        blueprint.paint(BlueprintLayer.STAIRS_RAMP, [world(a, z + i)], stair_tokens[n % len(stair_tokens)])
        links.append({"kind": "hunt_connector", "from": world(a, z + i), "to": world(b, z + i + 1), "floor": z + i + 1})
    return {"tiles": painted, "links": links, "entrance_road_tiles": linked, "metrics": layout.metrics}
