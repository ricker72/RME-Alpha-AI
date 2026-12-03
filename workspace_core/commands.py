from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from workspace_core.interfaces import BrushData, CoreOperationResult, ICoreEngine, SpriteEntry, TileCoord


@dataclass(frozen=True)
class PaintTileCommand:
    engine: ICoreEngine
    coord: TileCoord | tuple[TileCoord, ...]
    sprite: SpriteEntry

    def execute(self) -> CoreOperationResult:
        coords = self.coord if isinstance(self.coord, tuple) else (self.coord,)
        return self.engine.paint_tiles(coords, self.sprite)


@dataclass(frozen=True)
class EraseTileCommand:
    engine: ICoreEngine
    coord: TileCoord

    def execute(self) -> CoreOperationResult:
        return self.engine.erase_tiles((self.coord,))


@dataclass(frozen=True)
class PaintBrushCommand:
    engine: ICoreEngine
    coords: tuple[TileCoord, ...]
    brush: BrushData

    def execute(self) -> CoreOperationResult:
        return self.engine.paint_brush(self.coords, self.brush)


@dataclass(frozen=True)
class FillAreaCommand:
    engine: ICoreEngine
    bounds: tuple[int, int, int, int]
    z: int
    brush: BrushData

    def execute(self) -> CoreOperationResult:
        return self.engine.fill_area(self.bounds, self.z, self.brush)


@dataclass(frozen=True)
class ReplaceTileCommand:
    engine: ICoreEngine
    coord: TileCoord
    brush: BrushData

    def execute(self) -> CoreOperationResult:
        return self.engine.replace_tile(self.coord, self.brush)


@dataclass(frozen=True)
class SelectionMoveCommand:
    engine: ICoreEngine
    coords: tuple[TileCoord, ...]
    dx: int
    dy: int
    dz: int = 0

    def execute(self) -> CoreOperationResult:
        return self.engine.move_selection(self.coords, self.dx, self.dy, self.dz)


@dataclass(frozen=True)
class SelectionCopyCommand:
    engine: ICoreEngine
    coords: tuple[TileCoord, ...]

    def execute(self) -> CoreOperationResult:
        return self.engine.copy_selection(self.coords)


@dataclass(frozen=True)
class SelectionPasteCommand:
    engine: ICoreEngine
    target: TileCoord

    def execute(self) -> CoreOperationResult:
        return self.engine.paste_selection(self.target)


@dataclass(frozen=True)
class ChangeFloorCommand:
    engine: ICoreEngine
    z: int

    def execute(self) -> CoreOperationResult:
        return self.engine.change_floor(self.z)


@dataclass(frozen=True)
class SelectionCommand:
    engine: ICoreEngine
    coords: tuple[TileCoord, ...]

    def execute(self) -> CoreOperationResult:
        return self.engine.validate_selection(self.coords)


@dataclass(frozen=True)
class GenerateRegionCommand:
    engine: ICoreEngine
    prompt: str

    def execute(self) -> CoreOperationResult:
        return self.engine.generate_region(self.prompt)


def coords_tuple(coords: Iterable[TileCoord]) -> tuple[TileCoord, ...]:
    return tuple(coords)
