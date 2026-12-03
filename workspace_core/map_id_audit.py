from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.build.otbm_walk import (
    ATTR_ITEM,
    NODE_END,
    NODE_START,
    OTBM_HOUSETILE,
    OTBM_ITEM,
    OTBM_ROOTV1,
    OTBM_TILE,
    OTBM_TILE_AREA,
    OTBM_TOWN,
    OTBM_WAYPOINT,
    Reader,
    skip_attribute,
)

_TILE_ZONE = 19
SAMPLE_MAX_TILES = 150000
MISS_RATE_WARN = 0.025
MIN_BAD_TILES = 300


class _StopSampling(Exception):
    pass


def sample_tiles(path: str | Path, tile_limit: int = SAMPLE_MAX_TILES,
                 resolve=None) -> dict[str, int]:
    data = Path(path).read_bytes()
    reader = Reader(data)
    reader.i = 4
    if reader.u8() != NODE_START:
        raise ValueError("sin NODE_START tras identificador")
    bad = 0
    total = 0
    current: list[int] = []

    def flush():
        nonlocal bad, total
        total += 1
        if current and resolve is not None and any(not resolve(i) for i in current):
            bad += 1
        if total >= tile_limit:
            raise _StopSampling

    def read_node(base=None):
        node_type = reader.u8()
        if node_type == OTBM_ROOTV1:
            reader.u32(); reader.u16(); reader.u16(); reader.u32(); reader.u32()
        elif node_type == OTBM_TILE_AREA:
            base = (reader.u16(), reader.u16(), reader.raw(1)[0])
        elif node_type in (OTBM_TILE, OTBM_HOUSETILE):
            del current[:]
            reader.raw(2)
            if node_type == OTBM_HOUSETILE:
                reader.u32()
            compact = None
            while True:
                peeked = reader.peek()
                if peeked is None or peeked in (NODE_START, NODE_END):
                    break
                tag = reader.u8()
                if tag == ATTR_ITEM:
                    compact = reader.u16()
                else:
                    skip_attribute(reader, tag)
            while reader.peek() == NODE_START:
                reader.i += 1
                read_node(base)
            if reader.peek() == NODE_END:
                reader.i += 1
            if compact is not None:
                current.insert(0, compact)
            flush()
            return
        elif node_type == _TILE_ZONE:
            count = reader.u16()
            for _ in range(count):
                reader.u16()
        elif node_type == OTBM_TOWN:
            reader.u32(); reader.string(); reader.u16(); reader.u16(); reader.raw(1)
        elif node_type == OTBM_WAYPOINT:
            reader.string(); reader.u16(); reader.u16(); reader.raw(1)
        elif node_type == OTBM_ITEM:
            current.append(reader.u16())
        while True:
            peeked = reader.peek()
            if peeked is None or peeked in (NODE_START, NODE_END):
                break
            skip_attribute(reader, reader.u8())
        while reader.peek() == NODE_START:
            reader.i += 1
            read_node(base)
        if reader.peek() == NODE_END:
            reader.i += 1

    try:
        read_node()
    except _StopSampling:
        pass
    return {"tiles": total, "bad": bad}


def audit_map_file(path: str | Path, resolve) -> dict[str, object]:
    source = Path(path)
    if not source.is_file():
        return {"ok": False, "reason": "no existe", "warn": False}
    try:
        counts = sample_tiles(source, resolve=resolve)
    except (OSError, ValueError, AssertionError) as exc:
        return {"ok": False, "reason": str(exc)[:120], "warn": False}
    total, bad = counts["tiles"], counts["bad"]
    rate = bad / total if total else 0.0
    return {"ok": True, "path": str(source), "total": total,
            "missing_count": bad, "miss_rate": rate,
            "warn": total > 0 and bad >= MIN_BAD_TILES and rate >= MISS_RATE_WARN}
