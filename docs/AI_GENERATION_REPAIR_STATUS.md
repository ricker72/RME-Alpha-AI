# AI map generation repair status

This document records the certified generation path and the evidence required
before an AI-generated map can be reported as playable.

## Contract

`prompt -> semantic plan -> active asset catalog -> materialized TileStack`
`-> certified transaction -> OTBM validation -> viewport refresh -> gameplay QA`

Every materialized ground and item ID must exist in the active object's
`appearances*.dat` namespace and the ground must resolve to an official sprite.

## Phase status

| Phase | Status | Evidence |
|---|---|---|
| 0. Reproducibility/observability | Implemented | generation trace, MCP stage metrics, materialization counts |
| 1. Active asset authority | Implemented with coherence diagnostics | palette/procedural/AI share active catalog; certified boundary checks IDs; manifest exposes incomplete sprite packs |
| 2. Procedural asset learning | Implemented for biome/decorative materialization | procedural uses active official catalog, filters decoration IDs through appearances.dat, and materializes via WorkspaceServices |
| 3. AI Studio/MCP contract | Implemented for proposal/preview | shared visual proposal engine and asset context in MCP metrics |
| 4. Atomic materialization | Runtime verified | asset checks occur before `replace_tile_stack`; procedural layers use one certified snapshot/commit; indexed chunk reads preserve pending mutations |
| 5. Viewport refresh | Runtime verified for AI and MCP paths | visual report reaches `PASS`; MCP approval emits a WorkspaceServices mutation event and the modified tile is returned by refreshed chunk |
| 6. appearances-driven templates | Runtime verified | learner indexes 43,514 official appearances and maps catalog-backed ground/terrain/structure/decorative roles plus flags, patterns, animation frames, sprite IDs and 5,127 satellite-bearing templates |
| 7. Playability QA | Runtime canary verified | combined procedural region + generated house + certified monster spawn reaches 100% walkability/connectivity, passes asset/spawn/house audits, exports OTBM plus monster sidecar, and reopens with ground, house ID and spawn intact |

## Non-success rule

No operation may report a generated map as successful when the planned or
materialized tile count is zero, when an asset is unresolved, or when the
certified Core is unavailable. A green grid is a diagnostic state, not a
successful generation result.
