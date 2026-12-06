# Universal 1-to-1 Skill

## What it does

This DSH bundle registers the `universal_1_to_1_skill_builder_git_branch` companion skill so it is active in every session/task. The skill forces any AI or agent harness to execute user requests strictly 1-by-1 (one skill, one component, or one file per step), preventing model output token limits while preserving continuity and safe Git branch workflows.

## Rules enforced

- **R1**: Decompose each task into atomic units — 1 skill, 1 component, or 1 file at a time.
- **R2**: Create, modify, or overwrite only ONE file per turn or step.
- **R3**: Never ask whether to continue; execute continuously until complete.
- **R4**: Every companion skill defines activation triggers, 1-by-1 segmentation, output token budget discipline, dependency/contract safety, and non-stop continuation rules.
- **R5**: Commit on a dedicated feature branch (never `main`/`master`); push to the GitHub owner/repository specified by the user.

## Output

One JSON telemetry line per step (see `step_telemetry_schema` in the skill file).

## How it is activated

Installed as the `@local/dsh-universal-1to1-skill` bundle, declaring agent preset `preset-universal-1to1` which mounts `@deepseek-ai/dsh-skill-filesystem` pointing at the bundled skill JSONL. The preset loads in every session that selects it.

## Limitations

- The skill file is JSONL; every line must be valid JSON.
- GitHub push requires the user to provide the owner/repository details (R5).
- Does not commit directly to `main` or `master`.
