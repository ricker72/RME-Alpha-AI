"""
workspace_core/client_assets.py
===============================
Single owner for client-asset locations (mirrors RME source/client_assets.cpp).

RME never hardcodes a client filename: the Preferences dialog owns the client
directory and every subsystem derives .dat/.spr paths from it (via g_settings).
This module is the same idea: the persisted StartupConfig
(startup_assets.json) owns the asset folder and the appearances database, and
TileRenderer / AssetProvider / validators derive paths from here.

Resolution order (no hashed or versioned filename lives in source):
  1. Persisted preferences (StartupConfig.appearances_file / asset_folder),
     when the path still exists on disk.
  2. Explicit process overrides RME_AGENT_APPEARANCES_PATH / RME_AGENT_ASSET_PATH
     (dev/CI; configure_asset_environment syncs the confirmed preferences here).
  3. Discovery: exactly one appearances-*.dat globbed under the asset root.
"""

from __future__ import annotations

import os
from pathlib import Path


def _preferences() -> tuple[Path | None, Path | None]:
    """Return (appearances_file, asset_folder) from persisted preferences."""
    try:
        from workspace_core.startup import StartupConfigStore
    except ImportError:
        return None, None
    try:
        config = StartupConfigStore().load()
    except OSError:
        return None, None
    appearances = config.appearances_file
    if appearances is not None:
        try:
            if not appearances.is_file():
                appearances = None
        except OSError:
            appearances = None
    assets = config.asset_folder
    if assets is not None:
        try:
            if not assets.is_dir():
                assets = None
        except OSError:
            assets = None
    return appearances, assets


def find_appearances_files(folder: Path | None) -> tuple[Path, ...]:
    """All appearances-*.dat candidates under one folder, sorted."""
    if folder is None:
        return ()
    try:
        return tuple(sorted(folder.glob("appearances-*.dat")))
    except OSError:
        return ()


def find_client_appearances(client_root: Path | None) -> tuple[Path, ...]:
    """Every appearances-*.dat under a complete client folder, ranked.

    Covers CipSoft ``assets/`` and OTClient ``cache/`` layouts: a direct
    top-level hit wins, otherwise a recursive scan prefers ``assets/`` over
    ``cache/`` over deeper paths. No version is inferred here.
    """
    if client_root is None:
        return ()
    try:
        if not client_root.is_dir():
            return ()
    except OSError:
        return ()
    try:
        direct = sorted(client_root.glob("appearances-*.dat"))
        if len(direct) == 1:
            return tuple(direct)
        found: dict[str, Path] = {}
        for candidate in client_root.rglob("appearances-*.dat"):
            try:
                if candidate.is_file():
                    found.setdefault(str(candidate.resolve()), candidate)
            except OSError:
                continue
        if not found:
            return tuple(direct)

        def rank(path: Path) -> tuple[int, int]:
            parts = {part.lower() for part in path.parts}
            priority = 0 if "assets" in parts else (1 if "cache" in parts else 2)
            return (priority, len(path.parts))

        return tuple(sorted(found.values(), key=rank))
    except OSError:
        return ()


def resolve_client_asset_dir(client_root: Path | str | None) -> Path | None:
    """Asset dir owning the appearances-*.dat for a complete client folder."""
    if client_root is None:
        return None
    root = Path(client_root).expanduser()
    matches = find_client_appearances(root)
    if not matches:
        return None
    try:
        parents = {str(match.parent.resolve()) for match in matches}
    except OSError:
        return matches[0].parent
    if len(parents) == 1:
        return matches[0].parent
    for match in matches:
        if "assets" in {part.lower() for part in match.parts}:
            return match.parent
    for match in matches:
        if "cache" in {part.lower() for part in match.parts}:
            return match.parent
    return None


def _normalize_asset_dir(folder: Path) -> Path:
    """Map a user-selected client root to its real asset dir when unique."""
    try:
        if list(folder.glob("appearances-*.dat")):
            return folder
    except OSError:
        return folder
    resolved = resolve_client_asset_dir(folder)
    return resolved if resolved is not None else folder


def resolve_asset_root() -> Path | None:
    """Preferences asset folder, else the process override, else the default."""
    _, preferred = _preferences()
    if preferred is not None:
        return _normalize_asset_dir(preferred)
    explicit = os.environ.get("RME_AGENT_ASSET_PATH")
    if explicit:
        return _normalize_asset_dir(Path(explicit).expanduser())
    try:
        from workspace_core.runtime import resolve_asset_root as runtime_root
    except ImportError:
        return None
    try:
        root = runtime_root()
        if root is not None:
            return root
    except RuntimeError:
        pass
    # Current Tibia desktop installs keep the CDN pack here.  Treat it as a
    # normal discovery candidate; never require the legacy .spr/.dat layout.
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        candidate = Path(local_app_data) / "Tibia" / "packages" / "Tibia" / "assets"
        if find_appearances_files(candidate) and (candidate / "catalog-content.json").is_file():
            return candidate
    return None


def resolve_appearances_file(asset_root: str | Path | None = None) -> Path | None:
    """Preferences appearances file, else override, else discovered glob."""
    preferred, _ = _preferences()
    if preferred is not None:
        return preferred
    explicit = os.environ.get("RME_AGENT_APPEARANCES_PATH")
    if explicit:
        candidate = Path(explicit).expanduser()
        return candidate if candidate.is_file() else None
    root = Path(asset_root).expanduser() if asset_root else resolve_asset_root()
    direct = find_appearances_files(root)
    if len(direct) == 1:
        return direct[0]
    ranked = find_client_appearances(root)
    if len(ranked) == 1:
        return ranked[0]
    # Conflicting .dat files across dirs: prefer the ranked assets/cache hit.
    parents = {str(match.parent.resolve()) for match in ranked} if ranked else set()
    if len(parents) == 1:
        return ranked[0]
    return None


def asset_profile_roots() -> tuple[Path, ...]:
    """Active folder first (15.24 stays primary), then secondary profiles.

    Extras come from persisted StartupConfig.asset_profiles plus the
    RME_AGENT_ASSET_PATH_EXTRA override (os.pathsep-separated, dev/CI).
    Only existing directories are returned, deduplicated, never shadowing
    the active folder.
    """
    active = resolve_asset_root()
    ordered: list[Path] = []
    if active is not None:
        ordered.append(Path(active).expanduser())
    try:
        from workspace_core.startup import StartupConfigStore

        stored = StartupConfigStore().load().asset_profiles
    except (ImportError, OSError):
        stored = ()
    candidates = [str(entry) for entry in stored]
    extra = os.environ.get("RME_AGENT_ASSET_PATH_EXTRA", "")
    candidates.extend(part for part in extra.split(os.pathsep) if part.strip())
    seen = {os.path.normcase(str(path)) for path in ordered}
    for raw in candidates:
        try:
            folder = Path(raw).expanduser()
            if not folder.is_dir():
                continue
        except OSError:
            continue
        key = os.path.normcase(str(folder))
        if key not in seen:
            seen.add(key)
            ordered.append(folder)
    return tuple(ordered)


def describe_asset_profile(folder: str | Path) -> dict[str, object]:
    """Cheap label + stats for one asset folder (best-effort, no Qt)."""
    root = Path(folder).expanduser()
    info: dict[str, object] = {"folder": str(root), "label": root.name, "ok": False}
    try:
        matches = find_appearances_files(root)
        if len(matches) != 1:
            info["error"] = "expected exactly one appearances-*.dat"
            return info
        info["appearances"] = matches[0].name
        sheets = 0
        catalog = root / "catalog-content.json"
        if catalog.is_file():
            import json as _json

            try:
                entries = _json.loads(catalog.read_text(encoding="utf-8"))
                sheets = sum(
                    1 for entry in entries
                    if isinstance(entry, dict) and entry.get("type") == "sprite"
                )
            except (OSError, ValueError):
                sheets = 0
        info["sprite_sheets"] = sheets
        from workspace_core.rendering.appearance_provider import AppearanceProvider

        stats = AppearanceProvider(matches[0]).stats()
        info["appearances_total"] = stats["appearances"]
        info["categories"] = stats["categories"]
        info["ok"] = True
    except Exception as exc:  # noqa: BLE001 - describe must never raise
        info["error"] = f"{type(exc).__name__}: {exc}"
    return info
