"""Background OTBM chunk extraction (pan fluidity).

Panning froze the GUI for seconds because every new 64x64 chunk was
extracted synchronously (Python node parsing, ~25us/node x ~200k nodes)
inside the 16ms pan tick. This worker owns a PRIVATE OTBMNodeReader over
its own read-only mmap — concurrent reads are thread-safe and it touches
no shared state. Jobs carry path + prefiltered areas + rect + limits;
results come back as plain tile dicts via queued Qt signals and are
adopted on the GUI thread by CertifiedCoreAdapter.adopt_raw_tiles (same
wrap code as the synchronous path, hence pixel-identical tiles).
"""
from __future__ import annotations

import collections
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot


class ChunkExtractor(QObject):
    """Single-threaded background extractor (one job at a time).

    The OTBM reader is opened per job (read-only mmap, closed on
    completion) so no file stays locked and no per-map state lingers.
    The thread itself is stopped via shutdown(), wired to
    QApplication.aboutToQuit by the owner.
    """

    chunk_ready = Signal(tuple, list)
    chunk_failed = Signal(tuple, str)
    _kick = Signal()

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._queue: collections.deque = collections.deque()
        self._queued_keys: set[tuple] = set()
        self._stopping = False
        self._thread = QThread()
        self.moveToThread(self._thread)
        self._kick.connect(self._drain, type=Qt.QueuedConnection)
        self._thread.start()

    # -- GUI thread ------------------------------------------------------
    def submit(self, key: tuple, job: dict[str, Any], priority: bool = False) -> bool:
        """Queue one extraction; False when already queued/invalid.

        job: {path, areas, x, y, z, width, height, max_tiles}.
        """
        if not isinstance(job, dict) or not job.get("path"):
            return False
        if key in self._queued_keys:
            return False
        self._queued_keys.add(key)
        entry = (tuple(key), dict(job))
        if priority:
            self._queue.appendleft(entry)
        else:
            self._queue.append(entry)
        self._kick.emit()
        return True

    def drop(self, keys: set[tuple]) -> None:
        """Forget stale jobs (e.g. after a floor change)."""
        if not keys:
            return
        kept: collections.deque = collections.deque()
        for key, job in self._queue:
            if key in keys:
                self._queued_keys.discard(key)
            else:
                kept.append((key, job))
        self._queue = kept

    def pending_count(self) -> int:
        return len(self._queue)

    def shutdown(self) -> None:
        self._stopping = True
        self._queue.clear()
        self._queued_keys.clear()
        try:
            self._close_reader()
        except Exception:
            pass
        try:
            self._thread.quit()
            self._thread.wait(3000)
        except Exception:
            pass

    # -- worker thread ----------------------------------------------------
    @Slot()
    def _drain(self) -> None:
        from core.otbm.otbm_importer import OTBMNodeReader

        while self._queue and not self._stopping:
            key, job = self._queue.popleft()
            self._queued_keys.discard(key)
            try:
                with OTBMNodeReader(str(job["path"])) as reader:
                    chunk = reader.extract_chunk_indexed(
                        int(job["x"]), int(job["y"]), int(job["z"]),
                        int(job["width"]), int(job["height"]),
                        list(job.get("areas", ()) or ()),
                        max_tiles=int(job.get("max_tiles", 4096)),
                    )
                tiles = list(chunk.get("tiles", []) or ())
            except Exception as exc:
                self.chunk_failed.emit(tuple(key), f"{type(exc).__name__}: {exc}")
                continue
            self.chunk_ready.emit(tuple(key), tiles)
