"""Make bundled Qt DLLs discoverable before PySide6 imports QtCore."""

from __future__ import annotations

import os
import sys
from pathlib import Path


if getattr(sys, "frozen", False):
    bundle_root = Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    qt_root = bundle_root / "PySide6"
    # PyInstaller's onedir layout keeps Qt modules in ``PySide6`` while
    # transitive dependencies (ICU, VC runtime, and shiboken) may live at the
    # bundle root or in ``shiboken6``.  Register every deployment-local DLL
    # directory before the first PySide6 import; PATH alone is not sufficient
    # for the Windows loader on recent Python versions.
    dll_directories = [
        qt_root,
        qt_root / "Qt6" / "bin",
        bundle_root / "shiboken6",
        bundle_root,
    ]
    for dll_directory in dll_directories:
        if dll_directory.is_dir():
            os.add_dll_directory(str(dll_directory))
            os.environ["PATH"] = str(dll_directory) + os.pathsep + os.environ.get("PATH", "")
