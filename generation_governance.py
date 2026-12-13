"""Human-mapper references, reproducibility and approval governance."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class HumanPattern:
    name: str
    category: str
    plaza_ratio: str
    house_distribution: str
    building_separation: str
    decoration_density: str
    terrain_transition: str
    dungeon_composition: str
    source: str
    approved: bool = False

    def validate(self) -> tuple[str, ...]:
        values = asdict(self)
        errors = [f"missing {key}" for key, value in values.items() if key != "approved" and not str(value).strip()]
        if not self.approved:
            errors.append("pattern is not approved")
        if self.source.startswith("copy:"):
            errors.append("direct map copying is forbidden")
        return tuple(errors)


@dataclass(frozen=True)
class ReproducibilityManifest:
    seed: int
    prompt: str
    planner_version: str
    model: str
    catalogs: tuple[str, ...]
    assets: tuple[str, ...]
    coordinates: tuple[str, ...]
    changes: tuple[str, ...]

    def fingerprint(self) -> str:
        payload = json.dumps(asdict(self), ensure_ascii=False, sort_keys=True).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def to_json(self) -> str:
        return json.dumps({**asdict(self), "fingerprint": self.fingerprint()}, ensure_ascii=False, indent=2)


def stable_seed(text: str) -> int:
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


@dataclass(frozen=True)
class LayerState:
    name: str
    visible: bool = True


DEFAULT_LAYERS = tuple(LayerState(name) for name in (
    "original", "preview", "approved", "final", "paths", "walls", "walkable",
    "towns", "dungeons", "validation_errors", "ai_generated",
))


@dataclass(frozen=True)
class BlockReview:
    block_id: str
    kind: str
    scope: str
    coordinates: str
    status: str = "pending"
    affected_tiles: int = 0

    def approve(self) -> "BlockReview":
        return BlockReview(self.block_id, self.kind, self.scope, self.coordinates, "approved", self.affected_tiles)

    def reject(self) -> "BlockReview":
        return BlockReview(self.block_id, self.kind, self.scope, self.coordinates, "rejected", self.affected_tiles)


@dataclass(frozen=True)
class QualityScore:
    otbm_validity: float
    connectivity: float
    terrain_coherence: float
    material_compliance: float
    decoration_density: float
    prompt_compliance: float
    style_compatibility: float
    out_of_scope: float
    blockers: tuple[str, ...] = ()

    @property
    def overall(self) -> float:
        values = (self.otbm_validity, self.connectivity, self.terrain_coherence, self.material_compliance,
                  self.decoration_density, self.prompt_compliance, self.style_compatibility, 100.0 - self.out_of_scope)
        return round(sum(values) / len(values), 2)

    @property
    def can_approve(self) -> bool:
        return not self.blockers and self.out_of_scope <= 0 and self.overall >= 80.0


class DegradationGuard:
    """Approval guard; it never writes to the map itself."""

    def __init__(self, original_tiles: set[str], requested_scope: set[str]):
        self.original_tiles = set(original_tiles)
        self.requested_scope = set(requested_scope)
        self.snapshot_id = hashlib.sha256("|".join(sorted(original_tiles)).encode()).hexdigest()[:16]

    def validate_changes(self, changed_tiles: set[str]) -> tuple[str, ...]:
        errors: list[str] = []
        outside = changed_tiles - self.requested_scope
        if outside:
            errors.append(f"changes outside requested scope: {len(outside)}")
        removed = self.original_tiles - changed_tiles
        if removed:
            errors.append(f"existing structures would be lost: {len(removed)}")
        return tuple(errors)

    def rollback_required(self, validation_ok: bool) -> bool:
        return not validation_ok
