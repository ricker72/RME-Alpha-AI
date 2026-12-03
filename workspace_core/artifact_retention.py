"""Retention policy for disposable Workspace development artifacts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import shutil


LOGGER = logging.getLogger(__name__)
DEFAULT_RETENTION = timedelta(hours=24)
PRESERVED_ROOT_DOCUMENTS = {"README.md"}
EXCLUDED_ROOTS = {"build", "dist"}
TRANSIENT_DIRECTORY_NAMES = {
    ".mypy_cache",
    ".pytest_cache",
    "__pycache__",
    "htmlcov",
}
ARTIFACT_DIRECTORY_SUFFIXES = (".egg-info", "_screenshots", "_reports")
ARTIFACT_NAME_MARKERS = (
    "audit",
    "checklist",
    "plan",
    "report",
    "screenshot",
    "test_result",
    "test-results",
)
ARTIFACT_SUFFIXES = {".html", ".json", ".log", ".md", ".png", ".txt", ".xml"}


@dataclass(slots=True)
class RetentionReport:
    removed_files: int = 0
    removed_directories: int = 0
    reclaimed_bytes: int = 0
    errors: list[str] = field(default_factory=list)
    skipped: bool = False


def workspace_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _is_within(candidate: Path, root: Path) -> bool:
    try:
        candidate.resolve().relative_to(root)
    except ValueError:
        return False
    return True


def _is_excluded(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    return bool(relative.parts and relative.parts[0] in EXCLUDED_ROOTS)


def _is_transient_directory(path: Path) -> bool:
    name = path.name.lower()
    return name in TRANSIENT_DIRECTORY_NAMES or name.endswith(ARTIFACT_DIRECTORY_SUFFIXES)


def _is_managed_file(path: Path, root: Path) -> bool:
    relative = path.relative_to(root)
    lowered_parts = tuple(part.lower() for part in relative.parts)
    if "tests" in lowered_parts:
        return True
    if path.parent == root and path.name not in PRESERVED_ROOT_DOCUMENTS:
        if path.suffix.lower() in {".md", ".log"}:
            return True
    if path.name in {".coverage", "coverage.xml"}:
        return True
    lowered_name = path.name.lower()
    return (
        path.suffix.lower() in ARTIFACT_SUFFIXES
        and any(marker in lowered_name for marker in ARTIFACT_NAME_MARKERS)
    )


def _is_expired(path: Path, cutoff_timestamp: float) -> bool:
    try:
        return path.stat().st_mtime <= cutoff_timestamp
    except OSError:
        return False


def cleanup_expired_artifacts(
    root: Path | None = None,
    *,
    retention: timedelta = DEFAULT_RETENTION,
    now: datetime | None = None,
) -> RetentionReport:
    """Delete managed artifacts older than the retention window.

    The source checkout marker is mandatory, and every candidate is resolved and
    checked against the Workspace root before removal.
    """

    report = RetentionReport()
    resolved_root = (root or workspace_root()).resolve()
    if not (resolved_root / "pyproject.toml").is_file():
        report.skipped = True
        return report

    current_time = now or datetime.now(timezone.utc)
    cutoff = (current_time - retention).timestamp()

    files = [
        path
        for path in resolved_root.rglob("*")
        if path.is_file()
        and not _is_excluded(path, resolved_root)
        and _is_managed_file(path, resolved_root)
        and _is_expired(path, cutoff)
    ]
    for path in files:
        if not _is_within(path, resolved_root):
            report.errors.append(f"unsafe path rejected: {path}")
            continue
        try:
            size = path.stat().st_size
            path.unlink()
            report.removed_files += 1
            report.reclaimed_bytes += size
        except OSError as exc:
            report.errors.append(f"{path}: {exc}")

    directories = sorted(
        (
            path
            for path in resolved_root.rglob("*")
            if path.is_dir()
            and not _is_excluded(path, resolved_root)
            and (_is_transient_directory(path) or "tests" in path.relative_to(resolved_root).parts)
            and _is_expired(path, cutoff)
        ),
        key=lambda path: len(path.parts),
        reverse=True,
    )
    for path in directories:
        if not _is_within(path, resolved_root):
            report.errors.append(f"unsafe path rejected: {path}")
            continue
        try:
            if _is_transient_directory(path):
                shutil.rmtree(path)
            else:
                path.rmdir()
            report.removed_directories += 1
        except OSError:
            # A tests directory can still contain a fresh test and must survive.
            continue

    LOGGER.info(
        "ARTIFACT_RETENTION files=%d dirs=%d bytes=%d errors=%d",
        report.removed_files,
        report.removed_directories,
        report.reclaimed_bytes,
        len(report.errors),
    )
    return report

