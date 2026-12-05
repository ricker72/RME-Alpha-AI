#!/usr/bin/env python3
"""Benchmark de arranque: fases cronometradas con presupuesto total.

Uso:
    python scripts/startup_bench.py [--budget 15.0]

Mide imports, validación de assets, engine y construcción de la ventana
(offscreen). Sale 1 si el total supera el presupuesto. Referencia medida
antes de optimizar: ~22.4s (ventana 18s).
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

BUDGET_SECONDS = 15.0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--budget", type=float, default=BUDGET_SECONDS)
    args = parser.parse_args()

    phases: list[tuple[str, float]] = []
    wall_start = time.perf_counter()

    step = time.perf_counter()
    from workspace_core.startup import (
        AssetValidator,
        StartupConfigStore,
        validate_startup_config,
    )
    phases.append(("imports_startup", time.perf_counter() - step))

    step = time.perf_counter()
    result = validate_startup_config(StartupConfigStore(), AssetValidator())
    phases.append(("validate_assets", time.perf_counter() - step))

    step = time.perf_counter()
    from workspace_core.adapter import load_core_engine
    phases.append(("import_adapter", time.perf_counter() - step))

    step = time.perf_counter()
    engine = load_core_engine(start_progressive=False)
    phases.append(("load_core_engine", time.perf_counter() - step))

    step = time.perf_counter()
    from PySide6.QtWidgets import QApplication
    app = QApplication([])  # noqa: F841
    phases.append(("qapplication", time.perf_counter() - step))

    step = time.perf_counter()
    from mainwindow import RmeWorkspaceMainWindow
    phases.append(("import_mainwindow", time.perf_counter() - step))

    step = time.perf_counter()
    window = RmeWorkspaceMainWindow(engine)  # noqa: F841
    phases.append(("construct_window", time.perf_counter() - step))

    total = time.perf_counter() - wall_start
    print(f"assets_ok={result.ok}")
    for name, seconds in phases:
        print(f"  {name}: {seconds:.2f}s")
    print(f"TOTAL: {total:.2f}s (presupuesto: {args.budget:.1f}s)")
    if total > args.budget:
        print("FUERA DE PRESUPUESTO", file=sys.stderr)
        return 1
    print("DENTRO DE PRESUPUESTO")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
