#!/usr/bin/env python3
"""Genera workspace_core/matrix_snapshot.json para el .exe congelado.

PyInstaller empaqueta los .py en el archivo PYZ: el Matrix audit no
puede escanear fuentes sueltas dentro del bundle. Este script corre el
escaneo en el repo y guarda el snapshot que el HUD usa como fallback
(ver matrix_audit.scan_with_fallback). Correr antes de cada build.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from workspace_core.matrix_audit import save_snapshot, scan_codebase


def main() -> int:
    report = scan_codebase(ROOT)
    if not report.files_scanned:
        print("ERROR: escaneo vacío, no se escribió snapshot")
        return 1
    dest = save_snapshot(report)
    print(f"OK: {dest} ({report.files_scanned} archivos, {report.total_hits} hits)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
