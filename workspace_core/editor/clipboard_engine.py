from __future__ import annotations

import copy
from dataclasses import dataclass, field
from time import perf_counter, time
from typing import Any

from workspace_core.interfaces import CoreOperationResult, TileCoord, TileState


@dataclass(frozen=True)
class TileStateSnapshot:
    coord: TileCoord
    ground_sprite: Any = None
    item_count: int = 0
    walkable: bool = True
    ground_id: int | None = None
    items: tuple[Any, ...] = ()
    flags: int = 0
    house_id: int | None = None
    spawn: Any = None
    creature: Any = None

    @classmethod
    def from_tile_state(cls, state: TileState) -> "TileStateSnapshot":
        return cls(
            coord=state.coord,
            ground_sprite=copy.deepcopy(state.ground_sprite),
            item_count=state.item_count,
            walkable=state.walkable,
            ground_id=state.ground_id,
            items=copy.deepcopy(tuple(state.items)),
            flags=state.flags,
            house_id=state.house_id,
            spawn=copy.deepcopy(state.spawn),
            creature=copy.deepcopy(state.creature),
        )

    def to_tile_state(self, coord: TileCoord) -> TileState:
        return TileState(
            coord=coord,
            ground_sprite=copy.deepcopy(self.ground_sprite),
            item_count=self.item_count,
            walkable=self.walkable,
            ground_id=self.ground_id,
            items=copy.deepcopy(tuple(self.items)),
            flags=self.flags,
            house_id=self.house_id,
            spawn=copy.deepcopy(self.spawn),
            creature=copy.deepcopy(self.creature),
        )


@dataclass(frozen=True)
class ClipboardEntry:
    source_coord: TileCoord
    relative_x: int
    relative_y: int
    relative_z: int
    snapshot: TileStateSnapshot

    def target_coord(self, target: TileCoord) -> TileCoord:
        return TileCoord(
            target.x + self.relative_x,
            target.y + self.relative_y,
            target.z + self.relative_z,
        )


@dataclass(frozen=True)
class ClipboardMetadata:
    created_at: float
    origin: TileCoord
    tile_count: int
    bounds: tuple[int, int, int, int, int]


@dataclass(frozen=True)
class ClipboardSnapshot:
    entries: tuple[ClipboardEntry, ...]
    metadata: ClipboardMetadata

    @property
    def tile_count(self) -> int:
        return len(self.entries)

    def target_coords(self, target: TileCoord) -> tuple[TileCoord, ...]:
        return tuple(entry.target_coord(target) for entry in self.entries)

    def tile_states_for_target(self, target: TileCoord) -> tuple[TileState, ...]:
        return tuple(entry.snapshot.to_tile_state(entry.target_coord(target)) for entry in self.entries)


@dataclass
class ClipboardBuffer:
    snapshot: ClipboardSnapshot | None = None

    def store(self, snapshot: ClipboardSnapshot) -> None:
        self.snapshot = snapshot

    def clear(self) -> None:
        self.snapshot = None

    @property
    def has_data(self) -> bool:
        return self.snapshot is not None and self.snapshot.tile_count > 0

    @property
    def tile_count(self) -> int:
        return 0 if self.snapshot is None else self.snapshot.tile_count

    @property
    def bounds(self) -> tuple[int, int, int, int, int] | None:
        return None if self.snapshot is None else self.snapshot.metadata.bounds


@dataclass(frozen=True)
class PastePreview:
    target: TileCoord | None = None
    coords: tuple[TileCoord, ...] = ()
    valid: bool = False
    message: str = ""
    dx: int = 0
    dy: int = 0
    dz: int = 0

    @property
    def tile_count(self) -> int:
        return len(self.coords)


class ClipboardEngine:
    """Owns copy/paste state using immutable tile snapshots."""

    def __init__(self, services: Any) -> None:
        self._services = services
        self.buffer = ClipboardBuffer()
        self.preview = PastePreview()
        self.diagnostics: list[str] = []

    def copy(self) -> CoreOperationResult:
        self.diagnostics.append("copy_started")
        coords = tuple(self._services.editor.selection_controller.get_selection_state().selected_tiles)
        if not coords:
            result = CoreOperationResult(False, "No selection to copy")
            self.diagnostics.append(f"paste_validation: {result.message}")
            return result

        min_x = min(coord.x for coord in coords)
        min_y = min(coord.y for coord in coords)
        min_z = min(coord.z for coord in coords)
        max_x = max(coord.x for coord in coords)
        max_y = max(coord.y for coord in coords)
        origin = TileCoord(min_x, min_y, min_z)
        # UN SOLO chunk bulk por piso: get_tile_state por tile haría miles de
        # lecturas 1x1 y cada una re-escanea áreas indexadas de 256x256 byte
        # a byte -> cuelgue O(n²) del hilo GUI al copiar un rectángulo gigante
        # o todo el piso (mismo patrón que refresh_light_overlay).
        states_by_coord: dict[tuple[int, int, int], TileState] = {}
        get_chunk = getattr(getattr(self._services, "map", None), "get_map_chunk", None)
        if callable(get_chunk):
            by_floor: dict[int, list[TileCoord]] = {}
            for coord in coords:
                by_floor.setdefault(coord.z, []).append(coord)
            for floor, floor_coords in by_floor.items():
                floor_min_x = min(coord.x for coord in floor_coords)
                floor_min_y = min(coord.y for coord in floor_coords)
                floor_max_x = max(coord.x for coord in floor_coords)
                floor_max_y = max(coord.y for coord in floor_coords)
                width = floor_max_x - floor_min_x + 1
                height = floor_max_y - floor_min_y + 1
                try:
                    chunk = get_chunk(floor_min_x, floor_min_y, floor, width, height)
                except Exception:
                    continue
                for state in getattr(chunk, "tiles", ()) or ():
                    state_coord = getattr(state, "coord", None)
                    if state_coord is not None:
                        states_by_coord[(state_coord.x, state_coord.y, state_coord.z)] = state
            self.diagnostics.append(f"clipboard_bulk_chunks: floors={len(by_floor)}")
        entries: list[ClipboardEntry] = []
        for coord in coords:
            state = states_by_coord.get((coord.x, coord.y, coord.z))
            if state is None:
                state = self._services.map.get_tile_state(coord)
            if state is None:
                state = TileState(coord=coord, ground_sprite=None, item_count=0, walkable=True)
            snapshot = TileStateSnapshot.from_tile_state(state)
            entries.append(
                ClipboardEntry(
                    source_coord=coord,
                    relative_x=coord.x - origin.x,
                    relative_y=coord.y - origin.y,
                    relative_z=coord.z - origin.z,
                    snapshot=snapshot,
                )
            )
        clipboard = ClipboardSnapshot(
            entries=tuple(entries),
            metadata=ClipboardMetadata(
                created_at=time(),
                origin=origin,
                tile_count=len(entries),
                bounds=(min_x, min_y, max_x, max_y, min_z),
            ),
        )
        self.buffer.store(clipboard)
        self.diagnostics.append(f"clipboard_created: tiles={clipboard.tile_count}")
        self.diagnostics.append(f"copy_completed: tiles={clipboard.tile_count}")
        return CoreOperationResult(True, "Clipboard copied", clipboard)

    def paste_preview(self, target: TileCoord) -> PastePreview:
        if self.buffer.snapshot is None:
            self.preview = PastePreview(target=target, valid=False, message="Clipboard is empty")
            self.diagnostics.append("paste_preview: empty clipboard")
            return self.preview
        snapshot = self.buffer.snapshot
        coords = snapshot.target_coords(target)
        validation = self.validate_paste(target)
        origin = snapshot.metadata.origin
        self.preview = PastePreview(
            target=target,
            coords=coords,
            valid=validation.ok,
            message=validation.message,
            dx=target.x - origin.x,
            dy=target.y - origin.y,
            dz=target.z - origin.z,
        )
        self.diagnostics.append(
            f"paste_preview: tiles={len(coords)} target={target.x},{target.y},{target.z} valid={validation.ok}"
        )
        return self.preview

    def validate_paste(self, target: TileCoord | None = None) -> CoreOperationResult:
        if self.buffer.snapshot is None:
            result = CoreOperationResult(False, "Clipboard is empty")
            self.diagnostics.append(f"paste_validation: {result.message}")
            return result
        target = target or self.preview.target
        if target is None:
            result = CoreOperationResult(False, "Paste target is not set")
            self.diagnostics.append(f"paste_validation: {result.message}")
            return result
        result = self._services.validate_clipboard_paste(self.buffer.snapshot, target)
        self.diagnostics.append(f"paste_validation: {result.message}")
        return result

    def commit(self, target: TileCoord | None = None) -> CoreOperationResult:
        if self.buffer.snapshot is None:
            return CoreOperationResult(False, "Clipboard is empty")
        target = target or self.preview.target
        if target is None:
            return CoreOperationResult(False, "Paste target is not set")
        validation = self.validate_paste(target)
        if not validation.ok:
            return validation
        started = perf_counter()
        result = self._services.paste_clipboard_snapshot(self.buffer.snapshot, target)
        elapsed_ms = round((perf_counter() - started) * 1000, 3)
        if result.ok:
            count = len(tuple(result.payload or ()))
            self.diagnostics.append(f"paste_committed: tiles={count}")
            self.diagnostics.append(f"tiles_pasted: {count}")
            self.diagnostics.append(f"elapsed_time: {elapsed_ms}")
        return result

    def clear(self) -> None:
        self.buffer.clear()
        self.preview = PastePreview()
        self.diagnostics.append("clipboard_cleared")

    def cancel_paste(self) -> None:
        self.preview = PastePreview()
        self.diagnostics.append("paste_cancelled")

    def has_data(self) -> bool:
        return self.buffer.has_data

    def tile_count(self) -> int:
        return self.buffer.tile_count

    def bounds(self) -> tuple[int, int, int, int, int] | None:
        return self.buffer.bounds

    def offset(self) -> tuple[int, int, int]:
        return (self.preview.dx, self.preview.dy, self.preview.dz)
