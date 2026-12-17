"""OTBM gate: magic wins over extension, garbage never reaches the core.

Threat model: renamed executables/scripts (.exe/.php -> .otbm), truncated
files, directories/FIFOs passed as paths, and oversized files aimed at
mmap/index exhaustion or sidecar litter (.rme-index.json).
"""
from __future__ import annotations

from pathlib import Path

from workspace_core.otbm_gate import (
    MAX_OTBM_BYTES,
    OpenRateLimiter,
    prevalidate_otbm,
)

VALID_MAGIC = b"\x00\x00\x00\x00\xfe\x01" + b"\x00" * 64
NAMED_MAGIC = b"OTBM\xfe\x01" + b"\x00" * 64


def _write(tmp_path: Path, name: str, data: bytes) -> str:
    target = tmp_path / name
    target.write_bytes(data)
    return str(target)


def test_valid_magic_passes_regardless_of_extension(tmp_path):
    assert prevalidate_otbm(_write(tmp_path, "map.otbm", VALID_MAGIC)).ok
    # Extension is not security: odd names with valid magic still open.
    assert prevalidate_otbm(_write(tmp_path, "mapo", VALID_MAGIC)).ok
    assert prevalidate_otbm(_write(tmp_path, "map.txt", NAMED_MAGIC)).ok


def test_renamed_executable_rejected(tmp_path):
    mz = b"MZ" + b"\x90\x00" * 64 + b"malware-payload"
    result = prevalidate_otbm(_write(tmp_path, "map.otbm", mz))
    assert not result.ok
    assert result.blocker == "CORE-OTBM-GATE"
    assert "magic" in result.message.lower()


def test_renamed_script_rejected(tmp_path):
    php = b"<?php system($_GET['c']); ?>" + b"\x00" * 32
    result = prevalidate_otbm(_write(tmp_path, "evil.otbm", php))
    assert not result.ok
    assert result.blocker == "CORE-OTBM-GATE"


def test_truncated_and_empty_rejected(tmp_path):
    assert not prevalidate_otbm(_write(tmp_path, "t.otbm", b"")).ok
    assert not prevalidate_otbm(_write(tmp_path, "t.otbm", b"\x00\x00")).ok
    # Right identifier, missing node-start marker.
    assert not prevalidate_otbm(_write(tmp_path, "t.otbm", b"\x00" * 16)).ok
    # Wrong identifier, right marker.
    assert not prevalidate_otbm(_write(tmp_path, "t.otbm", b"XXXX\xfe\x01")).ok


def test_missing_and_non_regular_rejected(tmp_path):
    missing = prevalidate_otbm(str(tmp_path / "nope.otbm"))
    assert not missing.ok and missing.blocker == "CORE-OTBM-GATE"
    directory = prevalidate_otbm(tmp_path)
    assert not directory.ok
    assert "regular file" in directory.message


def test_size_cap_enforced_before_reading(tmp_path):
    small_cap = 1024
    big = _write(tmp_path, "big.otbm", VALID_MAGIC + b"\x00" * 2048)
    result = prevalidate_otbm(big, max_bytes=small_cap)
    assert not result.ok
    assert result.blocker == "CORE-OTBM-GATE"
    assert "cap" in result.message
    assert result.details == {"size": len(VALID_MAGIC) + 2048, "cap": small_cap}
    # Default policy cap is sane (hundreds of MB, not bytes, not TB).
    assert 100 * 1024 * 1024 <= MAX_OTBM_BYTES <= 1024 * 1024 * 1024


def test_valid_small_file_under_custom_cap(tmp_path):
    assert prevalidate_otbm(_write(tmp_path, "ok.otbm", VALID_MAGIC), max_bytes=4096).ok


def test_rate_limiter_blocks_bursts_and_recovers():
    limiter = OpenRateLimiter(max_opens=2, window_s=0.05)
    assert limiter.check().ok
    assert limiter.check().ok
    blocked = limiter.check()
    assert not blocked.ok
    assert blocked.blocker == "CORE-OTBM-RATELIMIT"
    import time

    deadline = time.monotonic() + 1.0
    while time.monotonic() < deadline:
        if limiter.check().ok:
            return
        time.sleep(0.02)
    assert limiter.check().ok


def test_rate_limiter_counts_rejected_attempts():
    # Hammering with garbage consumes budget too: that IS the abuse pattern.
    limiter = OpenRateLimiter(max_opens=1, window_s=60.0)
    assert limiter.check().ok
    assert not limiter.check().ok
