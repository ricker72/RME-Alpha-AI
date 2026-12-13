from __future__ import annotations

from dataclasses import dataclass, field
from time import perf_counter, time
from typing import Any

from workspace_core.interfaces import CoreOperationResult, TileCoord


@dataclass(frozen=True)
class MovePreview:
    origin_tiles: tuple[TileCoord, ...] = ()
    target_tiles: tuple[TileCoord, ...] = ()
    dx: int = 0
    dy: int = 0
    dz: int = 0
    valid: bool = False
    message: str = ""

    @property
    def tile_count(self) -> int:
        return len(self.origin_tiles)


@dataclass
class MoveState:
    active: bool = False
    origin_tiles: tuple[TileCoord, ...] = ()
    anchor_tile: TileCoord | None = None
    preview: MovePreview = field(default_factory=MovePreview)
    last_updated: float = field(default_factory=time)


class MoveController:
    """Owns move preview, validation and commit orchestration."""

    def __init__(self, services: Any) -> None:
        self._services = services
        self.state = MoveState()
        self.diagnostics: list[str] = []

    def begin_move(self, anchor_tile: TileCoord | None = None) -> MoveState:
        selection = tuple(self._services.editor.selection_controller.get_selection_state().selected_tiles)
        if not selection:
            self.state = MoveState(active=False)
            self.diagnostics.append("move_validation_failed: empty selection")
            return self.state
        anchor = anchor_tile or selection[0]
        self.state = MoveState(
            active=True,
            origin_tiles=selection,
            anchor_tile=anchor,
            preview=MovePreview(selection, selection, 0, 0, 0, True, "Move ready"),
        )
        self.diagnostics.append(f"move_started: tiles={len(selection)} anchor={anchor.x},{anchor.y},{anchor.z}")
        return self.state

    def update_preview(self, target_tile: TileCoord) -> MovePreview:
        if not self.state.active or self.state.anchor_tile is None:
            self.begin_move(target_tile)
        if self.state.anchor_tile is None:
            return self.state.preview
        dx = target_tile.x - self.state.anchor_tile.x
        dy = target_tile.y - self.state.anchor_tile.y
        dz = target_tile.z - self.state.anchor_tile.z
        target_tiles = self._offset_tiles(self.state.origin_tiles, dx, dy, dz)
        validation = self.validate_move(dx, dy, dz, target_tiles)
        preview = MovePreview(
            origin_tiles=self.state.origin_tiles,
            target_tiles=target_tiles,
            dx=dx,
            dy=dy,
            dz=dz,
            valid=validation.ok,
            message=validation.message,
        )
        self.state.preview = preview
        self.state.last_updated = time()
        self.diagnostics.append(
            f"move_preview: dx={dx} dy={dy} dz={dz} valid={preview.valid} tiles={len(target_tiles)}"
        )
        return preview

    def validate_move(
        self,
        dx: int | None = None,
        dy: int | None = None,
        dz: int | None = None,
        target_tiles: tuple[TileCoord, ...] | None = None,
    ) -> CoreOperationResult:
        origin_tiles = self.state.origin_tiles
        if not origin_tiles:
            result = CoreOperationResult(False, "Move requires an active selection")
            self.diagnostics.append(f"move_validation_failed: {result.message}")
            return result
        dx = self.state.preview.dx if dx is None else dx
        dy = self.state.preview.dy if dy is None else dy
        dz = self.state.preview.dz if dz is None else dz
        if dx == 0 and dy == 0 and dz == 0:
            return CoreOperationResult(True, "Move offset is zero")
        target_tiles = target_tiles or self._offset_tiles(origin_tiles, dx, dy, dz)
        result = self._services.validate_move_selection(origin_tiles, target_tiles)
        if not result.ok:
            self.diagnostics.append(f"move_validation_failed: {result.message}")
        return result

    def commit_move(self) -> CoreOperationResult:
        if not self.state.active:
            return CoreOperationResult(False, "No active move to commit")
        preview = self.state.preview
        validation = self.validate_move(preview.dx, preview.dy, preview.dz, preview.target_tiles)
        if not validation.ok:
            return validation
        started = perf_counter()
        result = self._services.move_selection_by(
            self.state.origin_tiles,
            preview.dx,
            preview.dy,
            preview.dz,
        )
        elapsed_ms = round((perf_counter() - started) * 1000, 3)
        if not result.ok:
            self.diagnostics.append(f"move_validation_failed: {result.message}")
            return result

        moved = tuple(result.payload or preview.target_tiles)
        self._services.editor.selection_controller.add_to_selection(())
        self._services.editor.selection_controller.state.selected_tiles = moved
        self._services.editor.selection_controller.state.bounds = (
            self._services.editor.selection_controller._bounds(moved)
        )
        self._services.editor.session.set_selection(moved)
        self.diagnostics.append(f"move_committed: tiles_moved={len(moved)} elapsed_time={elapsed_ms}")
        self.diagnostics.append(f"tiles_moved: {len(moved)}")
        self.diagnostics.append(f"elapsed_time: {elapsed_ms}")
        self.clear()
        return CoreOperationResult(True, "Selection moved", moved)

    def cancel_move(self) -> MoveState:
        self.diagnostics.append("move_cancelled")
        self.clear()
        return self.state

    def get_preview_bounds(self) -> tuple[int, int, int, int, int] | None:
        coords = self.state.preview.target_tiles
        if not coords:
            return None
        return (
            min(coord.x for coord in coords),
            min(coord.y for coord in coords),
            max(coord.x for coord in coords),
            max(coord.y for coord in coords),
            coords[0].z,
        )

    def get_offset(self) -> tuple[int, int, int]:
        preview = self.state.preview
        return (preview.dx, preview.dy, preview.dz)

    def clear(self) -> None:
        self.state = MoveState()

    @staticmethod
    def _offset_tiles(coords: tuple[TileCoord, ...], dx: int, dy: int, dz: int) -> tuple[TileCoord, ...]:
        return tuple(TileCoord(coord.x + dx, coord.y + dy, coord.z + dz) for coord in coords)
