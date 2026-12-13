# Release Notes — RME Alpha AI

**Version:** 1.0.8 Alpha (`v1.0.8-alpha`)
**Date:** 2026-12-13

## Rev. 17 — v1.0.8-alpha (Release)

- Background reference learning starts automatically when an OTBM opens.
- Floor-aware visual packages preserve official minimap colors and grids.
- Reference knowledge now covers floors 0–15 and outside-town regions.
- MCP exposes reference scanning and shared knowledge search tools.
- Local fallback keeps learning available without Neon credentials.
- Neon exchange stores shared visual manifests and floor profiles.
- AI Studio and Procedural receive the same validated reference context.
- Packaging excludes API tokens, user paths, caches and temporary files.

## Rev. 18 — v1.0.8-alpha (Palette hotfix)

- Fixed the `icy mountain` palette brush appearing selectable but painting nothing.
- Reconnected its official `ice mountain` material, borders and viewport behavior.
- Added inventory regression tests preventing empty visible brush definitions.

**Version:** 1.0.7 Alpha (`v1.0.7-alpha`)
**Date:** 2026-12-13

## Rev. 16 — v1.0.7-alpha (Release)

- Portable GitHub build: the PyInstaller specification now resolves the certified Core from the repository or `RME_AGENT_CORE_PATH`, without personal Windows paths.
- Reference-map learning: 65 reference maps are indexed into the certified Planner knowledge pipeline with floors, materials, brushes, borders, minimap colors, transitions and archetypes.
- OTBM ingestion fix: corrected traversal finalization and added gzip-compatible `.otbm` reading.
- Knowledge database fix: duplicate reference names and archetype names are disambiguated without losing source provenance; SQLite integrity passes.
- NVIDIA provider fix: model capabilities refresh after saving an API key and NVIDIA is accepted by the certified provider pipeline.
- Window and viewport stability: maximized startup and responsive dock layout remain portable across screen sizes.
- Security and packaging: user paths, build outputs, caches, logs and API secrets are excluded from GitHub sources.
- AI Studio can plan original maps from certified references, resolve official materials through RME brushes, validate borders and walkability, and materialize only through the certified Core.
- Procedural workflows support biomes, islands, towns, temples, houses, nature, mountains, beaches, quests, shops and depots across floors 0–15.

**Version:** 1.0.6 Alpha (`v1.0.6-alpha`)
**Date:** 2026-12-06 (rev. 15 — Release build for GitHub)

## Rev. 15 — v1.0.6-alpha (Release)

- Certified Agente RME engine (`core` + `rme_rendering`) bundled inside the frozen executable, so the packaged app boots with the correct core.
- Runtime resources shipped in `_internal`: masters, materials, terrain corpus, RME data tables, Canary `items.xml`, and Planner knowledge.
- Fixed main window launch: House Builder is now a floating `QDialog` HUD instead of a `QDockWidget`, eliminating the `TypeError` from `addDockWidget` that blocked opening the main window.
- Progressive certified-core loading off the Qt thread and asset validation at startup.
- AI Planner: 100% hybrid against any `appearances-*.dat`; exposes only the brushes visible in the active client pack (curated, Dudantas, or future). Ollama, OpenRouter, and PaxSenix providers with automatic selection and multi-model consensus.
- AI-built houses: the planner sends `layers: ["houses"]` + `house: {name, rent?}`; the core generates the ID (AI-supplied IDs are rejected), validates overlap, single floor, name, and walkable entrance, paints `house_id`, creates the record, and audits with full rollback on any failure.
- Semantic-area spawns: semantic area selector → HUD with level, profile (easy/balanced/hard/raid), Analyze, Generate preview, and Apply transaction. The core picks monsters from the official catalog and applies only after accessibility validation.
- Material Sync HUD: updates the versioned trees from the active Tibia client folder (`items_xml`, `tilesets`, `brushs`, `borders`) with read-only-first scanning, `.bak` backups on every write, and AI-assisted curation (free models only, keys in memory/env only).
- Subcore Lua + Lua Studio: sandboxed `lupa` runtime with API `app/Map/Tile/Brushes/Selection/Position`, atomic writes with undo, and a floating HUD editor with highlight, run, console, API reference, autocomplete, lint, formatting, rainbow brackets, ƒx browser, and clear button.
- New Palette + SQLite Inspector: second floating dock; read-only inspector of `materials.db` schema v6 (Summary, Brushes, Tilesets) and an independent palette for browsing materials and brushes.
- Cleaning tools (all with confirm and undo): Map Cleanup, Remove Corpses, Unreachable, Invalid Houses, Modified State.
- RME-parity menu: Rotate item, Open/Close door, Select House.
- Properties: Door ID field (0–255, house tiles only) plus fix for the `get_item_type_info` crash.
- Import Monsters/NPCs and Export Minimap/Tilesets.
- Reload (F5) + Find Monster: monster search by name, up to 2000 results.
- Smooth panning: spatial area index plus chunk extraction in a worker thread.
- House/PZ Multiply per-pixel tinting with RME-parity texture modulation.
- Doodad `turtle` repaints again: `thickness="1/500"` is treated as an object count with floor 1, not as per-tile probability.
- Select RAW opens its palette: materializes `RAW Palette` before searching the combination.
- Client pack `15.33.4b397e`: fingerprint registered from `package.json.version`; loads 43,518 objects + 5,084 leaves.
- RAW universal + borders 4621–4632: any ID from the active pack without a catalog entry gets a validated synthetic RAW.
- Black-square fix for NPC/monsters; readable NPC names; spawn icons under creatures; right-click on creatures; client pack `15.33.b21348`; About › Privacy HUD.
- Hybrid client support: 10 Dudantas versions (13.20–15.25) without inventing IDs; dedicated data trees for 15.24, 15.30, 15.33, and live fingerprinted builds (15.33.8f27df, 15.33.4b397e).
- RME-style dialogs: Jump to Item (Ctrl+J), Search for Item (Ctrl+F), Replace Items (Ctrl+Shift+F), Map Properties (Ctrl+P) with the 4-column Remere layout and 32 px icons.
- House gallery by official name with live sprite previews and mini-viewport; floor −/+; 2D rotation.
- RME-parity lighting with Light Control HUD (intensity, shadow, collision-aware occlusion).
- Canary-faithful animations with frame cache, preview toggle, and speed control.
- Creature context menu: Select NPC/Monster plus NPC/Monster Properties dialogs (name, spawn time, direction).
- Frame-cached viewport with progressive chunk rendering for large maps.
- Privacy HUD (About › Privacy) with local-first guarantees: 100% local, zero third parties, memory-less AI, keys in memory/env/OS secret store audited by `secret_guard.py` on every package.
- Local MCP bridge (STDIO) with certified, validated operations only; multi-client safety with fail-closed proposal ownership.
- Local Live menu (Ctrl+Shift+L): session handshake, peers, cursor sharing, and chat with RME live packet types.
- Verification: targeted regressions 80 passed / 2 skipped; full suite 617 passed / 3 skipped; `secret_guard` PASS.
- ZIP distribution on GitHub Releases: `RME.Alpha.AI.zip` with accompanying `RME.Alpha.AI.zip.sha256` (~400 MiB unzipped; never shipped through Git).

## Rev. 14 — v1.0.5-alpha

- Doodad `turtle` repaints — `thickness="1/500"` treated as object count with floor 1, not per-tile probability.
- Select RAW opens its palette — materializes `RAW Palette` before searching the combination.
- Client pack `15.33.4b397e` — fingerprint registered from `package.json.version`; loads 43,518 objects + 5,084 leaves.
- Verification — targeted regressions 80 passed / 2 skipped; full suite 617 passed / 3 skipped; `secret_guard` PASS.

## Rev. 13 — v1.0.5-alpha

- RAW universal + borders 4621–4632 — any ID from the active pack without a catalog entry gets a validated synthetic RAW.
- RME-parity menu — `Rotate item`, `Open/Close door`, `Select House`.
- Properties — Door ID field (0–255, house tiles only) plus `get_item_type_info` crash fix.
- Import Monsters/NPCs + Export Minimap/Tilesets.
- Cleaning tools — Map Cleanup, Remove Corpses, Unreachable, Invalid Houses, Modified State.
- Reload (F5) + Find Monster — monster search by name, up to 2000 results.
- New Palette + SQLite Inspector — read-only inspector of `materials.db` schema v6.
- Subcore Lua + Lua Studio — sandboxed `lupa` runtime, API `app/Map/Tile/Brushes/Selection/Position`, atomic writes with undo.
- Smooth panning — spatial area index + chunk extraction in a worker thread.
- House/PZ Multiply per-pixel tint — RME-parity texture modulation.

## Rev. 12 — v1.0.3-alpha (documented in v1.0.3-alpha)

- Black-square fix for NPC/monsters · readable NPC names · spawn icons under creatures · right-click on creatures · client pack `15.33.b21348` · About › Privacy HUD.

---

Full history of earlier revisions (rev. 1 → rev. 11) lives in the repository. This file covers rev. 12 onward.
