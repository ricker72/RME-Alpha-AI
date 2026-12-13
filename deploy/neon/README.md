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

Only abstract profiles, material roles, counts and transitions are uploaded.
Source map coordinates and raw tile chunks are never uploaded.
