#!/usr/bin/env python3
"""Minimal OTBM tree walker: extrae (x,y,z,ground_id,item_ids[]) reales."""
from __future__ import annotations
import struct
import sys
from collections import Counter

NODE_START = 0xFE
NODE_END = 0xFF
ESCAPE = 0xFD

OTBM_ROOTV1 = 0
OTBM_MAP_DATA = 2
OTBM_TILE_AREA = 4
OTBM_TILE = 5
OTBM_ITEM = 6
OTBM_TOWNS = 12
OTBM_TOWN = 13
OTBM_HOUSETILE = 14
OTBM_WAYPOINTS = 15
OTBM_WAYPOINT = 16

ATTR_DESCRIPTION = 1
ATTR_EXT_FILE = 2
ATTR_TILE_FLAGS = 3
ATTR_ACTION_ID = 4
ATTR_UNIQUE_ID = 5
ATTR_TEXT = 6
ATTR_DESC = 7
ATTR_TELE_DEST = 8
ATTR_ITEM = 9
ATTR_DEPOT_ID = 10
ATTR_EXT_SPAWN_FILE = 11
ATTR_RUNE_CHARGES = 12
ATTR_EXT_HOUSE_FILE = 13
ATTR_HOUSEDOORID = 14
ATTR_COUNT = 15
ATTR_DURATION = 16
ATTR_DECAYING_STATE = 17
ATTR_WRITTENDATE = 18
ATTR_WRITTENBY = 19
ATTR_SLEEPERGUID = 20
ATTR_SLEEPSTART = 21
ATTR_CHARGES = 22
ATTR_ATTRIBUTE_MAP = 128


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.i = 0
        self.n = len(data)

    def u8(self) -> int:
        v = self.data[self.i]
        self.i += 1
        return v

    def peek(self) -> int | None:
        return self.data[self.i] if self.i < self.n else None

    def raw(self, count: int) -> bytes:
        """Read `count` *logical* bytes, honoring 0xFD escaping."""
        out = bytearray()
        while len(out) < count:
            b = self.data[self.i]
            self.i += 1
            if b == ESCAPE:
                b = self.data[self.i]
                self.i += 1
            out.append(b)
        return bytes(out)

    def u16(self) -> int:
        return struct.unpack("<H", self.raw(2))[0]

    def u32(self) -> int:
        return struct.unpack("<I", self.raw(4))[0]

    def string(self) -> bytes:
        length = self.u16()
        return self.raw(length)


def skip_attribute(r: Reader, tag: int) -> None:
    if tag in (ATTR_DESCRIPTION, ATTR_EXT_FILE, ATTR_TEXT, ATTR_DESC,
               ATTR_EXT_SPAWN_FILE, ATTR_EXT_HOUSE_FILE, ATTR_WRITTENBY):
        r.string()
    elif tag == ATTR_TILE_FLAGS:
        r.u32()
    elif tag in (ATTR_ACTION_ID, ATTR_UNIQUE_ID, ATTR_DEPOT_ID, ATTR_CHARGES):
        r.u16()
    elif tag == ATTR_TELE_DEST:
        r.u16(); r.u16(); r.raw(1)
    elif tag == ATTR_ITEM:
        r.u16()  # embedded legacy item id (no nested attrs in practice here)
    elif tag in (ATTR_RUNE_CHARGES, ATTR_HOUSEDOORID, ATTR_COUNT, ATTR_DECAYING_STATE):
        r.raw(1)
    elif tag in (ATTR_DURATION, ATTR_WRITTENDATE, ATTR_SLEEPERGUID, ATTR_SLEEPSTART):
        r.u32()
    elif tag == ATTR_ATTRIBUTE_MAP:
        count = r.u16()
        for _ in range(count):
            r.string()  # key
            vtype = r.u8()
            if vtype == 1:
                r.string()
            elif vtype in (2, 3):
                r.u32()
            elif vtype == 4:
                r.raw(1)
            else:
                raise ValueError(f"unknown ATTRIBUTE_MAP value type {vtype}")
    elif tag in (23, 24, 25, 26, 27, 28, 29, 30):
        # Canary map-level extensions (extra external file refs: monster/npc/house/zones xml) — strings.
        r.string()
    else:
        raise ValueError(f"unknown attribute tag {tag}")


def parse(path: str, on_tile):
    """on_tile(x, y, z, ground_id, item_ids: list[int]) for every tile/housetile."""
    data = open(path, "rb").read()
    version = struct.unpack("<I", data[0:4])[0]
    r = Reader(data)
    r.i = 4
    assert r.u8() == NODE_START, "expected root node start"

    def read_node(current_tile=None, base=None):
        node_type = r.u8()
        tile_ctx = current_tile
        if node_type == OTBM_ROOTV1:
            r.u32(); r.u16(); r.u16(); r.u32(); r.u32()
        elif node_type == OTBM_TILE_AREA:
            x = r.u16(); y = r.u16(); z = r.raw(1)[0]
            base = (x, y, z)
        elif node_type in (OTBM_TILE, OTBM_HOUSETILE):
            xo = r.raw(1)[0]; yo = r.raw(1)[0]
            if node_type == OTBM_HOUSETILE:
                r.u32()
            bx, by, bz = base
            tile_ctx = {"x": bx + xo, "y": by + yo, "z": bz, "ground": None, "items": []}
        elif node_type == OTBM_TOWN:
            r.u32()  # town id
            r.string()  # town name
            r.u16(); r.u16(); r.raw(1)  # temple x, y, z
        elif node_type == OTBM_WAYPOINT:
            r.string()  # waypoint name
            r.u16(); r.u16(); r.raw(1)  # x, y, z
        elif node_type == OTBM_ITEM:
            item_id = r.u16()
            if tile_ctx is not None:
                if tile_ctx["ground"] is None and not tile_ctx["items"]:
                    tile_ctx["ground"] = item_id
                else:
                    tile_ctx["items"].append(item_id)
        # else: MAP_DATA / TOWNS / TOWN / WAYPOINTS / WAYPOINT / SPAWNS -> no raw prefix

        # attribute stream
        while True:
            b = r.peek()
            if b is None or b in (NODE_START, NODE_END):
                break
            tag = r.u8()
            try:
                skip_attribute(r, tag)
            except ValueError:
                start = max(0, r.i - 20)
                sys.stderr.write(f"FAIL at i={r.i} node_type={node_type} tag={tag} "
                                  f"context={r.data[start:r.i+20].hex()}\n")
                raise

        # children
        while r.peek() == NODE_START:
            r.i += 1
            read_node(tile_ctx, base)

        if r.peek() == NODE_END:
            r.i += 1

        if node_type in (OTBM_TILE, OTBM_HOUSETILE) and tile_ctx is not None:
            on_tile(tile_ctx["x"], tile_ctx["y"], tile_ctx["z"], tile_ctx["ground"], tile_ctx["items"])

    read_node()
    return version


if __name__ == "__main__":
    path = sys.argv[1]
    counter = Counter()
    tiles_with = {}
    total_tiles = 0

    def visit(x, y, z, ground, items):
        global total_tiles
        total_tiles += 1
        if ground is not None:
            counter[ground] += 1
        for i in items:
            counter[i] += 1

    version = parse(path, visit)
    print(f"OTBM version marker: {version}")
    print(f"Total tiles: {total_tiles}")
    print(f"Distinct item/ground ids: {len(counter)}")
    print("Top 30 mas frecuentes:")
    for item_id, count in counter.most_common(30):
        print(f"  id={item_id:<6} count={count}")
