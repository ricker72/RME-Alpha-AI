from __future__ import annotations

from typing import Any, Iterable, Protocol

from workspace_core.interfaces import BrushData, CoreOperationResult, TileCoord


class ExecutableCommand(Protocol):
    def execute(self) -> CoreOperationResult:
        ...


class CommandManager:
    """Routes map mutations through WorkspaceServices."""

    def __init__(self, services: Any) -> None:
        self._services = services
        self.executed_count = 0

    def execute(self, command: ExecutableCommand) -> CoreOperationResult:
        result = command.execute()
        if result.ok:
            self.executed_count += 1
        return result

    def paint_tile(self, coord: TileCoord, brush: BrushData) -> CoreOperationResult:
        if brush.tile_id is None:
            return CoreOperationResult(False, "Brush has no selected tile/item id")
        result = self._services.paint_tile(coord.x, coord.y, coord.z, brush.tile_id)
        if result.ok:
            self.executed_count += 1
        return result

    def paint_brush(self, coords: Iterable[TileCoord], brush: BrushData) -> CoreOperationResult:
        """Commit one complete visual brush gesture as a single command."""
        targets = tuple(coords)
        if not targets:
            return CoreOperationResult(False, "Brush command has no target coordinates")
        if brush.tile_id is None:
            return CoreOperationResult(False, "Brush has no selected tile/item id")
        result = self._services.map.paint_brush(targets, brush)
        if result.ok:
            self.executed_count += 1
        return result

    def record_external_commit(self, result: CoreOperationResult) -> CoreOperationResult:
        """Count a semantic engine commit in the same editor history boundary."""
        if result.ok:
            self.executed_count += 1
        return result

    def undo(self) -> CoreOperationResult:
        return self._services.undo()

    def redo(self) -> CoreOperationResult:
        return self._services.redo()
