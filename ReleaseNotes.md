<div align="center">

# 🗺️ RME Alpha AI — Version 1.1.0

### Revision 19 · MCP & AI Provider Reliability

![Release](https://img.shields.io/badge/RELEASE-v1.1.0-6d5dfc?style=for-the-badge&logo=github)
![MCP](https://img.shields.io/badge/MCP-STDIO%20FIX-11a8cd?style=for-the-badge&logo=dependabot)
![Regression tests](https://img.shields.io/badge/FOCUSED%20TESTS-20%20PASSED-18a058?style=for-the-badge&logo=pytest)
![Build](https://img.shields.io/badge/WINDOWS-x64-0078d4?style=for-the-badge&logo=windows11)

**Version:** 1.1.0 (`v1.1.0`)
**Date:** 2026-12-14 (rev. 19 — MCP and AI provider fixes)

<img src="https://raw.githubusercontent.com/ricker72/RME-Alpha-AI/main/docs/assets/v1.1.0-mcp-flow.gif" alt="Animated MCP request flow from the client through the authenticated proxy to certified RME services" width="760">

*More reliable MCP startup, clearer AI provider setup, and steadier map proposals.*

</div>

## 0. Rev. 19 — MCP & AI Provider Fixes

> [!NOTE]
> This release contains fixes made for MCP startup, AI provider configuration, and map proposal reliability.

### 🔌 MCP startup and packaged builds

- Added a dedicated console-subsystem `RME_Alpha_AI_MCP.exe` so MCP clients receive the STDIO handles they need without launching the GUI executable as a console process.
- Updated the MCP control panel to use the dedicated proxy in packaged builds and the Python entry point in development builds.
- Hardened the STDIO proxy against incomplete messages and a closed IPC bridge, with failures reported to stderr.

### 🤖 AI provider configuration

- Corrected provider key handling: each provider now uses its own credential length rules, and an empty key clears the saved credential.
- Refreshes provider configuration after saving or clearing a key, including local versus cloud Ollama configuration.
- Added live model catalogs and persistent model selection for NVIDIA, OpenRouter, PaxSenix, custom OpenAI-compatible endpoints, and Ollama.
- Preserves useful Planner server error details when a provider request fails.
- Moved provider status, model catalog, key, and connection work off the UI thread. API keys are not sent through UI signals.

### 🗺️ Map proposal reliability

- Keeps generated road and composition layers on the requested floor and within the requested map area.
- Warms indexed map tiles before AI proposal preview and approval reads, reducing avoidable delays while retaining the certified edit and visual review path.
- Adds timing diagnostics around AI generation, preview, and approval to make slow stages easier to identify.

### ✅ Verification

| Check | Result |
|:---|---:|
| Focused MCP, map-layer, version, client-context, and release-tool regression tests | **20 passed** |
| Full local test suite | **682 passed · 18 skipped · 4 failed** |
| Packaged GUI self-test | **Passed** |
| Packaged MCP proxy CLI smoke check (`--help`) | **Passed** |
| Live MCP IPC handshake | **Not verified — no local RME IPC listener was available** |
| Windows x64 PyInstaller onedir build | **Completed for this release** |

The four full-suite failures are known test mismatches: two assertions expect older NVIDIA model values, one expects an icy-mountain entry in the local OTBM catalog, and one still expects the AI prompt to end before its required governance contract. They remain visible here and are not counted as passing release checks.

> [!WARNING]
> A bug may still be present. If you encounter one, please report it with the steps to reproduce; we will review it and work to address it as quickly as possible.

---

<div align="center">

### 📦 Release package

The Windows x64 onedir build and SHA-256 checksum will be attached to the GitHub Release for `v1.1.0`.

**RME Alpha AI · Revision 19 · Built for dependable MCP workflows**

</div>
