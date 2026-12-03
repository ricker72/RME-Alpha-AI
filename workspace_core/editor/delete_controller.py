from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from time import perf_counter
from typing import Any

from workspace_core.interfaces import CoreOperationResult, TileCoord


class DeleteMode(str, Enum):
    CLEAR_TILE_STACK = "clear_tile_stack"
    CLEAR_ITEMS_ONLY = "clear_items_only"
    CLEAR_TOP_ITEM = "clear_top_item"
    CLEAR_CREATURES_ONLY = "clear_creatures_only"
    CLEAR_SELECTION = "clear_selection"


@dataclass(frozen=True)
class DeleteRequest:
    coords: tuple[TileCoord, ...]
    mode: DeleteMode


@dataclass(frozen=True)
class DeletePreview:
    request: DeleteRequest | None = None
    affected_coords: tuple[TileCoord, ...] = ()
    skipped_coords: tuple[TileCoord, ...] = ()
    skipped_reasons: tuple[str, ...] = ()
    valid: bool = False
    message: str = ""

    @property
    def tile_count(self) -> int:
        return len(self.affected_coords)


@dataclass(frozen=True)
class DeleteResult:
    deleted: tuple[TileCoord, ...] = ()
    skipped: tuple[TileCoord, ...] = ()
    skipped_reasons: tuple[str, ...] = ()


@dataclass
class DeleteDiagnostics:
    entries: list[str] = field(default_factory=list)

    def append(self, message: str) -> None:
        self.entries.append(message)


class DeleteController:
    """Owns delete preview, validation and commit orchestration."""

    def __init__(self, services: Any) -> None:
        self._services = services
        self._mode = DeleteMode.CLEAR_TILE_STACK
        self.preview = DeletePreview()
        self.diagnostics = DeleteDiagnostics()

    def set_mode(self, mode: DeleteMode | str) -> None:
        self._mode = self._normalize_mode(mode)

    def get_mode(self) -> DeleteMode:
        return self._mode

    def create_preview(self, mode: DeleteMode | str | None = None) -> DeletePreview:
        if mode is not None:
            self.set_mode(mode)
        coords = tuple(self._services.editor.selection_controller.get_selection_state().selected_tiles)
        request = DeleteRequest(coords=coords, mode=self._mode)
        self.diagnostics.append(f"delete_started: tiles={len(coords)}")
        self.diagnostics.append(f"delete_mode: {self._mode.value}")
        validation = self.validate_delete(request)
        skipped, reasons = self._skipped_empty_tiles(coords, self._mode)
        affected = tuple(coord for coord in coords if coord not in set(skipped))
        self.preview = DeletePreview(
            request=request,
            affected_coords=affected,
            skipped_coords=skipped,
            skipped_reasons=reasons,
            valid=validation.ok,
            message=validation.message,
        )
        self.diagnostics.append(
            f"delete_preview: mode={self._mode.value} affected={len(affected)} skipped={len(skipped)} valid={validation.ok}"
        )
        return self.preview

    def validate_delete(self, request: DeleteRequest | None = None) -> CoreOperationResult:
        request = request or self.preview.request
        if request is None:
            result = CoreOperationResult(False, "Delete preview is not initialized")
            self.diagnostics.append(f"delete_validation_failed: {result.message}")
            return result
        result = self._services.validate_delete_selection(request.coords, request.mode.value)
        if not result.ok:
            self.diagnostics.append(f"delete_validation_failed: {result.message}")
        return result

    def commit_delete(self) -> CoreOperationResult:
        if self.preview.request is None:
            self.create_preview()
        validation = self.validate_delete()
        if not validation.ok:
            return validation
        request = self.preview.request
        if request is None:
            return CoreOperationResult(False, "Delete preview is not initialized")
        started = perf_counter()
        result = self._services.delete_selection(request.coords, request.mode.value)
        elapsed_ms = round((perf_counter() - started) * 1000, 3)
        if not result.ok:
            self.diagnostics.append(f"delete_validation_failed: {result.message}")
            return result
        payload = result.payload if isinstance(result.payload, DeleteResult) else None
        deleted = payload.deleted if payload else tuple(result.payload.get("deleted", ()))
        skipped = payload.skipped if payload else tuple(result.payload.get("skipped", ()))
        reasons = payload.skipped_reasons if payload else tuple(result.payload.get("skipped_reasons", ()))
        self.diagnostics.append(f"delete_committed: deleted={len(deleted)} skipped={len(skipped)}")
        self.diagnostics.append(f"tiles_requested: {len(request.coords)}")
        self.diagnostics.append(f"tiles_deleted: {len(deleted)}")
        self.diagnostics.append(f"tiles_skipped: {len(skipped)}")
        self.diagnostics.append(f"skipped_reasons: {list(reasons)}")
        self.diagnostics.append(f"elapsed_time: {elapsed_ms}")
        self._services.editor.selection_controller.clear_selection()
        return result

    def cancel_delete(self) -> None:
        self.preview = DeletePreview()
        self.diagnostics.append("delete_cancelled")

    def get_preview_state(self) -> DeletePreview:
        return self.preview

    def get_affected_coords(self) -> tuple[TileCoord, ...]:
        return self.preview.affected_coords

    def get_dirty_bounds(self) -> tuple[TileCoord, ...]:
        return self.preview.affected_coords + self.preview.skipped_coords

    def _skipped_empty_tiles(
        self,
        coords: tuple[TileCoord, ...],
        mode: DeleteMode,
    ) -> tuple[tuple[TileCoord, ...], tuple[str, ...]]:
        skipped: list[TileCoord] = []
        reasons: list[str] = []
        for coord in coords:
            stack = self._services.map.get_tile_stack(coord.x, coord.y, coord.z)
            empty = stack.ground_id is None and not stack.items and stack.creature is None
            if mode is DeleteMode.CLEAR_ITEMS_ONLY:
                empty = not stack.items
            elif mode is DeleteMode.CLEAR_TOP_ITEM:
                empty = not stack.items
            elif mode is DeleteMode.CLEAR_CREATURES_ONLY:
                empty = stack.creature is None
            if empty:
                skipped.append(coord)
                reasons.append(f"{coord.x},{coord.y},{coord.z}: empty")
        return tuple(skipped), tuple(reasons)

    @staticmethod
    def _normalize_mode(mode: DeleteMode | str) -> DeleteMode:
        if isinstance(mode, DeleteMode):
            return mode
        return DeleteMode(mode)
