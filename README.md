<p align="center">

# 🗺️ RME Alpha AI

[![Version](https://img.shields.io/badge/version-v1.0.6--alpha-blue?style=for-the-badge&logo=github)](ReleaseNotes.md)
[![License](https://img.shields.io/badge/license-MIT-green?style=for-the-badge)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11--3.14-yellow?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![PySide6](https://img.shields.io/badge/PySide6-6.8%2B-orange?style=for-the-badge&logo=qt&logoColor=white)](https://doc.qt.io/qtforpython/)
[![Platform](https://img.shields.io/badge/platform-Windows-0078D4?style=for-the-badge)](https://www.microsoft.com/windows)

**An AI-powered map editor and assistant for OpenTibia.**
*The classic Remere's Map Editor workflow, rebuilt with semantic planning, visual validation and RME visual parity.*

</p>

---

## Contents

- [What is RME Alpha AI?](#what-is-rme-alpha-ai)
- [Features](#features)
- [Requirements](#requirements)
- [Repository layout](#repository-layout)
- [Getting started](#getting-started)
- [Client assets](#client-assets)
- [Planner knowledge database](#planner-knowledge-database)
- [Building the executable](#building-the-executable)
- [Tests](#tests)
- [Command line tools](#command-line-tools)
- [Troubleshooting](#troubleshooting)
- [Security](#security)
- [License](#license)

---

## What is RME Alpha AI?

RME Alpha AI is an early-stage OpenTibia map editor that combines the classic
Remere's Map Editor (RME) workflow with a local AI planner. It opens and edits
OTBM maps, renders the official client appearance data, and can generate or
validate map structures through a semantic planning pipeline.

Everything runs locally. No map data is uploaded by the editor itself.

## Features

- **RME-compatible editing** — OTBM import/export, terrain/tileset/sprite palette,
  auto-bordering, house and spawn tooling.
- **Official appearance rendering** — reads the client `appearances-*.dat` and
  `sprites-*.bmp.lzma` packs directly.
- **Semantic planner** — biome, house, spawn and quest planning backed by a
  local SQLite knowledge base and an optional LLM provider.
- **Visual validation** — preview and comparison passes for RME visual parity.
- **Lua subcore** — sandboxed Lua scripting with atomic undo.
- **MCP server** — exposes editor operations to external AI agents.
- **100% local by default** — network access is only used by optional AI
  providers and the update check.

## Requirements

### Required

| Component | Minimum | Notes |
| --- | --- | --- |
| Operating system | Windows 10/11 64-bit | The build script targets Windows. |
| Python | 3.11 | 3.11 – 3.14 supported; verified with **3.14.10**. |
| pip | Latest | `python -m pip install --upgrade pip` |
| Disk space | ~2 GB | Includes dependencies and the build output. |
| RAM | 8 GB | 16 GB recommended for large maps and planning. |

> Use a 64-bit Python interpreter. 32-bit builds cannot load the large sprite
> packs used by the renderer.

### Python dependencies

All dependencies are declared in [`requirements.txt`](requirements.txt):

- `PySide6` — Qt 6 GUI.
- `requests`, `lupa`, `PyYAML`, `psutil`, `py7zr`, `Pillow`, `numpy`,
  `defusedxml` — engine runtime.
- `matplotlib` — optional autonomous visual diagnostics.
- `PyInstaller` — packaging.

### Optional

- **Tibia 15.x client assets** — required to start the editor and render
  sprites (see [Client assets](#client-assets)).
- **Planner knowledge database** — required for full Planner features (see
  [Planner knowledge database](#planner-knowledge-database)).
- **LLM provider** — Ollama or an OpenAI-compatible endpoint for the AI
  assistant. The editor works without it.

## Repository layout

```text
.
├── main.py                     # editor entry point
├── mainwindow.py               # Qt main window
├── rme_workspace.spec          # PyInstaller onedir spec
├── build_release.py            # staging + promotion build script
├── requirements.txt
├── core/                       # vendored certified Agente RME engine
├── rme_rendering/              # vendored RME rendering tables
├── rme_alpha/                  # workspace AI/DSL/brush layer
├── workspace_core/             # adapter, startup, rendering, IPC
├── panels/ viewport/ widgets/  # Qt UI packages
├── mcp_server_core/            # modular MCP server
├── resources/                  # materials, icons, versioned data tables
├── assets/                     # appearance metadata (client sprites are external)
├── data/ config/ templates/    # engine data and configuration
├── projects/                   # Canary sources, reference maps and project data
├── exports/planner_knowledge/  # curated planner seeds (knowledge DB is optional)
├── runtime_hooks/              # PyInstaller Qt DLL hook
├── scripts/                    # build, release and smoke-test utilities
└── tests/                      # pytest suite
```

## Getting started

```powershell
# 1. Clone the repository
git clone https://github.com/ricker72/RME-Alpha-AI.git
cd RME-Alpha-AI

# 2. Create an isolated environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 3. Install dependencies
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

# 4. Run the editor from source
python main.py
```

On the first run the editor asks for your language and for the client assets
folder. On later runs it reads the saved configuration from
`%APPDATA%\Agente RME\RME Workspace\startup_assets.json`.

## Client assets

The repository does **not** redistribute Tibia client sprites (they are
proprietary). To start and render the editor you need a Tibia **15.33** assets
folder that contains:

```text
assets/
├── catalog-content.json
├── appearances-*.dat
├── sprites-*.bmp.lzma
├── minimap-*.bmp.lzma
├── satellite-*.bmp.lzma
└── subarea-*.bmp.lzma
```

The startup validator checks this folder **before** the main window is created.
If the folder is missing or incomplete, the editor shows the asset setup dialog
and exits when it is cancelled. Point the dialog at a complete folder, or set
the environment variable before starting:

```powershell
$env:RME_AGENT_ASSET_PATH = "C:\path\to\tibia-15.33\assets"
python main.py
```

The startup validator reports the appearance count and the number of sprite
sheets found. If the assets are missing, the editor shows the
`PMX-07-ASSET-BLOCKER` message instead of rendering sprites.

Material XML (`materials.xml`, `brushs.xml`, `borders.xml`, `tilesets.xml`) is
already vendored under `resources/materials/`. Override it only if you need a
different client version:

```powershell
$env:RME_MATERIAL_ROOT = "C:\path\to\materials"
```

## Planner knowledge database

The full `RME_PLANNER_KNOWLEDGE.sqlite3` database is about **130 MB**, which is
above GitHub's 100 MB per-file limit, so it is not committed. The repository
ships the reference corpus and the curated experience seed instead.

For full Planner features, place the knowledge database here before running or
building:

```text
exports\planner_knowledge\RME_PLANNER_KNOWLEDGE.sqlite3
```

If the file is absent, the editor still starts and the Planner automatically
falls back to direct experience mode. The build script bundles the database
automatically when it is present.

The appearance catalogs (`APPEARANCE_RENDER_CATALOG.json` and
`APPEARANCE_ITEM_CATALOG.json`) are derived from the bundled appearance
metadata and ship with the repository, so the rebuild reproduces item and
sprite knowledge without the client sprite packs.

To rebuild it from the vendored catalogs (appearance metadata, materials,
reference corpus), run:

```powershell
python scripts\build_planner_knowledge.py --world-otbm "C:\path\to\world.otbm"
```

The build also needs the official Tibia world map (`world.otbm`, about 185 MB),
which is **not** redistributed with this repository. You can pass it with
`--world-otbm`, set the `RME_WORLD_OTBM` environment variable, or copy it to
`projects\world\world.otbm`. Optional sidecars such as `world-house.xml`,
`world-monster.xml`, `world-npc.xml` and `world-zones.xml` are picked up from the
same folder when present.

The command writes `exports\planner_knowledge\RME_PLANNER_KNOWLEDGE.sqlite3`
and prints a JSON report. It exits with status 1 if the SQLite integrity check
does not pass, in which case the previous database is preserved.

## Building the executable

The supported build produces a self-contained `onedir` distribution:

```powershell
python build_release.py
```

Result:

```text
dist_current\
└── RME_Alpha_AI\
    ├── RME_Alpha_AI.exe
    └── _internal\...
```

The script:

1. Zips the curated Planner experience database (if present).
2. Runs PyInstaller with [`rme_workspace.spec`](rme_workspace.spec).
3. Removes stale `build*` / `dist*` artifacts.
4. Promotes the staging build to `dist_current\RME_Alpha_AI\`.
5. Writes `RELEASE_VERSION_RECOMMENDATION.txt` and the GitHub release text.

The spec is portable: it resolves the engine from the repository root. To build
against a different engine checkout, set:

```powershell
$env:RME_AGENT_CORE_PATH = "C:\path\to\agente_rme"
```

### Optional user install deployment

To copy the build into a separate install folder and produce a release zip:

```powershell
$env:RME_USER_INSTALL_DIR = "C:\Users\<you>\RME Alpha AI"
python build_release.py --deploy-user
```

The script refuses to deploy inside the source repository.

## Tests

```powershell
python -m pytest tests -q
```

Some integration tests require a controlled OTBM fixture or the full client
assets; they skip automatically when a fixture is missing. To run the
project's own smoke checks:

```powershell
python scripts\smoke_test.py
python scripts\smoke_test_brushes.py
```

## Command line tools

```powershell
# Batch map operations
python rme_batch_cli.py --help

# Interactive CLI
python rme_cli.py --help

# MCP server (stdio)
python mcp_server.py
```

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `Certified Agente RME runtime not found` | The vendored `core/` is missing. Restore it or set `RME_AGENT_CORE_PATH`. |
| `PMX-07-ASSET-BLOCKER` | Point `RME_AGENT_ASSET_PATH` at a complete client assets folder. |
| `Planner database server did not become ready` | Add `RME_PLANNER_KNOWLEDGE.sqlite3` or ignore it; the editor falls back to experience mode. |
| Qt platform plugin / DLL errors | Reinstall `PySide6` with `python -m pip install --force-reinstall PySide6`. |
| Build cannot find a module | Activate the virtual environment and run `python -m pip install -r requirements.txt` again. |
| Antivirus blocks the packaged `.exe` | The PyInstaller bootloader is often flagged; sign the binary or whitelist the folder. |

Logs are written to the workspace log directory (`configure_logging()` in
`workspace_core/logging_setup.py`). Startup phases are logged as
`STARTUP_BEGIN`, `ASSET_VALIDATION`, `SETUP_DIALOG` and
`CORE_PROGRESSIVE_INITIALIZATION_READY`.

## Security

- Credentials must come from environment variables or the Windows secret store
  (`windows_secret_store.py`), never from source files.
- Run the repository secret scan before publishing:

  ```powershell
  python scripts\secret_guard.py --path .
  ```

- The MCP server binds to loopback only and requires a per-session token.
- Report vulnerabilities privately instead of opening a public issue.

## License

The source code is released under the [MIT License](LICENSE).

Tibia client assets, map files, and third-party trademarks are **not** covered
by this license and are not distributed with the repository.
