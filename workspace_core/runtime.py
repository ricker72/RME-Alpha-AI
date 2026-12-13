"""Portable runtime discovery for the workspace and certified agent packages."""

from __future__ import annotations

import os
import importlib.util
import sys
from pathlib import Path


TRUTHY = frozenset({"1", "true", "yes", "on"})


def env_flag(name: str, default: bool = False) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in TRUTHY


def _valid_core_root(path: Path) -> bool:
    return (
        path.is_dir()
        and (path / "core" / "editor" / "workspace_agent_service.py").is_file()
        and (path / "core" / "world_engine" / "world_engine.py").is_file()
    )


def core_root_candidates(workspace_root: Path | None = None) -> tuple[Path, ...]:
    """Return ordered candidates without importing or mutating ``sys.path``."""
    candidates: list[Path] = []
    explicit = os.environ.get("RME_AGENT_CORE_PATH")
    if explicit:
        candidates.append(Path(explicit).expanduser())

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidates.append(Path(sys._MEIPASS))

    spec = importlib.util.find_spec("core")
    if spec is not None and spec.origin:
        candidates.append(Path(spec.origin).resolve().parent.parent)

    asset_root = os.environ.get("RME_AGENT_ASSET_PATH")
    if asset_root:
        candidates.append(Path(asset_root).expanduser().parent)

    if workspace_root is not None:
        root = workspace_root.resolve()
        candidates.extend((root, root.parent, root.parent.parent))

    home = Path.home()
    candidates.extend(
        (
            home / "OneDrive" / "Documentos" / "GitHub" / "agente_rme",
            home / "Documents" / "GitHub" / "agente_rme",
            home / "Documentos" / "GitHub" / "agente_rme",
        )
    )

    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        normalized = candidate.resolve(strict=False)
        key = os.path.normcase(str(normalized))
        if key not in seen:
            seen.add(key)
            unique.append(normalized)
    return tuple(unique)


def resolve_certified_core_root(workspace_root: Path | None = None) -> Path:
    candidates = core_root_candidates(workspace_root)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        # PyInstaller stores Python modules in PYZ, so source .py files are not
        # expected to exist beside bundled data resources.
        return Path(sys._MEIPASS)
    for candidate in candidates:
        if _valid_core_root(candidate):
            return candidate
    searched = "; ".join(str(path) for path in candidates) or "(no candidates)"
    raise RuntimeError(
        "Certified Agente RME runtime not found. Set RME_AGENT_CORE_PATH to the "
        f"rme-engine source/install root. Searched: {searched}"
    )


def resolve_asset_root(workspace_root: Path | None = None) -> Path:
    explicit = os.environ.get("RME_AGENT_ASSET_PATH")
    if explicit:
        return Path(explicit).expanduser().resolve(strict=False)
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundled = Path(sys._MEIPASS) / "assets"
        if bundled.is_dir():
            return bundled
    return resolve_certified_core_root(workspace_root) / "assets"


def _valid_material_root(path: Path) -> bool:
    """Return whether *path* contains the official RME material manifests."""
    return (
        path.is_dir()
        and (path / "materials.xml").is_file()
        and (path / "brushs.xml").is_file()
        and (path / "borders.xml").is_file()
        and (path / "tilesets.xml").is_file()
        and any((path / "brushs").rglob("*.xml"))
        and any((path / "borders").rglob("*.xml"))
        and any((path / "tilesets").rglob("*.xml"))
    )


def material_root_candidates(workspace_root: Path | None = None) -> tuple[Path, ...]:
    """Return portable material roots in the same order used at runtime."""
    candidates: list[Path] = []
    explicit = os.environ.get("RME_MATERIAL_ROOT")
    if explicit:
        candidates.append(Path(explicit).expanduser())

    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        bundle = Path(sys._MEIPASS)
        candidates.extend(
            (
                bundle / "resources" / "materials",
                bundle
                / "projects"
                / "canary-extracted"
                / "canary-map-editor-v4.0-windows"
                / "data"
                / "materials",
            )
        )

    root = (workspace_root or Path(__file__).resolve().parent.parent).resolve()
    candidates.append(root / "resources" / "materials")
    for core_root in core_root_candidates(root):
        candidates.append(
            core_root
            / "projects"
            / "canary-extracted"
            / "canary-map-editor-v4.0-windows"
            / "data"
            / "materials"
        )

    unique: list[Path] = []
    seen: set[str] = set()
    for candidate in candidates:
        normalized = candidate.resolve(strict=False)
        key = os.path.normcase(str(normalized))
        if key not in seen:
            seen.add(key)
            unique.append(normalized)
    return tuple(unique)


def resolve_material_root(workspace_root: Path | None = None) -> Path:
    """Resolve a complete RME material tree or fail with searched locations."""
    candidates = material_root_candidates(workspace_root)
    for candidate in candidates:
        if _valid_material_root(candidate):
            return candidate
    searched = "; ".join(str(path) for path in candidates) or "(no candidates)"
    raise RuntimeError(
        "Official RME materials are incomplete. Restore materials.xml, "
        "brushs.xml, borders.xml, tilesets.xml and their imported XML trees, "
        f"or set RME_MATERIAL_ROOT. Searched: {searched}"
    )


def resolve_planner_data_root(workspace_root: Path | None = None) -> Path:
    """Return the writable, process-shared Planner runtime root.

    Source runs intentionally share the agent checkout databases. Frozen builds
    keep tokens, preferences and experience under the current user's profile;
    bundled reference knowledge remains read-only under ``_MEIPASS``.
    """
    explicit = os.environ.get("RME_PLANNER_DATA_ROOT")
    if explicit:
        root = Path(explicit).expanduser().resolve(strict=False)
    elif getattr(sys, "frozen", False):
        local = Path(os.environ.get("LOCALAPPDATA", Path.home()))
        root = local / "Agente RME" / "RME Workspace" / "planner_runtime"
    else:
        root = resolve_certified_core_root(workspace_root)
    (root / "exports" / "planner_knowledge").mkdir(parents=True, exist_ok=True)
    return root


def allow_null_core() -> bool:
    """Null mode is opt-in and intended exclusively for tests/UI development."""
    return env_flag("RME_WORKSPACE_ALLOW_NULL_CORE", False)
