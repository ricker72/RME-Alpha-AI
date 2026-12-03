from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable

from PySide6.QtCore import QRectF

from workspace_core.interfaces import TileCoord


@dataclass(frozen=True, order=True)
class DirtyTile:
    x: int
    y: int
    z: int

    @classmethod
    def from_coord(cls, coord: TileCoord) -> DirtyTile:
        return cls(coord.x, coord.y, coord.z)


@dataclass(frozen=True, order=True)
class DirtyChunk:
    x: int
    y: int
    z: int


@dataclass(frozen=True)
class DirtyRect:
    min_x: int
    min_y: int
    max_x: int
    max_y: int
    z: int

    def scene_rect(self, tile_size: int = 32) -> QRectF:
        return QRectF(
            self.min_x * tile_size,
            self.min_y * tile_size,
            max(1, self.max_x - self.min_x) * tile_size,
            max(1, self.max_y - self.min_y) * tile_size,
        )


class DirtyRegionManager:
    def __init__(self, chunk_size: int = 64, tile_size: int = 32) -> None:
        self.chunk_size = chunk_size
        self.tile_size = tile_size
        self._tiles: set[DirtyTile] = set()
        self._chunks: set[DirtyChunk] = set()
        self._rects: list[DirtyRect] = []

    def mark_tile(self, coord: TileCoord) -> DirtyTile:
        tile = DirtyTile.from_coord(coord)
        self._tiles.add(tile)
        self._chunks.add(self._chunk_for(tile))
        self._rects = []
        return tile

    def mark_tiles(self, coords: Iterable[TileCoord]) -> tuple[DirtyTile, ...]:
        return tuple(self.mark_tile(coord) for coord in coords)

    def mark_chunk(self, key: tuple[int, int, int]) -> DirtyChunk:
        chunk = DirtyChunk(*key)
        self._chunks.add(chunk)
        self._rects = []
        return chunk

    def dirty_tiles(self) -> tuple[DirtyTile, ...]:
        return tuple(sorted(self._tiles))

    def dirty_chunks(self) -> tuple[DirtyChunk, ...]:
        return tuple(sorted(self._chunks))

    def chunk_keys(self) -> tuple[tuple[int, int, int], ...]:
        return tuple((chunk.x, chunk.y, chunk.z) for chunk in self.dirty_chunks())

    def coalesced_rects(self) -> tuple[DirtyRect, ...]:
        if self._rects:
            return tuple(self._rects)
        by_floor: dict[int, list[DirtyTile]] = {}
        for tile in self._tiles:
            by_floor.setdefault(tile.z, []).append(tile)
        rects: list[DirtyRect] = []
        for z, tiles in by_floor.items():
            min_x = min(tile.x for tile in tiles)
            min_y = min(tile.y for tile in tiles)
            max_x = max(tile.x for tile in tiles) + 1
            max_y = max(tile.y for tile in tiles) + 1
            rects.append(DirtyRect(min_x, min_y, max_x, max_y, z))
        self._rects = rects
        return tuple(rects)

    def scene_rects(self) -> tuple[QRectF, ...]:
        return tuple(rect.scene_rect(self.tile_size) for rect in self.coalesced_rects())

    def consume_chunks(self) -> tuple[tuple[int, int, int], ...]:
        keys = self.chunk_keys()
        self.clear()
        return keys

    def clear(self) -> None:
        self._tiles.clear()
        self._chunks.clear()
        self._rects.clear()

    def stats(self) -> dict[str, int]:
        return {
            "dirty_tiles": len(self._tiles),
            "dirty_chunks": len(self._chunks),
            "dirty_rects": len(self.coalesced_rects()) if self._tiles else 0,
        }

    def _chunk_for(self, tile: DirtyTile) -> DirtyChunk:
        return DirtyChunk(math.floor(tile.x / self.chunk_size), math.floor(tile.y / self.chunk_size), tile.z)
