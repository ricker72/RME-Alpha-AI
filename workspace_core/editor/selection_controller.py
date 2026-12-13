from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from time import time
from typing import Any

from workspace_core.interfaces import TileCoord, TileState


class SelectionMode(str, Enum):
    REPLACE = "replace"
    ADD = "add"
    SUBTRACT = "subtract"


class SelectionShape(str, Enum):
    SINGLE = "single"
    RECTANGLE = "rectangle"
    POLYGON = "polygon"


@dataclass(frozen=True)
class SelectionBounds:
    min_x: int
    min_y: int
    max_x: int
    max_y: int
    floor: int


@dataclass
class SelectionState:
    active: bool = False
    start_tile: TileCoord | None = None
    end_tile: TileCoord | None = None
    selected_tiles: tuple[TileCoord, ...] = ()
    bounds: SelectionBounds | None = None
    floor: int = 7
    mode: SelectionMode = SelectionMode.REPLACE
    shape: SelectionShape = SelectionShape.SINGLE
    additive: bool = False
    subtractive: bool = False
    polygon_vertices: tuple[TileCoord, ...] = ()
    last_updated: float = field(default_factory=time)

    @property
    def tile_count(self) -> int:
        return len(self.selected_tiles)


@dataclass(frozen=True)
class SelectionSnapshot:
    coords: tuple[TileCoord, ...]
    tiles: tuple[TileState | None, ...] = ()
    bounds: SelectionBounds | None = None


class SelectionController:
    """Owns selection state and never mutates map tiles."""

    def __init__(self, services: Any | None = None) -> None:
        self._services = services
        self.state = SelectionState()
        self.diagnostics: list[str] = []

    def begin_selection(
        self,
        tile: TileCoord,
        floor: int | None = None,
        modifiers: dict[str, bool] | None = None,
    ) -> SelectionState:
        mode = self._mode_from_modifiers(modifiers or {})
        floor = tile.z if floor is None else floor
        self.state = SelectionState(
            active=True,
            start_tile=TileCoord(tile.x, tile.y, floor),
            end_tile=TileCoord(tile.x, tile.y, floor),
            floor=floor,
            mode=mode,
            shape=SelectionShape.SINGLE,
            additive=mode is SelectionMode.ADD,
            subtractive=mode is SelectionMode.SUBTRACT,
        )
        self.diagnostics.append(f"selection_started: x={tile.x} y={tile.y} z={floor} mode={mode.value}")
        return self.update_selection(TileCoord(tile.x, tile.y, floor))

    def update_selection(self, tile: TileCoord) -> SelectionState:
        if self.state.start_tile is None:
            return self.begin_selection(tile, tile.z)
        end = TileCoord(tile.x, tile.y, self.state.floor)
        coords = self._rect_coords(self.state.start_tile, end)
        self.state.end_tile = end
        self.state.shape = SelectionShape.RECTANGLE if len(coords) > 1 else SelectionShape.SINGLE
        self.state.selected_tiles = coords
        self.state.bounds = self._bounds(coords)
        self.state.last_updated = time()
        self.diagnostics.append(f"selection_updated: tiles={len(coords)}")
        return self.state

    def commit_selection(self) -> SelectionState:
        incoming = set(self.state.selected_tiles)
        current = set(self._committed_tiles())
        if self.state.mode is SelectionMode.ADD:
            selected = tuple(sorted(current | incoming, key=self._coord_key))
            self.diagnostics.append(f"selection_additive: tiles={len(incoming)}")
        elif self.state.mode is SelectionMode.SUBTRACT:
            selected = tuple(sorted(current - incoming, key=self._coord_key))
            self.diagnostics.append(f"selection_subtractive: tiles={len(incoming)}")
        else:
            selected = tuple(sorted(incoming, key=self._coord_key))

        self.state.active = False
        self.state.selected_tiles = selected
        self.state.bounds = self._bounds(selected)
        self.state.last_updated = time()
        if self._services is not None:
            self._services.editor.session.set_selection(selected)
        message = "selection_empty" if not selected else f"selection_committed: tiles={len(selected)}"
        self.diagnostics.append(message)
        return self.state

    def clear_selection(self) -> SelectionState:
        self.state = SelectionState(floor=self.state.floor)
        if self._services is not None:
            self._services.editor.session.set_selection(())
        self.diagnostics.append("selection_cleared")
        return self.state

    def select_tile(self, tile: TileCoord, floor: int | None = None) -> SelectionState:
        self.begin_selection(tile, tile.z if floor is None else floor)
        return self.commit_selection()

    def select_rect(self, start: TileCoord, end: TileCoord, floor: int | None = None) -> SelectionState:
        self.begin_selection(start, start.z if floor is None else floor)
        self.update_selection(end)
        return self.commit_selection()

    def select_polygon(self, vertices: tuple[TileCoord, ...], floor: int | None = None) -> SelectionState:
        """Select tiles whose centers lie inside a polygon on one floor."""
        if len(vertices) < 3:
            return self.clear_selection()
        z = vertices[0].z if floor is None else floor
        points = tuple(TileCoord(v.x, v.y, z) for v in vertices)
        min_x, max_x = min(v.x for v in points), max(v.x for v in points)
        min_y, max_y = min(v.y for v in points), max(v.y for v in points)
        coords = tuple(
            TileCoord(x, y, z)
            for y in range(min_y, max_y + 1)
            for x in range(min_x, max_x + 1)
            if self._point_in_polygon(x + 0.5, y + 0.5, points)
        )
        self.state = SelectionState(active=False, start_tile=points[0], end_tile=points[-1],
            selected_tiles=coords, bounds=self._bounds(coords), floor=z,
            shape=SelectionShape.POLYGON, polygon_vertices=points)
        if self._services is not None:
            self._services.editor.session.set_selection(coords)
        self.diagnostics.append(f"polygon_selection_committed: tiles={len(coords)} vertices={len(points)}")
        return self.state

    @staticmethod
    def _point_in_polygon(x: float, y: float, vertices: tuple[TileCoord, ...]) -> bool:
        inside = False
        j = len(vertices) - 1
        for i, current in enumerate(vertices):
            previous = vertices[j]
            if (current.y > y) != (previous.y > y) and x < (previous.x - current.x) * (y - current.y) / (previous.y - current.y) + current.x:
                inside = not inside
            j = i
        return inside

    def set_selection(self, coords: tuple[TileCoord, ...], floor: int | None = None) -> SelectionState:
        selected = tuple(sorted(set(coords), key=self._coord_key))
        selected_floor = floor if floor is not None else (selected[0].z if selected else self.state.floor)
        self.state = SelectionState(
            active=False,
            selected_tiles=selected,
            bounds=self._bounds(selected),
            floor=selected_floor,
            mode=SelectionMode.REPLACE,
            shape=SelectionShape.RECTANGLE if len(selected) > 1 else SelectionShape.SINGLE,
        )
        if self._services is not None:
            self._services.editor.session.set_selection(selected)
        self.diagnostics.append(f"selection_set: tiles={len(selected)} floor={selected_floor}")
        return self.state

    def add_to_selection(self, coords: tuple[TileCoord, ...]) -> SelectionState:
        selected = tuple(sorted(set(self._committed_tiles()) | set(coords), key=self._coord_key))
        self.state.selected_tiles = selected
        self.state.bounds = self._bounds(selected)
        self.state.mode = SelectionMode.ADD
        if self._services is not None:
            self._services.editor.session.set_selection(selected)
        self.diagnostics.append(f"selection_additive: tiles={len(coords)}")
        return self.state

    def subtract_from_selection(self, coords: tuple[TileCoord, ...]) -> SelectionState:
        selected = tuple(sorted(set(self._committed_tiles()) - set(coords), key=self._coord_key))
        self.state.selected_tiles = selected
        self.state.bounds = self._bounds(selected)
        self.state.mode = SelectionMode.SUBTRACT
        if self._services is not None:
            self._services.editor.session.set_selection(selected)
        self.diagnostics.append(f"selection_subtractive: tiles={len(coords)}")
        return self.state

    def get_selection_state(self) -> SelectionState:
        return self.state

    def get_selection_bounds(self) -> SelectionBounds | None:
        return self.state.bounds

    def create_snapshot(self) -> SelectionSnapshot:
        coords = self.state.selected_tiles
        tiles: list[TileState | None] = []
        if self._services is not None:
            tiles = [self._services.map.get_tile_state(coord) for coord in coords]
        snapshot = SelectionSnapshot(coords=coords, tiles=tuple(tiles), bounds=self.state.bounds)
        self.diagnostics.append(f"copy_buffer_created: tiles={len(coords)}")
        return snapshot

    def _committed_tiles(self) -> tuple[TileCoord, ...]:
        if self._services is not None and self._services.editor.session.selection:
            return self._services.editor.session.selection
        return self.state.selected_tiles

    @staticmethod
    def _mode_from_modifiers(modifiers: dict[str, bool]) -> SelectionMode:
        if modifiers.get("ctrl"):
            return SelectionMode.SUBTRACT
        if modifiers.get("shift"):
            return SelectionMode.ADD
        return SelectionMode.REPLACE

    @staticmethod
    def _rect_coords(start: TileCoord, end: TileCoord) -> tuple[TileCoord, ...]:
        min_x, max_x = sorted((start.x, end.x))
        min_y, max_y = sorted((start.y, end.y))
        return tuple(TileCoord(x, y, start.z) for y in range(min_y, max_y + 1) for x in range(min_x, max_x + 1))

    @staticmethod
    def _bounds(coords: tuple[TileCoord, ...]) -> SelectionBounds | None:
        if not coords:
            return None
        return SelectionBounds(
            min(coord.x for coord in coords),
            min(coord.y for coord in coords),
            max(coord.x for coord in coords),
            max(coord.y for coord in coords),
            coords[0].z,
        )

    @staticmethod
    def _coord_key(coord: TileCoord) -> tuple[int, int, int]:
        return (coord.z, coord.y, coord.x)
