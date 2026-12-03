"""Fail-closed planning stages for human-style OpenTibia map generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Iterable


class GenerationStage(str, Enum):
    TERRAIN = "terrain"
    BOUNDARIES = "boundaries"
    AREAS = "areas"
    STRUCTURES = "structures"
    INTERIORS = "interiors"
    DUNGEONS = "dungeons"
    DECORATION = "decoration"
    VALIDATION = "validation"


@dataclass(frozen=True)
class DesignArea:
    name: str
    kind: str
    scope: str
    coordinates: str


@dataclass(frozen=True)
class HierarchicalMapPlan:
    project: str
    region: str
    town: str
    areas: tuple[DesignArea, ...]
    stages: tuple[GenerationStage, ...] = tuple(GenerationStage)
    style_constraints: str = ""

    def validate(self) -> tuple[str, ...]:
        errors: list[str] = []
        for label, value in (("project", self.project), ("region", self.region), ("town", self.town)):
            if not value.strip():
                errors.append(f"missing {label}")
        if not self.areas:
            errors.append("at least one scoped area is required")
        for index, area in enumerate(self.areas):
            if not area.name.strip() or not area.kind.strip() or not area.scope.strip() or not area.coordinates.strip():
                errors.append(f"area[{index}] requires name, kind, scope and coordinates")
        if not self.style_constraints.strip():
            errors.append("style profile constraints are required")
        return tuple(errors)

    def prompt(self) -> str:
        errors = self.validate()
        if errors:
            raise ValueError("Planner plan blocked: " + "; ".join(errors))
        area_lines = "\n".join(
            f"- {area.kind} {area.name}: scope={area.scope}; coordinates={area.coordinates}"
            for area in self.areas
        )
        stages = " → ".join(stage.value for stage in self.stages)
        return (
            f"OpenTibia human-mapper plan for project={self.project}, region={self.region}, town={self.town}.\n"
            f"Stages: {stages}.\nAreas:\n{area_lines}\n"
            f"Style constraints: {self.style_constraints}\n"
            "Use only official catalog/material/brush references. Require Planner approval at every stage; "
            "do not invent IDs, coordinates or structures. Validate reachability before mutation/export."
        )


@dataclass(frozen=True)
class ConnectivityReport:
    ok: bool
    reachable: frozenset[str]
    unreachable: frozenset[str]
    errors: tuple[str, ...] = ()


def validate_connectivity(nodes: Iterable[str], edges: Iterable[tuple[str, str]], entry: str) -> ConnectivityReport:
    node_set = {str(node) for node in nodes}
    if entry not in node_set:
        return ConnectivityReport(False, frozenset(), frozenset(node_set), ("entry is not present",))
    graph = {node: set() for node in node_set}
    for left, right in edges:
        if left not in node_set or right not in node_set:
            return ConnectivityReport(False, frozenset(), frozenset(node_set), ("edge references an unknown node",))
        graph[left].add(right)
        graph[right].add(left)
    reachable: set[str] = set()
    pending = [entry]
    while pending:
        current = pending.pop()
        if current in reachable:
            continue
        reachable.add(current)
        pending.extend(graph[current] - reachable)
    unreachable = node_set - reachable
    return ConnectivityReport(not unreachable, frozenset(reachable), frozenset(unreachable), ())
