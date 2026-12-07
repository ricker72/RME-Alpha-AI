# Universal 1-to-1 Skill

## What it does

This DSH bundle registers the `universal-1to1-skill-builder-git-branch`
companion skill through an isolated `@deepseek-ai/dsh-skill-filesystem`
provider. The skill decomposes work into atomic units (one skill, one
component, or one file per step), bounds each step's output, preserves
dependency and contract safety, continues without internal confirmation
questions, and keeps commits on a dedicated branch instead of `main` or
`master`.

## How it mounts

`cordis.patch.yml` inserts one row, `universal-1to1-skill-filesystem`, at the
profile level. The `skill` registry is host+per-scope layered, so a host-level
provider registers into the global layer and every agent reads it — including
agents created by the shipped presets. The bundle:

- declares no agent preset and does not change `agent-preset-registry.default`;
- uses `providerName: universal-1to1` so it cannot collide with the shipped
  `filesystem` provider;
- sets `includeDefaultRoots: false`, so the provider discovers only its own
  bundled directory and does not rescan project or user roots;
- resolves the skill directory from the installed package rather than from the
  process cwd.

Installing the bundle is the opt-in. Removing it removes the skill from the
catalog.

## Skill format

The skill is a directory bundle, the format the provider discovers:

```text
skills/universal-1to1-skill-builder-git-branch/SKILL.md
```

`SKILL.md` starts with YAML frontmatter requiring `name` (kebab-case) and
`description`. The previous `.skill.jsonl` file was removed: the filesystem
provider only discovers `<name>/SKILL.md` or `<name>.md`, so a JSONL file would
parse but never load as a skill.

## Rules enforced

- **R1**: Decompose each task into atomic units — one skill, one component, or
  one file at a time.
- **R2**: Create, modify, or overwrite only ONE file per step.
- **R3**: Do not ask to continue *inside an already approved phase*. This is
  scoped: mandatory approvals from the harness, workspace, or repository
  protocol and explicit user instructions always win.
- **R4**: Every companion skill defines activation triggers, 1-by-1
  segmentation, output-token budget discipline, dependency/contract safety,
  and non-stop internal continuation rules.
- **R5**: Commit on a dedicated feature branch (never `main`/`master`) and push
  to the GitHub owner and repository specified by the user.

The skill covers execution discipline and Git workflow only. It grants no
offensive-security, stress-testing, or network capability.

## Output

One JSON telemetry line per step; the schema is documented in `SKILL.md`.

## Installing

Add the package to the profile that should expose the skill, then reload the
profile. Because the row is part of the bundle patch, no preset selection is
needed. Verify in a session that the skill catalog contains
`universal-1to1-skill-builder-git-branch`.

## Limitations

- The bundle is `private: true` and scoped `@local/`; it is consumed from the
  repository, not published to a registry.
- If a profile or preset does not mount `@deepseek-ai/dsh-tool-skill`, the
  agent has no skill catalog surface even though the provider is registered.
