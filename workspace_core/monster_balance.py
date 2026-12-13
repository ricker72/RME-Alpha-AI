"""Optional, provenance-bearing monster level balance catalog."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class MonsterBalance:
    name: str
    min_level: int
    max_level: int
    source: str

    def matches(self, level: int) -> bool:
        return self.min_level <= int(level) <= self.max_level


@dataclass(frozen=True)
class MonsterBalanceSnapshot:
    entries: tuple[MonsterBalance, ...]
    source: str | None
    diagnostics: tuple[str, ...]


def load_monster_balance(path: str | Path | None = None) -> MonsterBalanceSnapshot:
    raw_path = str(path or os.environ.get("RME_MONSTER_BALANCE_PATH", "")).strip()
    if not raw_path:
        return MonsterBalanceSnapshot((), None, ("No certified monster balance source configured",))
    source_path = Path(raw_path).expanduser()
    try:
        payload: Any = json.loads(source_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return MonsterBalanceSnapshot((), str(source_path), (f"Monster balance source unavailable: {exc}",))
    rows = payload.get("monsters", payload) if isinstance(payload, dict) else payload
    if not isinstance(rows, list):
        return MonsterBalanceSnapshot((), str(source_path), ("Monster balance must be a JSON list or {monsters: [...]}",))
    entries: list[MonsterBalance] = []
    diagnostics: list[str] = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            diagnostics.append(f"entry {index} ignored: not an object")
            continue
        name = str(row.get("name", "")).strip()
        try:
            minimum = int(row["min_level"])
            maximum = int(row["max_level"])
        except (KeyError, TypeError, ValueError):
            diagnostics.append(f"entry {index} ignored: min_level/max_level required")
            continue
        if not name or minimum < 0 or maximum < minimum:
            diagnostics.append(f"entry {index} ignored: invalid name or level range")
            continue
        entries.append(MonsterBalance(name, minimum, maximum, str(row.get("source", source_path))))
    return MonsterBalanceSnapshot(tuple(entries), str(source_path), tuple(diagnostics))
