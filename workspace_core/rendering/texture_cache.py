from __future__ import annotations

import lzma
import threading
import time
from pathlib import Path
from typing import Any


class TextureCache:
    def __init__(self, max_sheets: int = 64) -> None:
        self.max_sheets = max_sheets
        self._cache: dict[str, bytes] = {}
        self._lock = threading.RLock()
        self.hits = 0
        self.misses = 0
        self.decode_time_ms = 0.0
        self._diagnostics: list[str] = []

    def get_sheet_bytes(self, path: str | Path) -> bytes | None:
        key = str(Path(path))
        with self._lock:
            if key in self._cache:
                self.hits += 1
                return self._cache[key]
            self.misses += 1
        started = time.perf_counter()
        try:
            raw = Path(path).read_bytes()
            decoded = self._decode_lzma_sheet(raw) if str(path).endswith(".lzma") else raw
        except Exception as exc:  # noqa: BLE001
            self._diagnostics.append(f"decode failure: {path}: {exc}")
            return None
        elapsed = (time.perf_counter() - started) * 1000
        with self._lock:
            self.decode_time_ms += elapsed
            if len(self._cache) >= self.max_sheets:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = decoded
        return decoded

    def store(self, path: str | Path, data: bytes) -> None:
        """Insert already-decoded bytes (async worker results)."""
        key = str(Path(path))
        with self._lock:
            if len(self._cache) >= self.max_sheets:
                self._cache.pop(next(iter(self._cache)))
            self._cache[key] = data

    def stats(self) -> dict[str, Any]:
        total = self.hits + self.misses
        return {
            "decoded_sheets": len(self._cache),
            "hits": self.hits,
            "misses": self.misses,
            "hit_ratio": round(self.hits / total, 3) if total else 0.0,
            "decode_time_ms": round(self.decode_time_ms, 3),
        }

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics)

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self.hits = 0
            self.misses = 0
            self.decode_time_ms = 0.0
            self._diagnostics.clear()

    @staticmethod
    def _decode_lzma_sheet(raw: bytes) -> bytes:
        try:
            decoded = lzma.decompress(raw)
            if decoded:
                return decoded
        except lzma.LZMAError:
            pass

        # Tibia CDN sprite sheets carry a 32-byte envelope before a 13-byte
        # LZMA1 header: props, dict size, uncompressed size, then raw payload.
        if len(raw) > 45 and raw[32] == 0x5D:
            dict_size = int.from_bytes(raw[33:37], "little") or (1 << 25)
            filters = [{"id": lzma.FILTER_LZMA1, "dict_size": dict_size, "lc": 3, "lp": 0, "pb": 2}]
            return lzma.decompress(raw[45:], format=lzma.FORMAT_RAW, filters=filters)
        return lzma.decompress(raw)
