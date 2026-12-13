from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
import math
import time
from typing import Callable, Iterable

from workspace_core.interfaces import MapChunk, TileCoord
from workspace_core.rendering.dirty_region import DirtyRegionManager
from workspace_core.rendering.render_queue import RenderJob, RenderPriority, RenderQueue, RenderResult
from workspace_core.rendering.visible_tile_solver import VisibleTileSolver


TILE_SIZE = 32
CHUNK_SIZE = 64


@dataclass
class CameraState:
    center_x: float = 0.0
    center_y: float = 0.0
    floor: int = 7
    zoom: float = 1.0
    viewport_width: int = 640
    viewport_height: int = 480


class CameraController:
    MIN_ZOOM = 0.25
    MAX_ZOOM = 4.0

    def __init__(self, tile_size: int = TILE_SIZE) -> None:
        self.tile_size = tile_size
        self.state = CameraState()

    def reset(self, floor: int = 7, zoom: float = 1.0) -> CameraState:
        self.state.floor = max(0, min(15, floor))
        self.set_zoom(zoom)
        return self.state

    def set_viewport_size(self, width: int, height: int) -> CameraState:
        self.state.viewport_width = max(1, int(width))
        self.state.viewport_height = max(1, int(height))
        return self.state

    def center_on_tile(self, x: float, y: float, floor: int | None = None) -> CameraState:
        self.state.center_x = float(x)
        self.state.center_y = float(y)
        if floor is not None:
            self.state.floor = max(0, min(15, int(floor)))
        return self.state

    def pan_tiles(self, dx: float, dy: float) -> CameraState:
        self.state.center_x += float(dx)
        self.state.center_y += float(dy)
        return self.state

    def set_zoom(self, zoom: float) -> float:
        self.state.zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(zoom)))
        return self.state.zoom

    def visible_bounds(self, margin_tiles: int = 0) -> tuple[int, int, int, int]:
        tiles_w = self.state.viewport_width / (self.tile_size * self.state.zoom)
        tiles_h = self.state.viewport_height / (self.tile_size * self.state.zoom)
        min_x = math.floor(self.state.center_x - tiles_w / 2) - margin_tiles
        min_y = math.floor(self.state.center_y - tiles_h / 2) - margin_tiles
        max_x = math.ceil(self.state.center_x + tiles_w / 2) + margin_tiles
        max_y = math.ceil(self.state.center_y + tiles_h / 2) + margin_tiles
        return (min_x, min_y, max_x, max_y)

    def world_to_screen(self, x: float, y: float) -> tuple[float, float]:
        sx = (x - self.state.center_x) * self.tile_size * self.state.zoom + self.state.viewport_width / 2
        sy = (y - self.state.center_y) * self.tile_size * self.state.zoom + self.state.viewport_height / 2
        return (sx, sy)

    def screen_to_world(self, x: float, y: float) -> tuple[float, float]:
        wx = (x - self.state.viewport_width / 2) / (self.tile_size * self.state.zoom) + self.state.center_x
        wy = (y - self.state.viewport_height / 2) / (self.tile_size * self.state.zoom) + self.state.center_y
        return (wx, wy)


class VisibleChunkManager:
    def __init__(self, chunk_size: int = CHUNK_SIZE, safety_margin_chunks: int = 1) -> None:
        self.chunk_size = chunk_size
        self.safety_margin_chunks = max(0, safety_margin_chunks)

    def chunk_keys_for_bounds(
        self,
        bounds: tuple[int, int, int, int],
        floor: int,
        margin_chunks: int | None = None,
    ) -> tuple[tuple[int, int, int], ...]:
        min_x, min_y, max_x, max_y = bounds
        margin_count = self.safety_margin_chunks if margin_chunks is None else max(0, int(margin_chunks))
        margin = margin_count * self.chunk_size
        min_x -= margin
        min_y -= margin
        max_x += margin
        max_y += margin
        start_cx = math.floor(min_x / self.chunk_size)
        end_cx = math.floor(max(max_x - 1, min_x) / self.chunk_size)
        start_cy = math.floor(min_y / self.chunk_size)
        end_cy = math.floor(max(max_y - 1, min_y) / self.chunk_size)
        return tuple(
            (cx, cy, floor)
            for cy in range(start_cy, end_cy + 1)
            for cx in range(start_cx, end_cx + 1)
        )

    def chunk_rect(self, key: tuple[int, int, int]) -> tuple[int, int, int, int, int]:
        cx, cy, floor = key
        x = cx * self.chunk_size
        y = cy * self.chunk_size
        return (x, y, floor, self.chunk_size, self.chunk_size)


class RenderCache:
    def __init__(self, max_chunks: int = 64) -> None:
        self.max_chunks = max(1, max_chunks)
        self._chunks: OrderedDict[tuple[int, int, int], MapChunk] = OrderedDict()
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self._pinned_dirty: set[tuple[int, int, int]] = set()

    def get(self, key: tuple[int, int, int]) -> MapChunk | None:
        chunk = self._chunks.get(key)
        if chunk is None:
            self.misses += 1
            return None
        self.hits += 1
        self._chunks.move_to_end(key)
        return chunk

    def set(
        self,
        key: tuple[int, int, int],
        chunk: MapChunk,
        visible_keys: Iterable[tuple[int, int, int]] = (),
    ) -> list[tuple[int, int, int]]:
        self._chunks[key] = chunk
        self._chunks.move_to_end(key)
        evicted: list[tuple[int, int, int]] = []
        visible = set(visible_keys)
        while len(self._chunks) > self.max_chunks:
            stale_key = self._eviction_candidate(visible)
            if stale_key is None:
                break
            self._chunks.pop(stale_key, None)
            self.evictions += 1
            evicted.append(stale_key)
        return evicted

    def retain_only(self, keys: Iterable[tuple[int, int, int]]) -> list[tuple[int, int, int]]:
        keep = set(keys)
        evicted: list[tuple[int, int, int]] = []
        for key in list(self._chunks):
            if key not in keep and key not in self._pinned_dirty:
                self._chunks.pop(key, None)
                evicted.append(key)
        return evicted

    def invalidate(self, key: tuple[int, int, int]) -> None:
        self._chunks.pop(key, None)

    def mark_dirty(self, key: tuple[int, int, int]) -> None:
        self._pinned_dirty.add(key)

    def mark_clean(self, key: tuple[int, int, int]) -> None:
        self._pinned_dirty.discard(key)

    def clear_floor(self, floor: int) -> list[tuple[int, int, int]]:
        removed: list[tuple[int, int, int]] = []
        for key in list(self._chunks):
            if key[2] != floor:
                self._chunks.pop(key, None)
                removed.append(key)
        return removed

    def clear(self) -> None:
        self._chunks.clear()
        self._pinned_dirty.clear()

    def keys(self) -> tuple[tuple[int, int, int], ...]:
        return tuple(self._chunks)

    def values(self) -> tuple[MapChunk, ...]:
        return tuple(self._chunks.values())

    def stats(self) -> dict[str, int | float]:
        total = self.hits + self.misses
        return {
            "cached_chunks": len(self._chunks),
            "cache_hits": self.hits,
            "cache_misses": self.misses,
            "cache_evictions": self.evictions,
            "cache_hit_ratio": round(self.hits / total, 3) if total else 0.0,
            "dirty_pinned_chunks": len(self._pinned_dirty),
        }

    def _eviction_candidate(self, visible: set[tuple[int, int, int]]) -> tuple[int, int, int] | None:
        for key in self._chunks:
            if key not in visible and key not in self._pinned_dirty:
                return key
        for key in self._chunks:
            if key not in self._pinned_dirty:
                return key
        return None


class DirtyRegionTracker:
    def __init__(self, chunk_size: int = CHUNK_SIZE) -> None:
        self.chunk_size = chunk_size
        self._dirty_tiles: set[tuple[int, int, int]] = set()
        self._dirty_chunks: set[tuple[int, int, int]] = set()

    def mark_tiles(self, coords: Iterable[TileCoord]) -> None:
        for coord in coords:
            self._dirty_tiles.add((coord.x, coord.y, coord.z))
            self._dirty_chunks.add((coord.x // self.chunk_size, coord.y // self.chunk_size, coord.z))

    def mark_chunk(self, key: tuple[int, int, int]) -> None:
        self._dirty_chunks.add(key)

    def consume_chunks(self) -> tuple[tuple[int, int, int], ...]:
        chunks = tuple(sorted(self._dirty_chunks))
        self._dirty_chunks.clear()
        self._dirty_tiles.clear()
        return chunks

    def dirty_tiles(self) -> tuple[tuple[int, int, int], ...]:
        return tuple(sorted(self._dirty_tiles))

    def stats(self) -> dict[str, int]:
        return {
            "dirty_tiles": len(self._dirty_tiles),
            "dirty_chunks": len(self._dirty_chunks),
        }


@dataclass
class RenderStatistics:
    chunks_requested: int = 0
    chunks_loaded: int = 0
    tiles_rendered: int = 0
    empty_chunks: int = 0
    render_time_ms: float = 0.0
    current_floor: int = 7
    visible_bounds: tuple[int, int, int, int] = (0, 0, 0, 0)
    loaded_chunk_keys: tuple[tuple[int, int, int], ...] = ()
    dirty_regions: int = 0
    fps: float = 0.0
    memory_budget_chunks: int = 64
    extra: dict[str, object] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        data = {
            "chunks_requested": self.chunks_requested,
            "chunks_loaded": self.chunks_loaded,
            "tiles_rendered": self.tiles_rendered,
            "empty_chunks": self.empty_chunks,
            "render_time_ms": round(self.render_time_ms, 3),
            "current_floor": self.current_floor,
            "visible_bounds": self.visible_bounds,
            "loaded_chunk_keys": self.loaded_chunk_keys,
            "dirty_regions": self.dirty_regions,
            "fps": round(self.fps, 2),
            "memory_budget_chunks": self.memory_budget_chunks,
        }
        data.update(self.extra)
        return data


class RenderScheduler:
    def __init__(self) -> None:
        self.full_redraws = 0
        self.dirty_redraws = 0
        self.last_reason = "startup"

    def schedule_full(self, reason: str) -> None:
        self.full_redraws += 1
        self.last_reason = reason

    def schedule_dirty(self, reason: str) -> None:
        self.dirty_redraws += 1
        self.last_reason = reason

    def stats(self) -> dict[str, int | str]:
        return {
            "full_redraws": self.full_redraws,
            "dirty_redraws": self.dirty_redraws,
            "last_render_reason": self.last_reason,
        }


class FloorRenderer:
    def __init__(self, min_floor: int = 0, max_floor: int = 15) -> None:
        self.min_floor = min_floor
        self.max_floor = max_floor
        self.current_floor = 7
        self.transparent_floors = False
        self.floor_fade = 1.0

    def set_floor(self, floor: int) -> int:
        self.current_floor = max(self.min_floor, min(self.max_floor, int(floor)))
        return self.current_floor

    def visible_floors(self) -> tuple[int, ...]:
        if not self.transparent_floors:
            return (self.current_floor,)
        if self.current_floor < 8:
            return tuple(range(7, self.current_floor - 1, -1))
        return tuple(range(min(15, self.current_floor + 2), self.current_floor - 1, -1))


class RenderEngine:
    def __init__(
        self,
        chunk_loader: Callable[[int, int, int, int, int], MapChunk],
        *,
        chunk_size: int = CHUNK_SIZE,
        max_cached_chunks: int = 64,
        safety_margin_chunks: int = 1,
    ) -> None:
        self.chunk_loader = chunk_loader
        self.visible_chunks = VisibleChunkManager(chunk_size, safety_margin_chunks)
        self.visible_solver = VisibleTileSolver(chunk_size, TILE_SIZE)
        self.cache = RenderCache(max_cached_chunks)
        self.dirty = DirtyRegionTracker(chunk_size)
        self.dirty_regions = DirtyRegionManager(chunk_size, TILE_SIZE)
        self.queue = RenderQueue()
        self.scheduler = RenderScheduler()
        self.floor_renderer = FloorRenderer()
        self.last_stats = RenderStatistics(memory_budget_chunks=max_cached_chunks)

    def load_chunk_key(
        self,
        key: tuple[int, int, int],
        visible_keys: Iterable[tuple[int, int, int]] = (),
    ) -> MapChunk:
        chunk = self.cache.get(key)
        if chunk is None:
            x, y, z, width, height = self.visible_chunks.chunk_rect(key)
            chunk = self.chunk_loader(x, y, z, width, height)
            self.cache.set(key, chunk, visible_keys)
        self.cache.mark_clean(key)
        return chunk

    def load_visible(
        self,
        bounds: tuple[int, int, int, int],
        floor: int,
        *,
        margin_chunks: int | None = None,
        retain_only: bool = True,
    ) -> tuple[MapChunk, ...]:
        started = time.perf_counter()
        floor = self.floor_renderer.set_floor(floor)
        keys = self.visible_chunks.chunk_keys_for_bounds(bounds, floor, margin_chunks)
        self.queue.submit(RenderJob("pan_zoom_render", bounds=bounds, floor=floor, priority=RenderPriority.PAN_ZOOM))
        chunks: list[MapChunk] = []
        loaded = 0
        empty = 0
        visible_set = set(keys)
        for key in keys:
            cached = self.cache.get(key)
            if cached is None:
                priority = RenderPriority.VISIBLE_DIRTY if key in self.dirty_regions.chunk_keys() else RenderPriority.PREFETCH
                self.queue.submit(RenderJob("dirty_chunk_render" if priority == RenderPriority.VISIBLE_DIRTY else "prefetch", chunk_key=key, floor=floor, priority=priority))
                chunk = self.load_chunk_key(key, visible_set)
                loaded += 1
            else:
                chunk = cached
                self.cache.mark_clean(key)
            if not chunk.tiles:
                empty += 1
            chunks.append(chunk)
        if retain_only:
            self.cache.retain_only(keys)
        while True:
            job = self.queue.pop_next()
            if job is None:
                break
            self.queue.complete(RenderResult(job))
        elapsed = (time.perf_counter() - started) * 1000
        self.last_stats = RenderStatistics(
            chunks_requested=len(keys),
            chunks_loaded=loaded,
            tiles_rendered=sum(len(chunk.tiles) for chunk in chunks),
            empty_chunks=empty,
            render_time_ms=elapsed,
            current_floor=floor,
            visible_bounds=bounds,
            loaded_chunk_keys=self.cache.keys(),
            dirty_regions=len(self.dirty.dirty_tiles()),
            fps=1000.0 / elapsed if elapsed > 0 else 0.0,
            memory_budget_chunks=self.cache.max_chunks,
            extra={**self.cache.stats(), **self.scheduler.stats(), **self.dirty.stats(), **self.dirty_regions.stats(), **self.queue.stats()},
        )
        return tuple(chunks)

    def invalidate_tiles(self, coords: Iterable[TileCoord]) -> tuple[tuple[int, int, int], ...]:
        self.dirty.mark_tiles(coords)
        self.dirty_regions.mark_tiles(coords)
        keys = self.dirty.consume_chunks()
        for key in keys:
            self.cache.mark_dirty(key)
            self.cache.invalidate(key)
            self.queue.submit(RenderJob("dirty_chunk_render", chunk_key=key, priority=RenderPriority.VISIBLE_DIRTY))
        self.scheduler.schedule_dirty("tiles-invalidated")
        return keys

    def clear_for_floor(self, floor: int) -> None:
        self.cache.clear()
        self.queue.submit(RenderJob("floor_render", floor=floor, priority=RenderPriority.FLOOR))
        self.floor_renderer.set_floor(floor)
        self.scheduler.schedule_full("floor-change")

    def stats(self) -> dict[str, object]:
        return self.last_stats.as_dict()

    def clear_caches(self) -> None:
        self.cache.clear()
        self.queue.clear()
        self.dirty_regions.clear()
        self.dirty.consume_chunks()
