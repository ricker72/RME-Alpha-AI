# Remote Planner Architecture

## Boundary

- Railway/Vercel: model inference, Krailos analysis, appearance learning, plan compression.
- RME Alpha AI: official asset resolution, ID verification, OTBM validation, atomic apply.
- RME Alpha AI: visible viewport painting and bounded chunk refresh only.
- Remote service never receives credentials, map writes, or renderer commands.

## Request

`POST /v1/planner/proposals`

- `objective`: user prompt.
- `map_context`: bounded viewport metadata and selected reference name.
- `asset_fingerprint`: active appearances pack fingerprint.
- `planner_version`: certified contract version.

## Response

- `plan_version`: contract version.
- `reference_inventory`: names, official IDs, templates, satellites.
- `layers`: compact semantic regions, floors, materials, borders, nature.
- `constraints`: walkability, connectivity, elevation, missing-asset rules.
- `evidence`: source hashes and analysis diagnostics.

## Security and resource limits

- Authentication uses an environment-provided service token.
- Payloads are bounded; no full sprite sheets or full maps are uploaded.
- RME rejects unknown IDs and stale asset fingerprints.
- RME rejects plans exceeding configured tile and region budgets.
- Remote timeout falls back to certified local planning.

## Deployment decision

- Railway is preferred for persistent planner workers and model caching.
- Vercel is suitable only for stateless request validation or orchestration.
- Neither platform should render the desktop viewport.

## Required configuration

- `RME_REMOTE_PLANNER_URL`
- `RME_REMOTE_PLANNER_TOKEN`
- `RME_REMOTE_PLANNER_TIMEOUT_SECONDS`
- `RME_REMOTE_PLANNER_MAX_TILES`
