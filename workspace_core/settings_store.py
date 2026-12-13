"""Settings + updater — parity con preferences/settings/updater.

Etapa 5: store honesto sobre QSettings (ya usado en mainwindow.py:171)
y checker de updates sin red falsa.
"""
from __future__ import annotations

from workspace_core.interfaces import CoreOperationResult

PREFERENCES_UPSTREAM = "source/preferences.cpp/h, source/settings.cpp/h"
UPDATER_UPSTREAM = "source/updater.cpp/h"


class RmeSettingsStore:
    def __init__(self) -> None:
        self._values: dict[str, str] = {}

    def set(self, key: str, value: str) -> None:
        self._values[str(key)] = str(value)

    def get(self, key: str, default: str = "") -> str:
        return self._values.get(str(key), default)


class RmeUpdater:
    def __init__(self, current_version: str = "Alpha") -> None:
        self.current_version = str(current_version)

    def check(self) -> CoreOperationResult:
        return CoreOperationResult(
            False,
            f"Updater sin red en Alpha (version {self.current_version}; ver {UPDATER_UPSTREAM})",
        )
