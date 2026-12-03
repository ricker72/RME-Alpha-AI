from __future__ import annotations

from dataclasses import dataclass

from workspace_core.editor.selection_controller import SelectionBounds, SelectionSnapshot
from workspace_core.interfaces import TileCoord, TileState


@dataclass
class CopyBuffer:
    coords: tuple[TileCoord, ...] = ()
    tiles: tuple[TileState | None, ...] = ()
    bounds: SelectionBounds | None = None

    def store(self, snapshot: SelectionSnapshot) -> None:
        self.coords = tuple(snapshot.coords)
        self.tiles = tuple(snapshot.tiles)
        self.bounds = snapshot.bounds

    def clear(self) -> None:
        self.coords = ()
        self.tiles = ()
        self.bounds = None

    @property
    def has_data(self) -> bool:
        return bool(self.coords)

    @property
    def count(self) -> int:
        return len(self.coords)
