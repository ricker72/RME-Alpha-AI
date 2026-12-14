"""Import or reprocess a local OTBM/RME JSONL observation source."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.world_generator.map_observation_store import MapObservationStore


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Local .otbm, .jsonl, or .ndjson path")
    parser.add_argument("--reprocess", action="store_true", help="Replay with the current parser/normalizer")
    args = parser.parse_args()
    store = MapObservationStore(Path(__file__).resolve().parents[1])
    report = store.reprocess(args.source) if args.reprocess else store.ingest(args.source)
    print(json.dumps({
        "status": report["status"], "source_label": report["source_label"],
        "source_sha256": report["source_sha256"], "parser_version": report["parser_version"],
        "floors": [{key: floor[key] for key in (
            "floor", "observed_tiles", "known_empty_tiles", "expected_cells",
            "coverage_percent", "unobserved_cells", "coverage_basis",
        )} for floor in report["floors"]],
        "entities": report.get("entities", {}),
        "privacy": report["privacy"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
