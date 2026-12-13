# RME Agent Instructions

Follow `/AGENTS.md` as a mandatory pre-edit gate. Cite current Canary/RME/OpenTibia evidence before suggesting or modifying code. Keep certified engine behavior outside UI code and never invent concrete game data or passing results.

## Pre-edit gate

1. Run `python -m tools.skills run skill.edit_guard` before any write.
2. If `guard_passed` is false, do not edit; resolve security failures first.
3. Cite file paths and line numbers for all technical claims.
4. Do not invent APIs, functions, or endpoints not present in the repository.

## Certified engine boundary

- All map mutations must pass through `workspace_core/services.py` → `ICoreEngine` → atomic transaction → OTBM validation → visual QA.
- No MCP tool may write directly to the map outside the certified path.
- Plugin discovery mode only; no direct renderer/Planner/brush duplication.

## Token and context budget

Apply all rules in `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
