"""Private, versioned observations imported from OTBM or normalized recordings.

Exact coordinates, stacks, and entity positions remain in the local SQLite DB.
Only aggregate summaries are eligible for optional Neon sharing.
"""

from __future__ import annotations

import hashlib
import gzip
import json
import sqlite3
import struct
import tempfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageDraw

from core.otbm.otbm_importer import OTBMAttributeReader, OTBMNode, OTBMNodeReader
from core.world_generator.reference_map_corpus import ReferenceMapCorpusAnalyzer
from rme_rendering.rme_mapcolors import rme_minimap_color_to_rgb
from workspace_core.editor.stack_normalizer import normalize_tile_stack
from workspace_core.interfaces import TileCoord, TileStack


FORMAT = "rme-map-observation-recording-v1"
PARSER_VERSION = 1
MAX_RECORDING_BYTES = 64 * 1024 * 1024
MAX_RECORDS = 1_000_000
MAX_COORD = 65535
_ENTITY_TYPES = {"spawn", "npc", "shop", "house", "town"}


class MapObservationStore:
    """Idempotent local store for floor coverage and normalized map evidence."""

    def __init__(self, root: str | Path = ".") -> None:
        self.root = Path(root).resolve()
        self.output_dir = self.root / "exports" / "map_observations"
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.output_dir / "MAP_OBSERVATIONS.sqlite3"
        self._init_db()

    def ingest(self, path: str | Path) -> dict[str, Any]:
        source = Path(path).expanduser().resolve(strict=True)
        if not source.is_file():
            raise ValueError("Observation source must be a file")
        source_sha = self._sha256(source)
        if source.suffix.casefold() == ".otbm":
            rows, entities, floors = self._read_otbm(source)
            source_kind = "otbm"
            client_version = None
            coverage_bounds = {}
        elif source.suffix.casefold() in {".jsonl", ".ndjson"}:
            rows, entities, header = self._read_recording(source)
            source_kind = "recording"
            client_version = header["client_version"]
            coverage_bounds = header["coverage_bounds"]
            floors = sorted(set(header["floors"]) | {int(row["z"]) for row in rows})
        else:
            raise ValueError("Supported inputs: OTBM and RME observation JSONL")
        rows = self._deduplicate_tiles(rows)
        return self._publish(
            source, source_sha, rows, entities, floors, source_kind,
            client_version=client_version, coverage_bounds=coverage_bounds,
        )

    def reprocess(self, path: str | Path) -> dict[str, Any]:
        """Replay the source file through the current parser and normalizer."""
        return self.ingest(path)

    def coverage(self, source_sha256: str) -> dict[str, Any]:
        with sqlite3.connect(self.db_path) as db:
            source = db.execute(
                "SELECT source_label,source_kind,parser_version,client_version,bounds_json,floors_json FROM observation_sources WHERE source_sha256=?",
                (source_sha256,),
            ).fetchone()
            if not source:
                raise ValueError("Unknown observation source hash")
            floor_rows = db.execute(
                "SELECT floor,observed_count,known_empty_count,expected_count,coverage_percent,image_path,unobserved_count FROM observation_floor_coverage WHERE source_sha256=? ORDER BY floor",
                (source_sha256,),
            ).fetchall()
            entities = db.execute(
                "SELECT kind,COUNT(*) FROM gameplay_observations WHERE source_sha256=? GROUP BY kind",
                (source_sha256,),
            ).fetchall()
        return {
            "source": source[0], "source_kind": source[1],
            "parser_version": source[2], "client_version": source[3],
            "bounds_by_floor": json.loads(source[4]),
            "floors": json.loads(source[5]),
            "floor_coverage": [
                {"floor": f, "observed_tiles": observed, "known_empty_tiles": empty,
                 "expected_cells": expected, "coverage_percent": percent,
                 "unobserved_cells": unobserved, "minimap_path": image}
                for f, observed, empty, expected, percent, image, unobserved in floor_rows
            ],
            "gameplay_entities": dict(entities),
            "privacy": "coordinates and ordered stacks are stored locally only",
        }

    def shared_summary(self, source_sha256: str) -> dict[str, Any]:
        """Return coordinate-free counts safe for explicit optional exchange."""
        report = self.coverage(source_sha256)
        materials: Counter[int] = Counter()
        with sqlite3.connect(self.db_path) as db:
            for (stack_json,) in db.execute(
                "SELECT normalized_stack_json FROM observed_tiles WHERE source_sha256=?",
                (source_sha256,),
            ):
                stack = json.loads(stack_json)
                for item_id in stack.get("items", ()):
                    materials[self._item_value(item_id)] += 1
                if stack.get("ground_id") is not None:
                    materials[int(stack["ground_id"])] += 1
        return {
            "source_sha256": source_sha256,
            "source_label": Path(report["source"]).name,
            "source_kind": report["source_kind"],
            "client_version": report["client_version"],
            "parser_version": report["parser_version"],
            "floors": [
                {key: floor[key] for key in (
                    "floor", "observed_tiles", "known_empty_tiles", "expected_cells",
                    "coverage_percent", "unobserved_cells",
                )}
                for floor in report["floor_coverage"]
            ],
            "material_frequency": [
                {"item_id": item_id, "count": count}
                for item_id, count in materials.most_common(256)
            ],
            "gameplay_entity_counts": report["gameplay_entities"],
            "privacy": "aggregate only; no coordinates, stacks, or local paths",
        }

    def cache_shared_summaries(self, rows: list[dict[str, Any]]) -> int:
        """Cache remote aggregates locally for offline Planner context."""
        saved = 0
        with sqlite3.connect(self.db_path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS shared_observation_summaries(
                source_sha256 TEXT PRIMARY KEY, source_label TEXT NOT NULL,
                payload_json TEXT NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            for row in rows:
                summary = row.get("observation_summary") if isinstance(row, dict) else None
                source_sha = str(summary.get("source_sha256", "")) if isinstance(summary, dict) else ""
                if len(source_sha) != 64 or any(char not in "0123456789abcdef" for char in source_sha.casefold()):
                    continue
                db.execute(
                    "INSERT INTO shared_observation_summaries(source_sha256,source_label,payload_json) "
                    "VALUES(?,?,?) ON CONFLICT(source_sha256) DO UPDATE SET "
                    "source_label=excluded.source_label,payload_json=excluded.payload_json,updated_at=CURRENT_TIMESTAMP",
                    (source_sha, str(summary.get("source_label", row.get("name", "shared map")))[:160],
                     json.dumps(summary, ensure_ascii=False, sort_keys=True)),
                )
                saved += 1
        return saved

    def shared_knowledge(self, query: str = "", limit: int = 8) -> list[dict[str, Any]]:
        needle = f"%{str(query).casefold()}%"
        with sqlite3.connect(self.db_path) as db:
            try:
                rows = db.execute(
                    "SELECT payload_json FROM shared_observation_summaries "
                    "WHERE lower(source_label) LIKE ? ORDER BY updated_at DESC LIMIT ?",
                    (needle, max(1, min(32, int(limit)))),
                ).fetchall()
            except sqlite3.OperationalError:
                return []
        return [json.loads(payload) for (payload,) in rows]

    def _read_otbm(self, source: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[int]]:
        analyzer = ReferenceMapCorpusAnalyzer(self.root)
        tiles, towns = self._read_tiles_with_attributes(source, analyzer)
        if not tiles:
            raise ValueError("OTBM contains no observed tiles")
        rows = []
        for tile in tiles:
            raw_items = list(tile.get("items", ()))
            ground = tile.get("ground")
            color_tile = dict(tile)
            color_tile["items"] = ([int(ground)] if ground is not None else []) + [
                self._item_value(value) for value in raw_items
            ]
            color = analyzer._tile_minimap_color(color_tile)
            rows.append({
                "x": int(tile["x"]), "y": int(tile["y"]), "z": int(tile["z"]),
                "state": "observed", "ground_id": int(ground) if ground is not None else None,
                "items": raw_items, "minimap_color": int(color[0]) if color else None,
                "confidence": 1.0, "observed_at": None,
            })
        entities: list[dict[str, Any]] = []
        for town in towns:
            entities.append(self._entity("town", (town["x"], town["y"], town["z"]), town, 1.0, "otbm-town-node"))
        for tile in tiles:
            house_id = tile.get("house_id")
            if house_id:
                entities.append(self._entity(
                    "house", (tile["x"], tile["y"], tile["z"]),
                    {"house_id": int(house_id)}, 1.0, "otbm-house-tile",
                ))
        try:
            from workspace_core.editor.spawn_sidecar_loader import parse_spawn_sidecars
            spawns, _diagnostics = parse_spawn_sidecars(source)
        except (ImportError, OSError, ValueError):
            spawns = {}
        for (x, y, z), spawn in spawns.items():
            kind = str(spawn.get("kind", "monster")).casefold()
            entities.append(self._entity(
                "npc" if kind == "npc" else "spawn", (x, y, z), spawn,
                1.0, f"{source.stem}-{kind}.xml",
            ))
        floors = sorted({int(row["z"]) for row in rows})
        return rows, entities, floors

    def _read_tiles_with_attributes(
        self, source: Path, analyzer: ReferenceMapCorpusAnalyzer,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        reader_path = source
        temporary_path: Path | None = None
        with source.open("rb") as probe:
            compressed = probe.read(2) == b"\x1f\x8b"
        if compressed:
            handle = tempfile.NamedTemporaryFile(suffix=".otbm", delete=False)
            temporary_path = Path(handle.name)
            try:
                handle.write(gzip.decompress(source.read_bytes()))
                handle.close()
                reader_path = temporary_path
            except Exception:
                handle.close()
                temporary_path.unlink(missing_ok=True)
                raise
        tiles: list[dict[str, Any]] = []
        towns: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        area: tuple[int, int, int] | None = None
        tile_depth = -1

        def finish() -> None:
            nonlocal current
            if current is not None:
                tiles.append(current)
                current = None

        try:
            with OTBMNodeReader(reader_path) as reader:
                def on_node(node: OTBMNode, _context: dict[str, Any]) -> None:
                    nonlocal current, area, tile_depth
                    if node.node_type == 0x04:
                        finish()
                        area = OTBMAttributeReader.parse_tile_area(node.attrs)
                    elif node.node_type in (0x05, 0x0E) and area is not None:
                        finish()
                        current = OTBMAttributeReader.parse_tile(
                            node.attrs, *area, house=node.node_type == 0x0E,
                        )
                        tile_depth = node.depth
                    elif node.node_type == 0x06 and current is not None and node.depth == tile_depth + 1:
                        current["items"].append(OTBMAttributeReader.parse_item(node.attrs))
                    elif node.node_type == 0x0D:
                        finish()
                        towns.append(analyzer._town(node.attrs))
                reader.traverse(on_node, max_nodes=None, max_bytes=None)
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        finish()
        return tiles, towns

    def _read_recording(self, source: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        if source.stat().st_size > MAX_RECORDING_BYTES:
            raise ValueError("Observation recording exceeds 64 MiB")
        rows: list[dict[str, Any]] = []
        entities: list[dict[str, Any]] = []
        header: dict[str, Any] | None = None
        with source.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, start=1):
                if not line.strip():
                    continue
                if line_number > MAX_RECORDS + 1:
                    raise ValueError("Observation recording exceeds one million records")
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Invalid JSONL at line {line_number}") from exc
                if header is None:
                    header = self._validate_header(record)
                    continue
                kind = record.get("type")
                if kind == "tile":
                    coord = self._coord(record.get("coord"))
                    state = str(record.get("state", "observed"))
                    if state not in {"observed", "known_empty"}:
                        raise ValueError(f"Invalid tile state at line {line_number}")
                    if str(coord[2]) in header["coverage_bounds"]:
                        bounds = header["coverage_bounds"][str(coord[2])]
                        if not (bounds["min_x"] <= coord[0] <= bounds["max_x"] and bounds["min_y"] <= coord[1] <= bounds["max_y"]):
                            raise ValueError(f"Tile lies outside declared coverage bounds at line {line_number}")
                    rows.append({
                        "x": coord[0], "y": coord[1], "z": coord[2], "state": state,
                        "ground_id": self._item_id(record.get("ground_id"), optional=True),
                        "items": self._items(record.get("items", [])),
                        "minimap_color": self._color(record.get("minimap_color")),
                        "confidence": self._confidence(record.get("confidence", 1.0)),
                        "observed_at": str(record.get("observed_at", ""))[:64] or None,
                    })
                elif kind == "entity":
                    entity_type = str(record.get("entity_type", "")).casefold()
                    if entity_type not in _ENTITY_TYPES:
                        raise ValueError(f"Unsupported entity type at line {line_number}")
                    entities.append(self._entity(
                        entity_type, self._coord(record.get("coord")),
                        record.get("data", {}), self._confidence(record.get("confidence", 0.5)),
                        str(record.get("provenance", "recording"))[:160],
                    ))
                else:
                    raise ValueError(f"Unsupported record type at line {line_number}")
        if header is None:
            raise ValueError("Observation recording has no header")
        if not rows:
            raise ValueError("Observation recording contains no tile records")
        return rows, entities, header

    @classmethod
    def _validate_header(cls, value: dict[str, Any]) -> dict[str, Any]:
        if value.get("type") != "header" or value.get("format") != FORMAT:
            raise ValueError(f"Recording format must be {FORMAT}")
        bounds: dict[str, dict[str, int]] = {}
        for floor, raw in dict(value.get("coverage_bounds", {})).items():
            z = int(floor)
            if not 0 <= z <= 15 or not isinstance(raw, dict):
                raise ValueError("Invalid coverage floor/bounds")
            min_x, min_y = int(raw["min_x"]), int(raw["min_y"])
            max_x, max_y = int(raw["max_x"]), int(raw["max_y"])
            if min_x > max_x or min_y > max_y or any(abs(v) > MAX_COORD for v in (min_x, min_y, max_x, max_y)):
                raise ValueError("Invalid coverage rectangle")
            if (max_x - min_x + 1) * (max_y - min_y + 1) > 4_000_000:
                raise ValueError("Coverage rectangle exceeds four million cells")
            bounds[str(z)] = {"min_x": min_x, "min_y": min_y, "max_x": max_x, "max_y": max_y}
        floors = sorted({int(z) for z in value.get("floors", bounds.keys())})
        if any(z < 0 or z > 15 for z in floors):
            raise ValueError("Floor must be between 0 and 15")
        return {
            "client_version": str(value.get("client_version", "unknown"))[:64],
            "coverage_bounds": bounds,
            "floors": floors,
        }

    def _publish(
        self, source: Path, source_sha: str, rows: list[dict[str, Any]],
        entities: list[dict[str, Any]], floors: list[int], source_kind: str,
        *, client_version: str | None, coverage_bounds: dict[str, Any],
    ) -> dict[str, Any]:
        from core.editor.item_type_flags import RMEItemTypeCatalog

        catalog = RMEItemTypeCatalog.load(self.root)
        normalized_rows = []
        diagnostics: Counter[str] = Counter()
        for row in rows:
            raw_ids = list(row["items"])
            ground_id = row["ground_id"]
            coord = TileCoord(int(row["x"]), int(row["y"]), int(row["z"]))
            stack = TileStack(coord=coord, ground_id=ground_id, items=tuple(raw_ids))
            normalized, warnings = normalize_tile_stack(stack, catalog)
            diagnostics.update(w.split(" ", 1)[0] for w in warnings)
            # Observation data is evidence: keep its captured stack order intact.
            # The canonical sorter is reported as a diagnostic, never substituted.
            row["normalized_stack"] = {
                "ground_id": normalized.ground_id,
                "items": [self._normalize_special_item(value, catalog) for value in raw_ids],
            }
            normalized_rows.append(row)
        floor_reports, bounds_by_floor = self._floor_reports(
            source_sha, rows, floors, coverage_bounds,
        )
        material_counts: Counter[int] = Counter()
        for row in normalized_rows:
            if row["ground_id"] is not None:
                material_counts[int(row["ground_id"])] += 1
            material_counts.update(self._item_value(value) for value in row["normalized_stack"]["items"])
        with sqlite3.connect(self.db_path) as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM observed_tiles WHERE source_sha256=?", (source_sha,))
            db.execute("DELETE FROM gameplay_observations WHERE source_sha256=?", (source_sha,))
            db.execute("DELETE FROM observation_floor_coverage WHERE source_sha256=?", (source_sha,))
            db.execute(
                "INSERT INTO observation_sources VALUES(?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(source_sha256) DO UPDATE SET parser_version=excluded.parser_version, "
                "client_version=excluded.client_version,bounds_json=excluded.bounds_json, "
                "floors_json=excluded.floors_json,updated_at=excluded.updated_at,source_path_local=excluded.source_path_local,tile_count=excluded.tile_count",
                (source_sha, source.name, source_kind, FORMAT if source_kind == "recording" else "otbm",
                 PARSER_VERSION, client_version, json.dumps(bounds_by_floor), json.dumps(floors),
                 str(source), datetime.now(timezone.utc).isoformat(), len(rows)),
            )
            db.executemany(
                "INSERT INTO observed_tiles VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                [(source_sha, int(r["x"]), int(r["y"]), int(r["z"]), r["state"],
                  json.dumps({"ground_id": r["ground_id"], "items": r["items"]}),
                  json.dumps(r["normalized_stack"]), r["minimap_color"], float(r["confidence"]),
                  r["observed_at"], PARSER_VERSION) for r in normalized_rows],
            )
            db.executemany(
                "INSERT INTO gameplay_observations VALUES(?,?,?,?,?,?,?,?,?)",
                [(source_sha, e["entity_id"], e["kind"], *e["coord"], json.dumps(e["data"]),
                  float(e["confidence"]), json.dumps(e["provenance"])) for e in entities],
            )
            db.executemany(
                "INSERT INTO observation_floor_coverage VALUES(?,?,?,?,?,?,?,?,?)",
                [(source_sha, f["floor"], f["observed_tiles"], f["known_empty_tiles"],
                  f["expected_cells"], f["coverage_percent"], f["unobserved_cells"],
                  json.dumps(f["bounds"], sort_keys=True), f["minimap_path"]) for f in floor_reports],
            )
            db.execute(
                "INSERT INTO observation_reprocess_runs(source_sha256,parser_version,record_count,diagnostics_json) VALUES(?,?,?,?)",
                (source_sha, PARSER_VERSION, len(rows), json.dumps(dict(diagnostics), sort_keys=True)),
            )
        return {
            "status": "PASS", "format": FORMAT, "source_sha256": source_sha,
            "source_label": source.name, "source_kind": source_kind,
            "parser_version": PARSER_VERSION, "client_version": client_version,
            "floors": floor_reports, "entities": dict(Counter(e["kind"] for e in entities)),
            "normalization_diagnostics": dict(diagnostics),
            "privacy": "coordinates, ordered stacks, and source path remain local",
        }

    def _floor_reports(
        self, source_sha: str, rows: list[dict[str, Any]], floors: list[int],
        declared_bounds: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        output = self.output_dir / source_sha[:16]
        output.mkdir(parents=True, exist_ok=True)
        reports = []
        all_bounds: dict[str, Any] = {}
        by_floor = {z: [r for r in rows if int(r["z"]) == z] for z in floors}
        for z in floors:
            floor_rows = by_floor.get(z, [])
            if not floor_rows and str(z) not in declared_bounds:
                continue
            if str(z) in declared_bounds:
                bounds = declared_bounds[str(z)]
            else:
                bounds = {
                    "min_x": min(int(r["x"]) for r in floor_rows),
                    "min_y": min(int(r["y"]) for r in floor_rows),
                    "max_x": max(int(r["x"]) for r in floor_rows),
                    "max_y": max(int(r["y"]) for r in floor_rows),
                }
            min_x, min_y, max_x, max_y = (bounds[k] for k in ("min_x", "min_y", "max_x", "max_y"))
            expected = (max_x - min_x + 1) * (max_y - min_y + 1)
            observed = sum(1 for r in floor_rows if r["state"] == "observed")
            empty = sum(1 for r in floor_rows if r["state"] == "known_empty")
            covered = observed + empty
            width, height = max_x - min_x + 1, max_y - min_y + 1
            scale = min(1.0, 1024 / max(1, width), 1024 / max(1, height))
            image_width, image_height = max(1, round(width * scale)), max(1, round(height * scale))
            image = Image.new("RGB", (image_width, image_height), (62, 72, 82))
            draw = ImageDraw.Draw(image)
            for row in floor_rows:
                px = min(image_width - 1, int((int(row["x"]) - min_x) * scale))
                py = min(image_height - 1, int((int(row["y"]) - min_y) * scale))
                color = (30, 35, 40) if row["state"] == "known_empty" else (
                    rme_minimap_color_to_rgb(int(row["minimap_color"]))
                    if row["minimap_color"] is not None else (180, 90, 180)
                )
                draw.point((px, py), fill=color)
            for x in range(0, image.width, 16):
                draw.line((x, 0, x, image.height), fill=(16, 16, 16))
            for y in range(0, image.height, 16):
                draw.line((0, y, image.width, y), fill=(16, 16, 16))
            image_path = output / f"floor-{z}.png"
            image.save(image_path)
            report = {
                "floor": z, "bounds": bounds, "observed_tiles": observed,
                "known_empty_tiles": empty, "expected_cells": expected,
                "coverage_percent": round(covered / max(1, expected) * 100, 3),
                "unobserved_cells": max(0, expected - covered),
                "coverage_basis": "declared_recording_bounds" if str(z) in declared_bounds else "serialized_otbm_extent",
                "minimap_path": str(image_path),
            }
            reports.append(report)
            all_bounds[str(z)] = bounds
        return reports, all_bounds

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS observation_sources(
                    source_sha256 TEXT PRIMARY KEY, source_label TEXT NOT NULL,
                    source_kind TEXT NOT NULL, source_format TEXT NOT NULL,
                    parser_version INTEGER NOT NULL, client_version TEXT,
                    bounds_json TEXT NOT NULL, floors_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL, source_path_local TEXT NOT NULL,
                    tile_count INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS observed_tiles(
                    source_sha256 TEXT NOT NULL, x INTEGER NOT NULL, y INTEGER NOT NULL,
                    z INTEGER NOT NULL CHECK(z BETWEEN 0 AND 15), state TEXT NOT NULL,
                    raw_stack_json TEXT NOT NULL, normalized_stack_json TEXT NOT NULL,
                    minimap_color INTEGER, confidence REAL NOT NULL,
                    observed_at TEXT, parser_version INTEGER NOT NULL,
                    PRIMARY KEY(source_sha256,x,y,z)
                );
                CREATE TABLE IF NOT EXISTS gameplay_observations(
                    source_sha256 TEXT NOT NULL, entity_id TEXT NOT NULL, kind TEXT NOT NULL,
                    x INTEGER NOT NULL, y INTEGER NOT NULL, z INTEGER NOT NULL,
                    data_json TEXT NOT NULL, confidence REAL NOT NULL,
                    provenance_json TEXT NOT NULL,
                    PRIMARY KEY(source_sha256,entity_id)
                );
                CREATE TABLE IF NOT EXISTS observation_floor_coverage(
                    source_sha256 TEXT NOT NULL, floor INTEGER NOT NULL,
                    observed_count INTEGER NOT NULL, known_empty_count INTEGER NOT NULL,
                    expected_count INTEGER NOT NULL, coverage_percent REAL NOT NULL,
                    unobserved_count INTEGER NOT NULL, bounds_json TEXT NOT NULL,
                    image_path TEXT NOT NULL, PRIMARY KEY(source_sha256,floor)
                );
                CREATE TABLE IF NOT EXISTS observation_reprocess_runs(
                    run_id INTEGER PRIMARY KEY AUTOINCREMENT, source_sha256 TEXT NOT NULL,
                    parser_version INTEGER NOT NULL, record_count INTEGER NOT NULL,
                    diagnostics_json TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
            """)

    @staticmethod
    def _entity(kind: str, coord: Iterable[Any], data: Any, confidence: float, provenance: str) -> dict[str, Any]:
        position = tuple(int(v) for v in coord)
        if kind not in _ENTITY_TYPES or len(position) != 3 or abs(position[0]) > MAX_COORD or abs(position[1]) > MAX_COORD or not 0 <= position[2] <= 15:
            raise ValueError("Invalid gameplay observation coordinate")
        payload = data if isinstance(data, dict) else {"value": str(data)}
        canonical = json.dumps([kind, position, payload, provenance], sort_keys=True, ensure_ascii=False)
        return {"kind": kind, "coord": position, "data": payload,
                "confidence": MapObservationStore._confidence(confidence),
                "provenance": {"source": provenance},
                "entity_id": hashlib.sha256(canonical.encode("utf-8")).hexdigest()}

    @staticmethod
    def _coord(value: Any) -> tuple[int, int, int]:
        if not isinstance(value, (list, tuple)) or len(value) != 3:
            raise ValueError("Coordinate must be [x,y,z]")
        x, y, z = (int(part) for part in value)
        if abs(x) > MAX_COORD or abs(y) > MAX_COORD or not 0 <= z <= 15:
            raise ValueError("Coordinate outside supported OTBM range")
        return x, y, z

    @staticmethod
    def _items(value: Any) -> list[int | dict[str, Any]]:
        if not isinstance(value, list) or len(value) > 256:
            raise ValueError("items must be a list of at most 256 IDs")
        return [MapObservationStore._json_item(item) for item in value]

    @staticmethod
    def _item_value(value: Any) -> int:
        candidate = value.get("item_id", value.get("id")) if isinstance(value, dict) else value
        if candidate is None:
            raise ValueError("Observed item is missing its official ID")
        return int(candidate)

    @staticmethod
    def _deduplicate_tiles(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
        merged: dict[tuple[int, int, int], dict[str, Any]] = {}
        for row in rows:
            key = (int(row["x"]), int(row["y"]), int(row["z"]))
            previous = merged.get(key)
            if previous is None:
                merged[key] = row
                continue
            combined_confidence = 1.0 - (1.0 - float(previous["confidence"])) * (1.0 - float(row["confidence"]))
            chosen = row if float(row["confidence"]) >= float(previous["confidence"]) else previous
            merged[key] = dict(chosen, confidence=round(combined_confidence, 6))
        return list(merged.values())

    @staticmethod
    def _normalize_special_item(value: Any, catalog: Any) -> int | dict[str, Any]:
        item = MapObservationStore._json_item(value)
        if not isinstance(item, dict):
            return item
        entry = catalog.get(int(item["id"]))
        flags = {str(flag).casefold() for flag in getattr(entry, "exact_flags", ())}
        if {"splash", "fluid_container"}.intersection(flags):
            raw = item.get("subtype", item.get("count", 1))
            try:
                from workspace_core.rendering.tile_renderer import _LIQUID_SPRITE_SUBTYPE
                item["render_subtype"] = int(_LIQUID_SPRITE_SUBTYPE.get(int(raw), 0))
            except (ImportError, TypeError, ValueError):
                item["render_subtype"] = None
        return item

    @staticmethod
    def _json_item(value: Any) -> int | dict[str, Any]:
        item_id = MapObservationStore._item_id(
            value.get("item_id", value.get("id")) if isinstance(value, dict) else value
        )
        if not isinstance(value, dict):
            return int(item_id)
        allowed = {"id", "item_id", "attributes", "count", "subtype", "render_subtype", "action_id", "unique_id",
                   "depot_id", "charges", "house_door_id", "text", "description",
                   "teleport_destination"}
        result = {str(key): val for key, val in value.items() if key in allowed}
        result["id"] = int(item_id)
        json.dumps(result, ensure_ascii=False)
        return result

    @staticmethod
    def _item_id(value: Any, *, optional: bool = False) -> int | None:
        if value is None and optional:
            return None
        item_id = int(value)
        if not 1 <= item_id <= 65535:
            raise ValueError("Item ID outside OTBM uint16 range")
        return item_id

    @staticmethod
    def _color(value: Any) -> int | None:
        if value is None:
            return None
        color = int(value)
        if not 0 <= color <= 255:
            raise ValueError("Minimap color must be an official byte value")
        return color

    @staticmethod
    def _confidence(value: Any) -> float:
        score = float(value)
        if not 0.0 <= score <= 1.0:
            raise ValueError("Confidence must be between 0 and 1")
        return score

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
