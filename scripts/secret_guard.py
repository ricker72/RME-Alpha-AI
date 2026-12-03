#!/usr/bin/env python3
"""Reject credential values from the RME Workspace filesystem tree."""

from __future__ import annotations

import argparse
import re
import zipfile
from pathlib import Path
from typing import Iterator


SECRET_PATTERNS = (
    ("OpenRouter/API token", re.compile(rb"\bsk-(?:or-v1|paxsenix|proj)-[A-Za-z0-9_-]{20,}\b")),
    ("generic secret key", re.compile(rb"\bsk-[A-Za-z0-9_-]{32,}\b")),
    ("GitHub token", re.compile(rb"\b(?:ghp|gho|ghu|ghs|github_pat)_[A-Za-z0-9_]{20,}\b")),
    ("AWS access key", re.compile(rb"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("cloud token", re.compile(rb"\b[a-f0-9]{32}\.[A-Za-z0-9_-]{16,}\b", re.IGNORECASE)),
    (
        "private key",
        re.compile(
            rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
            rb"\s+[A-Za-z0-9+/=\r\n]{80,}\s+"
            rb"-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"
        ),
    ),
)


def files(root: Path) -> Iterator[tuple[str, bytes]]:
    root = root.resolve()
    ignored_directories = {".git", "node_modules", "__pycache__", ".venv", "venv"}
    non_config_suffixes = {
        ".dat", ".ilk", ".jpg", ".jpeg", ".mp3", ".mp4", ".otbm", ".pak",
        ".pdb", ".png", ".spr", ".wav", ".webp",
    }
    for candidate in root.rglob("*"):
        if not candidate.is_file() or candidate.is_symlink():
            continue
        try:
            relative = candidate.relative_to(root)
        except ValueError:
            continue
        if any(part in ignored_directories for part in relative.parts):
            continue
        if candidate.suffix.lower() in non_config_suffixes:
            continue
        if candidate.suffix.lower() == ".zip":
            try:
                with zipfile.ZipFile(candidate) as archive:
                    for member in archive.infolist():
                        member_path = Path(member.filename)
                        if member.is_dir() or member_path.suffix.lower() in non_config_suffixes:
                            continue
                        yield f"{relative.as_posix()}!{member.filename}", archive.read(member)
            except (OSError, zipfile.BadZipFile, RuntimeError):
                pass
            continue
        try:
            yield relative.as_posix(), candidate.read_bytes()
        except OSError:
            continue


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--path", type=Path, default=Path.cwd())
    args = parser.parse_args()

    violations: list[tuple[str, str]] = []
    for path, data in files(args.path):
        for description, pattern in SECRET_PATTERNS:
            if pattern.search(data):
                violations.append((path, description))

    if violations:
        print("BLOCKED: possible credentials detected. Values are intentionally hidden.")
        for path, description in violations:
            print(f" - {path}: {description}")
        print("Remove the credential, rotate it, and use an environment variable or OS secret store.")
        return 2

    print(f"PASS: no credential values detected under {args.path.resolve()}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
