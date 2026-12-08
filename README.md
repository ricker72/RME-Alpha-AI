<p align="center">
  <img
    width="100%"
    alt="RME Alpha AI animated banner"
    src="https://capsule-render.vercel.app/api?type=waving&amp;color=0:0D1117,35:4C1D95,70:7C3AED,100:22D3EE&amp;height=260&amp;section=header&amp;text=RME%20Alpha%20AI&amp;fontSize=64&amp;fontColor=FFFFFF&amp;animation=fadeIn&amp;fontAlignY=36&amp;desc=AI-powered%20OpenTibia%20map%20editor&amp;descAlignY=58&amp;descSize=20"
  />
</p>

<p align="center">
  <a href="https://github.com/ricker72/RME-Alpha-AI/releases/latest">
    <img src="https://img.shields.io/github/v/release/ricker72/RME-Alpha-AI?include_prereleases&amp;sort=semver&amp;style=for-the-badge&amp;logo=github&amp;color=7C3AED" alt="Latest release">
  </a>
  <a href="https://github.com/ricker72/RME-Alpha-AI/actions/workflows/ci.yml">
    <img src="https://img.shields.io/github/actions/workflow/status/ricker72/RME-Alpha-AI/ci.yml?branch=main&amp;style=for-the-badge&amp;logo=githubactions&amp;logoColor=white&amp;label=CI" alt="CI status">
  </a>
  <a href="https://github.com/ricker72/RME-Alpha-AI/blob/main/LICENSE">
    <img src="https://img.shields.io/github/license/ricker72/RME-Alpha-AI?style=for-the-badge&amp;color=22C55E" alt="MIT License">
  </a>
  <img src="https://img.shields.io/badge/Python-3.11%20to%203.14-3776AB?style=for-the-badge&amp;logo=python&amp;logoColor=white" alt="Python 3.11 to 3.14">
  <img src="https://img.shields.io/badge/PySide6-6.8%2B-41CD52?style=for-the-badge&amp;logo=qt&amp;logoColor=white" alt="PySide6 6.8+">
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&amp;logo=windows11&amp;logoColor=white" alt="Windows 10 and 11">
</p>

<p align="center">
  <a href="https://github.com/ricker72/RME-Alpha-AI/stargazers">
    <img src="https://img.shields.io/github/stars/ricker72/RME-Alpha-AI?style=flat-square&amp;logo=github&amp;color=F59E0B" alt="GitHub stars">
  </a>
  <a href="https://github.com/ricker72/RME-Alpha-AI/network/members">
    <img src="https://img.shields.io/github/forks/ricker72/RME-Alpha-AI?style=flat-square&amp;logo=github&amp;color=06B6D4" alt="GitHub forks">
  </a>
  <a href="https://github.com/ricker72/RME-Alpha-AI/issues">
    <img src="https://img.shields.io/github/issues/ricker72/RME-Alpha-AI?style=flat-square&amp;logo=github&amp;color=EF4444" alt="Open issues">
  </a>
  <a href="https://github.com/ricker72/RME-Alpha-AI/commits/main">
    <img src="https://img.shields.io/github/last-commit/ricker72/RME-Alpha-AI?style=flat-square&amp;logo=git&amp;color=8B5CF6" alt="Last commit">
  </a>
  <img src="https://img.shields.io/github/repo-size/ricker72/RME-Alpha-AI?style=flat-square&amp;logo=github&amp;color=14B8A6" alt="Repository size">
  <img src="https://img.shields.io/badge/status-alpha-F97316?style=flat-square" alt="Alpha status">
  <img src="https://img.shields.io/badge/privacy-local--first-10B981?style=flat-square&amp;logo=shield&amp;logoColor=white" alt="Local-first">
</p>

<p align="center">
  <a href="https://git.io/typing-svg">
    <img
      alt="Animated project capabilities"
      src="https://readme-typing-svg.demolab.com?font=JetBrains+Mono&amp;weight=600&amp;size=19&amp;duration=2800&amp;pause=900&amp;color=8B5CF6&amp;center=true&amp;vCenter=true&amp;multiline=false&amp;repeat=true&amp;width=800&amp;height=45&amp;lines=Edit+OTBM+maps+with+RME+visual+parity;Plan+biomes%2C+houses%2C+spawns+and+quests+with+AI;Render+official+Tibia+client+appearance+data;Automate+editor+operations+through+MCP;Keep+your+maps+and+workflows+local"

  </a>
</p>

<p align="center">
  <strong>The classic Remere's Map Editor workflow, rebuilt with semantic planning, visual validation and local AI assistance.</strong>
</p>

<p align="center">
  <a href="#overview">Overview</a> •
  <a href="#features">Features</a> •
  <a href="#quick-start">Quick start</a> •
  <a href="#client-assets">Client assets</a> •
  <a href="#planner">AI Planner</a> •
  <a href="#live">Live</a> •
  <a href="#architecture">Architecture</a> •
  <a href="#build">Build</a> •
  <a href="#testing">Testing</a> •
  <a href="#security">Security</a> •
  <a href="#contributing">Contributing</a>
</p>

<p align="center">
  <a href="ReleaseNotes.md">Release notes</a> •
  <a href="CHANGELOG.md">Changelog</a> •
  <a href="MANUAL_USUARIO.md">User manual</a> •
  <a href="docs/ARCHITECTURE.md">Architecture</a> •
  <a href="docs/RME_ALPHA_AI_MCP_INTEGRATION.md">MCP integration</a>
</p>

<a id="overview"></a>

<h2>
  <img src="https://img.shields.io/badge/OVERVIEW-7C3AED?style=for-the-badge" alt="Overview">
</h2>

<pre><code>RME Alpha AI is an experimental OpenTibia map editor that combines the familiar Remere's Map Editor workflow with a local semantic planning system.

It can open, edit and export OTBM maps, render official client appearance data and generate or validate map structures through an AI-assisted planning pipeline.</code></pre>

The project is designed around three principles:

• 🗺️ RME-compatible editing: preserve the workflows map creators already know.
• 🤖 Local AI assistance: plan biomes, houses, spawns and quests without sending map data to an external service by default.
• 🔍 Visual parity: validate generated content against official appearance data and RME rendering behaviour.

[!IMPORTANT]
RME Alpha AI is currently alpha software. Keep backups of production maps and validate exported OTBM files before deploying them to a live server.

[!NOTE]
Everything runs locally by default. Network access is only used when you explicitly configure an optional AI provider or run the update checker.

<p align="center">
  <img
    src="assets/images/rme_agent_ai_banner.png"
    width="920"
    alt="RME Alpha AI interface preview"

</p>

<a id="features"></a>

<h2>
  <img src="https://img.shields.io/badge/CORE_FEATURES-06B6D4?style=for-the-badge" alt="Core features">
</h2>

<pre><code>The editor combines classic OpenTibia map editing, official client rendering, semantic generation, controlled automation and local-first AI workflows.</code></pre>

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>🧭 RME-compatible editing</h3>
      <pre><code>Import and export OTBM maps with terrain, tileset, sprite, house and spawn workflows inspired by Remere's Map Editor.</code></pre>
    </td>
    <td width="50%" valign="top">
      <h3>🤖 Semantic AI Planner</h3>
      <pre><code>Plan biomes, settlements, houses, spawns and quests using a local knowledge base and an optional LLM provider.</code></pre>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🎨 Official appearance rendering</h3>
      <pre><code>Read official appearances-.dat and sprites-.bmp.lzma client files directly for visual parity checks.</code></pre>
    </td>
    <td width="50%" valign="top">
      <h3>🔎 Visual validation</h3>
      <pre><code>Run preview and comparison passes to check generated structures against expected RME rendering behaviour.</code></pre>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🌋 Procedural map generation</h3>
      <pre><code>Coordinate biome, terrain and material generation through deterministic map-generation pipelines.</code></pre>
    </td>
    <td width="50%" valign="top">
      <h3>↩️ Atomic undo</h3>
      <pre><code>Apply Lua and automated operations through controlled transactions that can be reverted safely.</code></pre>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>🔌 MCP server</h3>
      <pre><code>Expose controlled editor operations to compatible external AI agents through a secured local MCP server.</code></pre>
    </td>
    <td width="50%" valign="top">
      <h3>🔐 Local-first security</h3>
      <pre><code>Use loopback-only connections, per-session tokens, environment variables and the Windows secret store.</code></pre>
    </td>
  </tr>
</table>

<details>
<summary><strong>✨ Additional capabilities</strong></summary>

• Terrain, tileset and sprite palettes.
• Automatic border generation.
• House and spawn editing tools.
• Sandboxed Lua scripting.
• Biome and material orchestration.
• Interactive and batch command-line tools.
• Planner experience database.
• Multilingual user interface infrastructure.
• Workspace IPC and runtime metrics.
• Browser-based Live viewer with per-session tokens.
• Human feedback loop stored as a separate learned Planner corpus.
• Contextual region inpainting and map remastering.
• NPC and quest population, layered compilation, ecology and sidecar export.
• PyInstaller-based Windows packaging.
• Smoke tests and automated GitHub workflows.
• Optional OpenAI-compatible or Ollama-backed assistance.

</details>

<a id="requirements"></a>

<h2>
  <img src="https://img.shields.io/badge/SYSTEM_REQUIREMENTS-8B5CF6?style=for-the-badge" alt="System requirements">
</h2>

<pre><code>RME Alpha AI targets modern 64-bit Windows environments and requires a complete Tibia client asset package for sprite rendering.</code></pre>

Component	Minimum	Recommended	Notes
:--	:--	:--	:--
Operating system	Windows 10 64-bit	Windows 11 64-bit	Current build scripts target Windows
Python	3.11	3.14	Python 3.11–3.14 supported
RAM	8 GB	16 GB or more	Large maps and Planner operations use more memory
Disk space	Approximately 2 GB	4 GB or more	Includes dependencies and build output
pip	Current supported version	Latest version	Upgrade before installing dependencies
Client assets	Tibia 15.33 assets	Complete asset package	Required for sprite rendering
Architecture	64-bit	64-bit	32-bit Python cannot load large sprite packs reliably

[!WARNING]
Use a 64-bit Python interpreter. A 32-bit environment cannot reliably load the large sprite packages required by the renderer.

Main Python dependencies

<pre><code>The runtime uses PySide6 for the desktop interface, Lua integration for scripting, Pillow and NumPy for image operations, and PyInstaller for Windows packaging.</code></pre>

Package	Purpose
:--	:--
PySide6	Qt 6 desktop interface
requests	Optional network requests and update checks
lupa	Embedded Lua runtime
PyYAML	YAML configuration
psutil	Process and runtime monitoring
py7zr	7-Zip archive support
Pillow	Image processing
numpy	Numerical and rendering operations
defusedxml	Safer XML processing
matplotlib	Optional visual diagnostics
PyInstaller	Windows application packaging
pytest	Automated test suite

All required runtime dependencies are declared in requirements.txt (requirements.txt) and pyproject.toml (pyproject.toml).

<a id="quick-start"></a>

<h2>
  <img src="https://img.shields.io/badge/QUICK_START-22C55E?style=for-the-badge" alt="Quick start">
</h2>

<pre><code>Clone the repository, create a virtual environment, install dependencies and start the desktop editor from main.py or the Windows launcher.</code></pre>

1. Clone the repository

git clone https://github.com/ricker72/RME-Alpha-AI.git
cd RME-Alpha-AI

2. Create an isolated Python environment

python -m venv .venv
.\.venv\Scripts\Activate.ps1

If PowerShell blocks the activation script for the current session:

Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1

3. Install the dependencies

python -m pip install --upgrade pip
python -m pip install -r requirements.txt

4. Start RME Alpha AI

python main.py

You can also use the Windows launcher:

.\RME_Alpha_AI.bat

On the first run, the application asks for:

1. Your interface language.
2. The location of the Tibia client assets.
3. Optional Planner and AI-provider settings.

The selected asset path is stored under:

%APPDATA%\Agente RME\RME Workspace\startup_assets.json

<a id="client-assets"></a>

<h2>
  <img src="https://img.shields.io/badge/CLIENT_ASSETS-F59E0B?style=for-the-badge" alt="Client assets">
</h2>

<pre><code>Tibia client sprites are proprietary and are not redistributed with this repository. Provide your own complete Tibia 15.33 asset directory before launching the editor.</code></pre>

Required asset structure:

assets/
├── catalog-content.json
├── appearances-*.dat
├── sprites-*.bmp.lzma
├── minimap-*.bmp.lzma
├── satellite-*.bmp.lzma
└── subarea-*.bmp.lzma

The startup validator checks the directory before creating the main window. If the assets are missing or incomplete, the application displays the asset configuration dialog.

Set the asset directory manually

$env:RME_AGENT_ASSET_PATH = "C:\path\to\tibia-15.33\assets"
python main.py

If the files cannot be validated, the application reports:

PMX-07-ASSET-BLOCKER

Override the material definitions

$env:RME_MATERIAL_ROOT = "C:\path\to\materials"
python main.py

[!CAUTION]
Client assets, map files and Tibia trademarks are not covered by this repository's MIT licence.

<a id="planner"></a>

<h2>
  <img src="https://img.shields.io/badge/AI_PLANNER-EC4899?style=for-the-badge" alt="AI Planner">
</h2>

<pre><code>The Planner combines appearance metadata, material definitions, reference data and curated experiences to generate semantic map plans.</code></pre>

The full knowledge database is approximately 130 MB, exceeding GitHub's 100 MB per-file limit. For this reason, it is not committed to the repository.

Place the database at:

exports\planner_knowledge\RME_PLANNER_KNOWLEDGE.sqlite3

If the database is missing, RME Alpha AI still starts and automatically falls back to direct experience mode.

Rebuild the knowledge database

python scripts\build_planner_knowledge.py --world-otbm "C:\path\to\world.otbm"

You can also define the source map through an environment variable:

$env:RME_WORLD_OTBM = "C:\path\to\world.otbm"
python scripts\build_planner_knowledge.py

Or place it at:

projects\world\world.otbm

Optional sidecar files are loaded from the same directory when present:

• world-house.xml
• world-monster.xml
• world-npc.xml
• world-zones.xml

The build process:

1. Loads the vendored appearance catalogs.
2. Reads material and reference data.
3. Processes the supplied world map.
4. Builds a new SQLite knowledge database.
5. Runs an integrity check.
6. Preserves the previous database if validation fails.

Learned feedback corpus

Feedback collected through the Live layer is stored locally and converted into a separate learned database:

exports\planner_knowledge\RME_PLANNER_LEARNED.sqlite3

python scripts\enrich_jsonl_to_sqlite.py exports\planner_knowledge\human_feedback.jsonl

The reference database and the rich APPEARANCE_ITEM_CATALOG.json are protected from accidental overwrite. The learned database is runtime data, is ignored by Git, and never replaces the reference knowledge database.

Optional AI providers

<pre><code>RME Alpha AI can operate without an LLM. Optional AI providers can be configured when semantic interpretation or assistant-driven planning is required.</code></pre>

Supported configuration targets:

• A locally running Ollama instance.
• A compatible local model server.
• An OpenAI-compatible endpoint.

Credentials must be provided through environment variables or the Windows secret store. Do not write API keys directly into source files or configuration committed to Git.

<a id="live"></a>

<h2>
  <img src="https://img.shields.io/badge/LIVE_FEEDBACK-8B5CF6?style=for-the-badge" alt="Live feedback">
</h2>

<pre><code>Share an editing session with a reviewer in the browser while the desktop editor remains the source of truth.</code></pre>

The Live layer is local-first and opt-in:

• Start the browser canvas and WebSocket feed on 127.0.0.1:8765:
  python rme_cli.py --live-web --token "session-token"
• Connect as a spectator to a host:
  python rme_cli.py --spectate HOST:PORT --token "session-token"
• Reviewers receive tile deltas in real time; AI and human edits are recorded separately.
• Feedback notes are stored locally and converted into the learned Planner corpus.

The Live web viewer is shipped in assets/web_live and requires no external service.

<a id="architecture"></a>

<h2>
  <img src="https://img.shields.io/badge/PROJECT_ARCHITECTURE-0EA5E9?style=for-the-badge" alt="Project architecture">
</h2>

<pre><code>The codebase separates UI, workspace services, certified core engine boundaries, rendering, Planner logic, generators, validators and MCP automation.</code></pre>

RME-Alpha-AI/
├── main.py                       # Desktop application entry point
├── mainwindow.py                 # Main Qt window and editor integration
├── app_theme.py                  # Application theme configuration
├── i18n.py                       # Internationalisation infrastructure
│
├── core/                         # Certified vendored RME engine
├── rme_rendering/                # Rendering tables and compatibility layer
├── rme_alpha/                    # AI, DSL and brush workspace layer
├── workspace_core/               # Startup, adapters, rendering and IPC
│
├── panels/                       # Main interface panels
├── viewport/                     # Map viewport implementation
├── widgets/                      # Reusable Qt widgets
│
├── generators/                   # Content and map generators
├── schemas/                      # Shared generation and macro schemas
├── validators/                   # Map and configuration validators
├── rag/                          # Retrieval and knowledge components
├── skills/                       # AI skill definitions
├── blueprints/                   # Generation blueprints
│
├── mcp_server.py                 # MCP server entry point
├── mcp_server_core/              # Modular MCP implementation
├── mcp_security.py               # MCP security controls
├── mcp_operations.py             # Exposed editor operations
├── mcp_tools_registry.py         # Map, blueprint and live MCP tool definitions
│
├── resources/                    # Materials, icons and versioned resources
├── assets/                       # Appearance metadata and project images
├── data/                         # Runtime data
├── config/                       # Configuration
├── templates/                    # Project templates
├── projects/                     # Reference maps and project data
├── exports/                      # Generated Planner data and exports
│
├── scripts/                      # Build, validation and smoke-test scripts
├── runtime_hooks/                # PyInstaller runtime hooks
├── tests/                        # Pytest suite
│
├── build_release.py              # Release build pipeline
├── rme_workspace.spec            # PyInstaller specification
├── requirements.txt              # Python dependencies
└── pyproject.toml                # Package and tool configuration

For deeper technical documentation, see:

• docs/ARCHITECTURE.md (docs/ARCHITECTURE.md)
• PROJECT_ARCHITECTURE_ANALYSIS.md (PROJECT_ARCHITECTURE_ANALYSIS.md)
• MCP_ARCHITECTURE.md (MCP_ARCHITECTURE.md)
• docs/RME_ALPHA_AI_MCP_INTEGRATION.md (docs/RME_ALPHA_AI_MCP_INTEGRATION.md)
• docs/RME-DSL-1.0.md (docs/RME-DSL-1.0.md)

<a id="cli"></a>

<h2>
  <img src="https://img.shields.io/badge/COMMAND_LINE_TOOLS-14B8A6?style=for-the-badge" alt="Command-line tools">
</h2>

<pre><code>RME Alpha AI includes desktop, batch and MCP entry points for interactive editing, scripted map operations and controlled external automation.</code></pre>

Interactive CLI

python rme_cli.py --help

Batch map operations

python rme_batch_cli.py --help

Local MCP server

python mcp_server.py

Live viewer and remote spectating

python rme_cli.py --live-web --token "session-token"
python rme_cli.py --spectate HOST:PORT --token "session-token"

Package command entry points:

Command	Entry point	Purpose
:--	:--	:--
rme-workspace	main:main	Launch the desktop editor
rme-alpha-ai-mcp	mcp_server:main	Start the MCP server
rme-alpha-ai-batch	rme_batch_cli:main	Run batch operations

<a id="build"></a>

<h2>
  <img src="https://img.shields.io/badge/BUILDING_THE_APPLICATION-F97316?style=for-the-badge" alt="Building the application">
</h2>

<pre><code>The supported Windows build produces a self-contained onedir distribution with the curated runtime files required by the editor.</code></pre>

python build_release.py

Expected output:

dist_current/
└── RME_Alpha_AI/
    ├── RME_Alpha_AI.exe
    └── _internal/
        └── ...

The release script:

1. Packages the curated Planner experience database when available.
2. Runs PyInstaller using rme_workspace.spec (rme_workspace.spec).
3. Removes stale build and distribution artifacts.
4. Promotes the staging build to dist_current\RME_Alpha_AI\.
5. Generates the release version recommendation and GitHub release text.

Build against another engine checkout

$env:RME_AGENT_CORE_PATH = "C:\path\to\agente_rme"
python build_release.py

Create a user installation and release archive

$env:RME_USER_INSTALL_DIR = "C:\Users\<you>\RME Alpha AI"
python build_release.py --deploy-user

The build script refuses to deploy the application inside the source repository.

<a id="testing"></a>

<h2>
  <img src="https://img.shields.io/badge/TESTING-10B981?style=for-the-badge" alt="Testing">
</h2>

<pre><code>The repository includes automated tests, smoke tests and a secret guard to validate editor behaviour and prevent sensitive data from entering source control.</code></pre>

Run the automated test suite

python -m pytest tests -q

Run the smoke tests

python scripts\smoke_test.py
python scripts\smoke_test_brushes.py

Some integration tests require complete Tibia client assets or a controlled OTBM fixture. Those tests skip automatically when the required fixture is unavailable.

Run the secret guard

python scripts\secret_guard.py --path .

The repository includes GitHub workflows for:

• Continuous integration.
• Windows builds.
• Release automation.
• Security checks.

<a id="troubleshooting"></a>

<h2>
  <img src="https://img.shields.io/badge/TROUBLESHOOTING-EAB308?style=for-the-badge" alt="Troubleshooting">
</h2>

<pre><code>Most startup issues are related to missing client assets, an incomplete core runtime, incompatible PySide6 installation or a broken Python environment.</code></pre>

Symptom	Likely cause	Recommended action
:--	:--	:--
Certified Agente RME runtime not found	The vendored core/ directory is missing	Restore core/ or set RME_AGENT_CORE_PATH
PMX-07-ASSET-BLOCKER	Client assets are incomplete or unavailable	Set RME_AGENT_ASSET_PATH to a complete asset directory
Planner server does not become ready	Knowledge database is missing	Add the SQLite database or continue in direct experience mode
Qt platform plugin or DLL error	Broken or incompatible PySide6 installation	Reinstall PySide6 in the active virtual environment
Build cannot find a module	Dependencies were installed in another environment	Activate .venv and reinstall requirements.txt
Packaged executable is blocked	Antivirus flags the PyInstaller bootloader	Sign the binary or whitelist the distribution directory
Sprites do not render	Asset version or material definitions do not match	Validate the asset directory and material root
PowerShell cannot activate .venv	Script execution policy blocks local scripts	Use a process-scoped Bypass execution policy

To reinstall PySide6:

python -m pip install --force-reinstall "PySide6>=6.8,<7"

Runtime logs include startup phases such as:

STARTUP_BEGIN
ASSET_VALIDATION
SETUP_DIALOG
CORE_PROGRESSIVE_INITIALIZATION_READY

Logging configuration is implemented in:

workspace_core/logging_setup.py

<a id="security"></a>

<h2>
  <img src="https://img.shields.io/badge/SECURITY-EF4444?style=for-the-badge" alt="Security">
</h2>

<pre><code>RME Alpha AI follows a local-first security model with environment-based credentials, Windows secret storage, loopback-only MCP access and controlled execution boundaries.</code></pre>

Security principles:

• Credentials are loaded from environment variables or the Windows secret store.
• API keys must never be committed to source control.
• The MCP server binds to the loopback interface only.
• MCP sessions require a per-session token.
• Lua operations run through controlled and sandboxed execution paths.
• XML data is processed with safer parsing components.
• Automated security checks run through the repository workflow.

Read the full security documentation:

• docs/SECURITY.md (docs/SECURITY.md)
• docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md (docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md)

[!IMPORTANT]
Do not report sensitive vulnerabilities in a public issue. Contact the repository maintainer privately and include the affected version, reproduction steps and potential impact.

<a id="contributing"></a>

<h2>
  <img src="https://img.shields.io/badge/CONTRIBUTING-A855F7?style=for-the-badge" alt="Contributing">
</h2>

<pre><code>Contributions, bug reports and technical feedback are welcome. Keep pull requests focused, tested and free from credentials or proprietary client assets.</code></pre>

Recommended workflow

1. Fork the repository.
2. Create a branch from main.
3. Install the development dependencies.
4. Make a focused change.
5. Add or update tests.
6. Run the test suite and secret guard.
7. Open a pull request with a clear description.

git checkout -b feature/short-description
python -m pip install -r requirements.txt
python -m pytest tests -q
python scripts\secret_guard.py --path .

Use conventional and descriptive commit messages where possible:

feat: add biome preview validation
fix: prevent invalid asset path persistence
docs: improve Planner setup instructions
test: cover OTBM export failure handling
refactor: isolate MCP session validation

Before opening a pull request, confirm that:

• The application starts from a clean environment.
• Existing tests pass.
• New behaviour includes appropriate tests.
• No credentials or proprietary client assets are included.
• Documentation reflects user-visible changes.
• The change remains compatible with 64-bit Windows.

<p align="center">
  <a href="https://github.com/ricker72/RME-Alpha-AI/issues">
    <img src="https://img.shields.io/badge/REPORT_A_BUG-EF4444?style=for-the-badge&amp;logo=github&amp;logoColor=white" alt="Report a bug">
  </a>
  <a href="https://github.com/ricker72/RME-Alpha-AI/pulls">
    <img src="https://img.shields.io/badge/OPEN_A_PULL_REQUEST-22C55E?style=for-the-badge&amp;logo=github&amp;logoColor=white" alt="Open a pull request">
  </a>
  <a href="https://github.com/ricker72/RME-Alpha-AI/releases/latest">
    <img src="https://img.shields.io/badge/LATEST_RELEASE-7C3AED?style=for-the-badge&amp;logo=github&amp;logoColor=white" alt="Latest release">
  </a>
</p>

<a id="roadmap"></a>

<h2>
  <img src="https://img.shields.io/badge/PROJECT_DIRECTION-3B82F6?style=for-the-badge" alt="Project direction">
</h2>

<pre><code>The roadmap focuses on stronger OTBM compatibility, better visual parity, safer deterministic automation and broader Planner coverage.</code></pre>

Current development areas include:

• Expanded OTBM compatibility validation.
• Improved RME visual parity.
• Additional biome and settlement generators.
• Stronger Planner knowledge coverage.
• More deterministic AI-assisted operations.
• Broader automated test coverage.
• Improved release packaging and diagnostics.
• Additional editor automation through MCP.

The roadmap may change while the application remains in alpha.

<a id="documentation"></a>

<h2>
  <img src="https://img.shields.io/badge/DOCUMENTATION-6366F1?style=for-the-badge" alt="Documentation">
</h2>

<pre><code>Project documentation covers the user manual, architecture, MCP integration, security model, CI setup, DSL specification and release notes.</code></pre>

Document	Description
:--	:--
MANUAL_USUARIO.md (MANUAL_USUARIO.md)	User manual
ReleaseNotes.md (ReleaseNotes.md)	Current release notes
CHANGELOG.md (CHANGELOG.md)	Version history
docs/ARCHITECTURE.md (docs/ARCHITECTURE.md)	Application architecture
MCP_ARCHITECTURE.md (MCP_ARCHITECTURE.md)	MCP architecture and components
docs/RME_ALPHA_AI_MCP_INTEGRATION.md (docs/RME_ALPHA_AI_MCP_INTEGRATION.md)	MCP integration guide
docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md (docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md)	MCP security design
docs/RME-DSL-1.0.md (docs/RME-DSL-1.0.md)	RME DSL specification
docs/CI.md (docs/CI.md)	Continuous integration notes
docs/CROSS_PLATFORM.md (docs/CROSS_PLATFORM.md)	Cross-platform considerations
PROJECT_ARCHITECTURE_ANALYSIS.md (PROJECT_ARCHITECTURE_ANALYSIS.md)	Detailed architecture analysis

<a id="license"></a>

<h2>
  <img src="https://img.shields.io/badge/LICENSE-22C55E?style=for-the-badge" alt="License">
</h2>

<pre><code>The source code is distributed under the MIT License. Tibia client assets, map files and third-party trademarks are proprietary materials and are not redistributed here.</code></pre>

The source code is distributed under the MIT License (LICENSE).

Tibia client assets, map files and third-party trademarks are proprietary materials and are not distributed with this repository or covered by its MIT licence.

This project is an independent community project and is not affiliated with, endorsed by or sponsored by CipSoft GmbH.

<p align="center">
  <strong>Built for OpenTibia creators, map designers and developers.</strong>
</p>

<p align="center">
  If RME Alpha AI helps your project, consider starring the repository.
</p>

<p align="center">
  <a href="https://github.com/ricker72/RME-Alpha-AI">
    <img src="https://img.shields.io/badge/⭐_STAR_RME_ALPHA_AI-0D1117?style=for-the-badge&amp;logo=github&amp;logoColor=white" alt="Star RME Alpha AI">
  </a>
</p>

<p align="center">
  <img
    width="100%"
    alt="Animated footer"
    src="https://capsule-render.vercel.app/api?type=waving&amp;color=0:22D3EE,45:7C3AED,100:0D1117&amp;height=130&amp;section=footer"

</p>
