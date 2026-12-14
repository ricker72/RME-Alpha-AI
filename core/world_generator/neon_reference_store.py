"""Optional Neon backend for shared, abstract reference-map knowledge."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any
from threading import Lock
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


DEFAULT_NEON_DATA_API_URL = (
    "https://ep-old-fire-awy0uetb.apirest.c-12.us-east-1.aws.neon.tech/neondb/rest/v1"
)


class NeonReferenceStore:
    """Push and query learned profiles; disabled unless DATABASE_URL is configured."""

    def __init__(self, database_url: str | None = None) -> None:
        self.database_url = database_url or os.environ.get("RME_NEON_DATABASE_URL", "").strip()
        self.data_api_url = os.environ.get("RME_NEON_DATA_API_URL", DEFAULT_NEON_DATA_API_URL).strip().rstrip("/")
        configured_auth = os.environ.get("RME_NEON_AUTH_URL", "").strip().rstrip("/")
        self.auth_url = configured_auth or self._derive_auth_url(self.data_api_url)
        self._anonymous_token = ""
        self._token_expires_at = 0.0
        self._token_lock = Lock()

    @staticmethod
    def _derive_auth_url(data_api_url: str) -> str:
        marker = ".apirest."
        if marker not in data_api_url or not data_api_url.endswith("/rest/v1"):
            return ""
        return data_api_url.replace(marker, ".neonauth.", 1)[:-len("/rest/v1")] + "/auth"

    @property
    def enabled(self) -> bool:
        return self.postgres_enabled or self.data_api_enabled

    @property
    def postgres_enabled(self) -> bool:
        return bool(self.database_url)

    @property
    def data_api_enabled(self) -> bool:
        return bool(self.data_api_url and self.auth_url)

    def _connect(self):
        if not self.enabled:
            raise RuntimeError("RME_NEON_DATABASE_URL is not configured")
        try:
            import psycopg
        except ImportError as exc:
            raise RuntimeError("Install psycopg[binary] to enable Neon sync") from exc
        return psycopg.connect(self.database_url)

    def _get_anonymous_token(self) -> str:
        import time
        with self._token_lock:
            if self._anonymous_token and time.time() < self._token_expires_at:
                return self._anonymous_token
            if not self.auth_url:
                raise RuntimeError("Neon Auth URL is unavailable")
            request = Request(self.auth_url + "/token/anonymous", headers={"Accept": "application/json"})
            try:
                with urlopen(request, timeout=12) as response:
                    payload = json.loads(response.read(64 * 1024).decode("utf-8"))
            except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
                raise RuntimeError(f"Neon anonymous authentication failed ({type(exc).__name__})") from None
            token = str(payload.get("token", ""))
            if not token:
                raise RuntimeError("Neon anonymous authentication returned no token")
            self._anonymous_token = token
            # Neon Data API tokens are short lived; refresh before their expiry.
            self._token_expires_at = time.time() + 9 * 60
            return token

    def _data_api_request(self, method: str, resource: str, *, query: dict[str, str] | None = None,
                          payload: Any = None, prefer: str = "") -> Any:
        url = f"{self.data_api_url}/{resource}"
        if query:
            url += "?" + urlencode(query, safe="*")
        headers = {
            "Authorization": f"Bearer {self._get_anonymous_token()}",
            "Accept": "application/json",
        }
        body = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        if prefer:
            headers["Prefer"] = prefer
        request = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=15) as response:
                raw = response.read(2 * 1024 * 1024)
                return json.loads(raw.decode("utf-8")) if raw else None
        except HTTPError as exc:
            # Do not expose response bodies, which may contain remote data.
            raise RuntimeError(f"Neon Data API returned HTTP {exc.code}") from None
        except (URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"Neon Data API request failed ({type(exc).__name__})") from None

    def migrate(self, schema_path: str | Path) -> None:
        schema = Path(schema_path).read_text(encoding="utf-8")
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(schema)

    def upsert_report(self, report: dict[str, Any]) -> None:
        if not self.postgres_enabled:
            return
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

    def upsert_observation_summary(self, summary: dict[str, Any]) -> None:
        """Exchange bounded, coordinate-free map aggregates."""
        if not self.postgres_enabled:
            self._data_api_request(
                "POST", "map_observation_summaries",
                query={"on_conflict": "source_sha256"},
                payload={key: summary[key] for key in (
                    "source_sha256", "source_label", "source_kind", "client_version",
                    "parser_version", "floors", "material_frequency", "gameplay_entity_counts",
                )},
                prefer="resolution=ignore-duplicates,return=minimal",
            )
            return
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO map_observation_summaries
                       (source_sha256,source_label,source_kind,client_version,parser_version,
                        floors,material_frequency,gameplay_entity_counts)
                       VALUES(%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s::jsonb)
                       ON CONFLICT(source_sha256) DO UPDATE SET source_label=EXCLUDED.source_label,
                       source_kind=EXCLUDED.source_kind,client_version=EXCLUDED.client_version,
                       parser_version=EXCLUDED.parser_version,floors=EXCLUDED.floors,
                       material_frequency=EXCLUDED.material_frequency,
                       gameplay_entity_counts=EXCLUDED.gameplay_entity_counts,updated_at=now()""",
                    (summary["source_sha256"], summary["source_label"], summary["source_kind"],
                     summary.get("client_version"), int(summary["parser_version"]),
                     json.dumps(summary["floors"]), json.dumps(summary["material_frequency"]),
                     json.dumps(summary["gameplay_entity_counts"])),
                )

    def search(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        if not self.postgres_enabled:
            rows = self._data_api_request(
                "GET", "map_observation_summaries",
                query={
                    "select": "source_sha256,source_label,source_kind,client_version,parser_version,floors,material_frequency,gameplay_entity_counts",
                    "source_label": f"ilike.*{query[:120]}*" if query else "not.is.null",
                    "order": "updated_at.desc", "limit": str(max(1, min(32, int(limit)))),
                },
            ) or []
            return [{"name": row["source_label"], "source": "Neon aggregate observations",
                     "observation_summary": {**row,
                         "privacy": "aggregate only; no coordinates, stacks, or local paths"}}
                    for row in rows if isinstance(row, dict)]
        with self._connect() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT name,source_label,profile,material_roles FROM reference_maps WHERE lower(name) LIKE lower(%s) ORDER BY updated_at DESC LIMIT %s",
                    (f"%{query}%", max(1, min(32, int(limit)))),
                )
                results = [{"name": n, "source": s, "profile": p, "material_roles": m} for n, s, p, m in cursor.fetchall()]
                try:
                    cursor.execute(
                        "SELECT source_sha256,source_label,source_kind,client_version,parser_version,floors,material_frequency,gameplay_entity_counts "
                        "FROM map_observation_summaries WHERE lower(source_label) LIKE lower(%s) "
                        "ORDER BY updated_at DESC LIMIT %s", (f"%{query}%", max(1, min(32, int(limit))))
                    )
                    for sha, label, kind, version, parser, floors, materials, entities in cursor.fetchall():
                        results.append({"name": label, "source": "Neon aggregate observations", "observation_summary": {
                            "source_sha256": sha,
                            "source_label": label, "source_kind": kind, "client_version": version,
                            "parser_version": parser, "floors": floors, "material_frequency": materials,
                            "gameplay_entity_counts": entities,
                            "privacy": "aggregate only; no coordinates, stacks, or local paths"}})
                except Exception as exc:
                    # Existing deployments may not have applied migration 002 yet.
                    if "map_observation_summaries" not in str(exc):
                        raise
                return results[:max(1, min(32, int(limit)))]
