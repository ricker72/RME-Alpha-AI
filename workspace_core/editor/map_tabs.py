"""Map tabs + palette window — parity con editor_tabs/map_tab/map_window/palette_window.

Etapa 5: modelo honesto de pestanas de mapa y paginas de paleta sobre
el MapDocument existente, sin duplicar el editor C++.
"""
from __future__ import annotations

from dataclasses import dataclass, field

UPSTREAM_SOURCES = (
    "source/editor_tabs.cpp/h, source/map_tab.cpp/h, source/map_window.cpp/h, "
    "source/palette_window.cpp/h, source/palette_*.cpp/h, source/editor.cpp/h"
)


@dataclass
class MapTabEntry:
    name: str
    path: str | None = None
    dirty: bool = False


class MapTabManager:
    def __init__(self) -> None:
        self._tabs: list[MapTabEntry] = []
        self._current = -1

    def open_tab(self, name: str, path: str | None = None) -> MapTabEntry:
        entry = MapTabEntry(name=name, path=path)
        self._tabs.append(entry)
        self._current = len(self._tabs) - 1
        return entry

    def close_tab(self, index: int) -> bool:
        if 0 <= index < len(self._tabs):
            del self._tabs[index]
            self._current = min(self._current, len(self._tabs) - 1)
            return True
        return False

    def mark_dirty(self, index: int, dirty: bool = True) -> bool:
        if 0 <= index < len(self._tabs):
            self._tabs[index].dirty = bool(dirty)
            return True
        return False

    def count(self) -> int:
        return len(self._tabs)

    def current(self) -> MapTabEntry | None:
        if 0 <= self._current < len(self._tabs):
            return self._tabs[self._current]
        return None


PALETTE_PAGES = (
    "terrain", "doodad", "items", "creatures", "npc",
    "spawns", "houses", "waypoints", "zones", "raw",
)


class PaletteWindowModel:
    """Paginas de paleta (palette_window + palette_*)."""

    def __init__(self, current: str = "terrain") -> None:
        if current not in PALETTE_PAGES:
            raise ValueError(f"page must be one of {PALETTE_PAGES}")
        self._current = current

    def pages(self) -> tuple[str, ...]:
        return PALETTE_PAGES

    def current(self) -> str:
        return self._current

    def select(self, page: str) -> str:
        if page not in PALETTE_PAGES:
            raise ValueError(f"page must be one of {PALETTE_PAGES}")
        self._current = page
        return self._current
