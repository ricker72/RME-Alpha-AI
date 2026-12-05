"""RME-style transactional selection owned by the engine."""

from __future__ import annotations

from enum import IntFlag
from typing import Iterable

from core.editor.action_queue import ActionIdentifier, ActionQueue, BatchAction


TileKey = tuple[int, int, int]


def rect_tiles(x1: int, y1: int, x2: int, y2: int, z: int) -> list[TileKey]:
    """Row-major rectangle tiles (workspace SelectionController parity)."""
    min_x, max_x = sorted((int(x1), int(x2)))
    min_y, max_y = sorted((int(y1), int(y2)))
    floor = int(z)
    return [
        (x, y, floor) for y in range(min_y, max_y + 1) for x in range(min_x, max_x + 1)
    ]


def point_in_polygon(x: float, y: float, vertices: list[TileKey]) -> bool:
    """Ray-casting containment (same rule as the desktop selector)."""
    inside = False
    j = len(vertices) - 1
    for i, current in enumerate(vertices):
        previous = vertices[j]
        if (current[1] > y) != (previous[1] > y) and x < (
            previous[0] - current[0]
        ) * (y - current[1]) / (previous[1] - current[1]) + current[0]:
            inside = not inside
        j = i
    return inside


def polygon_tiles(vertices: Iterable[TileKey], z: int) -> list[TileKey]:
    """Tiles whose centers lie inside a single-floor polygon."""
    points = [(int(x), int(y), int(z)) for x, y, _floor in vertices]
    if len(points) < 3:
        return []
    min_x = min(point[0] for point in points)
    max_x = max(point[0] for point in points)
    min_y = min(point[1] for point in points)
    max_y = max(point[1] for point in points)
    return [
        (x, y, int(z))
        for y in range(min_y, max_y + 1)
        for x in range(min_x, max_x + 1)
        if point_in_polygon(x + 0.5, y + 0.5, points)
    ]


class SelectionSessionMode(IntFlag):
    EXTERNAL = 0
    INTERNAL = 1
    SUBTHREAD = 2


class RMESelectionManager:
    def __init__(self, actions: ActionQueue) -> None:
        self.actions = actions
        self._positions: set[TileKey] = set()
        self._session_before: set[TileKey] | None = None
        self._session_working: set[TileKey] | None = None
        self._session_mode = SelectionSessionMode.EXTERNAL
        self.busy = False
        self.history: list[set[TileKey]] = []

    @property
    def positions(self) -> set[TileKey]:
        return self._positions

    def set_positions(
        self,
        positions: Iterable[TileKey],
        *,
        mode: SelectionSessionMode = SelectionSessionMode.EXTERNAL,
        label: str = "Select tiles",
    ) -> BatchAction | None:
        target = {tuple(int(value) for value in position) for position in positions}
        if target == self._positions:
            return None
        if mode & SelectionSessionMode.INTERNAL:
            self._replace_internal(target)
            return None
        action = self._selection_action(set(self._positions), target, label)
        self.actions.commit(action)
        return action

    def start(self, mode: SelectionSessionMode = SelectionSessionMode.EXTERNAL) -> None:
        if self.busy:
            raise RuntimeError("selection session already active")
        self.busy = True
        self._session_mode = mode
        self._session_before = set(self._positions)
        self._session_working = set(self._positions)

    def add(self, positions: Iterable[TileKey]) -> None:
        self._require_session()
        assert self._session_working is not None
        self._session_working.update(tuple(int(value) for value in position) for position in positions)

    def remove(self, positions: Iterable[TileKey]) -> None:
        self._require_session()
        assert self._session_working is not None
        self._session_working.difference_update(
            tuple(int(value) for value in position) for position in positions
        )

    def clear(self) -> None:
        if self.busy:
            assert self._session_working is not None
            self._session_working.clear()
        else:
            self.set_positions(set(), label="Unselect tiles")

    def select_rect(
        self, x1: int, y1: int, x2: int, y2: int, z: int, label: str = "Select tiles"
    ) -> BatchAction | None:
        """Replace the selection with a rectangle (drag parity)."""
        return self.set_positions(rect_tiles(x1, y1, x2, y2, z), label=label)

    def extend_rect(
        self, x1: int, y1: int, x2: int, y2: int, z: int, label: str = "Extend selection"
    ) -> BatchAction | None:
        """Shift-style union of a rectangle into the selection."""
        return self.set_positions(
            set(self._positions) | set(rect_tiles(x1, y1, x2, y2, z)), label=label
        )

    def subtract_rect(
        self, x1: int, y1: int, x2: int, y2: int, z: int, label: str = "Subtract selection"
    ) -> BatchAction | None:
        """Ctrl-style removal of a rectangle from the selection."""
        return self.set_positions(
            set(self._positions) - set(rect_tiles(x1, y1, x2, y2, z)), label=label
        )

    def select_polygon(
        self, vertices: Iterable[TileKey], z: int, label: str = "Select polygon"
    ) -> BatchAction | None:
        """Replace the selection with polygon-contained tiles."""
        return self.set_positions(polygon_tiles(vertices, z), label=label)

    def commit(self, label: str = "Select tiles") -> BatchAction | None:
        self._require_session()
        assert self._session_before is not None and self._session_working is not None
        before = set(self._session_before)
        after = set(self._session_working)
        if before == after:
            return None
        if self._session_mode & SelectionSessionMode.INTERNAL:
            self._replace_internal(after)
            action = None
        else:
            action = self._selection_action(before, after, label)
            if not (self._session_mode & SelectionSessionMode.SUBTHREAD):
                self.actions.commit(action)
        self._session_before = set(after)
        return action

    def finish(self, label: str = "Select tiles") -> BatchAction | None:
        action = self.commit(label)
        self.busy = False
        self._session_before = None
        self._session_working = None
        self._session_mode = SelectionSessionMode.EXTERNAL
        return action

    def audit(self) -> dict[str, object]:
        return {
            "rme_selection_ready": True,
            "selected_tile_count": len(self._positions),
            "busy": self.busy,
            "owner": "core.editor",
        }

    def _selection_action(self, before: set[TileKey], after: set[TileKey], label: str) -> BatchAction:
        before_snapshot = frozenset(before)
        after_snapshot = frozenset(after)
        identifier = (
            ActionIdentifier.SELECT
            if len(after_snapshot) >= len(before_snapshot)
            else ActionIdentifier.UNSELECT
        )
        return BatchAction(
            label=label,
            identifier=identifier,
            metadata={
                "selection_before": sorted(before_snapshot),
                "selection_after": sorted(after_snapshot),
                "selection_external": True,
            },
            redo_callback=lambda: self._replace_internal(set(after_snapshot)),
            undo_callback=lambda: self._replace_internal(set(before_snapshot)),
        )

    def _replace_internal(self, positions: set[TileKey]) -> None:
        self.history.append(set(self._positions))
        self._positions.clear()
        self._positions.update(positions)

    def _require_session(self) -> None:
        if not self.busy:
            raise RuntimeError("selection operation requires an active session")


__all__ = [
    "RMESelectionManager",
    "SelectionSessionMode",
    "polygon_tiles",
    "point_in_polygon",
    "rect_tiles",
]
