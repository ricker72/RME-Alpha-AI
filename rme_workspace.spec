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

sys.path.insert(0, str(CORE_ROOT))

required_core_resources = (
    CORE_ROOT / "APPEARANCE_ITEM_CATALOG.json",
    CORE_ROOT / "APPEARANCE_RENDER_CATALOG.json",
    CORE_ROOT / "data" / "rme_connected_item_tables.json",
    CORE_ROOT / "data" / "rme_ground_border_table.json",
)
missing_core_resources = [str(path) for path in required_core_resources if not path.is_file()]
if missing_core_resources:
    raise SystemExit(
        "Certified Agente RME package data is incomplete: "
        + ", ".join(missing_core_resources)
    )

snapshot_path = ROOT / "workspace_core" / "matrix_snapshot.json"
if not snapshot_path.is_file():
    raise SystemExit(
        "Matrix Audit snapshot missing. Generate it before running PyInstaller."
    )

datas = [
    (str(ROOT / "resources"), "resources"),
    (str(ROOT / "ReleaseNotes.md"), "."),
    (str(snapshot_path), "workspace_core"),
]
# Core's connected-item tables are outside the Python package and are resolved
# from the frozen application's _MEIPASS root at runtime.
for resource in (CORE_ROOT / "data").rglob("*"):
    if resource.is_file():
        datas.append((str(resource), resource.relative_to(CORE_ROOT).parent.as_posix()))
for resource in required_core_resources[:2]:
    datas.append((str(resource), "."))
datas += collect_data_files("core")
datas += collect_data_files("rme_rendering")
hiddenimports = (
    collect_submodules("core")
    + collect_submodules("rme_rendering")
    + collect_submodules("lupa")
)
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
