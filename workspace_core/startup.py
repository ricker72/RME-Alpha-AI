"""
workspace_core/startup.py
=========================
MERGE-01 startup gate for RME-style asset detection.

This module owns only startup configuration, asset validation, diagnostics,
and the state machine that decides whether the editor may be initialized.
It deliberately does not import certified core modules.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from workspace_core.client_assets import find_appearances_files
from workspace_core.rendering.appearance_provider import AppearanceProvider
from workspace_core.runtime import resolve_asset_root


APP_VERSION = "MERGE-01"


def default_asset_root() -> Path:
    try:
        return resolve_asset_root(Path(__file__).resolve().parents[1])
    except RuntimeError:
        return Path(__file__).resolve().parents[1] / "assets"


DEFAULT_ASSET_ROOT = default_asset_root()


class StartupState(str, Enum):
    NOT_CONFIGURED = "NOT_CONFIGURED"
    VALIDATING = "VALIDATING"
    VALID = "VALID"
    INITIALIZING = "INITIALIZING"
    READY = "READY"
    FAILED = "FAILED"
    SETUP_DIALOG = "SETUP_DIALOG"


@dataclass(frozen=True)
class StartupConfig:
    client_root: Path | None = None
    asset_folder: Path | None = None
    appearances_file: Path | None = None
    catalog_path: Path | None = None
    last_validation_timestamp: str | None = None
    application_version: str = APP_VERSION
    remember_location: bool = True
    user_confirmed_assets: bool = False
    validated_appearances_mtime_ns: int | None = None
    validated_appearances_size: int | None = None
    validated_appearance_count: int = 0
    # Secondary asset folders (15.24 stays primary in asset_folder).
    # Only validated folders are ever stored here.
    asset_profiles: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "StartupConfig":
        def maybe_path(value: Any) -> Path | None:
            return Path(value).expanduser() if value else None

        raw_profiles = payload.get("asset_profiles") or ()
        profiles = tuple(
            dict.fromkeys(
                str(entry) for entry in raw_profiles if isinstance(entry, str) and entry.strip()
            )
        )
        return cls(
            client_root=maybe_path(payload.get("client_root")),
            asset_folder=maybe_path(payload.get("asset_folder")),
            appearances_file=maybe_path(payload.get("appearances_file")),
            catalog_path=maybe_path(payload.get("catalog_path")),
            last_validation_timestamp=payload.get("last_validation_timestamp"),
            application_version=str(payload.get("application_version") or APP_VERSION),
            remember_location=bool(payload.get("remember_location", True)),
            user_confirmed_assets=bool(payload.get("user_confirmed_assets", False)),
            validated_appearances_mtime_ns=payload.get("validated_appearances_mtime_ns"),
            validated_appearances_size=payload.get("validated_appearances_size"),
            validated_appearance_count=int(payload.get("validated_appearance_count", 0) or 0),
            asset_profiles=profiles,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "client_root": str(self.client_root) if self.client_root else None,
            "asset_folder": str(self.asset_folder) if self.asset_folder else None,
            "appearances_file": str(self.appearances_file) if self.appearances_file else None,
            "catalog_path": str(self.catalog_path) if self.catalog_path else None,
            "last_validation_timestamp": self.last_validation_timestamp,
            "application_version": self.application_version,
            "remember_location": self.remember_location,
            "user_confirmed_assets": self.user_confirmed_assets,
            "validated_appearances_mtime_ns": self.validated_appearances_mtime_ns,
            "validated_appearances_size": self.validated_appearances_size,
            "validated_appearance_count": self.validated_appearance_count,
            "asset_profiles": list(self.asset_profiles),
        }


@dataclass(frozen=True)
class StartupDiagnostics:
    client_root: str = ""
    asset_folder: str = ""
    appearances_found: tuple[str, ...] = ()
    catalog_found: bool = False
    sprite_sheets_found: int = 0
    appearance_count: int = 0
    sprite_sheet_count: int = 0
    catalog_version: str = "unknown"
    validation_result: str = "not run"
    errors: tuple[str, ...] = ()
    events: tuple[str, ...] = ()

    @property
    def ok(self) -> bool:
        return self.validation_result == "VALID"

    def lines(self) -> tuple[str, ...]:
        rows = [
            f"Client root: {self.client_root or '-'}",
            f"Asset folder: {self.asset_folder or '-'}",
            f"Appearances found: {len(self.appearances_found)}",
            f"Catalog found: {'yes' if self.catalog_found else 'no'}",
            f"Sprite sheets found: {self.sprite_sheets_found}",
            f"Appearance count: {self.appearance_count}",
            f"Sprite sheet count: {self.sprite_sheet_count}",
            f"Catalog version: {self.catalog_version}",
            f"Validation result: {self.validation_result}",
        ]
        rows.extend(f"Error: {error}" for error in self.errors)
        rows.extend(f"Event: {event}" for event in self.events)
        return tuple(rows)


@dataclass(frozen=True)
class AssetValidationResult:
    state: StartupState
    config: StartupConfig
    diagnostics: StartupDiagnostics

    @property
    def ok(self) -> bool:
        return self.state == StartupState.VALID


@dataclass
class StartupSession:
    state: StartupState = StartupState.NOT_CONFIGURED
    diagnostics: StartupDiagnostics = field(default_factory=StartupDiagnostics)
    events: list[str] = field(default_factory=lambda: ["STARTUP_BEGIN"])

    @property
    def editor_locked(self) -> bool:
        return self.state != StartupState.READY

    def transition(self, state: StartupState, event: str) -> None:
        self.state = state
        self.events.append(event)


class StartupConfigStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_config_path()

    def load(self) -> StartupConfig:
        if not self.path.exists():
            return StartupConfig()
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return StartupConfig()
        if not isinstance(payload, dict):
            return StartupConfig()
        return StartupConfig.from_dict(payload)

    def save(self, config: StartupConfig) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(config.to_dict(), indent=2, sort_keys=True),
            encoding="utf-8",
        )


class AssetValidator:
    def validate(
        self,
        asset_folder: str | Path | None,
        *,
        cached_appearance_count: int = 0,
    ) -> AssetValidationResult:
        events: list[str] = ["VALIDATION_BEGIN"]
        errors: list[str] = []
        folder = Path(asset_folder).expanduser() if asset_folder else None
        appearances: list[Path] = []
        catalog_path: Path | None = None
        catalog_entries: list[dict[str, Any]] = []
        declared_sprite_count = 0
        catalog_version = "unknown"
        sprite_count = 0
        appearance_count = 0

        if folder is None:
            errors.append("Missing asset folder")
            return self._failed(None, appearances, False, 0, 0, catalog_version, errors, events)
        if not folder.exists() or not folder.is_dir():
            errors.append("Missing folder")
            return self._failed(folder, appearances, False, 0, 0, catalog_version, errors, events)

        selected_folder = folder
        # Hybrid client roots: the user may select a complete Tibia/OTClient
        # folder whose payload lives in assets/, cache/ or deeper (dudantas
        # OTClient keeps the cache/ read-only payload beside client.exe).
        # A direct hit wins; otherwise resolve the unique nested asset dir.
        from workspace_core.client_assets import (
            find_client_appearances,
            resolve_client_asset_dir,
        )

        nested_assets = folder / "assets"
        if not (folder / "catalog-content.json").is_file() and nested_assets.is_dir():
            folder = nested_assets
            events.append("CLIENT_ROOT_RESOLVED")
        if not (folder / "catalog-content.json").is_file() or not list(
            find_appearances_files(folder)
        ):
            nested = resolve_client_asset_dir(selected_folder)
            if nested is not None and nested != folder:
                folder = nested
                events.append("CLIENT_ROOT_RESOLVED")
        client_root = selected_folder if folder != selected_folder else (
            folder.parent if (folder.parent / "package.json").is_file() else None
        )
        # dudantas OTClient hint (folder name only, never a version claim).
        try:
            from workspace_core.hybrid_assets import infer_dudantas_tag

            dudantas_hint = infer_dudantas_tag(selected_folder.name)
            if dudantas_hint is not None:
                events.append(f"DUDANTAS_HINT_{dudantas_hint['tag']}")
        except Exception:
            pass

        appearances = list(find_appearances_files(folder))
        if len(appearances) != 1:
            ranked = list(find_client_appearances(folder))
            if len(ranked) == 1:
                appearances = ranked
        if len(appearances) != 1:
            errors.append("Missing appearances" if not appearances else "Multiple appearances files found")
        else:
            try:
                if cached_appearance_count > 0:
                    appearance_count = cached_appearance_count
                else:
                    stats = AppearanceProvider(appearances[0]).stats()
                    appearance_count = int(stats.get("appearances", 0))
                if appearance_count <= 0:
                    errors.append("Unknown asset format")
                else:
                    events.append("APPEARANCES_OK")
            except (OSError, ValueError, TypeError) as exc:
                errors.append(f"Corrupt file: {appearances[0].name}: {exc}")

        catalog_path = folder / "catalog-content.json"
        catalog_found = catalog_path.exists()
        if not catalog_found:
            errors.append("Missing catalog")
        else:
            try:
                payload = json.loads(catalog_path.read_text(encoding="utf-8"))
                if isinstance(payload, dict):
                    catalog_version = str(payload.get("version", "dict"))
                    raw_entries = payload.get("content") or payload.get("entries") or []
                else:
                    catalog_version = "list"
                    raw_entries = payload
                if not isinstance(raw_entries, list):
                    errors.append("Invalid catalog")
                else:
                    catalog_entries = [entry for entry in raw_entries if isinstance(entry, dict)]
                    declared_sprite_count = sum(
                        1 for entry in catalog_entries if entry.get("type") == "sprite"
                    )
                    events.append("CATALOG_OK")
            except (OSError, json.JSONDecodeError) as exc:
                errors.append(f"Corrupt file: catalog-content.json: {exc}")

        sprite_count = self._count_reachable_sprites(folder, catalog_entries)
        if sprite_count <= 0:
            if declared_sprite_count:
                errors.append(
                    "No sprite sheets: the catalog declares "
                    f"{declared_sprite_count} sprite files, but none are present in the selected folder. "
                    "Select the complete Tibia client folder or its assets folder."
                )
            else:
                errors.append("No sprite sheets")
        else:
            events.append("SPRITES_OK")

        if errors:
            return self._failed(
                folder,
                appearances,
                catalog_found,
                sprite_count,
                appearance_count,
                catalog_version,
                errors,
                events,
            )

        timestamp = datetime.now(timezone.utc).isoformat()
        config = StartupConfig(
            client_root=client_root,
            asset_folder=folder,
            appearances_file=appearances[0],
            catalog_path=catalog_path,
            last_validation_timestamp=timestamp,
            application_version=APP_VERSION,
        )
        diagnostics = StartupDiagnostics(
            client_root=str(client_root) if client_root else "",
            asset_folder=str(folder),
            appearances_found=tuple(path.name for path in appearances),
            catalog_found=True,
            sprite_sheets_found=sprite_count,
            appearance_count=appearance_count,
            sprite_sheet_count=sprite_count,
            catalog_version=catalog_version,
            validation_result="VALID",
            errors=(),
            events=tuple(events + ["DATABASE_READY"]),
        )
        return AssetValidationResult(StartupState.VALID, config, diagnostics)

    def _failed(
        self,
        folder: Path | None,
        appearances: list[Path],
        catalog_found: bool,
        sprite_count: int,
        appearance_count: int,
        catalog_version: str,
        errors: list[str],
        events: list[str],
    ) -> AssetValidationResult:
        diagnostics = StartupDiagnostics(
            client_root=(
                str(folder.parent)
                if folder is not None and (folder.parent / "package.json").is_file()
                else ""
            ),
            asset_folder=str(folder) if folder else "",
            appearances_found=tuple(path.name for path in appearances),
            catalog_found=catalog_found,
            sprite_sheets_found=sprite_count,
            appearance_count=appearance_count,
            sprite_sheet_count=sprite_count,
            catalog_version=catalog_version,
            validation_result="FAILED",
            errors=tuple(errors),
            events=tuple(events + ["VALIDATION_FAILED"]),
        )
        return AssetValidationResult(StartupState.FAILED, StartupConfig(asset_folder=folder), diagnostics)

    @staticmethod
    def _count_reachable_sprites(folder: Path, catalog_entries: list[dict[str, Any]]) -> int:
        count = 0
        for entry in catalog_entries:
            file_name = entry.get("file")
            if not isinstance(file_name, str) or "sprite" not in file_name.lower():
                continue
            candidates = (folder / file_name, folder / "sprites" / file_name, folder / "images" / file_name)
            if any(candidate.exists() and candidate.is_file() for candidate in candidates):
                count += 1
        if count:
            return count
        sprites_dir = folder / "sprites"
        if sprites_dir.exists():
            return len([path for path in sprites_dir.iterdir() if path.is_file()])
        return 0


def default_config_path() -> Path:
    override = os.environ.get("RME_WORKSPACE_STARTUP_CONFIG")
    if override:
        return Path(override).expanduser()
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "Agente RME" / "RME Workspace" / "startup_assets.json"
    return Path.home() / ".rme_workspace" / "startup_assets.json"


def load_settings(store: StartupConfigStore) -> StartupConfig:
    return store.load()


def validate_startup_config(
    store: StartupConfigStore | None = None,
    validator: AssetValidator | None = None,
) -> AssetValidationResult:
    config_store = store or StartupConfigStore()
    config = config_store.load()
    asset_folder = config.asset_folder or DEFAULT_ASSET_ROOT
    cached_count = 0
    if config.user_confirmed_assets and config.appearances_file and config.appearances_file.is_file():
        try:
            appearance_stat = config.appearances_file.stat()
            if (
                appearance_stat.st_mtime_ns == config.validated_appearances_mtime_ns
                and appearance_stat.st_size == config.validated_appearances_size
            ):
                cached_count = config.validated_appearance_count
        except OSError:
            cached_count = 0
    result = (validator or AssetValidator()).validate(
        asset_folder,
        cached_appearance_count=cached_count,
    )
    if result.ok:
        result = AssetValidationResult(
            result.state,
            replace(
                result.config,
                remember_location=config.remember_location,
                user_confirmed_assets=config.user_confirmed_assets,
                asset_profiles=config.asset_profiles,
            ),
            result.diagnostics,
        )
    return result


def persist_valid_config(store: StartupConfigStore, result: AssetValidationResult) -> None:
    if result.ok:
        config = result.config
        try:
            previous_profiles = store.load().asset_profiles
        except OSError:
            previous_profiles = ()
        new_active = str(config.asset_folder) if config.asset_folder else ""
        carried = tuple(
            dict.fromkeys(
                p
                for p in (*(config.asset_profiles or ()), *previous_profiles)
                if p and p != new_active
            )
        )
        if carried != config.asset_profiles:
            config = replace(config, asset_profiles=carried)
        try:
            stat = config.appearances_file.stat() if config.appearances_file else None
        except OSError:
            stat = None
        if stat is not None:
            config = replace(
                config,
                validated_appearances_mtime_ns=stat.st_mtime_ns,
                validated_appearances_size=stat.st_size,
                validated_appearance_count=result.diagnostics.appearance_count,
            )
        store.save(config)


def configure_asset_environment(config: StartupConfig) -> None:
    if config.asset_folder is not None:
        os.environ["RME_AGENT_ASSET_PATH"] = str(config.asset_folder)
    if config.appearances_file is not None:
        os.environ["RME_AGENT_APPEARANCES_PATH"] = str(config.appearances_file)


def register_asset_profile(store: StartupConfigStore, folder: str | Path) -> StartupConfig:
    """Remember a validated secondary folder without touching the active one."""
    config = store.load()
    folder_text = str(Path(folder).expanduser())
    active = str(config.asset_folder) if config.asset_folder else ""
    if folder_text == active:
        return config
    profiles = tuple(dict.fromkeys([*(p for p in config.asset_profiles if p), folder_text]))
    updated = replace(config, asset_profiles=profiles)
    store.save(updated)
    return updated


def remove_asset_profile(store: StartupConfigStore, folder: str | Path) -> StartupConfig:
    """Forget a secondary folder. The active primary is never removed."""
    config = store.load()
    active = str(config.asset_folder) if config.asset_folder else ""
    target = str(Path(folder).expanduser())
    if target == active:
        return config
    updated = replace(config, asset_profiles=tuple(p for p in config.asset_profiles if p != target))
    store.save(updated)
    return updated


def switch_active_profile(store: StartupConfigStore, result: AssetValidationResult) -> StartupConfig:
    """Persist a validated profile switch, keeping the previous setup as secondary.

    The previous active folder joins asset_profiles (new active excluded);
    15.24 stays recoverable as a one-click secondary when users try the new pack.
    """
    if not result.ok:
        raise ValueError("Cannot activate an invalid asset profile.")
    previous = store.load()
    merged = ([str(previous.asset_folder)] if previous.asset_folder else []) + list(
        previous.asset_profiles
    )
    new_active = str(result.config.asset_folder) if result.config.asset_folder else ""
    profiles = tuple(dict.fromkeys(p for p in merged if p and p != new_active))
    merged_result = AssetValidationResult(
        result.state,
        replace(
            result.config,
            asset_profiles=profiles,
            remember_location=previous.remember_location,
            user_confirmed_assets=True,
        ),
        result.diagnostics,
    )
    persist_valid_config(store, merged_result)
    return store.load()


def mark_ready(session: StartupSession, diagnostics: StartupDiagnostics) -> None:
    session.transition(StartupState.INITIALIZING, "EDITOR_INITIALIZING")
    session.diagnostics = diagnostics
    session.transition(StartupState.READY, "EDITOR_READY")
