from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from workspace_core.interfaces import MapChunk, MapMetadata, TileCoord


@dataclass
class ViewportState:
    floor: int = 7
    zoom: float = 1.0
    visible_bounds: tuple[int, int, int, int] = (0, 0, 64, 64)
    hover_tile: tuple[int, int, int] | None = None
    center_tile: tuple[int, int, int] | None = None
    grid_visible: bool = False
    brush_preview: tuple[TileCoord, ...] = ()
    selection_overlay: tuple[TileCoord, ...] = ()
    invalidated_chunks: set[tuple[int, int, int]] | None = None
    loaded_chunks: set[tuple[int, int, int]] | None = None
    render_stats: dict[str, Any] | None = None


class ViewportController:
    """Tracks viewport state and routes floor/chunk requests via services."""

    MIN_ZOOM = 0.25
    MAX_ZOOM = 4.0
    MIN_FLOOR = 0
    MAX_FLOOR = 15

    def __init__(self, services: Any) -> None:
        self._services = services
        self.state = ViewportState(
            floor=services.map.get_current_floor(),
            visible_bounds=services.map.get_visible_bounds(),
            invalidated_chunks=set(),
            loaded_chunks=set(),
            render_stats={},
        )

    def set_floor(self, floor: int) -> int:
        requested = max(self.MIN_FLOOR, min(self.MAX_FLOOR, floor))
        result = self._services.set_current_floor(requested)
        if result.ok:
            self.state.floor = int(result.payload if result.payload is not None else requested)
        return self.state.floor

    def set_zoom(self, zoom: float) -> float:
        self.state.zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, zoom))
        return self.state.zoom

    def reset_zoom(self) -> float:
        self.state.zoom = 1.0
        return self.state.zoom

    def set_center_tile(self, x: int, y: int, z: int | None = None) -> tuple[int, int, int]:
        self.state.center_tile = (x, y, self.state.floor if z is None else z)
        return self.state.center_tile

    def toggle_grid(self, visible: bool | None = None) -> bool:
        self.state.grid_visible = (not self.state.grid_visible) if visible is None else bool(visible)
        return self.state.grid_visible

    def set_visible_bounds(self, bounds: tuple[int, int, int, int]) -> None:
        self.state.visible_bounds = bounds

    def set_hover_tile(self, x: int, y: int, z: int | None = None) -> None:
        self.state.hover_tile = (x, y, self.state.floor if z is None else z)

    def set_brush_preview(self, coords: tuple[TileCoord, ...]) -> None:
        self.state.brush_preview = tuple(coords)

    def clear_brush_preview(self) -> None:
        self.state.brush_preview = ()

    def set_selection_overlay(self, coords: tuple[TileCoord, ...]) -> None:
        self.state.selection_overlay = tuple(coords)

    def clear_selection_overlay(self) -> None:
        self.state.selection_overlay = ()

    def invalidate_chunk(self, x: int, y: int, z: int | None = None) -> tuple[int, int, int]:
        chunk = (x, y, self.state.floor if z is None else z)
        if self.state.invalidated_chunks is None:
            self.state.invalidated_chunks = set()
        self.state.invalidated_chunks.add(chunk)
        return chunk

    def clear_invalidated_chunks(self) -> None:
        if self.state.invalidated_chunks is None:
            self.state.invalidated_chunks = set()
        else:
            self.state.invalidated_chunks.clear()

    def requested_chunk_keys(self, chunk_size: int = 64) -> tuple[tuple[int, int, int], ...]:
        min_x, min_y, max_x, max_y = self.state.visible_bounds
        keys: list[tuple[int, int, int]] = []
        for cy in range(min_y, max_y, chunk_size):
            for cx in range(min_x, max_x, chunk_size):
                keys.append((cx // chunk_size, cy // chunk_size, self.state.floor))
        return tuple(keys)

    def update_render_stats(self, stats: dict[str, Any]) -> None:
        self.state.render_stats = dict(stats)
        loaded = stats.get("loaded_chunk_keys")
        if loaded is not None:
            self.state.loaded_chunks = set(loaded)

    def reset_for_document(self, metadata: MapMetadata | None = None) -> None:
        floor = metadata.current_floor if metadata is not None else self._services.map.get_current_floor()
        self.state.floor = max(self.MIN_FLOOR, min(self.MAX_FLOOR, floor))
        self.state.zoom = 1.0
        self.state.visible_bounds = self._services.map.get_visible_bounds()
        self.state.hover_tile = None
        self.state.center_tile = None
        self.state.brush_preview = ()
        self.state.selection_overlay = ()
        self.clear_invalidated_chunks()
        if self.state.loaded_chunks is None:
            self.state.loaded_chunks = set()
        else:
            self.state.loaded_chunks.clear()
        self.state.render_stats = {}

    def visible_chunk(self) -> MapChunk:
        min_x, min_y, max_x, max_y = self.state.visible_bounds
        return self._services.map.get_map_chunk(
            min_x,
            min_y,
            self.state.floor,
            max(0, max_x - min_x),
            max(0, max_y - min_y),
        )
