from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Slot
from PySide6.QtGui import QImage, QPixmap

from .async_sheet_loader import AsyncSheetLoader
from .sprite_sheet_resolver import SpriteSheetRef
from .texture_cache import TextureCache


class SpriteDecoder(QObject):
    def __init__(
        self,
        texture_cache: TextureCache,
        tile_size: int = 32,
        max_sheets: int = 64,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self.texture_cache = texture_cache
        self.tile_size = tile_size
        self.max_sheets = max_sheets
        self._loader: AsyncSheetLoader | None = None
        self._generation = 0
        # Decoded atlas sheets keyed by file path. RME uploads each sheet to
        # the GPU once (getOrUploadGLTexture) and blits UV rects; decoding the
        # full BMP per sprite (the previous behavior) made first paint of a
        # sheet cost N full decodes and stalled the GUI thread.
        self._sheets: OrderedDict[str, QPixmap] = OrderedDict()
        self.sheet_evictions = 0
        self.sheet_hits = 0
        self.sheet_misses = 0
        self._diagnostics: list[str] = []

    def decode(self, sheet: SpriteSheetRef) -> QPixmap | None:
        atlas = self._atlas(sheet)
        if atlas is None:
            return None
        sprite_width, sprite_height = self.sprite_dimensions(sheet.sprite_type)
        index = sheet.sprite_id - sheet.first_sprite_id
        columns = max(1, atlas.width() // sprite_width)
        sx = (index % columns) * sprite_width
        sy = (index // columns) * sprite_height
        if sx + sprite_width > atlas.width() or sy + sprite_height > atlas.height():
            self._diagnostics.append(f"missing atlas position for sprite {sheet.sprite_id}")
            return None
        return atlas.copy(sx, sy, sprite_width, sprite_height)

    def _atlas(self, sheet: SpriteSheetRef) -> QPixmap | None:
        key = str(Path(sheet.asset_root) / sheet.file)
        cached = self._sheets.get(key)
        if cached is not None and not cached.isNull():
            self.sheet_hits += 1
            self._sheets.move_to_end(key)
            return cached
        self.sheet_misses += 1
        data = self.texture_cache.get_sheet_bytes(key)
        if data is None:
            self._diagnostics.append(f"missing sprite sheet bytes: {key}")
            return None
        pixmap = QPixmap()
        if not pixmap.loadFromData(data):
            self._diagnostics.append(f"corrupt bmp/lzma sheet: {key}")
            return None
        if key in self._sheets:
            self._sheets.move_to_end(key)
        elif len(self._sheets) >= self.max_sheets:
            self._sheets.popitem(last=False)
            self.sheet_evictions += 1
        self._sheets[key] = pixmap
        return pixmap

    @staticmethod
    def sprite_dimensions(sprite_type: int) -> tuple[int, int]:
        # Canary SpriteLayout: 0=1x1, 1=1x2, 2=2x1, 3=2x2.
        return {
            0: (32, 32),
            1: (32, 64),
            2: (64, 32),
            3: (64, 64),
        }.get(int(sprite_type), (32, 32))

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics) + self.texture_cache.diagnostics()

    def prefetch(self, sheets: list[SpriteSheetRef]) -> int:
        """Queue missing sheets on the background decoder. Non-blocking.

        Returns the queued count. Results land in the texture/atlas caches on
        the GUI thread; the animation timer re-renders registered tiles, so no
        callback is needed. Sheets already cached are skipped.
        """
        if self._loader is None:
            self._loader = AsyncSheetLoader(self)
            self._loader.sheet_ready.connect(self._store_async_sheet)
            self._loader.sheet_failed.connect(self._note_async_failure)
        queued = 0
        for sheet in sheets:
            key = str(Path(sheet.asset_root) / sheet.file)
            if key in self._sheets:
                continue
            if self._loader.request(key, key, self._generation):
                queued += 1
        return queued

    @Slot(str, bytes, QImage, int)
    def _store_async_sheet(self, key: str, raw: bytes, image: QImage, generation: int) -> None:
        # Runs on the GUI thread: the only place QPixmap may be created.
        if generation != self._generation or image.isNull():
            return
        self.texture_cache.store(key, raw)
        pixmap = QPixmap.fromImage(image)
        if pixmap.isNull():
            return
        if len(self._sheets) >= self.max_sheets:
            self._sheets.pop(next(iter(self._sheets)))
        self._sheets[key] = pixmap

    @Slot(str, str, int)
    def _note_async_failure(self, key: str, message: str, generation: int) -> None:
        if generation != self._generation:
            return
        self._diagnostics.append(f"async sheet failed: {key}: {message}")

    def pending_async(self) -> int:
        return self._loader.pending_count() if self._loader is not None else 0

    def clear(self) -> None:
        self._generation += 1
        if self._loader is not None:
            self._loader.shutdown()
            self._loader = None
        self._sheets.clear()
        self.sheet_hits = 0
        self.sheet_misses = 0
        self.sheet_evictions = 0

    def stats(self) -> dict[str, Any]:
        total = self.sheet_hits + self.sheet_misses
        stats = self.texture_cache.stats()
        stats.update(
            {
                "atlas_sheets": len(self._sheets),
                "atlas_hits": self.sheet_hits,
                "atlas_misses": self.sheet_misses,
                "atlas_hit_ratio": round(self.sheet_hits / total, 3) if total else 0.0,
                "atlas_evictions": self.sheet_evictions,
            }
        )
        return stats
