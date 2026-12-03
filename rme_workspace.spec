# -*- mode: python ; coding: utf-8 -*-
"""Reproducible RME Alpha AI onedir package for Windows and Linux."""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

ROOT = Path(SPECPATH).resolve()
CORE_ROOT = ROOT / "vendor" / "agente_rme"
if not (CORE_ROOT / "core" / "editor" / "workspace_agent_service.py").is_file():
    raise SystemExit(
        "Certified Agente RME source is missing. Checkout the pinned repository "
        "into vendor/agente_rme before building."
    )

datas = [
    (str(ROOT / "resources"), "resources"),
    (str(ROOT / "ReleaseNotes.md"), "."),
]
datas += collect_data_files("core")
hiddenimports = collect_submodules("core") + collect_submodules("lupa")
binaries = collect_dynamic_libs("lupa")

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT), str(CORE_ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RME_Alpha_AI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(ROOT / "resources" / "rmeAIstudio.ico") if sys.platform == "win32" else None,
    contents_directory="_internal",
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="RME_Alpha_AI",
)
