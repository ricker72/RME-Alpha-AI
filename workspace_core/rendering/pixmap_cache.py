from __future__ import annotations

from dataclasses import dataclass
from collections import OrderedDict
from typing import Any

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPixmap


@dataclass(frozen=True, slots=True)
class CachedPixmap:
    pixmap: QPixmap
    offset_x: int
    offset_y: int
    tile_rect: QRectF
    # Bounds de la criatura en coords de canvas (para anclar etiquetas sobre
    # su cabeza real, no sobre el centro del tile). None si no hay criatura.
    creature_rect: QRectF | None = None


class PixmapCache:
    def __init__(self, max_entries: int = 4096) -> None:
        self.max_entries = max_entries
        # Rendering is read-mostly and animated frames are inserted alongside
        # static tiles.  FIFO evicted hot static entries during animation,
        # forcing expensive sprite decode/composition on the next viewport
        # pass.  LRU keeps the working set that is actually visible.
        self._cache: OrderedDict[tuple[Any, ...], CachedPixmap] = OrderedDict()
        self.evictions = 0
        self.hits = 0
        self.misses = 0

    def get(self, key: tuple[Any, ...]) -> CachedPixmap | None:
        entry = self._cache.get(key)
        if entry is None:
            self.misses += 1
        else:
            self.hits += 1
            self._cache.move_to_end(key)
        return entry

    def set(self, key: tuple[Any, ...], entry: CachedPixmap) -> None:
        if key in self._cache:
            self._cache.move_to_end(key)
        elif len(self._cache) >= self.max_entries:
            self._cache.popitem(last=False)
            self.evictions += 1
        self._cache[key] = entry

    def invalidate(self, key: tuple[int, int, int]) -> None:
        for cached_key in tuple(self._cache):
            if cached_key[:3] == key:
                self._cache.pop(cached_key, None)

    def clear(self) -> None:
        self._cache.clear()
        self.hits = 0
        self.misses = 0
        self.evictions = 0

    def stats(self) -> dict[str, float | int]:
        total = self.hits + self.misses
        return {
            "pixmaps_cached": len(self._cache),
            "pixmap_hits": self.hits,
            "pixmap_misses": self.misses,
            "pixmap_hit_ratio": round(self.hits / total, 3) if total else 0.0,
            "pixmap_evictions": self.evictions,
        }
