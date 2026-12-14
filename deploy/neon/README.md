# Neon reference knowledge

## Setup

```powershell
$env:RME_NEON_DATABASE_URL = "postgresql://..."
python -m pip install "psycopg[binary]>=3.2,<4"
```

Apply `schema.sql` through Neon SQL Editor or `NeonReferenceStore.migrate()`.

## Upload a map

```powershell
python scripts/scan_reference_map.py "C:\maps\Krailos.otbm"
```

The scanner always writes local JSON/SQLite first. Neon sync is optional.

## Docker headless services

```powershell
docker compose build
docker compose run --rm rme-mcp --stdio
```

Set `RME_NEON_DATABASE_URL` through environment variables or secret storage.
Never place Neon tokens, API keys, or personal paths in the image.

Only abstract profiles, material roles, counts and transitions are uploaded.
Source map coordinates and raw tile chunks are never uploaded.
# Map observation aggregates

The `migrations/003_neon_data_api_permissions.sql` migration creates the table
and grants bounded aggregate access. RME uses the configured Data API URL and
Neon Auth's short-lived anonymous JWT; no Neon management key is embedded.
`RME_NEON_DATA_API_URL` and `RME_NEON_AUTH_URL` can override the defaults.
Uploads are enabled by default as requested; set
`RME_NEON_SHARE_MAP_OBSERVATIONS=0` to disable them. Shared rows contain aggregate floor coverage,
material frequencies and entity counts only. Coordinates, stack order, captures
and local source paths remain in the client SQLite database. See
[`../../docs/MAP_OBSERVATION_RECORDING.md`](../../docs/MAP_OBSERVATION_RECORDING.md).
