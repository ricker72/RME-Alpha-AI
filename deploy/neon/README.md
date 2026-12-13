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
