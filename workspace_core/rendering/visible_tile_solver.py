from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Protocol

CHUNK_SIZE = 64
TILE_SIZE = 32


class CameraLike(Protocol):
    center_x: float
    center_y: float
    floor: int
    zoom: float
    viewport_width: int
    viewport_height: int


@dataclass(frozen=True)
class VisibleChunkSet:
    visible_bounds: tuple[int, int, int, int]
    visible_chunk_keys: tuple[tuple[int, int, int], ...]
    prefetch_chunk_keys: tuple[tuple[int, int, int], ...]
    eviction_candidates: tuple[tuple[int, int, int], ...]


class VisibleTileSolver:
    def __init__(self, chunk_size: int = CHUNK_SIZE, tile_size: int = TILE_SIZE) -> None:
        self.chunk_size = chunk_size
        self.tile_size = tile_size

    def visible_bounds(self, camera: CameraLike, margin_tiles: int = 0) -> tuple[int, int, int, int]:
        tiles_w = camera.viewport_width / (self.tile_size * camera.zoom)
        tiles_h = camera.viewport_height / (self.tile_size * camera.zoom)
        min_x = math.floor(camera.center_x - tiles_w / 2) - margin_tiles
        min_y = math.floor(camera.center_y - tiles_h / 2) - margin_tiles
        max_x = math.ceil(camera.center_x + tiles_w / 2) + margin_tiles
        max_y = math.ceil(camera.center_y + tiles_h / 2) + margin_tiles
        return (min_x, min_y, max_x, max_y)

    def chunk_keys(
        self,
        bounds: tuple[int, int, int, int],
        floor: int,
        margin_chunks: int = 0,
    ) -> tuple[tuple[int, int, int], ...]:
        min_x, min_y, max_x, max_y = bounds
        min_x -= margin_chunks * self.chunk_size
        min_y -= margin_chunks * self.chunk_size
        max_x += margin_chunks * self.chunk_size
        max_y += margin_chunks * self.chunk_size
        start_cx = math.floor(min_x / self.chunk_size)
        end_cx = math.floor(max(max_x - 1, min_x) / self.chunk_size)
        start_cy = math.floor(min_y / self.chunk_size)
        end_cy = math.floor(max(max_y - 1, min_y) / self.chunk_size)
        return tuple(
            (cx, cy, floor)
            for cy in range(start_cy, end_cy + 1)
            for cx in range(start_cx, end_cx + 1)
        )

    def solve(
        self,
        camera: CameraLike,
        resident_keys: tuple[tuple[int, int, int], ...] = (),
        prefetch_margin_chunks: int = 1,
    ) -> VisibleChunkSet:
        bounds = self.visible_bounds(camera)
        visible = self.chunk_keys(bounds, camera.floor, 0)
        prefetch = self.chunk_keys(bounds, camera.floor, prefetch_margin_chunks)
        keep = set(prefetch)
        eviction = tuple(key for key in resident_keys if key not in keep)
        return VisibleChunkSet(bounds, visible, prefetch, eviction)
