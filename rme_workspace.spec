# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the RME Alpha AI workspace (onedir build).

Layout contract
---------------
* ``EXE(..., exclude_binaries=True)`` produces only the bootloader; the
  ``COLLECT`` step owns every binary/data file (PyInstaller 6 onedir rules).
* The certified Agente RME engine (``core`` + ``rme_rendering``) is bundled
  from ``RME_AGENT_CORE_PATH`` (default: the user's agente_rme checkout).
  At runtime ``workspace_core.runtime.resolve_certified_core_root`` returns
  ``sys._MEIPASS`` in frozen mode, so the packages must live in the bundle.
* Non-Python runtime data (resources, client assets, RME data tables,
  Canary items.xml and planner knowledge) is copied into ``_internal``.
"""

from __future__ import annotations

import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules


# ``__file__`` is not defined in PyInstaller's spec namespace; SPECPATH is.
ROOT = os.path.abspath(globals().get("SPECPATH") or os.getcwd())
AGENTE_ROOT = os.path.abspath(os.environ.get(
    "RME_AGENT_CORE_PATH",
    ROOT,
))
PYSIDE6_SITE_PACKAGES = os.path.join(sys.prefix, "Lib", "site-packages")

# The build interpreter must resolve ``core`` to the certified Agente RME
# checkout, never to a stale editable install.  PathFinder runs before the
# editable finders, so prepending the root wins.
sys.path.insert(0, ROOT)
sys.path.insert(0, AGENTE_ROOT)
if os.path.isdir(os.path.join(PYSIDE6_SITE_PACKAGES, "PySide6")):
    sys.path.insert(0, PYSIDE6_SITE_PACKAGES)

block_cipher = None


def _tree(source: str, target: str, datas: list[tuple[str, str]]) -> None:
    """Append a directory or file to the datas list when it exists."""
    if os.path.exists(source):
        datas.append((source, target))


# ---------------------------------------------------------------------------
# Hidden imports
# ---------------------------------------------------------------------------
hiddenimports = [
    "mcp_server",
    "PySide6",
    "PySide6.QtCore",
    "PySide6.QtGui",
    "PySide6.QtWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtPrintSupport",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
]
hiddenimports += collect_submodules("PySide6.QtCore")
hiddenimports += collect_submodules("PySide6.QtGui")
hiddenimports += collect_submodules("PySide6.QtWidgets")
hiddenimports += collect_submodules("PySide6.QtNetwork")

# Certified Agente RME engine (must be importable from AGENTE_ROOT).
hiddenimports += ["core", "rme_rendering"]
hiddenimports += collect_submodules("core")
hiddenimports += collect_submodules("rme_rendering")

# Workspace subpackages that the UI imports lazily.
hiddenimports += collect_submodules("workspace_core")
hiddenimports += [
    "rme_alpha.brushes_catalog",
    "rme_alpha.dsl_validator",
    "rme_alpha.dsl_executor",
    "rme_alpha.context_injection",
    "rme_alpha.prompt_templates",
    "rme_alpha.biome_definitions",
    "rme_alpha.urban_zoning",
    "rme_alpha.structural_templates",
    "rme_alpha.ground_transitions",
    "rme_alpha.spawn_ecosystem",
    "scripts.db_to_dataset",
]

# Optional runtime libraries imported inside functions.
hiddenimports += ["lupa"]
hiddenimports += collect_submodules("lupa")
hiddenimports += ["yaml", "py7zr", "psutil", "defusedxml", "PIL", "requests"]

# ---------------------------------------------------------------------------
# Data files
# ---------------------------------------------------------------------------
datas: list[tuple[str, str]] = []

# PySide6 package data (Qt plugins/translations are also handled by the
# PyInstaller PySide6 hooks; collecting explicitly keeps this spec self-contained).
for data_file in collect_data_files("PySide6"):
    datas.append(data_file)

# Workspace runtime resources (materials, versioned data trees, icons, fonts,
# creatures, NPC/script templates, fingerprints, ground corpus).
_tree(os.path.join(ROOT, "resources"), "resources", datas)

# Data read relative to the frozen ``workspace_core`` package.
_tree(os.path.join(ROOT, "workspace_core", "matrix_snapshot.json"), "workspace_core", datas)
_tree(os.path.join(ROOT, "workspace_core", "data"), "workspace_core/data", datas)

# Certified Agente RME runtime data. ``core`` resolves these relative to
# ``__file__.parents[N]`` which is ``_MEIPASS`` in the frozen bundle.
_tree(os.path.join(AGENTE_ROOT, "assets"), "assets", datas)
_tree(os.path.join(AGENTE_ROOT, "data"), "data", datas)
_tree(os.path.join(AGENTE_ROOT, "config"), "config", datas)
_tree(
    os.path.join(
        AGENTE_ROOT,
        "projects",
        "canary-extracted",
        "canary-map-editor-v4.0-windows",
        "data",
        "items",
    ),
    "projects/canary-extracted/canary-map-editor-v4.0-windows/data/items",
    datas,
)
_tree(
    os.path.join(AGENTE_ROOT, "exports", "planner_visual_memory"),
    "exports/planner_visual_memory",
    datas,
)

# Planner knowledge: bundled read-only knowledge DB plus reference corpus.
planner_knowledge = os.path.join(AGENTE_ROOT, "exports", "planner_knowledge")
for name in (
    "RME_PLANNER_KNOWLEDGE.sqlite3",
    "REFERENCE_MAP_CORPUS.json",
    "reference_corpus_state.json",
):
    _tree(os.path.join(planner_knowledge, name), "exports/planner_knowledge", datas)

# build_release.py zips the curated experience DB and points this env var at
# it; the frozen Planner restores it on first use.
seed_zip = os.environ.get("RME_EXPERIENCE_SEED_ZIP", "").strip()
if seed_zip and os.path.isfile(seed_zip):
    datas.append((seed_zip, "exports/planner_knowledge"))
elif os.path.isfile(os.path.join(planner_knowledge, "RME_PLANNER_EXPERIENCE.sqlite3.zip")):
    datas.append((
        os.path.join(planner_knowledge, "RME_PLANNER_EXPERIENCE.sqlite3.zip"),
        "exports/planner_knowledge",
    ))

# Bundle-root resources verified by ``main.py --self-test``.
for _root_resource in (
    "APPEARANCE_ITEM_CATALOG.json",
    "APPEARANCE_RENDER_CATALOG.json",
    "ReleaseNotes.md",
):
    _tree(os.path.join(ROOT, _root_resource), ".", datas)

# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------
a = Analysis(
    ["main.py"],
    pathex=[ROOT, AGENTE_ROOT, PYSIDE6_SITE_PACKAGES],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[os.path.join(ROOT, "runtime_hooks", "qt_dll_path.py")],
    excludes=[
        "tests",
        "pytest",
        "mypy",
        "black",
        "ruff",
        "flake8",
        "pandas",
        "scipy",
        "torch",
        "transformers",
        "sentence_transformers",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="RME_Alpha_AI",
    icon=os.path.join(ROOT, "resources", "rmeAIstudio.ico"),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

# Separate console-subsystem executable for MCP clients. STDIO transports need
# inherited stdin/stdout handles; the GUI executable uses the windowed loader.
mcp_analysis = Analysis(
    ["mcp_stdio_proxy.py"],
    pathex=[ROOT],
    binaries=[],
    datas=[],
    hiddenimports=["windows_secret_store"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=None,
    noarchive=False,
)
mcp_pyz = PYZ(mcp_analysis.pure, mcp_analysis.zipped_data, cipher=None)
mcp_exe = EXE(
    mcp_pyz,
    mcp_analysis.scripts,
    [],
    exclude_binaries=True,
    name="RME_Alpha_AI_MCP",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    mcp_exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    mcp_analysis.binaries,
    mcp_analysis.zipfiles,
    mcp_analysis.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="RME_Alpha_AI",
)
