"""Reference-map scanner and cumulative material-learning store."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from copy import deepcopy
from pathlib import Path
from typing import Any

from core.world_generator.reference_map_corpus import ReferenceMapCorpusAnalyzer
from core.world_generator.reference_map_scanner import ReferenceMapScanner
from core.world_generator.neon_reference_store import NeonReferenceStore
from core.world_generator.reference_visual_package import ReferenceVisualPackageBuilder
from core.world_generator.map_observation_store import MapObservationStore


class ReferenceLearningTool:
    """Scan arbitrary OTBMs without copying source geometry into generated maps."""

    def __init__(self, root: str | Path = ".") -> None:
        self.root = Path(root).resolve()
        self.output_dir = self.root / "exports" / "reference_learning"
        self.db_path = self.output_dir / "REFERENCE_LEARNING.sqlite3"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def scan(self, path: str | Path) -> dict[str, Any]:
        source = Path(path).expanduser().resolve()
        profile = ReferenceMapCorpusAnalyzer(self.root).analyze_path(source)
        report = ReferenceMapScanner.report_from_profile(profile)
        report["profile"] = profile
        report["learning"] = {
            "policy": "abstract material grammar only; no source coordinates or tile chunks",
            "source_sha256": profile.get("source_sha256", ""),
            "material_roles": self._role_summary(profile),
        }
        stem = source.stem.replace(" ", "_")
        report["visual_package"] = ReferenceVisualPackageBuilder(self.root).build(source, self.output_dir)
        observation_store = MapObservationStore(self.root)
        observation = observation_store.ingest(source)
        report["observations"] = observation
        (self.output_dir / f"{stem}.json").write_text(
            json.dumps(report, indent=2, sort_keys=True), encoding="utf-8"
        )
        self._store(report)
        self._write_catalog()
        neon = NeonReferenceStore()
        sync_enabled = os.environ.get("RME_NEON_SHARE_MAP_OBSERVATIONS", "1").strip().casefold() not in {"0", "false", "no", "off"}
        if neon.postgres_enabled:
            try:
                neon.upsert_report(_privacy_safe_shared_report(report, source.name))
            except Exception as exc:
                report["neon_sync"] = {"status": "FAILED", "error_type": type(exc).__name__}
        if neon.enabled and sync_enabled:
            try:
                neon.upsert_observation_summary(observation_store.shared_summary(observation["source_sha256"]))
                received = neon.search("", limit=32)
                cached = observation_store.cache_shared_summaries(received)
                report["neon_sync"] = {
                    "status": "SYNCED", "transport": "postgres" if neon.postgres_enabled else "data_api",
                    "received_summaries": cached,
                }
            except Exception as exc:
                # Keep local map opening/scanning available during offline or unconfigured Neon.
                report["neon_sync"] = {"status": "PENDING", "error_type": type(exc).__name__}
        return report

    def observe(self, path: str | Path) -> dict[str, Any]:
        return MapObservationStore(self.root).ingest(path)

    def observation_coverage(self, source_sha256: str) -> dict[str, Any]:
        return MapObservationStore(self.root).coverage(source_sha256)

    def reprocess_observations(self, path: str | Path) -> dict[str, Any]:
        return MapObservationStore(self.root).reprocess(path)

    def scan_many(self, paths: list[str | Path]) -> dict[str, Any]:
        reports = []
        errors = []
        for path in paths:
            try:
                reports.append(self.scan(path))
            except (OSError, ValueError, sqlite3.Error, UnicodeError) as exc:
                errors.append({"path": str(path), "error": f"{type(exc).__name__}: {exc}"})
        return {
            "status": "PASS" if reports and not errors else "BLOCKED",
            "scanned": len(reports),
            "errors": errors,
            "database": str(self.db_path),
            "reports": [item["map"] for item in reports],
        }

    def search(self, query: str, limit: int = 8) -> list[dict[str, Any]]:
        """Read learned profiles locally when shared Neon is unavailable."""
        needle = str(query).casefold().strip()
        with sqlite3.connect(self.db_path) as db:
            rows = db.execute("SELECT name,source,sha256,profile_json FROM reference_maps ORDER BY name").fetchall()
        result = []
        for name, source, sha256, payload in rows:
            if needle and needle not in str(name).casefold() and needle not in str(source).casefold():
                continue
            report = json.loads(payload)
            observations = {}
            try:
                observations = MapObservationStore(self.root).shared_summary(sha256)
            except (OSError, sqlite3.Error, ValueError):
                pass
            result.append({"name": name, "source": source, "sha256": sha256, "profile": report.get("profile", {}), "visual_package": report.get("visual_package", {}), "observation_summary": observations})
            if len(result) >= max(1, min(32, int(limit))):
                break
        return result

    @staticmethod
    def _role_summary(profile: dict[str, Any]) -> dict[str, Any]:
        usage = profile.get("top_materials", [])
        return {
            "grounds": [row for row in usage if "ground" in row.get("categories", [])][:64],
            "nature": [row for row in usage if "nature" in row.get("categories", [])][:64],
            "borders": [row for row in usage if "border" in row.get("categories", [])][:64],
            "walls": [row for row in usage if "wall" in row.get("categories", [])][:64],
            "doodads": [row for row in usage if "decoration" in row.get("categories", [])][:64],
        }

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS reference_maps(
                    sha256 TEXT PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL,
                    profile_json TEXT NOT NULL, scanned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE TABLE IF NOT EXISTS material_usage(
                    sha256 TEXT NOT NULL, role TEXT NOT NULL, item_id INTEGER NOT NULL,
                    usage_count INTEGER NOT NULL, per_tile REAL NOT NULL,
                    PRIMARY KEY(sha256, role, item_id)
                );
                CREATE TABLE IF NOT EXISTS transitions(
                    sha256 TEXT NOT NULL, ground_a INTEGER NOT NULL, ground_b INTEGER NOT NULL,
                    edge_count INTEGER NOT NULL, PRIMARY KEY(sha256, ground_a, ground_b)
                );
                CREATE TABLE IF NOT EXISTS reference_floor_layers(
                    sha256 TEXT NOT NULL, floor INTEGER NOT NULL, layer_json TEXT NOT NULL,
                    PRIMARY KEY(sha256, floor)
                );
            """)

    def _store(self, report: dict[str, Any]) -> None:
        profile = report["profile"]
        sha256 = str(profile["source_sha256"])
        with sqlite3.connect(self.db_path) as db:
            db.execute(
                "INSERT OR REPLACE INTO reference_maps(sha256,name,source,profile_json) VALUES(?,?,?,?)",
                (sha256, report["map"], profile["source"], json.dumps(report, sort_keys=True)),
            )
            db.execute("DELETE FROM material_usage WHERE sha256=?", (sha256,))
            for role, rows in report["learning"]["material_roles"].items():
                for row in rows:
                    db.execute(
                        "INSERT OR REPLACE INTO material_usage VALUES(?,?,?,?,?)",
                        (sha256, role, int(row.get("item_id", 0)), int(row.get("usage_count", 0)), float(row.get("per_tile", 0))),
                    )
            db.execute("DELETE FROM transitions WHERE sha256=?", (sha256,))
            for row in profile.get("ground_transitions", []):
                db.execute("INSERT OR REPLACE INTO transitions VALUES(?,?,?,?)", (sha256, int(row["ground_a"]), int(row["ground_b"]), int(row.get("edge_count", row.get("edges", 0)))))
            db.execute("DELETE FROM reference_floor_layers WHERE sha256=?", (sha256,))
            for layer in report.get("visual_package", {}).get("floors", []):
                db.execute("INSERT OR REPLACE INTO reference_floor_layers VALUES(?,?,?)", (sha256, int(layer["floor"]), json.dumps(layer, sort_keys=True)))

    def _write_catalog(self) -> None:
        with sqlite3.connect(self.db_path) as db:
            rows = db.execute("SELECT name,source,sha256 FROM reference_maps ORDER BY name").fetchall()
        catalog = {"format": "rme-reference-learning-v1", "maps": [{"name": n, "source": s, "sha256": h} for n, s, h in rows]}
        (self.output_dir / "REFERENCE_LEARNING_CATALOG.json").write_text(json.dumps(catalog, indent=2), encoding="utf-8")


def _privacy_safe_shared_report(report: dict[str, Any], source_label: str) -> dict[str, Any]:
    """Remove local paths and tile-level observations before Neon synchronization."""
    shared = deepcopy(report)
    shared.pop("observations", None)

    def scrub(value: Any, key: str = "") -> Any:
        if isinstance(value, dict):
            result = {}
            for child_key, child in value.items():
                normalized = str(child_key).casefold()
                if normalized.endswith("path") or normalized in {"source_path_local", "local_path"}:
                    continue
                if normalized == "source":
                    result[child_key] = source_label
                else:
                    result[child_key] = scrub(child, normalized)
            return result
        if isinstance(value, list):
            return [scrub(item, key) for item in value]
        return value

    return scrub(shared)
