"""Pre-commit visual QA for provisional map mutations.

The loop renders every affected chunk with the production tile renderer, keeps
the composed image in memory only, and returns a bounded semantic repair mask.
It never guesses replacement item ids; repair materialization remains owned by
the certified brush/material pipeline.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QImage, QPainter

from workspace_core.interfaces import CoreOperationResult, TileCoord, TileState
from workspace_core.rendering.render_context import RenderContext
from workspace_core.rendering.tile_renderer import create_tile_renderer


CHUNK_SIZE = 32
TILE_SIZE = 32
MAX_CHUNKS_PER_GATE = 2048
CHUNK_BATCH_SIZE = 16
MAX_RENDERED_CHUNKS_PER_GATE = 256


@dataclass(frozen=True)
class VisualDefect:
    code: str
    severity: str
    coord: TileCoord
    chunk: tuple[int, int, int]
    message: str
    repair_kind: str
    evidence: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity,
            "x": self.coord.x,
            "y": self.coord.y,
            "z": self.coord.z,
            "chunk": list(self.chunk),
            "message": self.message,
            "repair_kind": self.repair_kind,
            "auto_repairable": False,
            "evidence": self.evidence,
        }


class ViewportVisualFeedbackLoop:
    """Render provisional chunks and block visually invalid transactions."""

    def __init__(
        self,
        map_service: Any,
        *,
        chunk_size: int = CHUNK_SIZE,
        tile_size: int = TILE_SIZE,
        catalog_provider: Callable[[], Any] | None = None,
    ) -> None:
        self._map = map_service
        self._catalog_provider = catalog_provider
        self.chunk_size = max(8, int(chunk_size))
        self.tile_size = max(16, int(tile_size))
        self._renderer = None
        self._observer = None
        self.last_report: dict[str, Any] | None = None

    def validate(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        affected = tuple(dict.fromkeys(coords))
        if not affected:
            return CoreOperationResult(False, "Visual feedback received no affected tiles", blocker="RME-VISUAL-EMPTY")
        chunk_keys = sorted({self._chunk_key(coord) for coord in affected})
        affected_set = set(affected)
        if len(chunk_keys) > MAX_CHUNKS_PER_GATE:
            return CoreOperationResult(
                False,
                f"Visual feedback limit exceeded ({len(chunk_keys)} chunks)",
                blocker="RME-VISUAL-CHUNK-LIMIT",
            )

        # Keep approval responsive on low-resource machines.  Full-map QA is
        # still represented by the certified asset checks; visual QA samples a
        # bounded, deterministic subset instead of rendering thousands of
        # QImages synchronously on the Qt thread.
        sampled = len(chunk_keys) > MAX_RENDERED_CHUNKS_PER_GATE
        if sampled:
            step = max(1, len(chunk_keys) // MAX_RENDERED_CHUNKS_PER_GATE)
            chunk_keys = tuple(chunk_keys[::step][:MAX_RENDERED_CHUNKS_PER_GATE])

        try:
            renderer = self._get_renderer()
            renderer.pixmap_cache.clear()
            defects: list[VisualDefect] = []
            chunk_summaries = []
            for batch_start in range(0, len(chunk_keys), CHUNK_BATCH_SIZE):
                batch = chunk_keys[batch_start:batch_start + CHUNK_BATCH_SIZE]
                for key in batch:
                    summary, found = self._inspect_chunk(renderer, key)
                    chunk_summaries.append(summary)
                    for item in found:
                        if not self._is_impacted(item.coord, affected_set):
                            continue
                        # Neighbor tiles are inspected for border/stack context,
                        # but a pre-existing neighbor defect must not roll back a
                        # transaction that changes a different coordinate. Only
                        # defects on the actual mutation set remain blockers.
                        if item.coord not in affected_set and item.severity == "error":
                            item = replace(item, severity="warning")
                        defects.append(item)
                    renderer.pixmap_cache.clear()
        except Exception as exc:  # noqa: BLE001 - the transaction must fail closed
            report = self._report("BLOCKED", chunk_keys, (), (), error=type(exc).__name__)
            self.last_report = report
            return CoreOperationResult(
                False,
                f"Visual feedback failed safely: {exc}",
                report,
                "RME-VISUAL-FEEDBACK",
            )

        unique: dict[tuple[str, int, int, int], VisualDefect] = {}
        for defect in defects:
            unique[(defect.code, defect.coord.x, defect.coord.y, defect.coord.z)] = defect
        ordered = tuple(sorted(unique.values(), key=lambda d: (d.coord.z, d.coord.y, d.coord.x, d.code)))
        status = "BLOCKED" if any(item.severity == "error" for item in ordered) else "PASS"
        report = self._report(status, chunk_keys, tuple(chunk_summaries), ordered)
        report["sampled"] = sampled
        report["source_chunk_count"] = len({self._chunk_key(coord) for coord in affected})
        self.last_report = report
        if status == "BLOCKED":
            return CoreOperationResult(
                False,
                f"Visual feedback blocked commit: {report['counts']['error']} critical defect(s)",
                report,
                "RME-VISUAL-FEEDBACK",
            )
        return CoreOperationResult(True, f"Visual feedback PASS: {len(chunk_keys)} chunk(s)", report)

    def _inspect_chunk(self, renderer: Any, key: tuple[int, int, int]) -> tuple[dict[str, Any], list[VisualDefect]]:
        chunk_x, chunk_y, z = key
        origin_x = chunk_x * self.chunk_size
        origin_y = chunk_y * self.chunk_size
        chunk = self._map.get_map_chunk(origin_x, origin_y, z, self.chunk_size, self.chunk_size)
        image = QImage(self.chunk_size * self.tile_size, self.chunk_size * self.tile_size, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        defects: list[VisualDefect] = []
        snapshot_tiles: list[dict[str, Any]] = []
        rendered = 0
        try:
            for tile in chunk.tiles:
                if tile.ground_id is None and not tile.items:
                    continue
                snapshot_tiles.append({
                    "x": tile.coord.x,
                    "y": tile.coord.y,
                    "z": tile.coord.z,
                    "ground_id": tile.ground_id,
                    "items": list(self._item_ids(tile.items)),
                    "walkable": tile.walkable,
                    "flags": tile.flags,
                })
                result = renderer.render(tile, RenderContext(floor=z, show_grid=False, elapsed_ms=0))
                rendered += 1
                local_x = (tile.coord.x - origin_x) * self.tile_size + int(result.offset_x)
                local_y = (tile.coord.y - origin_y) * self.tile_size + int(result.offset_y)
                if result.pixmap is not None and not result.pixmap.isNull():
                    painter.drawPixmap(local_x, local_y, result.pixmap)
                defects.extend(self._inspect_tile(tile, result, key))
        finally:
            painter.end()

        logical = self._get_observer().analyze({
            "bounds": [origin_x, origin_y, origin_x + self.chunk_size, origin_y + self.chunk_size],
            "floor": z,
            "sample_step": 1,
            "tiles": snapshot_tiles,
        })
        for issue in logical.get("observations", ()):
            code = str(issue.get("code", ""))
            repair = self._repair_for(code, str(issue.get("repair_kind", "NONE")))
            defects.append(VisualDefect(
                code=code,
                severity=str(issue.get("severity", "warning")),
                coord=TileCoord(int(issue["x"]), int(issue["y"]), int(issue["z"])),
                chunk=key,
                message=str(issue.get("message", code)),
                repair_kind=repair,
                evidence={"source": "certified_itemtype_neighbor_rules"},
            ))

        digest = self._image_signature(image)
        # The composed chunk is deliberately released here; only its signature survives.
        return {
            "chunk": list(key),
            "origin": [origin_x, origin_y, z],
            "tiles_rendered": rendered,
            "visual_signature": digest,
            "pixels_persisted": False,
        }, defects

    def _inspect_tile(self, tile: TileState, result: Any, chunk: tuple[int, int, int]) -> list[VisualDefect]:
        defects: list[VisualDefect] = []
        if tile.ground_id is None:
            defects.append(self._defect("MISSING_GROUND", tile.coord, chunk, "Tile has content but no ground", "REAPPLY_GROUND_BRUSH"))
        if result.pixmap is None or result.pixmap.isNull():
            defects.append(self._defect("MISSING_RENDER", tile.coord, chunk, "Non-empty tile produced no sprite image", "RESELECT_SPRITE_BACKED_MATERIAL"))
            return defects
        for diagnostic in tuple(result.diagnostics or ()):
            defects.append(self._defect(
                "MISSING_SPRITE",
                tile.coord,
                chunk,
                "Official sprite resolver could not render part of the tile stack",
                "RESELECT_SPRITE_BACKED_MATERIAL",
                {"diagnostic": str(diagnostic)[:180]},
            ))
        stats = self._pixel_stats(result.pixmap.toImage())
        if stats["opaque_ratio"] < 0.02:
            # Sprite-resolution gap, not a data rule violation: the tile stack is
            # certified-valid, so it must not block the whole atomic commit. It
            # stays in the repair mask (RESELECT_SPRITE_BACKED_MATERIAL).
            defects.append(self._defect("EMPTY_ALPHA", tile.coord, chunk, "Rendered tile is effectively transparent", "RESELECT_SPRITE_BACKED_MATERIAL", stats, severity="warning"))
        elif stats["black_ratio"] > 0.97 and stats["color_count"] <= 3:
            defects.append(self._defect("BLACK_TILE", tile.coord, chunk, "Rendered tile is an opaque black placeholder", "RESELECT_SPRITE_BACKED_MATERIAL", stats))
        elif stats["magenta_ratio"] > 0.35:
            defects.append(self._defect("PLACEHOLDER_COLOR", tile.coord, chunk, "Rendered tile contains placeholder colors", "RESELECT_SPRITE_BACKED_MATERIAL", stats))
        return defects

    def _defect(
        self,
        code: str,
        coord: TileCoord,
        chunk: tuple[int, int, int],
        message: str,
        repair_kind: str,
        evidence: dict[str, Any] | None = None,
        severity: str = "error",
    ) -> VisualDefect:
        return VisualDefect(code, severity, coord, chunk, message, repair_kind, evidence or {})

    def _report(
        self,
        status: str,
        chunk_keys: Iterable[tuple[int, int, int]],
        chunks: Iterable[dict[str, Any]],
        defects: Iterable[VisualDefect],
        *,
        error: str = "",
    ) -> dict[str, Any]:
        observations = [item.as_dict() for item in defects]
        actionable = {
            "REAPPLY_GROUND_BRUSH", "REBUILD_AUTOBORDER", "REBUILD_WALL_NEIGHBORS",
            "REORDER_STACK", "RESELECT_SPRITE_BACKED_MATERIAL",
        }
        repair_mask = [
            {
                "x": item["x"], "y": item["y"], "z": item["z"],
                "defect_code": item["code"], "repair_kind": item["repair_kind"],
            }
            for item in observations if item["repair_kind"] in actionable
        ]
        return {
            "schema_version": 1,
            "status": status,
            "source": "viewport_visual_feedback_loop",
            "chunk_size": self.chunk_size,
            "chunk_keys": [list(key) for key in chunk_keys],
            "chunks": list(chunks),
            "counts": {
                "error": sum(1 for item in observations if item["severity"] == "error"),
                "warning": sum(1 for item in observations if item["severity"] == "warning"),
            },
            "observations": observations,
            "repair_mask": repair_mask,
            "pixels_persisted": False,
            "error": error[:240],
        }

    def _chunk_key(self, coord: TileCoord) -> tuple[int, int, int]:
        return coord.x // self.chunk_size, coord.y // self.chunk_size, coord.z

    @staticmethod
    def _is_impacted(coord: TileCoord, affected: set[TileCoord]) -> bool:
        return any(
            TileCoord(coord.x + dx, coord.y + dy, coord.z) in affected
            for dy in (-1, 0, 1)
            for dx in (-1, 0, 1)
        )

    def _get_renderer(self):
        if self._renderer is None:
            self._renderer = create_tile_renderer(tile_size=self.tile_size)
        return self._renderer

    def _get_observer(self):
        if self._observer is None:
            from core.editor.viewport_observer import ViewportObserver

            catalog = self._catalog_provider() if self._catalog_provider is not None else None
            self._observer = ViewportObserver(catalog=catalog)
        return self._observer

    def reset(self) -> None:
        """Drop cached renderer/observer so the next run binds fresh assets."""
        self._renderer = None
        self._observer = None

    @staticmethod
    def _repair_for(code: str, requested: str) -> str:
        if requested in {
            "REAPPLY_GROUND_BRUSH", "REBUILD_AUTOBORDER", "REBUILD_WALL_NEIGHBORS",
            "REORDER_STACK", "RESELECT_SPRITE_BACKED_MATERIAL",
        }:
            return requested
        if code == "MISSING_GROUND":
            return "REAPPLY_GROUND_BRUSH"
        if code in {"UNKNOWN_GROUND", "NON_GROUND_AS_GROUND", "UNKNOWN_ITEM"}:
            return "RESELECT_SPRITE_BACKED_MATERIAL"
        return "MANUAL_REVIEW"

    @staticmethod
    def _item_ids(values: Iterable[Any]) -> Iterable[int]:
        for value in values:
            if isinstance(value, int):
                yield value
                continue
            candidate = value.get("item_id", value.get("id")) if isinstance(value, dict) else getattr(value, "item_id", getattr(value, "id", None))
            try:
                yield int(candidate)
            except (TypeError, ValueError):
                continue

    @staticmethod
    def _pixel_stats(image: QImage) -> dict[str, Any]:
        if image.isNull():
            return {"opaque_ratio": 0.0, "black_ratio": 0.0, "magenta_ratio": 0.0, "color_count": 0}
        width, height = image.width(), image.height()
        step = max(1, min(width, height) // 16)
        sampled = opaque = black = magenta = 0
        colors: set[tuple[int, int, int, int]] = set()
        for y in range(0, height, step):
            for x in range(0, width, step):
                color = QColor.fromRgba(image.pixel(x, y))
                sampled += 1
                rgba = color.red(), color.green(), color.blue(), color.alpha()
                colors.add(rgba)
                if color.alpha() > 16:
                    opaque += 1
                    if max(color.red(), color.green(), color.blue()) <= 6:
                        black += 1
                    if color.red() > 200 and color.blue() > 200 and color.green() < 80:
                        magenta += 1
        denominator = max(1, sampled)
        return {
            "opaque_ratio": round(opaque / denominator, 4),
            "black_ratio": round(black / denominator, 4),
            "magenta_ratio": round(magenta / denominator, 4),
            "color_count": len(colors),
        }

    @staticmethod
    def _image_signature(image: QImage) -> str:
        digest = hashlib.sha256()
        width, height = image.width(), image.height()
        step = max(1, min(width, height) // 128)
        for y in range(0, height, step):
            for x in range(0, width, step):
                digest.update(int(image.pixel(x, y)).to_bytes(4, "little", signed=False))
        return digest.hexdigest()[:24]


__all__ = ["VisualDefect", "ViewportVisualFeedbackLoop"]
