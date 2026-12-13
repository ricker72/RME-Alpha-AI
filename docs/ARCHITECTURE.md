# Architecture — RME Alpha AI

## Overview

RME Alpha AI is an AI-powered map editor for OpenTibia, rebuilding the classic Remere's Map Editor workflow with semantic planning, visual validation, and RME visual parity.

## High-level structure

```
workspace_core/   # Certified engine core (services, editor, rendering, AI)
panels/           # Qt docks and HUD panels
viewport/         # Map viewport and rendering
widgets/          # Reusable Qt widgets
mcp_server_core/  # MCP server core integration
scripts/          # CLI and utility scripts
resources/        # Static resources (system prompts, etc.)
tests/            # pytest suite
```

## Core layers

1. **`workspace_core/services.py`** — Façade from UI to certified services (`ICoreEngine`, `AIService`). All map mutations pass through this layer.
2. **`workspace_core/editor/`** — Certified editing logic (brushes, tiles, houses, spawns, transactions).
3. **`workspace_core/rendering/`** — Sprite decoding, texture cache, viewport rendering (appearances.proto parser).
4. **`workspace_core/ai_decoder.py`** — Evidence decoders for Planner knowledge (appearances, world OTBM, client assets).
5. **`mcp_server.py`** — Local STDIO MCP bridge; semantic operations only, no raw tile/OTBM write primitive.

## Mutation path (certified)

Planner → material resolution → brush engine → atomic transaction → OTBM validation → visual QA → human approval (`RME-MCP-ALLOW-APPROVAL`).

No MCP tool may write directly to the map outside this path.

## Platform

- Primary: Windows 10/11 64-bit (PySide6 Qt)
- Source runs on any platform with Python 3.11+ and PySide6
- CI builds for Windows, Linux, macOS
