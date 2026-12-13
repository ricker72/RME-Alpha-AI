"""Project-scoped, human-mapper style constraints."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSettings


@dataclass
class StyleProfile:
    name: str = "Default Human Mapper"
    environment: str = "town"
    density: str = "balanced"
    street_layout: str = "organic"
    verticality: str = "mixed floors"
    decoration: str = "restrained"
    symmetry: str = "low"
    protected_zones: str = ""
    notes: str = ""

    def prompt_constraints(self) -> str:
        return (
            f"Style profile: {self.name}. Environment={self.environment}; density={self.density}; "
            f"street layout={self.street_layout}; verticality={self.verticality}; "
            f"decoration={self.decoration}; symmetry={self.symmetry}. "
            f"Protected zones={self.protected_zones or 'none specified'}. "
            f"Notes={self.notes or 'none'}. Follow official OpenTibia materials, catalogs and certified brushes only."
        )


class StyleProfileStore:
    """Stores only project style preferences, never asset IDs or secrets."""

    def __init__(self, settings: QSettings):
        self.settings = settings

    def _key(self, project_path: str | None) -> str:
        path = str(Path(project_path).resolve()) if project_path else "unsaved"
        return f"style_profiles/{path}"

    def load(self, project_path: str | None) -> StyleProfile:
        raw = self.settings.value(self._key(project_path), "")
        if not raw:
            return StyleProfile()
        try:
            values: dict[str, Any] = json.loads(str(raw))
            return StyleProfile(**{field: str(values.get(field, getattr(StyleProfile(), field))) for field in asdict(StyleProfile())})
        except (TypeError, ValueError, json.JSONDecodeError):
            return StyleProfile()

    def save(self, project_path: str | None, profile: StyleProfile) -> None:
        self.settings.setValue(self._key(project_path), json.dumps(asdict(profile), ensure_ascii=False))
        self.settings.sync()
