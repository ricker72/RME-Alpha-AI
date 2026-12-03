from __future__ import annotations

import threading
from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal, Slot
from PySide6.QtGui import QImage


class _SheetDecodeWorker(QObject):
    """File I/O + LZMA + image decode. Lives on the worker thread.

    Only thread-safe operations here: pathlib reads, lzma (via
    TextureCache._decode_lzma_sheet) and QImage. QPixmap must never be
    touched on this thread; the GUI side converts QImage -> QPixmap.
    """

    decoded = Signal(str, bytes, QImage)
    failed = Signal(str, str)

    @Slot(str, str, int)
    def decode(self, key: str, path: str, generation: int) -> None:
        try:
            raw = Path(path).read_bytes()
            if path.endswith(".lzma"):
                from workspace_core.rendering.texture_cache import TextureCache

                raw = TextureCache._decode_lzma_sheet(raw)
            image = QImage()
            if image.loadFromData(raw):
                self.decoded.emit(key, raw, image)
            else:
                self.failed.emit(key, "undecodable image bytes")
        except (OSError, ValueError) as exc:
            self.failed.emit(key, str(exc))


class AsyncSheetLoader(QObject):
    """Single background thread that decodes sprite sheets to QImages.

    RME parity: async sprite loading (Redux renderer) keeps sheet decode off
    the GUI thread. Results are delivered on the GUI thread via Qt queued
    signals; the subscriber converts QImage -> QPixmap and fills its caches.
    Requests are deduplicated while in flight.
    """

    sheet_ready = Signal(str, bytes, QImage, int)
    sheet_failed = Signal(str, str, int)
    _dispatch = Signal(str, str, int)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._thread = QThread(self)
        self._worker = _SheetDecodeWorker()
        self._worker.moveToThread(self._thread)
        self._thread.finished.connect(self._worker.deleteLater)
        # Cross-thread signal: the slot always runs on the worker thread
        # (a direct method call would run in the caller's thread instead).
        self._dispatch.connect(self._worker.decode)
        self._worker.decoded.connect(self._forward_ready)
        self._worker.failed.connect(self._forward_failed)
        self._pending: dict[str, int] = {}
        self._lock = threading.RLock()
        self._thread.start()

    def request(self, key: str, path: str, generation: int) -> bool:
        """Queue one sheet decode unless already in flight. Returns queued."""
        with self._lock:
            if key in self._pending:
                return False
            self._pending[key] = generation
        self._dispatch.emit(key, path, generation)
        return True

    def _forward_ready(self, key: str, raw: bytes, image: QImage) -> None:
        with self._lock:
            generation = self._pending.pop(key, None)
        if generation is None:
            return
        self.sheet_ready.emit(key, raw, image, generation)

    def _forward_failed(self, key: str, message: str) -> None:
        with self._lock:
            generation = self._pending.pop(key, None)
        if generation is None:
            return
        self.sheet_failed.emit(key, message, generation)

    def pending_count(self) -> int:
        with self._lock:
            return len(self._pending)

    def shutdown(self) -> None:
        """Stop the worker thread and fail loudly if it does not terminate."""
        with self._lock:
            self._pending.clear()
        if not self._thread.isRunning():
            return
        self._thread.quit()
        if not self._thread.wait(5000):
            raise RuntimeError(
                "AsyncSheetLoader worker thread did not stop within 5000 ms."
            )
        if self._thread.isRunning():
            raise RuntimeError(
                "AsyncSheetLoader worker thread is still running after shutdown."
            )
