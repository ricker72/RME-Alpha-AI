from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Iterable

from workspace_core.interfaces import CoreOperationResult, TileCoord


MutationStage = Callable[[], CoreOperationResult]
PostprocessStage = Callable[[tuple[TileCoord, ...]], CoreOperationResult]


@dataclass(frozen=True)
class NeighborCommitReport:
    label: str
    seed_coords: tuple[TileCoord, ...]
    affected_coords: tuple[TileCoord, ...]
    passes: int
    diagnostics: tuple[str, ...] = ()


class NeighborAwareBrushCommit:
    """Atomic RME brush boundary including every neighbor a solver may rewrite."""

    def __init__(self, services: Any, *, max_passes: int = 4) -> None:
        self._services = services
        self._max_passes = max(1, int(max_passes))

    @staticmethod
    def expand(coords: Iterable[TileCoord], radius: int = 1) -> tuple[TileCoord, ...]:
        radius = max(0, min(8, int(radius)))
        return tuple(
            dict.fromkeys(
                TileCoord(coord.x + dx, coord.y + dy, coord.z)
                for coord in coords
                for dy in range(-radius, radius + 1)
                for dx in range(-radius, radius + 1)
                if 0 <= coord.x + dx <= 65535
                and 0 <= coord.y + dy <= 65535
                and 0 <= coord.z <= 15
            )
        )

    def execute(
        self,
        *,
        label: str,
        seed_coords: Iterable[TileCoord],
        mutate: MutationStage,
        postprocess: PostprocessStage | None = None,
        radius: int = 1,
    ) -> CoreOperationResult:
        seeds = tuple(dict.fromkeys(seed_coords))
        if not seeds:
            return CoreOperationResult(False, "Neighbor-aware commit has no seed coordinates")
        if any(not (0 <= coord.x <= 65535 and 0 <= coord.y <= 65535 and 0 <= coord.z <= 15) for coord in seeds):
            return CoreOperationResult(False, "Neighbor-aware commit contains an invalid OTBM coordinate", blocker="RME-COORD-BOUNDS")
        affected = self.expand(seeds, radius)
        if len(affected) > 250_000:
            return CoreOperationResult(False, "Neighbor-aware commit exceeds the safe tile limit", blocker="RME-NEIGHBOR-LIMIT")
        checkpoint = self._services.map.capture_edit_snapshot(affected)
        if not checkpoint.ok:
            return checkpoint

        diagnostics: list[str] = [f"neighbor_halo={len(affected) - len(seeds)}"]
        passes = 0
        try:
            mutation = mutate()
            if not mutation.ok:
                return self._rollback(checkpoint.payload, mutation)
            if postprocess is not None:
                for pass_index in range(self._max_passes):
                    before = self._state_signature(affected)
                    processed = postprocess(affected)
                    if not processed.ok:
                        return self._rollback(checkpoint.payload, processed)
                    passes = pass_index + 1
                    payload = processed.payload if isinstance(processed.payload, dict) else {}
                    diagnostics.extend(str(value) for value in payload.get("diagnostics", ()))
                    if self._state_signature(affected) == before:
                        diagnostics.append(f"neighbor_stable_pass={passes}")
                        break
                else:
                    failure = CoreOperationResult(
                        False,
                        f"Neighbor post-processing did not stabilize after {self._max_passes} passes",
                        blocker="RME-NEIGHBOR-NONCONVERGENCE",
                    )
                    return self._rollback(checkpoint.payload, failure)
            committed = self._services.map.commit_edit_transaction(checkpoint.payload, label)
            if not committed.ok:
                return self._rollback(checkpoint.payload, committed)
        except Exception as exc:  # noqa: BLE001 - no partial neighbor gesture may escape
            return self._rollback(
                checkpoint.payload,
                CoreOperationResult(False, f"Neighbor-aware commit raised: {exc}", blocker="RME-NEIGHBOR-COMMIT"),
            )

        report = NeighborCommitReport(
            label=label,
            seed_coords=seeds,
            affected_coords=affected,
            passes=passes,
            diagnostics=tuple(dict.fromkeys(diagnostics)),
        )
        return CoreOperationResult(True, f"{label} committed with neighbor-aware post-processing", report)

    def _state_signature(self, coords: tuple[TileCoord, ...]) -> tuple[Any, ...]:
        return tuple(
            self._services.map.get_tile_stack(coord.x, coord.y, coord.z)
            for coord in coords
        )

    def _rollback(self, snapshot: Any, failure: CoreOperationResult) -> CoreOperationResult:
        restored = self._services.map.restore_edit_snapshot(snapshot)
        if not restored.ok:
            return CoreOperationResult(
                False,
                f"{failure.message}; {restored.message}",
                {"failure": failure.payload, "rollback": restored.payload},
                blocker="RME-ATOMIC-ROLLBACK",
            )
        return CoreOperationResult(
            False,
            f"{failure.message}; atomic neighbor rollback completed",
            failure.payload,
            blocker=failure.blocker or "RME-NEIGHBOR-COMMIT",
        )
