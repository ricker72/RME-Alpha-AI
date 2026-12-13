"""Scan one or more reference OTBMs into the procedural learning catalog."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core.world_generator.reference_learning_tool import ReferenceLearningTool


def main() -> int:
    parser = argparse.ArgumentParser(description="Scan OTBM references for procedural map learning")
    parser.add_argument("maps", nargs="+", type=Path, help="OTBM files to scan")
    parser.add_argument("--root", type=Path, default=Path("."), help="RME workspace root")
    args = parser.parse_args()
    result = ReferenceLearningTool(args.root).scan_many(args.maps)
    print(json.dumps(result, indent=2))
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
