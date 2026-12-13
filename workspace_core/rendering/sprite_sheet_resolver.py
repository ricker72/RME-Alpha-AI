from __future__ import annotations

import json
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class SpriteSheetRef:
    sprite_id: int
    file: str
    first_sprite_id: int
    last_sprite_id: int
    sprite_type: int
    asset_root: str


class SpriteSheetResolver:
    def __init__(self, asset_root: str | Path) -> None:
        self.asset_root = Path(asset_root)
        self.catalog_path = self.asset_root / "catalog-content.json"
        self._sheets: list[dict[str, Any]] = []
        self._first_ids: list[int] = []
        self._diagnostics: list[str] = []
        self._loaded = False

    def load(self) -> None:
        if self._loaded:
            return
        data = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        self._sheets = [
            entry
            for entry in data
            if isinstance(entry, dict) and entry.get("type") == "sprite"
        ]
        self._sheets.sort(key=lambda entry: int(entry.get("firstspriteid", 0)))
        self._first_ids = [int(entry.get("firstspriteid", 0)) for entry in self._sheets]
        self._loaded = True

    def resolve(self, sprite_id: int) -> SpriteSheetRef | None:
        self.load()
        index = bisect_right(self._first_ids, int(sprite_id)) - 1
        if index >= 0:
            sheet = self._sheets[index]
            first_id = int(sheet.get("firstspriteid", 0))
            last_id = int(sheet.get("lastspriteid", first_id))
            if sprite_id <= last_id:
                return SpriteSheetRef(
                    sprite_id=sprite_id,
                    file=str(sheet["file"]),
                    first_sprite_id=first_id,
                    last_sprite_id=last_id,
                    sprite_type=int(sheet.get("spritetype", 0)),
                    asset_root=str(self.asset_root),
                )
        self._diagnostics.append(f"missing sprite sheet for sprite id {sprite_id}")
        return None

    def stats(self) -> dict[str, Any]:
        self.load()
        missing_files = sorted({
            str(self.asset_root / str(entry.get("file")))
            for entry in self._sheets
            if not (self.asset_root / str(entry.get("file"))).is_file()
        })
        return {
            "catalog": str(self.catalog_path),
            "sprite_sheets": len(self._sheets),
            "first_sprite": min(int(s.get("firstspriteid", 0)) for s in self._sheets) if self._sheets else None,
            "last_sprite": max(int(s.get("lastspriteid", 0)) for s in self._sheets) if self._sheets else None,
            "missing_files": missing_files,
            "complete": bool(self._sheets) and not missing_files,
        }

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics)
