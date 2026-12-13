from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from workspace_core.interfaces import TileCoord


class BrushShape(str, Enum):
    SQUARE = "square"
    CIRCLE = "circle"


class BrushPattern(str, Enum):
    SINGLE = "single"
    FOOTPRINT = "footprint"
    LINE = "line"
    RECTANGLE = "rectangle"
    FILLED_RECTANGLE = "filled_rectangle"
    STROKE = "stroke"


class PlacementMode(str, Enum):
    PREVIEW = "preview"
    COMMIT = "commit"


@dataclass(frozen=True)
class FootprintBounds:
    min_x: int
    min_y: int
    max_x: int
    max_y: int
    floor: int


@dataclass(frozen=True)
class PlacementDiagnostics:
    entries: tuple[str, ...] = ()


@dataclass(frozen=True)
class PlacementRequest:
    center_coord: TileCoord | None = None
    start_coord: TileCoord | None = None
    end_coord: TileCoord | None = None
    floor: int | None = None
    size: int = 1
    shape: BrushShape | str = BrushShape.SQUARE
    mode: PlacementMode | str = PlacementMode.PREVIEW
    pattern: BrushPattern | str = BrushPattern.FOOTPRINT
    filled: bool = True
    spacing: int = 1
    allow_repeats: bool = False


@dataclass(frozen=True)
class PlacementResult:
    center_coord: TileCoord | None
    start_coord: TileCoord | None
    end_coord: TileCoord | None
    floor: int
    size: int
    shape: str
    mode: str
    coords: tuple[TileCoord, ...]
    bounds: FootprintBounds | None
    ordered_coords: tuple[TileCoord, ...]
    skipped_duplicates: int = 0
    diagnostics: tuple[str, ...] = ()
    deterministic_key: str = ""


@dataclass(frozen=True)
class StrokeResult:
    start_coord: TileCoord
    end_coord: TileCoord
    coords: tuple[TileCoord, ...]
    ordered_coords: tuple[TileCoord, ...]
    skipped_duplicates: int
    bounds: FootprintBounds | None
    diagnostics: tuple[str, ...]
    deterministic_key: str


@dataclass
class StrokeState:
    start_coord: TileCoord | None = None
    last_coord: TileCoord | None = None
    settings: dict[str, Any] = field(default_factory=dict)
    coords: tuple[TileCoord, ...] = ()
    skipped_duplicates: int = 0
    active: bool = False


class BrushPatternEngine:
    def __init__(self) -> None:
        self._diagnostics: list[str] = ["brush_pattern_engine_enabled"]
        self._stroke = StrokeState()

    def footprint(self, center: TileCoord, size: int = 1, shape: BrushShape | str = BrushShape.SQUARE) -> PlacementResult:
        shape_value = _shape_value(shape)
        if shape_value == BrushShape.CIRCLE.value:
            coords = self.circle_footprint(center, size)
        elif shape_value == BrushShape.SQUARE.value:
            coords = self.square_footprint(center, size)
        else:
            coords = (center,)
            self._diagnostics.append(f"unsupported pattern shape={shape_value}")
        return self._result(
            center_coord=center,
            start_coord=center,
            end_coord=center,
            floor=center.z,
            size=size,
            shape=shape_value,
            mode=PlacementMode.PREVIEW.value,
            coords=coords,
            diagnostics=(f"shape={shape_value}", f"size={max(1, int(size or 1))}", f"footprint_count={len(coords)}"),
        )

    def square_footprint(self, center: TileCoord, size: int = 1) -> tuple[TileCoord, ...]:
        size = max(1, int(size or 1))
        radius = size // 2
        coords = tuple(
            TileCoord(x, y, center.z)
            for y in range(center.y - radius, center.y - radius + size)
            for x in range(center.x - radius, center.x - radius + size)
        )
        return _ordered_unique(coords).ordered

    def circle_footprint(self, center: TileCoord, size: int = 1) -> tuple[TileCoord, ...]:
        size = max(1, int(size or 1))
        radius = size // 2
        if radius <= 0:
            return (center,)
        coords: list[TileCoord] = []
        for y in range(center.y - radius, center.y - radius + size):
            for x in range(center.x - radius, center.x - radius + size):
                if (x - center.x) ** 2 + (y - center.y) ** 2 <= radius**2:
                    coords.append(TileCoord(x, y, center.z))
        return _ordered_unique(tuple(coords)).ordered

    def line(self, start: TileCoord, end: TileCoord) -> PlacementResult:
        coords = _bresenham(start, end)
        return self._result(
            center_coord=start,
            start_coord=start,
            end_coord=end,
            floor=start.z,
            size=1,
            shape=BrushShape.SQUARE.value,
            mode=PlacementMode.PREVIEW.value,
            coords=coords,
            diagnostics=("pattern=line", f"footprint_count={len(coords)}"),
        )

    def rectangle(self, start: TileCoord, end: TileCoord, filled: bool = True) -> PlacementResult:
        min_x, max_x = sorted((start.x, end.x))
        min_y, max_y = sorted((start.y, end.y))
        coords: list[TileCoord] = []
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                if filled or x in {min_x, max_x} or y in {min_y, max_y}:
                    coords.append(TileCoord(x, y, start.z))
        pattern = BrushPattern.FILLED_RECTANGLE if filled else BrushPattern.RECTANGLE
        return self._result(
            center_coord=start,
            start_coord=start,
            end_coord=end,
            floor=start.z,
            size=1,
            shape=BrushShape.SQUARE.value,
            mode=PlacementMode.PREVIEW.value,
            coords=tuple(coords),
            diagnostics=(f"pattern={pattern.value}", f"footprint_count={len(coords)}"),
        )

    def begin_stroke(self, start: TileCoord, settings: dict[str, Any] | None = None) -> StrokeState:
        settings = dict(settings or {})
        initial = self.footprint(start, int(settings.get("size", 1)), settings.get("shape", BrushShape.SQUARE.value))
        self._stroke = StrokeState(
            start_coord=start,
            last_coord=start,
            settings=settings,
            coords=initial.ordered_coords,
            skipped_duplicates=initial.skipped_duplicates,
            active=True,
        )
        self._diagnostics.append(f"stroke_begin: {start.x},{start.y},{start.z}")
        return self._stroke

    def update_stroke(self, coord: TileCoord) -> StrokeResult:
        if not self._stroke.active or self._stroke.start_coord is None:
            self.begin_stroke(coord, {})
        assert self._stroke.start_coord is not None
        settings = dict(self._stroke.settings)
        line = _bresenham(self._stroke.last_coord or self._stroke.start_coord, coord)
        incoming: list[TileCoord] = []
        for point in line:
            incoming.extend(
                self.footprint(point, int(settings.get("size", 1)), settings.get("shape", BrushShape.SQUARE.value)).ordered_coords
            )
        unique = _ordered_unique(self._stroke.coords + tuple(incoming))
        skipped = self._stroke.skipped_duplicates + unique.skipped
        self._stroke.coords = unique.ordered
        self._stroke.last_coord = coord
        self._stroke.skipped_duplicates = skipped
        result = self._stroke_result(coord, ("pattern=stroke", f"skipped_duplicates={skipped}"))
        self._diagnostics.append(f"stroke_update: tiles={len(result.coords)} skipped_duplicates={skipped}")
        return result

    def commit_stroke(self) -> StrokeResult:
        if not self._stroke.active or self._stroke.start_coord is None or self._stroke.last_coord is None:
            raise RuntimeError("No active stroke to commit")
        result = self._stroke_result(self._stroke.last_coord, ("pattern=stroke", "mode=commit"))
        self._diagnostics.append(f"stroke_commit: tiles={len(result.coords)} skipped_duplicates={result.skipped_duplicates}")
        self.reset_stroke()
        return result

    def reset_stroke(self) -> None:
        self._stroke = StrokeState()
        self._diagnostics.append("stroke_reset")

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(self._diagnostics))

    def _stroke_result(self, end: TileCoord, diagnostics: tuple[str, ...]) -> StrokeResult:
        assert self._stroke.start_coord is not None
        bounds = _bounds(self._stroke.coords)
        return StrokeResult(
            start_coord=self._stroke.start_coord,
            end_coord=end,
            coords=self._stroke.coords,
            ordered_coords=self._stroke.coords,
            skipped_duplicates=self._stroke.skipped_duplicates,
            bounds=bounds,
            diagnostics=diagnostics + _bounds_diagnostics(bounds),
            deterministic_key=_deterministic_key("stroke", self._stroke.start_coord, end, self._stroke.coords),
        )

    def _result(
        self,
        center_coord: TileCoord | None,
        start_coord: TileCoord | None,
        end_coord: TileCoord | None,
        floor: int,
        size: int,
        shape: str,
        mode: str,
        coords: tuple[TileCoord, ...],
        diagnostics: tuple[str, ...],
    ) -> PlacementResult:
        unique = _ordered_unique(coords)
        bounds = _bounds(unique.ordered)
        all_diagnostics = diagnostics + _bounds_diagnostics(bounds) + (f"skipped_duplicates={unique.skipped}",)
        self._diagnostics.extend(all_diagnostics)
        return PlacementResult(
            center_coord=center_coord,
            start_coord=start_coord,
            end_coord=end_coord,
            floor=floor,
            size=max(1, int(size or 1)),
            shape=shape,
            mode=mode,
            coords=unique.ordered,
            bounds=bounds,
            ordered_coords=unique.ordered,
            skipped_duplicates=unique.skipped,
            diagnostics=tuple(dict.fromkeys(all_diagnostics)),
            deterministic_key=_deterministic_key(shape, start_coord, end_coord, unique.ordered),
        )


@dataclass(frozen=True)
class _UniqueResult:
    ordered: tuple[TileCoord, ...]
    skipped: int


def _ordered_unique(coords: tuple[TileCoord, ...]) -> _UniqueResult:
    seen: set[TileCoord] = set()
    ordered: list[TileCoord] = []
    skipped = 0
    for coord in sorted(coords, key=lambda item: (item.z, item.y, item.x)):
        if coord in seen:
            skipped += 1
            continue
        seen.add(coord)
        ordered.append(coord)
    return _UniqueResult(tuple(ordered), skipped)


def _bounds(coords: tuple[TileCoord, ...]) -> FootprintBounds | None:
    if not coords:
        return None
    return FootprintBounds(
        min_x=min(coord.x for coord in coords),
        min_y=min(coord.y for coord in coords),
        max_x=max(coord.x for coord in coords),
        max_y=max(coord.y for coord in coords),
        floor=coords[0].z,
    )


def _bounds_diagnostics(bounds: FootprintBounds | None) -> tuple[str, ...]:
    if bounds is None:
        return ("bounds=empty",)
    return (f"bounds={bounds.min_x},{bounds.min_y},{bounds.max_x},{bounds.max_y},{bounds.floor}",)


def _bresenham(start: TileCoord, end: TileCoord) -> tuple[TileCoord, ...]:
    x0, y0 = start.x, start.y
    x1, y1 = end.x, end.y
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    error = dx + dy
    coords: list[TileCoord] = []
    while True:
        coords.append(TileCoord(x0, y0, start.z))
        if x0 == x1 and y0 == y1:
            break
        twice = 2 * error
        if twice >= dy:
            error += dy
            x0 += sx
        if twice <= dx:
            error += dx
            y0 += sy
    return tuple(coords)


def _shape_value(shape: BrushShape | str) -> str:
    if isinstance(shape, BrushShape):
        return shape.value
    value = str(shape or BrushShape.SQUARE.value).lower()
    if value in {"ground", "brush", "paint"}:
        return BrushShape.SQUARE.value
    return value


def _deterministic_key(pattern: str, start: TileCoord | None, end: TileCoord | None, coords: tuple[TileCoord, ...]) -> str:
    start_text = f"{start.x},{start.y},{start.z}" if start else "none"
    end_text = f"{end.x},{end.y},{end.z}" if end else "none"
    return f"{pattern}:{start_text}:{end_text}:{';'.join(f'{coord.x},{coord.y},{coord.z}' for coord in coords)}"
