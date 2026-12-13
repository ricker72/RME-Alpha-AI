"""Workspace bridge for deterministic and model-assisted viewport inspection."""

from __future__ import annotations

import uuid
import threading
from typing import Any, Iterable

from workspace_core.interfaces import AiProposal, CoreOperationResult, TileCoord


class ViewportObserverService:
    def __init__(self, services: Any) -> None:
        self.services = services
        self._observer = None
        self._observer_error = ""
        self._loading = False
        self._lock = threading.Lock()
        self._last_report: dict[str, Any] | None = None

    def warmup_async(self) -> None:
        with self._lock:
            if self._observer is not None or self._loading:
                return
            self._loading = True

        def load() -> None:
            try:
                from core.editor.viewport_observer import ViewportObserver
                waiter = getattr(self.services.engine, "wait_for_initialization", None)
                if callable(waiter) and not waiter(180.0):
                    raise RuntimeError("Certified Core did not finish ItemType initialization")
                catalog = self.services.engine.get_item_type_catalog()
                observer = ViewportObserver(catalog=catalog)
                with self._lock:
                    self._observer = observer
                    self._observer_error = ""
            except Exception as exc:  # noqa: BLE001
                with self._lock:
                    self._observer_error = str(exc)
            finally:
                with self._lock:
                    self._loading = False

        threading.Thread(target=load, name="RMEViewportCatalog", daemon=True).start()

    def capture_snapshot(
        self,
        bounds: tuple[int, int, int, int] | None = None,
        floor: int | None = None,
        *,
        max_tiles: int = 16_384,
    ) -> dict[str, Any]:
        min_x, min_y, max_x, max_y = bounds or self.services.map.get_visible_bounds()
        z = self.services.map.get_current_floor() if floor is None else int(floor)
        width, height = max(0, max_x - min_x), max(0, max_y - min_y)
        if width * height > max_tiles:
            scale = max(1, int((width * height / max_tiles) ** 0.5) + 1)
        else:
            scale = 1
        tiles = []
        chunk = self.services.map.get_map_chunk(min_x, min_y, z, width, height)
        for stack in chunk.tiles:
            if (stack.coord.x - min_x) % scale or (stack.coord.y - min_y) % scale:
                continue
            if stack.ground_id is None and not stack.items:
                continue
            tiles.append({
                "x": stack.coord.x, "y": stack.coord.y, "z": z,
                "ground_id": stack.ground_id,
                "items": list(_item_ids(stack.items)),
                "walkable": stack.walkable,
                "flags": stack.flags,
            })
        return {
            "bounds": [min_x, min_y, max_x, max_y],
            "floor": z,
            "sample_step": scale,
            "tiles": tiles,
        }

    def analyze_visible(
        self, bounds: tuple[int, int, int, int] | None = None, floor: int | None = None
    ) -> CoreOperationResult:
        observer = self._ready_observer()
        if observer is None:
            return CoreOperationResult(False, "Viewport observer is loading certified ItemTypes", blocker="RME-VIEWPORT-WARMUP")
        try:
            report = observer.analyze(self.capture_snapshot(bounds, floor))
        except Exception as exc:  # noqa: BLE001 - editor observer must never crash the UI
            return CoreOperationResult(False, f"Viewport observer failed safely: {exc}", blocker="RME-VIEWPORT-OBSERVER")
        self._last_report = report
        count = len(report.get("observations", ()))
        return CoreOperationResult(True, f"Viewport observer: {count} issue(s)", report)

    def review_with_models(
        self, bounds: tuple[int, int, int, int] | None = None, floor: int | None = None
    ) -> CoreOperationResult:
        try:
            from core.world_generator.planner_database_client import PlannerDatabaseClient

            client = self._planner_client(PlannerDatabaseClient)
            proposal = self.services.ai.current_proposal
            report = client.analyze_viewport(
                self.capture_snapshot(bounds, floor), ask_model=True,
                mode=self.services.ai.provider_mode(),
                objective=proposal.prompt if proposal is not None else "Review the current map viewport",
            )
        except Exception as exc:  # noqa: BLE001 - provider/network boundary is isolated
            return CoreOperationResult(False, f"Viewport AI review unavailable: {exc}", blocker="RME-VIEWPORT-AI")
        self._last_report = report
        return CoreOperationResult(True, "Viewport AI review ready", report)

    def review_visual_feedback(self, report: dict[str, Any]) -> CoreOperationResult:
        try:
            from core.world_generator.planner_database_client import PlannerDatabaseClient

            proposal = self.services.ai.current_proposal
            reviewed = self._planner_client(PlannerDatabaseClient).review_visual_feedback(
                report,
                mode=self.services.ai.provider_mode(),
                objective=proposal.prompt if proposal is not None else "Repair pre-commit viewport defects",
            )
        except Exception as exc:  # noqa: BLE001 - network/model feedback must not crash the editor
            return CoreOperationResult(False, f"Visual feedback review unavailable: {exc}", blocker="RME-VISUAL-AI")
        merged = dict(report)
        merged["model_review"] = reviewed.get("model_review", {})
        merged["planner_feedback"] = reviewed
        self._last_report = merged
        return CoreOperationResult(True, "Planner received the visual repair mask", merged)

    def stage_safe_repairs(self, report: dict[str, Any] | None = None) -> CoreOperationResult:
        active = report or self._last_report
        if not active:
            return CoreOperationResult(False, "No viewport report is available")
        bounds = tuple(int(value) for value in active.get("bounds", ()))
        floor = int(active.get("floor", self.services.map.get_current_floor()))
        if len(bounds) != 4:
            return CoreOperationResult(False, "Viewport report has invalid bounds")
        observer = self._ready_observer()
        if observer is None:
            return CoreOperationResult(False, "Viewport observer is not ready", blocker="RME-VIEWPORT-WARMUP")
        current = observer.analyze(self.capture_snapshot(bounds, floor))
        if current.get("snapshot_hash") != active.get("snapshot_hash"):
            return CoreOperationResult(False, "Viewport changed; analyze again before staging repairs", blocker="RME-VIEWPORT-STALE")
        changes = []
        for issue in active.get("observations", ()):
            if not isinstance(issue, dict) or not issue.get("auto_repairable"):
                continue
            if issue.get("repair_kind") != "REORDER_STACK":
                continue
            coord = TileCoord(int(issue["x"]), int(issue["y"]), int(issue["z"]))
            before = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            if not all(isinstance(item, int) for item in before.items):
                continue
            repair = issue.get("repair") or {}
            changes.append({
                "x": coord.x, "y": coord.y, "z": coord.z,
                "from": before.ground_id,
                "after": {"ground_id": before.ground_id, "items": list(repair.get("items", before.items))},
            })
        if not changes:
            return CoreOperationResult(False, "No unambiguous viewport repair can be staged")
        proposal = AiProposal(
            id=f"viewport-{uuid.uuid4().hex}",
            prompt="Certified viewport observer repair",
            plan={"changes": changes},
            diagnostics=("Generated from a fresh snapshot; user approval required",),
        )
        return self.services.ai.preview_external(proposal)

    @property
    def last_report(self) -> dict[str, Any] | None:
        return self._last_report

    def _ready_observer(self):
        with self._lock:
            observer, error = self._observer, self._observer_error
        if observer is None and not error:
            self.warmup_async()
        return observer

    @staticmethod
    def _planner_client(client_type):
        from workspace_core.runtime import resolve_planner_data_root

        return client_type(resolve_planner_data_root())


def _item_ids(values: Iterable[Any]) -> Iterable[int]:
    for value in values:
        if isinstance(value, int):
            yield value
            continue
        candidate = value.get("item_id", value.get("id")) if isinstance(value, dict) else getattr(value, "item_id", getattr(value, "id", None))
        if candidate is not None:
            try:
                yield int(candidate)
            except (TypeError, ValueError):
                continue


__all__ = ["ViewportObserverService"]
