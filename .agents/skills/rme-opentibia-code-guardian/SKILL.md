---
name: rme-opentibia-code-guardian
description: Mandatory preflight for every coding, debugging, testing, building, packaging, cleanup, UI, renderer, brush, Planner, AI, database, and OTBM task in RME Workspace. Requires current Agente RME wiki and Canary/RME/OpenTibia evidence before edits and prohibits vibe coding.
---

# RME OpenTibia Code Guardian

Read `/AGENTS.md` and invoke the installed `rme-opentibia-code-guardian` skill when available. Inspect and cite the current source or official data that owns the behavior, trace the active Workspace-to-certified-service call path, and stop if evidence is missing. Never invent IDs, flags, materials, brushes, OTBM rules, renderer behavior, or passing results.

Do not copy large Workspace builds or generated artifacts into Agente RME Git. Enforce the canonical 95 MiB GitHub size gate and publish application binaries through GitHub Releases.

Run `python scripts/secret_guard.py --path .` before packaging or publication. Credentials must come only from environment variables or an operating-system secret store and must never enter source, logs, databases, builds, or packages.
