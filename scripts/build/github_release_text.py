"""Generate the GitHub commit/release text shipped with user builds."""

from __future__ import annotations

import re
from pathlib import Path


def build_github_text(version: str, notes_path: str | Path) -> str:
    notes = Path(notes_path).read_text(encoding="utf-8")
    body = notes.strip()
    summary = f"Release {version} — RME Alpha AI user build"
    return (
        "# GitHub Commit / Release Text\n\n"
        "## Summary\n\n"
        f"{summary}\n\n"
        "## Description\n\n"
        f"RME Alpha AI {version} includes the following improvements and fixes:\n\n"
        f"{body}\n\n"
        "Full details are available in `ReleaseNotes.md`.\n"
    )


__all__ = ["build_github_text"]
