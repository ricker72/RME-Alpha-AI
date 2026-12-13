"""Optional Neon backend for shared, abstract reference-map knowledge."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any


class NeonReferenceStore:
    """Push and query learned profiles; disabled unless DATABASE_URL is configured."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or os.environ.get("RME_NEON_DATABASE_URL", "").strip()

    @property
    def enabled(self) -> bool:
        return bool(self.database_url)

    def _connect(self):
        if not self.enabled:
            raise RuntimeError("RME_NEON_DATABASE_URL is not configured")
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("Install psycopg[binary] to enable Neon sync") from exc
        return psycopg.connect(self.database_url)

    def migrate(self, schema_path: str | Path) -> None:
        schema = Path(schema_path).read_text(encoding="utf-8")
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(schema)

    def upsert_report(self, report: dict[str, Any]) -> None:
        profile = report["profile"]
        sha256 = str(profile["source_sha256"])
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO reference_maps(sha256,name,source_label,profile,material_roles)
                       VALUES(%s,%s,%s,%s::jsonb,%s::jsonb)
                       ON CONFLICT(sha256) DO UPDATE SET name=EXCLUDED.name,
                       profile=EXCLUDED.profile, material_roles=EXCLUDED.material_roles,
                       updated_at=now()""",
                    (sha256, report["map"], profile["source"], json.dumps(profile), json.dumps(report["learning"]["material_roles"])),
                )
                cursor.execute("DELETE FROM reference_material_usage WHERE map_sha256=%s", (sha256,))
                for role, rows in report["learning"]["material_roles"].items():
                    cursor.executemany(
                        "INSERT INTO reference_material_usage VALUES(%s,%s,%s,%s,%s)",
                        [(sha256, role, int(row.get("item_id", 0)), int(row.get("usage_count", 0)), float(row.get("per_tile", 0))) for row in rows],
                    )
                visual = report.get("visual_package", {})
                if visual:
                    cursor.execute(
                        """INSERT INTO reference_visual_packages(map_sha256,manifest,package_sha256)
                           VALUES(%s,%s::jsonb,%s) ON CONFLICT(map_sha256) DO UPDATE SET
                           manifest=EXCLUDED.manifest,package_sha256=EXCLUDED.package_sha256,updated_at=now()""",
                        (sha256, json.dumps({k: v for k, v in visual.items() if k != "path"}), sha256),
                    )
                    cursor.execute("DELETE FROM reference_floor_profiles WHERE map_sha256=%s", (sha256,))
                    cursor.executemany(
                        "INSERT INTO reference_floor_profiles VALUES(%s,%s,%s::jsonb,%s::jsonb,%s::jsonb,%s::jsonb)",
                        [(sha256, int(f["floor"]), json.dumps(f.get("bounds", [])), json.dumps(f.get("minimap_colors", [])), json.dumps(f.get("role_counts", {})), json.dumps(f.get("vertical_connectors", {}))) for f in visual.get("floors", [])],
                    )

    def search(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT name,source_label,profile,material_roles FROM reference_maps WHERE lower(name) LIKE lower(%s) ORDER BY updated_at DESC LIMIT %s",
                    (f"%{query}%", max(1, min(32, int(limit)))),
                )
                return [{"name": n, "source": s, "profile": p, "material_roles": m} for n, s, p, m in cursor.fetchall()]
