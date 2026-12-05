"""Single owner for locating appearances-*.dat (any version, no fixed name).

Authority order (wiki: appearances-*.dat owns flags, no filename is pinned):
explicit path, ``RME_AGENT_APPEARANCES_PATH``, exactly one
``appearances-*.dat`` under ``<root>/assets`` or ``<root>/cache``
(complete client layouts), then a ranked recursive scan preferring
``assets/`` over ``cache/``. Returns None when nothing is found so callers
keep their fail-closed behavior.
"""

from __future__ import annotations

import os
from pathlib import Path


def resolve_appearances_dat(
    root: str | Path, explicit: str | Path | None = None
) -> Path | None:
    if explicit is not None:
        return Path(explicit).expanduser()
    override = os.environ.get("RME_AGENT_APPEARANCES_PATH", "").strip()
    if override:
        return Path(override).expanduser()
    base = Path(root).expanduser()
    for scope in (base / "assets", base / "cache"):
        try:
            direct = sorted(scope.glob("appearances-*.dat"))
        except OSError:
            continue
        if len(direct) == 1:
            return direct[0]
    try:
        found: dict[str, Path] = {}
        for candidate in base.rglob("appearances-*.dat"):
            try:
                if candidate.is_file():
                    found.setdefault(str(candidate.resolve()), candidate)
            except OSError:
                continue
        if found:
            def rank(path: Path) -> tuple[int, int]:
                parts = {part.lower() for part in path.parts}
                priority = 0 if "assets" in parts else (1 if "cache" in parts else 2)
                return (priority, len(path.parts))

            return sorted(found.values(), key=rank)[0]
    except OSError:
        pass
    return None
