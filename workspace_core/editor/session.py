from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from workspace_core.interfaces import BrushData, TileCoord
from workspace_core.editor.map_document import MapDocument


@dataclass
class EditorSession:
    """Current editor session state, similar to RME Editor-owned state."""

    current_project: str | None = None
    current_map: MapDocument | None = None
    viewport_state: dict[str, Any] = field(default_factory=dict)
    selection: tuple[TileCoord, ...] = ()
    brush_state: BrushData = field(default_factory=BrushData)
    history_state: dict[str, Any] = field(default_factory=lambda: {"undo_depth": 0, "redo_depth": 0})
    diagnostics: list[str] = field(default_factory=list)

    @property
    def dirty(self) -> bool:
        return bool(self.current_map and self.current_map.modified)

    def set_map(self, document: MapDocument | None) -> None:
        self.current_map = document
        self.selection = ()
        self.viewport_state.clear()
        self.history_state = {"undo_depth": 0, "redo_depth": 0}

    def set_selection(self, coords: tuple[TileCoord, ...]) -> None:
        self.selection = coords

    def set_brush(self, brush: BrushData) -> None:
        self.brush_state = brush
