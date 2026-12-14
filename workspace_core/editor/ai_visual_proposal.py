from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Callable, Iterable

from workspace_core.interfaces import AiProposal, CoreOperationResult, TileCoord, TileStack


@dataclass(frozen=True)
class AITileDiff:
    coord: TileCoord
    before: TileStack
    after: TileStack
    change_type: str
    valid: bool = True
    diagnostic: str = ""


@dataclass(frozen=True)
class AIVisualDiff:
    proposal_id: str
    entries: tuple[AITileDiff, ...]
    valid: bool
    bounds: tuple[int, int, int, int] | None
    diagnostics: tuple[str, ...] = ()

    @property
    def affected_coords(self) -> tuple[TileCoord, ...]:
        return tuple(entry.coord for entry in self.entries)


class AIVisualProposalEngine:
    """Build a non-mutating tile diff, then apply it as one atomic map action."""

    def __init__(
        self,
        engine: Any,
        map_service: Any,
        *,
        max_changes: int = 250_000,
        visual_gate: Callable[[Iterable[TileCoord]], CoreOperationResult] | None = None,
    ) -> None:
        self._engine = engine
        self._map = map_service
        self._max_changes = max(1, int(max_changes))
        self._visual_gate = visual_gate
        self.current: AIVisualDiff | None = None
        self.last_visual_report: dict[str, Any] | None = None

    def preview(self, proposal: AiProposal | dict[str, Any]) -> CoreOperationResult:
        proposal_id, plan = self._proposal_parts(proposal)
        raw_changes = self._extract_changes(plan)
        if not raw_changes:
            materialize = getattr(self._engine, "materialize_ai_preview", None)
            if callable(materialize):
                generated = materialize(proposal_id)
                if not generated.ok:
                    self.current = None
                    return generated
                raw_changes = tuple((generated.payload or {}).get("changes", ()))
        if not raw_changes:
            self.current = None
            return CoreOperationResult(
                False,
                "AI proposal has no materialized tile changes to preview",
                blocker="RME-AI-DIFF-EMPTY",
            )
        if len(raw_changes) > self._max_changes:
            self.current = None
            return CoreOperationResult(
                False,
                f"AI proposal exceeds visual diff limit ({self._max_changes} tiles)",
                blocker="RME-AI-DIFF-LIMIT",
            )

        entries: list[AITileDiff] = []
        diagnostics: list[str] = []
        by_coord: dict[TileCoord, Any] = {}
        for change in raw_changes:
            coord = self._coord_from_change(change)
            if coord is None:
                diagnostics.append("change rejected: missing or invalid x/y/z")
                continue
            by_coord[coord] = change
        self._prefetch(by_coord)
        for coord, change in by_coord.items():
            before = self._map.get_tile_stack(coord.x, coord.y, coord.z)
            try:
                after = self._after_stack(coord, before, change)
            except (TypeError, ValueError, OverflowError) as exc:
                diagnostics.append(f"{coord.x},{coord.y},{coord.z}: invalid tile change ({type(exc).__name__})")
                continue
            valid, diagnostic = self._validate_entry(before, after, change)
            if before == after:
                continue
            entries.append(
                AITileDiff(coord, before, after, self._change_type(before, after), valid, diagnostic)
            )
            if diagnostic:
                diagnostics.append(f"{coord.x},{coord.y},{coord.z}: {diagnostic}")
        if not entries:
            self.current = None
            return CoreOperationResult(False, "AI proposal produces no map differences", blocker="RME-AI-DIFF-EMPTY")
        bounds = self._bounds(entry.coord for entry in entries)
        valid = all(entry.valid for entry in entries)
        self.current = AIVisualDiff(
            proposal_id,
            tuple(entries),
            valid,
            bounds,
            tuple(dict.fromkeys(diagnostics)),
        )
        self.last_visual_report = {
            "proposal_id": proposal_id,
            "planned_tiles": len(raw_changes),
            "materialized_tiles": len(entries),
            "valid_tiles": sum(1 for entry in entries if entry.valid),
            "bounds": bounds,
            "diagnostics": tuple(dict.fromkeys(diagnostics)),
        }
        return CoreOperationResult(
            valid,
            f"AI visual diff ready: {len(entries)} tile(s)" if valid else "AI visual diff contains blockers",
            self.current,
            None if valid else "RME-AI-DIFF-VALIDATION",
        )

    def apply(self, proposal_id: str | None = None) -> CoreOperationResult:
        diff = self.current
        if diff is None or (proposal_id and proposal_id != diff.proposal_id):
            return CoreOperationResult(False, "No matching AI visual diff is staged", blocker="RME-AI-DIFF-MISSING")
        if not diff.valid:
            return CoreOperationResult(False, "Blocked AI visual diff cannot be applied", diff, "RME-AI-DIFF-VALIDATION")
        coords = diff.affected_coords
        self._prefetch(coords)
        checkpoint = self._map.capture_edit_snapshot(coords)
        if not checkpoint.ok:
            return checkpoint
        try:
            for entry in diff.entries:
                current = self._map.get_tile_stack(entry.coord.x, entry.coord.y, entry.coord.z)
                if current != entry.before:
                    return self._rollback(
                        checkpoint.payload,
                        CoreOperationResult(
                            False,
                            f"AI diff is stale at {entry.coord.x},{entry.coord.y},{entry.coord.z}",
                            blocker="RME-AI-DIFF-STALE",
                        ),
                    )
                replaced = self._map.replace_tile_stack(entry.after)
                if not replaced.ok:
                    return self._rollback(checkpoint.payload, replaced)
            if self._visual_gate is not None:
                visual = self._visual_gate(coords)
                self.last_visual_report = visual.payload if isinstance(visual.payload, dict) else None
                if not visual.ok:
                    return self._rollback(checkpoint.payload, visual)
            committed = self._map.commit_edit_transaction(
                checkpoint.payload, f"AI proposal {diff.proposal_id[:8]}"
            )
            if not committed.ok:
                return self._rollback(checkpoint.payload, committed)
            finalized = self._finalize(diff.proposal_id, "approved")
            if not finalized.ok:
                return self._rollback(checkpoint.payload, finalized)
        except Exception as exc:  # noqa: BLE001 - the AI batch must be all-or-nothing
            return self._rollback(
                checkpoint.payload,
                CoreOperationResult(False, f"AI atomic apply raised: {exc}", blocker="RME-AI-ATOMIC-APPLY"),
            )
        self.current = None
        return CoreOperationResult(
            True,
            f"AI proposal applied atomically: {len(coords)} tile(s)",
            {"affected_coords": coords, "diff": diff, "visual_feedback": self.last_visual_report},
        )

    def reject(self, proposal_id: str | None = None) -> CoreOperationResult:
        target = proposal_id or (self.current.proposal_id if self.current else None)
        if not target:
            return CoreOperationResult(False, "No AI proposal is staged")
        result = self._finalize(target, "rejected")
        if result.ok:
            self.current = None
        return result

    def _prefetch(self, coords: Iterable[Any]) -> None:
        """Warm indexed map chunks before stack reads; this is an optimization only."""
        prefetch = getattr(self._engine, "_prefetch_tile_blocks", None)
        if not callable(prefetch):
            return
        try:
            prefetch(
                (coord.x, coord.y, coord.z) if isinstance(coord, TileCoord)
                else (int(coord["x"]), int(coord["y"]), int(coord["z"]))
                if isinstance(coord, dict)
                else (int(coord.x), int(coord.y), int(coord.z))
                for coord in coords
            )
        except Exception:  # noqa: BLE001 - optimization must never block review
            return

    def apply_selected(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        """Apply only selected diff tiles, retaining the rest for later review."""
        diff = self.current
        selected = set(coords)
        if diff is None:
            return CoreOperationResult(False, "No AI visual diff is staged", blocker="RME-AI-DIFF-MISSING")
        if not selected:
            return CoreOperationResult(False, "No review block was selected", blocker="RME-AI-BLOCK-EMPTY")
        entries = tuple(entry for entry in diff.entries if entry.coord in selected)
        if len(entries) != len(selected):
            return CoreOperationResult(False, "Selected block contains coordinates outside the staged diff", blocker="RME-AI-BLOCK-SCOPE")
        if not all(entry.valid for entry in entries):
            return CoreOperationResult(False, "Selected block contains invalid changes", blocker="RME-AI-DIFF-VALIDATION")
        self._prefetch(entry.coord for entry in entries)
        checkpoint = self._map.capture_edit_snapshot(entry.coord for entry in entries)
        if not checkpoint.ok:
            return checkpoint
        try:
            for entry in entries:
                current = self._map.get_tile_stack(entry.coord.x, entry.coord.y, entry.coord.z)
                if current != entry.before:
                    return self._rollback(checkpoint.payload, CoreOperationResult(False, "AI block is stale", blocker="RME-AI-DIFF-STALE"))
                replaced = self._map.replace_tile_stack(entry.after)
                if not replaced.ok:
                    return self._rollback(checkpoint.payload, replaced)
            if self._visual_gate is not None:
                visual = self._visual_gate(tuple(entry.coord for entry in entries))
                if not visual.ok:
                    return self._rollback(checkpoint.payload, visual)
            committed = self._map.commit_edit_transaction(checkpoint.payload, f"AI block {diff.proposal_id[:8]}")
            if not committed.ok:
                return self._rollback(checkpoint.payload, committed)
        except Exception as exc:  # noqa: BLE001
            return self._rollback(checkpoint.payload, CoreOperationResult(False, str(exc), blocker="RME-AI-ATOMIC-APPLY"))
        remaining = tuple(entry for entry in diff.entries if entry.coord not in selected)
        if remaining:
            self.current = AIVisualDiff(diff.proposal_id, remaining, all(e.valid for e in remaining), self._bounds(e.coord for e in remaining), diff.diagnostics)
        else:
            finalized = self._finalize(diff.proposal_id, "approved")
            if not finalized.ok:
                return finalized
            self.current = None
        return CoreOperationResult(True, f"AI block applied atomically: {len(entries)} tile(s)", {"affected_coords": tuple(e.coord for e in entries), "remaining": len(remaining)})

    @staticmethod
    def _proposal_parts(proposal: AiProposal | dict[str, Any]) -> tuple[str, Any]:
        if isinstance(proposal, AiProposal):
            return proposal.id, proposal.plan
        return str(proposal.get("id") or "workspace-ai"), proposal.get("plan", proposal)

    @staticmethod
    def _extract_changes(plan: Any) -> tuple[Any, ...]:
        if isinstance(plan, dict):
            for key in ("changes", "tile_changes", "tiles"):
                value = plan.get(key)
                if isinstance(value, (list, tuple)):
                    return tuple(value)
        return ()

    @staticmethod
    def _coord_from_change(change: Any) -> TileCoord | None:
        if isinstance(change, TileStack):
            return change.coord
        if not isinstance(change, dict):
            return None
        try:
            coord = TileCoord(int(change["x"]), int(change["y"]), int(change.get("z", 7)))
            if not (0 <= coord.x <= 65535 and 0 <= coord.y <= 65535 and 0 <= coord.z <= 15):
                return None
            return coord
        except (KeyError, TypeError, ValueError):
            return None

    @staticmethod
    def _after_stack(coord: TileCoord, before: TileStack, change: Any) -> TileStack:
        if isinstance(change, TileStack):
            return replace(change, coord=coord)
        raw = change.get("after") if isinstance(change, dict) else None
        if isinstance(raw, TileStack):
            return replace(raw, coord=coord)
        source = raw if isinstance(raw, dict) else change
        ground = source.get("ground_id", source.get("ground", source.get("to", before.ground_id)))
        if ground is not None:
            ground = int(ground)
        return TileStack(
            coord=coord,
            ground_id=ground,
            items=tuple(source.get("items", before.items) or ()),
            creature=source.get("creature", before.creature),
            spawn=source.get("spawn", before.spawn),
            house_id=source.get("house_id", before.house_id),
            zone=source.get("zone", before.zone),
            flags=int(source.get("flags", before.flags) or 0),
            walkable=bool(source.get("walkable", before.walkable)),
            protection_zone=bool(source.get("protection_zone", before.protection_zone)),
        )

    def _validate_entry(self, before: TileStack, after: TileStack, change: Any) -> tuple[bool, str]:
        validation = self._engine.validate_selection((after.coord,))
        if not validation.ok:
            return False, validation.message
        if before.protection_zone:
            return False, "protected tile"
        if after.ground_id == 9999:
            return False, "invalid material id 9999"
        asset_provider = getattr(self._engine, "asset_provider", None)
        appearance_has = getattr(asset_provider, "has", None)
        if callable(appearance_has):
            ids = ([] if after.ground_id is None else [after.ground_id])
            ids.extend(int(item) for item in after.items if isinstance(item, int))
            unknown = [item_id for item_id in ids if not appearance_has(item_id, 1)]
            if unknown:
                return False, f"asset ids absent from active appearances.dat: {unknown[:8]}"
            if after.ground_id is not None:
                sprite_ref = getattr(asset_provider, "sprite_ref_for_tile_id", lambda _id: None)(after.ground_id)
                if sprite_ref is None:
                    return False, f"ground {after.ground_id} has no resolvable official sprite"
        if isinstance(change, dict) and change.get("from") is not None:
            try:
                if before.ground_id != int(change["from"]):
                    return False, f"expected ground {change['from']}, found {before.ground_id}"
            except (TypeError, ValueError):
                return False, "invalid expected ground"
        return True, ""

    @staticmethod
    def _change_type(before: TileStack, after: TileStack) -> str:
        before_empty = before.ground_id is None and not before.items
        after_empty = after.ground_id is None and not after.items
        if before_empty and not after_empty:
            return "add"
        if not before_empty and after_empty:
            return "remove"
        return "modify"

    @staticmethod
    def _bounds(coords: Iterable[TileCoord]) -> tuple[int, int, int, int] | None:
        values = tuple(coords)
        if not values:
            return None
        return min(c.x for c in values), min(c.y for c in values), max(c.x for c in values) + 1, max(c.y for c in values) + 1

    def _finalize(self, proposal_id: str, status: str) -> CoreOperationResult:
        finalize = getattr(self._engine, "finalize_ai_proposal", None)
        if callable(finalize):
            return finalize(proposal_id, status)
        return CoreOperationResult(True, f"AI proposal {status}")

    def _rollback(self, snapshot: Any, failure: CoreOperationResult) -> CoreOperationResult:
        restored = self._map.restore_edit_snapshot(snapshot)
        if not restored.ok:
            return CoreOperationResult(False, f"{failure.message}; {restored.message}", blocker="RME-ATOMIC-ROLLBACK")
        return CoreOperationResult(
            False,
            f"{failure.message}; AI atomic rollback completed",
            failure.payload,
            failure.blocker or "RME-AI-ATOMIC-APPLY",
        )
