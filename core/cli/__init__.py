"""Certified CLI kernel: safe batch/CLI specification handling."""

from __future__ import annotations

from core.cli.batch_spec import ALLOWED_OPERATIONS, MAX_REQUEST_CHARS, load_spec, write_bat

__all__ = ["ALLOWED_OPERATIONS", "MAX_REQUEST_CHARS", "load_spec", "write_bat"]
