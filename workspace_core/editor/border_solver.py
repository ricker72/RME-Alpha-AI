from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

from workspace_core.editor.material_models import BrushDefinition
from workspace_core.editor.material_rule_engine import MaterialRuleEngine
from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack


NEIGHBOR_OFFSETS: dict[str, tuple[int, int]] = {
    "north": (0, -1),
    "south": (0, 1),
    "east": (1, 0),
    "west": (-1, 0),
    "northeast": (1, -1),
    "northwest": (-1, -1),
    "southeast": (1, 1),
    "southwest": (-1, 1),
}

MASK_BITS: dict[str, int] = {
    "northwest": 1 << 0,
    "north": 1 << 1,
    "northeast": 1 << 2,
    "west": 1 << 3,
    "east": 1 << 4,
    "southwest": 1 << 5,
    "south": 1 << 6,
    "southeast": 1 << 7,
}

EDGE_ORDER: tuple[str, ...] = (
    "north",
    "west",
    "south",
    "east",
    "northwest",
    "northeast",
    "southwest",
    "southeast",
)


@dataclass(frozen=True)
class BorderMask:
    value: int
    matched_neighbors: tuple[str, ...]


@dataclass(frozen=True)
class BorderRule:
    edge: str
    border_item_id: int
    source_group_id: int


@dataclass(frozen=True)
class BorderGroup:
    id: str
    name: str
    rules: tuple[BorderRule, ...]
    optional: bool = False


@dataclass(frozen=True)
class BorderRequest:
    material: BrushDefinition
    source_coord: TileCoord
    target_ground_id: int | None = None
    optional: bool = False


@dataclass(frozen=True)
class BorderProposal:
    material_id: str
    border_group_id: str
    border_group_name: str
    source_coord: TileCoord
    neighbor_coords: tuple[TileCoord, ...]
    neighbor_mask: BorderMask
    selected_border_item_ids: tuple[int, ...]
    target_ground_id: int | None
    clear_only: bool
    affected_coords: tuple[TileCoord, ...]
    valid: bool
    diagnostics: tuple[str, ...] = ()
    dirty_chunks: tuple[tuple[int, int, int], ...] = ()


BorderPreview = BorderProposal


@dataclass(frozen=True)
class BorderResult:
    ok: bool
    proposal: BorderProposal
    affected_coords: tuple[TileCoord, ...]
    dirty_chunks: tuple[tuple[int, int, int], ...]
    diagnostics: tuple[str, ...] = ()


@dataclass
class BorderDiagnostics:
    entries: list[str] = field(default_factory=list)

    def append(self, message: str) -> None:
        self.entries.append(message)

    def as_tuple(self) -> tuple[str, ...]:
        return tuple(self.entries)


class BorderSolver:
    def __init__(self, services: Any, chunk_size: int = 64, rule_engine: MaterialRuleEngine | None = None) -> None:
        self._services = services
        self._chunk_size = chunk_size
        self._diagnostics = BorderDiagnostics()
        self._rule_engine = rule_engine or MaterialRuleEngine.from_catalog(
            getattr(getattr(services, "editor", None), "brush_database", None)._catalog
            if getattr(getattr(services, "editor", None), "brush_database", None) is not None
            else None
        )

    def analyze_neighbors(self, coord: TileCoord) -> dict[str, TileStack]:
        neighbors: dict[str, TileStack] = {}
        for name, (dx, dy) in NEIGHBOR_OFFSETS.items():
            neighbors[name] = self._services.map.get_tile_stack(coord.x + dx, coord.y + dy, coord.z)
        return neighbors

    def compute_mask(self, request: BorderRequest, neighbors: dict[str, TileStack] | None = None) -> BorderMask:
        neighbors = neighbors if neighbors is not None else self.analyze_neighbors(request.source_coord)
        target_ground = request.target_ground_id or request.material.icon_item_id or next(iter(request.material.ground_ids), None)
        # RME compares GroundBrush ownership, not one randomized member ID.
        # Sea, grass, cave and similar brushes contain several valid grounds.
        family_ground_ids = set(request.material.ground_ids)
        if target_ground is not None:
            family_ground_ids.add(target_ground)
        matched: list[str] = []
        value = 0
        for name, stack in neighbors.items():
            if stack.ground_id is not None and stack.ground_id in family_ground_ids:
                matched.append(name)
                value |= MASK_BITS[name]
        return BorderMask(value, tuple(sorted(matched, key=lambda item: MASK_BITS[item])))

    def create_preview(self, request: BorderRequest) -> BorderPreview:
        return self.create_border_proposal(request)

    def create_border_proposal(self, request: BorderRequest) -> BorderProposal:
        source_stack = self._services.map.get_tile_stack(
            request.source_coord.x, request.source_coord.y, request.source_coord.z
        )
        target_ground = request.target_ground_id or request.material.icon_item_id or next(
            iter(request.material.ground_ids), None
        )
        neighbors = self.analyze_neighbors(request.source_coord)
        mask = self.compute_mask(request, neighbors)
        neighbor_coords = tuple(self._neighbor_coords(request.source_coord))
        affected = (request.source_coord,) + neighbor_coords
        dirty = self._dirty_chunks(affected)
        diagnostics: list[str] = []
        lookup = self._rule_engine.lookup_border(request.material, mask.value)
        diagnostics.extend(lookup.diagnostics)
        # An isolated/full-family center carries no border itself. Its eight
        # neighbors receive the outer border during the same neighbor commit.
        # A fully surrounded family has no transition edge.  An isolated
        # tile has all eight transition edges and must receive a full border.
        clear_only = mask.value == 0xFF
        if not lookup.border_item_ids:
            # A GroundBrush without an autoborder declaration is a valid RME
            # brush: it paints the ground and performs no border pass.  Only
            # brushes that actually declare border IDs may fail lookup.
            if clear_only or not request.material.border_ids:
                diagnostics.append(
                    "border_clear_only" if clear_only else "no_autoborder_defined"
                )
                return BorderProposal(
                    material_id=request.material.id,
                    border_group_id=lookup.border_group or "clear",
                    border_group_name=request.material.name,
                    source_coord=request.source_coord,
                    neighbor_coords=neighbor_coords,
                    neighbor_mask=mask,
                    selected_border_item_ids=(),
                    target_ground_id=target_ground,
                    clear_only=True,
                    affected_coords=affected,
                    valid=True,
                    diagnostics=tuple(dict.fromkeys(diagnostics)),
                    dirty_chunks=dirty,
                )
            self._diagnostics.append(f"missing_border_metadata: {request.material.id}")
            return BorderProposal(
                material_id=request.material.id,
                border_group_id=lookup.border_group or "missing",
                border_group_name="Missing border metadata",
                source_coord=request.source_coord,
                neighbor_coords=neighbor_coords,
                neighbor_mask=mask,
                selected_border_item_ids=(),
                target_ground_id=target_ground,
                clear_only=False,
                affected_coords=affected,
                valid=False,
                diagnostics=tuple(dict.fromkeys(diagnostics)),
                dirty_chunks=dirty,
            )
        diagnostics.append(f"neighbor_mask={mask.value}")
        diagnostics.append(f"affected_neighbor_count={len(neighbor_coords)}")
        return BorderProposal(
            material_id=request.material.id,
            border_group_id=lookup.border_group,
            border_group_name=request.material.name,
            source_coord=request.source_coord,
            neighbor_coords=neighbor_coords,
            neighbor_mask=mask,
            selected_border_item_ids=lookup.border_item_ids,
            target_ground_id=target_ground,
            clear_only=clear_only,
            affected_coords=affected,
            valid=bool(lookup.border_item_ids),
            diagnostics=tuple(dict.fromkeys(diagnostics)),
            dirty_chunks=dirty,
        )

    def validate(self, proposal: BorderProposal) -> CoreOperationResult:
        if not proposal.valid:
            return CoreOperationResult(False, "; ".join(proposal.diagnostics) or "border proposal invalid", proposal)
        for coord in proposal.affected_coords:
            stack = self._services.map.get_tile_stack(coord.x, coord.y, coord.z)
            if stack.protection_zone:
                return CoreOperationResult(False, f"border target protected at {coord.x},{coord.y},{coord.z}", proposal)
        return CoreOperationResult(True, "border proposal valid", proposal)

    def commit(self, proposal: BorderProposal) -> BorderResult:
        validation = self.validate(proposal)
        if not validation.ok:
            diagnostics = proposal.diagnostics + (validation.message,)
            return BorderResult(False, proposal, (), (), diagnostics)
        result = self._services.apply_borders(proposal)
        diagnostics = proposal.diagnostics + tuple(getattr(result, "payload", {}).get("diagnostics", ()) if isinstance(getattr(result, "payload", None), dict) else ())
        return BorderResult(result.ok, proposal, proposal.affected_coords, proposal.dirty_chunks, diagnostics)

    def refresh_neighbors(self, request: BorderRequest) -> BorderResult:
        proposal = self.create_border_proposal(request)
        if not proposal.valid:
            return BorderResult(False, proposal, (), proposal.dirty_chunks, proposal.diagnostics)
        return self.commit(proposal)

    def diagnostics(self) -> tuple[str, ...]:
        return self._diagnostics.as_tuple()

    def _rules_for_material(self, material: BrushDefinition) -> tuple[BorderRule, ...]:
        rules: list[BorderRule] = []
        for index, border_id in enumerate(material.border_ids):
            edge = EDGE_ORDER[index % len(EDGE_ORDER)]
            rules.append(BorderRule(edge=edge, border_item_id=int(border_id), source_group_id=int(border_id)))
        return tuple(rules)

    @staticmethod
    def _neighbor_coords(coord: TileCoord) -> tuple[TileCoord, ...]:
        return tuple(TileCoord(coord.x + dx, coord.y + dy, coord.z) for dx, dy in NEIGHBOR_OFFSETS.values())

    def _dirty_chunks(self, coords: Iterable[TileCoord]) -> tuple[tuple[int, int, int], ...]:
        return tuple(sorted({(coord.x // self._chunk_size, coord.y // self._chunk_size, coord.z) for coord in coords}))
