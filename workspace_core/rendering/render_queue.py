from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
import heapq
import itertools
from typing import Any


class RenderPriority(IntEnum):
    VISIBLE_DIRTY = 0
    FLOOR = 10
    PAN_ZOOM = 20
    INITIAL = 30
    OVERLAY = 40
    PREFETCH = 50
    CACHE_WARMUP = 60


@dataclass(frozen=True)
class RenderJob:
    job_type: str
    chunk_key: tuple[int, int, int] | None = None
    bounds: tuple[int, int, int, int] | None = None
    floor: int | None = None
    priority: RenderPriority = RenderPriority.PAN_ZOOM
    payload: Any = None

    @property
    def coalesce_key(self) -> tuple[Any, ...]:
        return (self.job_type, self.chunk_key, self.bounds, self.floor)


@dataclass(frozen=True)
class RenderResult:
    job: RenderJob
    ok: bool = True
    message: str = ""
    payload: Any = None


class RenderQueue:
    def __init__(self) -> None:
        self._heap: list[tuple[int, int, RenderJob]] = []
        self._keys: set[tuple[Any, ...]] = set()
        self._counter = itertools.count()
        self.submitted = 0
        self.coalesced = 0
        self.dispatched = 0
        self.completed = 0
        self._diagnostics: list[str] = []

    def submit(self, job: RenderJob) -> bool:
        key = job.coalesce_key
        if key in self._keys:
            self.coalesced += 1
            self._diagnostics.append(f"coalesced render job: {job.job_type} {job.chunk_key or job.bounds}")
            return False
        self._keys.add(key)
        heapq.heappush(self._heap, (int(job.priority), next(self._counter), job))
        self.submitted += 1
        return True

    def submit_many(self, jobs: tuple[RenderJob, ...]) -> int:
        return sum(1 for job in jobs if self.submit(job))

    def pop_next(self) -> RenderJob | None:
        if not self._heap:
            return None
        _priority, _order, job = heapq.heappop(self._heap)
        self._keys.discard(job.coalesce_key)
        self.dispatched += 1
        return job

    def complete(self, result: RenderResult) -> None:
        self.completed += 1
        if not result.ok:
            self._diagnostics.append(result.message or f"render job failed: {result.job.job_type}")

    def clear(self) -> None:
        self._heap.clear()
        self._keys.clear()

    def __len__(self) -> int:
        return len(self._heap)

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics)

    def stats(self) -> dict[str, int]:
        return {
            "render_queue_depth": len(self),
            "render_jobs_submitted": self.submitted,
            "render_jobs_coalesced": self.coalesced,
            "render_jobs_dispatched": self.dispatched,
            "render_jobs_completed": self.completed,
        }
