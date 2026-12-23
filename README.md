<div align="center">

# RME Alpha AI

![Version](https://img.shields.io/badge/version-1.1.0-6d5dfc?style=for-the-badge&logo=github)
![Revision](https://img.shields.io/badge/revision-19-7856a8?style=for-the-badge)
![Platform](https://img.shields.io/badge/platform-Windows%20x64-0078d4?style=for-the-badge&logo=windows11)
![MCP](https://img.shields.io/badge/MCP-STDIO-11a8cd?style=for-the-badge)
[![License](https://img.shields.io/badge/license-MIT-green?style=for-the-badge)](LICENSE)

**AI-assisted OpenTibia map editor with a certified proposal, preview, and validation workflow.**

[Releases](https://github.com/ricker72/RME-Alpha-AI/releases) · [Release notes](ReleaseNotes.md) · [MCP integration](docs/RME_ALPHA_AI_MCP_INTEGRATION.md) · [Report an issue](https://github.com/ricker72/RME-Alpha-AI/issues)

<img src="docs/assets/mcp-flow.svg" alt="MCP request flow: MCP client to local STDIO proxy to authenticated IPC bridge to running RME Alpha AI certified services" width="960">

<sub>Sharp static diagram. Animated capture: <a href="docs/assets/v1.1.0-mcp-flow.gif">v1.1.0-mcp-flow.gif</a>.</sub>

</div>

---

## Contents

- [About](#about)
- [What's new](#whats-new)
- [Highlights](#highlights)
- [AI providers](#ai-providers)
- [Map generation and safety](#map-generation-and-safety)
- [MCP server](#mcp-server)
- [Requirements](#requirements)
- [Install and start](#install-and-start)
- [Privacy and credentials](#privacy-and-credentials)
- [Known limitations and feedback](#known-limitations-and-feedback)
- [License](#license)

## About

RME Alpha AI combines a desktop map editor with AI-assisted planning. Describe a map change, review the generated proposal and preview, then approve it through the editor's certified core. The application is in active development; generated content should be reviewed before use.

## What's new

Recent updates integrated on `main` (verified in repository history):

- **Paint parity and viewport performance:** brush strokes follow RME carpet/table alignment fallback and center-sensitive dispatch, respect brush XML `draggable`/`one_size` flags, and coalesce light/shell/minimap refresh work during drags to reduce viewport overhead.
- **Tibia 15.40 client assets:** added fingerprint identification for the Tibia desktop 15.40 pack (`appearances-*.dat` + `catalog-content.json`), so the asset version detector recognizes it.
- **Image-to-map reconstruction:** image references can be converted into terrain blueprints for the color-first generation pipeline.
- **Procedural hunt generation:** hunt/cave layouts now use procedural multi-floor generation with connected routes, floor/ground variation, and validation/QA checks before materialization.
- **Neon reference search hardening:** reference lookup is more resilient (keyword-based matching and retry on expired anonymous token) with planner bridge diagnostics.
- **CI/build reliability:** GitHub Actions workflows were hardened, required build/test dependencies were aligned (`Pillow`, `PyYAML`), and runner logs/artifacts are captured for faster diagnosis.

For packaged release details, see the [release notes](ReleaseNotes.md).

## Highlights

| Area | What it provides |
|:--|:--|
| Map editing | Windows desktop editor for OpenTibia maps and client assets. |
| AI Studio and Planner | Semantic map proposals, generation review, and provider/model selection. |
| Client-aware materials | Proposals use the active client's available materials and asset context. |
| Validation and safety | Certified edit operations, OTBM validation, preview, and visual QA before changes are committed. |
| MCP integration | Local STDIO proxy for compatible MCP clients, connected to a running editor. |
| Editor tools | Map inspection, brushes, creature/spawn display, and map maintenance utilities. |

## AI providers

Provider availability depends on your configuration and network access. The application supports:

- **Ollama** for local model serving.
- **OpenRouter** for hosted models.
- **NVIDIA** provider integration.
- **PaxSenix** provider integration.
- **Custom OpenAI-compatible endpoints.**

Configure provider credentials and select a model from the AI model settings in the application. Local model hosting and cloud providers have different setup requirements; consult the provider's own documentation for account, model, and network prerequisites.

## Map generation and safety

AI output is treated as a proposal. The Planner supplies the request and active-client context; the certified workspace services validate proposed operations, create a preview, and run applicable map and visual checks. Changes are applied through the editor's core workflow after approval. The AI does not receive a raw tile or OTBM writing interface.

Map generation quality can vary with the prompt, selected model, client assets, and map context. Review previews and validation results before applying proposals.

## MCP server

RME Alpha AI provides a local **STDIO MCP proxy**. It connects to the IPC bridge exposed by an already running RME Alpha AI desktop application. Starting the proxy alone does not start the editor or its certified core.

### Packaged Windows application

Use the `RME_Alpha_AI_MCP.exe` executable shipped with the release and configure your MCP client to launch it with `--stdio`. Keep the executable and the application's `_internal` directory together in the extracted release folder.

Example configuration (replace the path with your installation path):

```json
{
  "mcpServers": {
    "rme-alpha-ai": {
      "command": "C:\\path\\to\\RME_Alpha_AI_MCP.exe",
      "args": ["--stdio"]
    }
  }
}
```

### Running from source

For development, configure the client to run the proxy with Python and use the repository root as its working directory:

```json
{
  "mcpServers": {
    "rme-alpha-ai": {
      "command": "python",
      "args": ["C:\\path\\to\\rme_workspace\\mcp_server.py", "--stdio"],
      "cwd": "C:\\path\\to\\rme_workspace"
    }
  }
}
```

Open RME Alpha AI and enable its MCP/IPC bridge before connecting the client. The proxy uses authenticated local IPC; it is not a public HTTP endpoint. See the [MCP integration guide](docs/RME_ALPHA_AI_MCP_INTEGRATION.md) for setup details and available operations.

## Requirements

| Requirement | Details |
|:--|:--|
| Operating system | Windows 10 or 11, 64-bit. |
| Client assets | A compatible Tibia client assets folder. Assets are selected locally and are not bundled with the application. |
| AI provider | Optional. Ollama requires a local Ollama installation; hosted providers require their own network access and credentials. |

## Install and start

1. Download the latest Windows package from [GitHub Releases](https://github.com/ricker72/RME-Alpha-AI/releases).
2. Extract the archive and keep the application executable alongside its `_internal` folder.
3. Start `RME_Alpha_AI.exe` and select your client assets when prompted.
4. Configure an AI provider if you want AI-assisted planning.
5. To use MCP, enable the bridge in the application and configure your MCP client as described above.

## Privacy and credentials

- Maps and client assets are handled locally by the desktop application.
- When using hosted AI providers, prompts and relevant map context are sent to the provider you selected. Review that provider's privacy terms before use.
- Store provider credentials through the application's settings and operating-system credential storage. Do not commit API keys, tokens, or private configuration files.
- MCP communication uses a local authenticated IPC bridge and STDIO transport by default.

## Known limitations and feedback

This is an actively developed release and bugs may still occur. If you find a problem, [open an issue](https://github.com/ricker72/RME-Alpha-AI/issues) with the application version, steps to reproduce, and relevant logs with secrets removed. Reports will be reviewed and addressed as quickly as possible.

## License

RME Alpha AI is distributed under the [MIT License](LICENSE).
