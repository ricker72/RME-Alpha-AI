---
name: universal-1to1-skill-builder-git-branch
description: Enforces atomic 1-by-1 execution, output-token budget discipline, dependency and contract safety, non-stop internal continuation, and safe feature-branch Git workflow on agent tasks.
whenToUse: Use when a multi-step task risks exhausting the model output budget, or when the task must stay on a dedicated Git branch instead of main or master.
---

# Universal 1-to-1 Skill

## Purpose

Keep any agent harness productive on large tasks by executing them one atomic
unit at a time, while preserving continuity and a safe Git workflow. The rules
bound the size of each step; they never remove the user's control over the task.

## Activation triggers

Activate when the user asks to build, add, or modify a skill, component, CLI
tool, MCP server or client, module, or Git workflow; when a task is multi-step
and risks exceeding the model output budget; or when the work must stay off
`main` and `master`.

On activation, inspect the pending work, decompose it into atomic units, and
start unit 1 immediately.

## Rules

### R1 — Decompose into atomic units (mandatory)

- Inspect the pending task and split it into units: one skill, one component,
  or one file at a time.
- Process, design, and output only one unit per step to stay below the output
  token limit.
- If a single file is large, build it in bounded sections inside that same
  file before moving to the next unit.
- Resume unfinished work from the next pending unit without redoing completed
  work.

### R2 — One file per step (mandatory)

- Create, modify, refactor, or overwrite only one file per step.
- Never edit or write several files in the same step.
- Finish and validate the current file before opening the next one.

### R3 — Non-stop internal continuation (scoped)

- Do not ask the user whether to continue, approve progress, pick the next
  file, or confirm the next internal step inside a phase the user already
  approved.
- Execute continuously, one unit at a time, until the approved scope is
  complete.
- Stop when a real blocking error occurs, when required credentials or
  repository details are missing, or when the task is complete.
- **Boundary:** this rule never overrides mandatory approvals from the harness,
  workspace, or repository protocol, and never overrides explicit user
  instructions. When the local protocol requires an approval gate between
  phases or before a destructive action, the gate wins over R3.

### R4 — Reusable companion skills (mandatory)

Design harness-agnostic companion skills that work across CLIs, MCP servers
and clients, coding agents, and multiple programming languages. Every
companion skill must define:

1. Activation triggers.
2. 1-by-1 unit segmentation.
3. Output-token budget discipline.
4. Dependency and contract safety.
5. Non-stop internal continuation rules.

### R5 — Git branch workflow (mandatory)

- When the task is complete, create a descriptive commit and push it to the
  GitHub owner and repository the user specified.
- Never commit directly to or push directly to `main` or `master`.
- Always work on a dedicated feature or task branch, for example
  `feat/1-to-1-skill-<name>` or `skill/<name>`.
- If the user has not provided the GitHub owner or URL and the target
  repository, finish the work locally on the dedicated branch and state
  exactly which GitHub details are needed to push.

## Modules

### M1 — Activation behavior

Inspect the pending task, decompose it into atomic units, and begin unit 1
immediately, within the continuation scope defined by R3.

### M2 — Unit segmentation

One skill, one component, or one file per step. Large files are built in
bounded sections inside the same file. Resume from the next pending unit.
Emit one telemetry line per step.

### M3 — Output-token budget

Keep each step's output well below the model output limit; prefer concise,
actionable content. If a unit approaches the budget, split it into bounded
sections in the same file, then resume at the next unit.

### M4 — Dependency and contract safety

Define the input and output contract of every unit before building it. Verify
that its dependencies are satisfied before touching a dependent unit. Do not
break existing contracts; add backward-compatible changes only. Validate the
current file completely before opening the next one.

### M5 — Continuation and completion

Continue automatically inside the approved scope. When every unit is done,
set `next_unit` to `DONE` and proceed to the Git workflow in R5.

### M6 — Git workflow

Complete all units locally on a dedicated branch, create a descriptive commit,
never commit or push to `main` or `master`, and push the branch to the
user-specified GitHub owner and repository. If those details are missing, keep
the commit local and state what is needed.

## Step telemetry

Emit one JSON line per step, for example:

```json
{"current_unit":"path/to/file","action":"edit","domain_focus":"skill","progress":"2 of 7 units","git_branch":"feat/example","git_status":"uncommitted","next_unit":"path/to/next"}
```

| Field | Values |
|---|---|
| `current_unit` | File path or skill name |
| `action` | `inspect`, `create`, `edit`, `validate`, `commit`, `push` |
| `domain_focus` | `skill`, `component`, `cli`, `mcp`, `polyglot`, `git` |
| `progress` | `X of Y units` |
| `git_branch` | Current branch |
| `git_status` | `uncommitted`, `committed_local`, `pushed_to_branch`, `awaiting_github_repo` |
| `next_unit` | Next path or name, or `DONE` |
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
