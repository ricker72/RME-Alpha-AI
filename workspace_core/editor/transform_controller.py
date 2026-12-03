from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from time import perf_counter, time
from typing import Any

from workspace_core.editor.clipboard_engine import (
    ClipboardEntry,
    ClipboardMetadata,
    ClipboardSnapshot,
    TileStateSnapshot,
)
from workspace_core.interfaces import CoreOperationResult, TileCoord, TileState


class TransformMode(str, Enum):
    ROTATE_90 = "rotate_90"
    ROTATE_180 = "rotate_180"
    ROTATE_270 = "rotate_270"
    MIRROR_HORIZONTAL = "mirror_horizontal"
    MIRROR_VERTICAL = "mirror_vertical"
    FLIP_HORIZONTAL = "flip_horizontal"
    FLIP_VERTICAL = "flip_vertical"


@dataclass(frozen=True)
class TransformAnchor:
    x: int
    y: int
    z: int
    width: int
    height: int


@dataclass(frozen=True)
class TransformRequest:
    mode: TransformMode
    snapshot: ClipboardSnapshot


@dataclass(frozen=True)
class TransformPreview:
    mode: TransformMode | None = None
    source_coords: tuple[TileCoord, ...] = ()
    target_coords: tuple[TileCoord, ...] = ()
    states: tuple[TileState, ...] = ()
    anchor: TransformAnchor | None = None
    valid: bool = False
    message: str = ""

    @property
    def tile_count(self) -> int:
        return len(self.target_coords)


@dataclass(frozen=True)
class TransformResult:
    ok: bool
    coords: tuple[TileCoord, ...] = ()
    message: str = ""


@dataclass
class TransformDiagnostics:
    entries: list[str] = field(default_factory=list)

    def append(self, message: str) -> None:
        self.entries.append(message)


class TransformController:
    """Owns deterministic tile-state transform previews and commits."""

    def __init__(self, services: Any) -> None:
        self._services = services
        self.preview = TransformPreview()
        self.diagnostics = TransformDiagnostics()

    def create_snapshot_from_selection(self) -> ClipboardSnapshot:
        coords = tuple(self._services.editor.selection_controller.get_selection_state().selected_tiles)
        if not coords:
            raise ValueError("Transform requires a selection")
        min_x = min(coord.x for coord in coords)
        min_y = min(coord.y for coord in coords)
        max_x = max(coord.x for coord in coords)
        max_y = max(coord.y for coord in coords)
        min_z = min(coord.z for coord in coords)
        origin = TileCoord(min_x, min_y, min_z)
        entries: list[ClipboardEntry] = []
        for coord in coords:
            state = self._services.map.get_tile_state(coord)
            if state is None:
                state = TileState(coord=coord, ground_sprite=None, item_count=0, walkable=True)
            entries.append(
                ClipboardEntry(
                    source_coord=coord,
                    relative_x=coord.x - origin.x,
                    relative_y=coord.y - origin.y,
                    relative_z=coord.z - origin.z,
                    snapshot=TileStateSnapshot.from_tile_state(state),
                )
            )
        snapshot = ClipboardSnapshot(
            entries=tuple(entries),
            metadata=ClipboardMetadata(
                created_at=time(),
                origin=origin,
                tile_count=len(entries),
                bounds=(min_x, min_y, max_x, max_y, min_z),
            ),
        )
        self.diagnostics.append(f"transform_started: tiles={snapshot.tile_count}")
        return snapshot

    def create_preview(
        self,
        mode: TransformMode | str,
        snapshot: ClipboardSnapshot | None = None,
    ) -> TransformPreview:
        mode = self._normalize_mode(mode)
        snapshot = snapshot or self.create_snapshot_from_selection()
        anchor = self._anchor(snapshot)
        source_coords = tuple(entry.source_coord for entry in snapshot.entries)
        transformed: list[TileState] = []
        for entry in snapshot.entries:
            target = self._transform_coord(entry.source_coord, mode, anchor)
            transformed.append(entry.snapshot.to_tile_state(target))
        states = tuple(transformed)
        target_coords = tuple(state.coord for state in states)
        validation = self.validate_transform(source_coords, states)
        self.preview = TransformPreview(
            mode=mode,
            source_coords=source_coords,
            target_coords=target_coords,
            states=states,
            anchor=anchor,
            valid=validation.ok,
            message=validation.message,
        )
        self.diagnostics.append(
            f"transform_preview: mode={mode.value} tiles={len(target_coords)} valid={validation.ok}"
        )
        self.diagnostics.append(
            f"transform_mode: {mode.value}"
        )
        self.diagnostics.append(
            f"transform_anchor: {anchor.x},{anchor.y},{anchor.z} {anchor.width}x{anchor.height}"
        )
        return self.preview

    def rotate_preview(self, degrees: int, snapshot: ClipboardSnapshot | None = None) -> TransformPreview:
        mapping = {90: TransformMode.ROTATE_90, 180: TransformMode.ROTATE_180, 270: TransformMode.ROTATE_270}
        if degrees not in mapping:
            raise ValueError(f"Unsupported rotation: {degrees}")
        return self.create_preview(mapping[degrees], snapshot)

    def mirror_preview(self, axis: str, snapshot: ClipboardSnapshot | None = None) -> TransformPreview:
        axis = axis.lower()
        if axis in ("x", "horizontal", "h"):
            return self.create_preview(TransformMode.MIRROR_HORIZONTAL, snapshot)
        if axis in ("y", "vertical", "v"):
            return self.create_preview(TransformMode.MIRROR_VERTICAL, snapshot)
        raise ValueError(f"Unsupported mirror axis: {axis}")

    def validate_transform(
        self,
        source_coords: tuple[TileCoord, ...] | None = None,
        states: tuple[TileState, ...] | None = None,
    ) -> CoreOperationResult:
        source_coords = source_coords or self.preview.source_coords
        states = states or self.preview.states
        if not source_coords or not states:
            result = CoreOperationResult(False, "Transform requires selected tiles")
            self.diagnostics.append(f"transform_validation_failed: {result.message}")
            return result
        result = self._services.validate_transform_selection(source_coords, states)
        if not result.ok:
            self.diagnostics.append(f"transform_validation_failed: {result.message}")
        return result

    def commit_transform(self) -> CoreOperationResult:
        validation = self.validate_transform()
        if not validation.ok:
            return validation
        started = perf_counter()
        result = self._services.transform_selection(self.preview.source_coords, self.preview.states)
        elapsed_ms = round((perf_counter() - started) * 1000, 3)
        if not result.ok:
            self.diagnostics.append(f"transform_validation_failed: {result.message}")
            return result
        coords = tuple(result.payload or self.preview.target_coords)
        controller = self._services.editor.selection_controller
        controller.state.selected_tiles = coords
        controller.state.bounds = controller._bounds(coords)
        self._services.editor.session.set_selection(coords)
        self.diagnostics.append(f"transform_committed: tiles={len(coords)}")
        self.diagnostics.append(f"tiles_transformed: {len(coords)}")
        self.diagnostics.append(f"elapsed_time: {elapsed_ms}")
        return CoreOperationResult(True, "Transform committed", coords)

    def cancel_transform(self) -> None:
        self.preview = TransformPreview()
        self.diagnostics.append("transform_cancelled")

    def get_preview_state(self) -> TransformPreview:
        return self.preview

    def get_transformed_coords(self) -> tuple[TileCoord, ...]:
        return self.preview.target_coords

    def get_dirty_bounds(self) -> tuple[TileCoord, ...]:
        return self.preview.source_coords + self.preview.target_coords

    @staticmethod
    def _normalize_mode(mode: TransformMode | str) -> TransformMode:
        if isinstance(mode, TransformMode):
            return mode
        aliases = {
            "flip_horizontal": TransformMode.MIRROR_HORIZONTAL,
            "flip_vertical": TransformMode.MIRROR_VERTICAL,
        }
        return aliases.get(mode, TransformMode(mode))

    @staticmethod
    def _anchor(snapshot: ClipboardSnapshot) -> TransformAnchor:
        min_x, min_y, max_x, max_y, z = snapshot.metadata.bounds
        return TransformAnchor(min_x, min_y, z, max_x - min_x, max_y - min_y)

    @staticmethod
    def _transform_coord(coord: TileCoord, mode: TransformMode, anchor: TransformAnchor) -> TileCoord:
        rx = coord.x - anchor.x
        ry = coord.y - anchor.y
        if mode is TransformMode.ROTATE_90:
            nx, ny = anchor.height - ry, rx
        elif mode is TransformMode.ROTATE_180:
            nx, ny = anchor.width - rx, anchor.height - ry
        elif mode is TransformMode.ROTATE_270:
            nx, ny = ry, anchor.width - rx
        elif mode in (TransformMode.MIRROR_HORIZONTAL, TransformMode.FLIP_HORIZONTAL):
            nx, ny = anchor.width - rx, ry
        elif mode in (TransformMode.MIRROR_VERTICAL, TransformMode.FLIP_VERTICAL):
            nx, ny = rx, anchor.height - ry
        else:
            raise ValueError(f"Unsupported transform mode: {mode}")
        return TileCoord(anchor.x + nx, anchor.y + ny, coord.z)
