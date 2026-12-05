#!/usr/bin/env python3
"""Rebuild the local Planner knowledge database from vendored sources.

The generated ``RME_PLANNER_KNOWLEDGE.sqlite3`` is about 130 MB, which exceeds
GitHub's 100 MB per-file limit, so it is not committed. This helper rebuilds it
from the appearance metadata, material manifests, reference corpus and the
other catalogs that *are* vendored in the repository.

The build also needs the official world map, which is not redistributed in the
repository because it is about 185 MB. Provide it with ``--world-otbm`` or the
``RME_WORLD_OTBM`` environment variable. The optional sidecars
(``world-house.xml``, ``world-monster.xml``, ``world-npc.xml``,
``world-zones.xml``) are read from the same folder when present.

Usage
-----
    python scripts/build_planner_knowledge.py
    python scripts/build_planner_knowledge.py --output D:\\tmp\\knowledge.sqlite3
    python scripts/build_planner_knowledge.py --world-otbm D:\\maps\\world.otbm

The command prints the build report and exits with status 1 when the database
integrity check does not pass.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent

# The engine writes these catalogs in place during the build. Keep the shipped
# copies so a failed rebuild does not leave the repository with a BLOCKED report.
GUARDED_REPORTS = (
    "exports/planner_knowledge/REFERENCE_MAP_CORPUS.json",
    "exports/planner_knowledge/reference_corpus_state.json",
    "exports/planner_knowledge/WORLD_TOWN_SCAN_REPORT.json",
    "exports/planner_visual_memory/WORLD_NAMED_ANCHORS.json",
)


def _snapshot_reports(root: Path) -> dict[Path, bytes]:
    snapshot: dict[Path, bytes] = {}
    for relative in GUARDED_REPORTS:
        path = root / relative
        if path.is_file():
            snapshot[path] = path.read_bytes()
    return snapshot


def _restore_reports(snapshot: dict[Path, bytes]) -> None:
    for path, payload in snapshot.items():
        try:
            if not path.is_file() or path.read_bytes() != payload:
                path.write_bytes(payload)
                print(f"Restored {path}", file=sys.stderr)
        except OSError as exc:
            print(f"Could not restore {path}: {exc}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--root",
        default=str(ROOT),
        help="Repository or Agente RME root that owns the source catalogs (default: repository root).",
    )
    parser.add_argument(
        "--output",
        default="",
        help="Destination database path (default: <root>/exports/planner_knowledge/RME_PLANNER_KNOWLEDGE.sqlite3).",
    )
    parser.add_argument(
        "--world-otbm",
        default="",
        help="Path to the official world.otbm (default: RME_WORLD_OTBM or <root>/projects/world/world.otbm).",
    )
    args = parser.parse_args(argv)

    if args.world_otbm:
        world_path = Path(args.world_otbm).expanduser().resolve()
        if not world_path.is_file():
            print(f"World map not found: {world_path}", file=sys.stderr)
            return 2
        os.environ["RME_WORLD_OTBM"] = str(world_path)

    root = Path(args.root).expanduser().resolve()
    if not (root / "core" / "world_generator" / "planner_knowledge_database.py").is_file():
        print(f"Certified engine not found under {root}", file=sys.stderr)
        return 2

    sys.path.insert(0, str(root))
    from core.world_generator.planner_knowledge_database import PlannerKnowledgeDatabase

    database_path = (
        Path(args.output).expanduser().resolve()
        if args.output
        else root / "exports" / "planner_knowledge" / "RME_PLANNER_KNOWLEDGE.sqlite3"
    )
    database_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"Source root: {root}")
    print(f"Database:   {database_path}")
    snapshot = _snapshot_reports(root)
    report = PlannerKnowledgeDatabase(database_path).build(root)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if report.get("status") != "PASS":
        _restore_reports(snapshot)
        print("Knowledge database build did not pass its integrity check.", file=sys.stderr)
        return 1
    print("Knowledge database rebuilt successfully.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
