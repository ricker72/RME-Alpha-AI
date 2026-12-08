# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for the RME Alpha AI workspace (onedir build).

Layout contract
---------------
* ``EXE(..., exclude_binaries=True)`` produces only the bootloader; the
  ``COLLECT`` step owns every binary/data file (PyInstaller 6 onedir rules).
* The certified Agente RME engine (``core`` + ``rme_rendering``) is vendored at
  the repository root.  ``RME_AGENT_CORE_PATH`` can point at another checkout,
  which is only needed for engine development.
* At runtime ``workspace_core.runtime.resolve_certified_core_root`` returns
  ``sys._MEIPASS`` in frozen mode, so the engine packages must live in the
  bundle.
* Non-Python runtime data (resources, client asset metadata, RME data tables,
  Canary ``items.xml`` and optional planner knowledge) is copied into
  ``_internal``.  Optional files are skipped when absent so the build works on
  a clean checkout.
"""

from __future__ import annotations

import os

from PyInstaller.utils.hooks import collect_data_files, collect_submodules


# ``__file__`` is not defined in PyInstaller's spec namespace; SPECPATH is.
ROOT = os.path.abspath(globals().get("SPECPATH") or os.getcwd())
AGENTE_ROOT = os.path.abspath(os.environ.get("RME_AGENT_CORE_PATH") or ROOT)

# The build interpreter must resolve ``core`` to the vendored engine, never to
# a stale editable install.  PathFinder runs before editable finders.
import sys

sys.path.insert(0, ROOT)
sys.path.insert(0, AGENTE_ROOT)

block_cipher = None


def _tree(source: str, target: str, datas: list[tuple[str, str]]) -> None:
    """Append a directory or file to the datas list when it exists."""
    if os.path.exists(source):
        datas.append((source, target))


# ---------------------------------------------------------------------------
# Hidden imports
# ---------------------------------------------------------------------------
hiddenimports = [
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

# Certified Agente RME engine (vendored at AGENTE_ROOT).
hiddenimports += ["core", "rme_rendering"]
hiddenimports += collect_submodules("core")
hiddenimports += collect_submodules("rme_rendering")
hiddenimports += collect_submodules("validators")
hiddenimports += collect_submodules("rag")
hiddenimports += ["ollama_client"]

# Workspace subpackages that the UI imports lazily.
hiddenimports += collect_submodules("workspace_core")
hiddenimports += collect_submodules("rme_alpha")
hiddenimports += collect_submodules("generators")
hiddenimports += collect_submodules("schemas")
hiddenimports += [
    "panels",
    "viewport",
    "widgets",
    "scripts.db_to_dataset",
    "scripts.otbm_walk",
    "scripts.enrich_jsonl_to_sqlite",
    "tools.map_remaster_upgrader",
    "schemas.macro_graph",
    "mcp_operations",
    "mcp_tools_registry",
    "mcp_tools_registry_handlers",
    "mcp_security",
]

# Third-party runtime libraries imported inside functions.
hiddenimports += ["lupa"]
hiddenimports += collect_submodules("lupa")
hiddenimports += ["yaml", "py7zr", "psutil", "defusedxml", "PIL", "numpy", "requests"]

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

# Live web viewer served by workspace_core.live_web_server; it lives in the repo
# so it must be bundled even when RME_AGENT_CORE_PATH points elsewhere.
_tree(os.path.join(ROOT, "assets", "web_live"), "assets/web_live", datas)

# Data read relative to the frozen ``workspace_core`` package.
_tree(os.path.join(ROOT, "workspace_core", "matrix_snapshot.json"), "workspace_core", datas)
_tree(os.path.join(ROOT, "workspace_core", "data"), "workspace_core/data", datas)

# Appearance catalogs derived from the bundled appearances.dat. The renderer and
# the Planner knowledge rebuild read them from the workspace root.
for name in ("APPEARANCE_RENDER_CATALOG.json", "APPEARANCE_ITEM_CATALOG.json"):
    _tree(os.path.join(AGENTE_ROOT, name), ".", datas)

# Vendored certified engine runtime data. ``core`` resolves these relative to
# ``__file__.parents[N]`` which is ``_MEIPASS`` in the frozen bundle.
_tree(os.path.join(AGENTE_ROOT, "assets"), "assets", datas)
_tree(os.path.join(AGENTE_ROOT, "data"), "data", datas)
_tree(os.path.join(AGENTE_ROOT, "config"), "config", datas)
_tree(os.path.join(AGENTE_ROOT, "templates"), "templates", datas)
_tree(os.path.join(AGENTE_ROOT, "blueprints"), "blueprints", datas)
_tree(os.path.join(AGENTE_ROOT, "lua"), "lua", datas)
_tree(os.path.join(AGENTE_ROOT, "recursos"), "recursos", datas)
_tree(os.path.join(AGENTE_ROOT, "generators"), "generators", datas)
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

# Planner knowledge is optional in the repository because the full
# RME_PLANNER_KNOWLEDGE.sqlite3 database is larger than GitHub's 100 MB hard
# limit.  Every file that exists is bundled; the Planner degrades to its direct
# experience fallback when the knowledge database is absent.
planner_knowledge = os.path.join(AGENTE_ROOT, "exports", "planner_knowledge")
for name in (
    "RME_PLANNER_KNOWLEDGE.sqlite3",
    "RME_PLANNER_EXPERIENCE.sqlite3",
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

# Ship release metadata so build_release.py can deploy it next to the binary.
_tree(os.path.join(ROOT, "ReleaseNotes.md"), ".", datas)
_tree(os.path.join(ROOT, "LICENSE"), ".", datas)

# ---------------------------------------------------------------------------
# Analysis
# ---------------------------------------------------------------------------
a = Analysis(
    ["main.py"],
    pathex=[ROOT, AGENTE_ROOT],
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

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="RME_Alpha_AI",
)
