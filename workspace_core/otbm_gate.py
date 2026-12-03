"""Strict pre-core gate for .otbm files (magic + kind + size).

Why this exists: the certified importer already rejects garbage by magic
(``OTBMImporter.import_file`` pre-reads 6 bytes, ``OTBMNodeReader`` validates
the identifier and fails closed on truncation/escapes). But without a gate
*before* the core, a multi-GB file carrying a valid 6-byte magic would be
mmapped and fully indexed (memory/CPU exhaustion), a FIFO path would block
the open call, and every attempt litters ``.rme-index.json`` sidecars next
to the source (storage saturation).

This gate runs first, with pure stdlib and no core imports (the adapter is
the only module allowed to import certified Core packages):

- rejects missing paths, directories, and non-regular files (FIFOs, sockets,
  devices: ``is_file()`` is False for all of them, so they are refused
  before any byte is read and nothing ever blocks);
- rejects files over ``MAX_OTBM_BYTES`` (stat only, no content read);
- validates the 6-byte magic: identifier ``00000000`` or ``OTBM`` followed
  by node-start ``0xFE`` — the same predicate as
  ``OTBMImporter._is_rme_delimited_otbm`` in
  ``core/otbm/otbm_importer.py`` (canonical constants live in
  ``core/otbm/compatibility/otbm_constants.py``:
  ``OTBM_ACCEPTED_IDENTIFIERS = (OTBM_IDENTIFIER, OTBM_NAMED_IDENTIFIER)``).

The file *extension* is deliberately ignored here: a renamed ``.exe`` fails
the magic check, while a valid map with an odd name still opens. Extension
filters belong to file dialogs, not to security.

``MAX_OTBM_BYTES`` (512 MiB) is policy, not protocol: legitimate RME maps
are tens of MB; beyond this, mmap + full index risks exhausting the desktop.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from pathlib import Path
import threading
import time

# Canonical wire constants, verbatim from
# core/otbm/compatibility/otbm_constants.py (OTBM_IDENTIFIER,
# OTBM_NAMED_IDENTIFIER) and source/filehandle.h (NODE_START 0xFE).
_OTBM_IDENTIFIER = b"\x00\x00\x00\x00"
_OTBM_NAMED_IDENTIFIER = b"OTBM"
_ACCEPTED_IDENTIFIERS = (_OTBM_IDENTIFIER, _OTBM_NAMED_IDENTIFIER)
_NODE_START = 0xFE
_MAGIC_LENGTH = 6

# Policy cap: refuse before mmap/index, not during.
MAX_OTBM_BYTES = 512 * 1024 * 1024

# Anti-abuse policy: opening maps is the most expensive operation in the app
# (full index + sidecar writes). A burst of opens — accidental script loop,
# malicious batch, or UI hammering — must degrade to a clear error instead
# of saturating CPU, memory and disk. Generous on purpose: normal editing
# (including tests) never opens dozens of maps per minute.
MAX_OPENS_PER_WINDOW = 30
OPEN_WINDOW_SECONDS = 60.0


@dataclass(frozen=True)
class OtbmGateResult:
    ok: bool
    message: str = ""
    blocker: str | None = None
    details: dict[str, object] | None = None


class OpenRateLimiter:
    """Sliding-window cap on map opens (anti-hammering, per engine).

    Counts *attempts* (including gate-rejected garbage: hammering with junk
    is exactly the abuse pattern). Monotonic clock, so wall-clock jumps can
    neither bypass nor wedge it. Thread-safe for future background opens.
    """

    def __init__(
        self, max_opens: int = MAX_OPENS_PER_WINDOW, window_s: float = OPEN_WINDOW_SECONDS
    ) -> None:
        self._max_opens = max(1, int(max_opens))
        try:
            window = float(window_s)
        except (TypeError, ValueError):
            window = OPEN_WINDOW_SECONDS
        self._window_s = window if window > 0 else OPEN_WINDOW_SECONDS
        self._attempts: deque[float] = deque()
        self._lock = threading.Lock()

    def check(self) -> OtbmGateResult:
        now = time.monotonic()
        with self._lock:
            while self._attempts and now - self._attempts[0] >= self._window_s:
                self._attempts.popleft()
            if len(self._attempts) >= self._max_opens:
                return OtbmGateResult(
                    False,
                    f"Too many map opens ({self._max_opens} per "
                    f"{self._window_s:.0f}s): wait a moment and retry.",
                    blocker="CORE-OTBM-RATELIMIT",
                )
            self._attempts.append(now)
        return OtbmGateResult(True, "Open rate within budget.")


def prevalidate_otbm(
    path: str | Path, *, max_bytes: int = MAX_OTBM_BYTES
) -> OtbmGateResult:
    """Fail-closed pre-checks run before the certified importer is touched."""
    try:
        candidate = Path(path).expanduser()
    except (TypeError, ValueError) as exc:
        return OtbmGateResult(False, f"Invalid path: {exc}", blocker="CORE-OTBM-GATE")
    if not candidate.exists():
        return OtbmGateResult(
            False, "File not found.", blocker="CORE-OTBM-GATE"
        )
    # is_file() follows symlinks and is False for directories, FIFOs,
    # sockets and devices: refused before any read, so a FIFO can never
    # block the open call and a directory can never be mmapped.
    if not candidate.is_file():
        return OtbmGateResult(
            False,
            "Not a regular file: refused before reading.",
            blocker="CORE-OTBM-GATE",
        )
    try:
        size = candidate.stat().st_size
    except OSError as exc:
        return OtbmGateResult(
            False, f"Unreadable file metadata: {exc}", blocker="CORE-OTBM-GATE"
        )
    if size < _MAGIC_LENGTH:
        return OtbmGateResult(
            False,
            f"File too small to be an OTBM ({size} bytes).",
            blocker="CORE-OTBM-GATE",
            details={"size": size},
        )
    if size > max_bytes:
        return OtbmGateResult(
            False,
            f"File too large ({size} bytes > {max_bytes} cap): refused "
            "before mapping to protect memory.",
            blocker="CORE-OTBM-GATE",
            details={"size": size, "cap": max_bytes},
        )
    try:
        with candidate.open("rb") as handle:
            magic = handle.read(_MAGIC_LENGTH)
    except OSError as exc:
        return OtbmGateResult(
            False, f"Unreadable file: {exc}", blocker="CORE-OTBM-GATE"
        )
    if len(magic) < _MAGIC_LENGTH or bytes(magic[0:4]) not in _ACCEPTED_IDENTIFIERS:
        return OtbmGateResult(
            False,
            "Invalid OTBM magic: not an OpenTibia map file "
            "(extension ignored, content rules).",
            blocker="CORE-OTBM-GATE",
        )
    if magic[4] != _NODE_START:
        return OtbmGateResult(
            False,
            "Invalid OTBM header: missing node-start marker.",
            blocker="CORE-OTBM-GATE",
        )
    return OtbmGateResult(True, "OTBM pre-validation passed.")
