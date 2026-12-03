from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterable

from workspace_core.editor.brush_pattern_engine import BrushPatternEngine
from workspace_core.editor.material_models import BrushDefinition, MaterialDefinition
from workspace_core.editor.material_rule_engine import MaterialRuleEngine, StructuralMaterialRule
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


class StructuralKind(str, Enum):
    WALL = "wall"
    MOUNTAIN = "mountain"


class StructuralRole(str, Enum):
    WALL_VERTICAL = "wall_vertical"
    WALL_HORIZONTAL = "wall_horizontal"
    WALL_CORNER_NE = "wall_corner_ne"
    WALL_CORNER_NW = "wall_corner_nw"
    WALL_CORNER_SE = "wall_corner_se"
    WALL_CORNER_SW = "wall_corner_sw"
    WALL_POLE = "wall_pole"
    WALL_SOUTH_END = "wall_south_end"
    WALL_EAST_END = "wall_east_end"
    WALL_NORTH_END = "wall_north_end"
    WALL_WEST_END = "wall_west_end"
    WALL_SOUTH_T = "wall_south_t"
    WALL_EAST_T = "wall_east_t"
    WALL_WEST_T = "wall_west_t"
    WALL_NORTH_T = "wall_north_t"
    WALL_NORTHWEST_DIAGONAL = "wall_northwest_diagonal"
    WALL_NORTHEAST_DIAGONAL = "wall_northeast_diagonal"
    WALL_SOUTHWEST_DIAGONAL = "wall_southwest_diagonal"
    WALL_SOUTHEAST_DIAGONAL = "wall_southeast_diagonal"
    WALL_INTERSECTION = "wall_intersection"
    MOUNTAIN_EDGE = "mountain_edge"
    MOUNTAIN_CORNER = "mountain_corner"
    MOUNTAIN_INSIDE = "mountain_inside"
    MOUNTAIN_CENTER = "mountain_center"


@dataclass(frozen=True)
class StructuralMask:
    value: int
    matched_neighbors: tuple[str, ...]


@dataclass(frozen=True)
class StructuralRule:
    structural_kind: StructuralKind
    role: str
    item_ids: tuple[int, ...]
    source_rule: StructuralMaterialRule | None = None
    missing_rule: bool = False
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class StructuralGroup:
    id: str
    structural_kind: StructuralKind
    rules: tuple[StructuralRule, ...]
    source_rule: str = ""
    missing_rule: bool = False


@dataclass(frozen=True)
class StructuralRequest:
    brush_definition: BrushDefinition
    center_coord: TileCoord
    material_definition: MaterialDefinition | None = None
    structural_kind: StructuralKind | str | None = None
    floor: int | None = None
    size: int = 1
    shape: str = "square"


@dataclass(frozen=True)
class StructuralPlacement:
    coord: TileCoord
    role: str
    item_id: int
    source_rule: str


@dataclass(frozen=True)
class StructuralProposal:
    brush_definition: BrushDefinition
    material_definition: MaterialDefinition | None
    structural_kind: StructuralKind
    center_coord: TileCoord
    floor: int
    size: int
    shape: str
    coords: tuple[TileCoord, ...]
    neighbor_coords: tuple[TileCoord, ...]
    mask: StructuralMask
    role: str
    proposed_item_ids: tuple[int, ...]
    placements: tuple[StructuralPlacement, ...]
    affected_coords: tuple[TileCoord, ...]
    dirty_chunks: tuple[tuple[int, int, int], ...]
    valid: bool
    diagnostics: tuple[str, ...] = ()
    source_rule: str = ""
    missing_rule: bool = False


StructuralPreview = StructuralProposal


@dataclass(frozen=True)
class StructuralResult:
    ok: bool
    proposal: StructuralProposal
    affected_coords: tuple[TileCoord, ...]
    dirty_chunks: tuple[tuple[int, int, int], ...]
    diagnostics: tuple[str, ...] = ()


@dataclass
class StructuralDiagnostics:
    entries: list[str] = field(default_factory=list)

    def append(self, message: str) -> None:
        if message not in self.entries:
            self.entries.append(message)

    def as_tuple(self) -> tuple[str, ...]:
        return tuple(self.entries)


class StructuralBrushEngine:
    def __init__(self, services: Any, rule_engine: MaterialRuleEngine | None = None, chunk_size: int = 64) -> None:
        self._services = services
        catalog = getattr(getattr(services, "editor", None), "brush_database", None)
        self._rule_engine = rule_engine or MaterialRuleEngine.from_catalog(getattr(catalog, "_catalog", None))
        self._chunk_size = chunk_size
        self._pattern_engine = BrushPatternEngine()
        self._diagnostics = StructuralDiagnostics(
            [
                "structural_engine_enabled",
                f"structural_groups_loaded={self._rule_engine.rule_stats().get('structural_rules', 0)}",
            ]
        )

    def create_footprint(self, request: StructuralRequest) -> tuple[TileCoord, ...]:
        floor = request.floor if request.floor is not None else request.center_coord.z
        center = TileCoord(request.center_coord.x, request.center_coord.y, floor)
        placement = self._pattern_engine.footprint(center, request.size, request.shape)
        self._diagnostics.append(f"structural_placement: {'; '.join(placement.diagnostics)}")
        return placement.ordered_coords

    def analyze_neighbors(self, coord: TileCoord) -> dict[str, TileStack]:
        return {
            name: self._services.map.get_tile_stack(coord.x + dx, coord.y + dy, coord.z)
            for name, (dx, dy) in NEIGHBOR_OFFSETS.items()
        }

    def compute_mask(self, request: StructuralRequest, neighbors: dict[str, TileStack] | None = None) -> StructuralMask:
        neighbors = neighbors if neighbors is not None else self.analyze_neighbors(request.center_coord)
        source = request.brush_definition.id
        matched: list[str] = []
        value = 0
        for name, stack in neighbors.items():
            if _stack_has_structural_source(stack, source):
                matched.append(name)
                value |= MASK_BITS[name]
        return StructuralMask(value, tuple(sorted(matched, key=lambda item: MASK_BITS[item])))

    def resolve_roles(self, request: StructuralRequest, mask: StructuralMask) -> tuple[str, ...]:
        kind = self._kind_for(request)
        if kind is StructuralKind.MOUNTAIN:
            return (self._mountain_role(mask),)
        return (self._wall_role(mask),)

    def create_preview(self, request: StructuralRequest) -> StructuralPreview:
        kind = self._kind_for(request)
        coords = self.create_footprint(request)
        neighbor_coords = tuple(self._neighbor_coords(coord) for coord in coords)
        flattened_neighbors = tuple(dict.fromkeys(coord for ring in neighbor_coords for coord in ring))
        known_ids = {
            item_id
            for rule in self._rule_engine.structural_rules_for(request.brush_definition, kind.value)
            for item_id in rule.item_ids
        }
        existing_neighbors = tuple(
            coord
            for coord in flattened_neighbors
            if _stack_has_structural_source(
                self._services.map.get_tile_stack(coord.x, coord.y, coord.z),
                request.brush_definition.id,
                known_ids,
            )
        )
        placement_coords = tuple(dict.fromkeys(coords + existing_neighbors))
        context_coords = tuple(dict.fromkeys(placement_coords + tuple(
            neighbor
            for coord in placement_coords
            for neighbor in self._neighbor_coords(coord)
        )))
        occupancy = set(placement_coords)
        occupancy.update(
            coord
            for coord in context_coords
            if _stack_has_structural_source(
                self._services.map.get_tile_stack(coord.x, coord.y, coord.z),
                request.brush_definition.id,
                known_ids,
            )
        )
        affected = context_coords
        dirty = self._dirty_chunks(affected)
        placements: list[StructuralPlacement] = []
        diagnostics: list[str] = [
            "structural_preview_created",
            f"affected_neighbor_count={len(affected) - len(coords)}",
            f"reoriented_existing_neighbors={len(existing_neighbors)}",
        ]
        missing_rule = False
        source_rule = ""
        center_mask = self._mask_from_occupancy(request.center_coord, occupancy)
        center_role = self.resolve_roles(request, center_mask)[0]
        for coord in placement_coords:
            coord_mask = self._mask_from_occupancy(coord, occupancy)
            role = self.resolve_roles(request, coord_mask)[0]
            rule = self._rule_engine.lookup_structural_rule(request.brush_definition, kind.value, role)
            if rule is None:
                missing_rule = True
                diagnostic = f"missing_{kind.value}_lookup: {request.brush_definition.id} role={role}"
                diagnostics.append(diagnostic)
                self._diagnostics.append(diagnostic)
                continue
            item_id = self._deterministic_item(rule.item_ids, coord_mask.value, coord)
            placements.append(StructuralPlacement(coord, role, item_id, rule.source_file))
            source_rule = rule.source_file
        proposed = tuple(placement.item_id for placement in placements)
        valid = bool(placements) and not missing_rule and len(placements) == len(placement_coords)
        return StructuralProposal(
            brush_definition=request.brush_definition,
            material_definition=request.material_definition,
            structural_kind=kind,
            center_coord=request.center_coord,
            floor=request.floor if request.floor is not None else request.center_coord.z,
            size=request.size,
            shape=request.shape,
            coords=coords,
            neighbor_coords=flattened_neighbors,
            mask=center_mask,
            role=center_role,
            proposed_item_ids=proposed,
            placements=tuple(placements),
            affected_coords=affected,
            dirty_chunks=dirty,
            valid=valid,
            diagnostics=tuple(dict.fromkeys(diagnostics)),
            source_rule=source_rule,
            missing_rule=missing_rule,
        )

    def validate(self, proposal: StructuralProposal) -> CoreOperationResult:
        if not proposal.valid or proposal.missing_rule:
            return CoreOperationResult(False, "; ".join(proposal.diagnostics) or "structural proposal invalid", proposal)
        for coord in (placement.coord for placement in proposal.placements):
            stack = self._services.map.get_tile_stack(coord.x, coord.y, coord.z)
            if stack.protection_zone:
                return CoreOperationResult(False, f"structural target protected at {coord.x},{coord.y},{coord.z}", proposal)
        return CoreOperationResult(True, "structural proposal valid", proposal)

    def commit(self, proposal: StructuralProposal) -> StructuralResult:
        validation = self.validate(proposal)
        if not validation.ok:
            diagnostics = proposal.diagnostics + (validation.message,)
            return StructuralResult(False, proposal, (), proposal.dirty_chunks, tuple(dict.fromkeys(diagnostics)))
        result = self._services.apply_structural_brush(proposal)
        payload = getattr(result, "payload", None)
        payload_diagnostics = tuple(payload.get("diagnostics", ()) if isinstance(payload, dict) else ())
        diagnostics = tuple(dict.fromkeys(proposal.diagnostics + payload_diagnostics))
        return StructuralResult(result.ok, proposal, proposal.affected_coords, proposal.dirty_chunks, diagnostics)

    def refresh_neighbors(self, request: StructuralRequest) -> StructuralResult:
        proposal = self.create_preview(request)
        if not proposal.valid:
            return StructuralResult(False, proposal, (), proposal.dirty_chunks, proposal.diagnostics)
        return self.commit(proposal)

    def diagnostics(self) -> tuple[str, ...]:
        stats = self._rule_engine.rule_stats()
        self._diagnostics.append(f"wall_groups_loaded={len([r for r in self._rule_engine.rule_set.structural_rules if r.structural_kind == 'wall'])}")
        self._diagnostics.append("mountain_groups_loaded=0")
        self._diagnostics.append(f"structural_roles_loaded={stats.get('structural_rules', 0)}")
        return self._diagnostics.as_tuple()

    def _kind_for(self, request: StructuralRequest) -> StructuralKind:
        if request.structural_kind is not None:
            if isinstance(request.structural_kind, StructuralKind):
                return request.structural_kind
            return StructuralKind(str(request.structural_kind))
        inferred = self._rule_engine.structural_kind_for(request.brush_definition)
        if inferred in {"wall", "mountain"}:
            return StructuralKind(inferred)
        if request.brush_definition.brush_type == "wall":
            return StructuralKind.WALL
        return StructuralKind.MOUNTAIN

    @staticmethod
    def _wall_role(mask: StructuralMask) -> str:
        north = "north" in mask.matched_neighbors
        south = "south" in mask.matched_neighbors
        east = "east" in mask.matched_neighbors
        west = "west" in mask.matched_neighbors
        # Keep the bit order used by the role table below: south, east, west,
        # north.  The previous north/west/east/south tuple rotated all
        # directional wall roles while leaving symmetric intersections intact.
        cardinal = (south, east, west, north)
        role_by_mask = {
            0b0000: StructuralRole.WALL_POLE,
            0b0001: StructuralRole.WALL_SOUTH_END,
            0b0010: StructuralRole.WALL_EAST_END,
            0b0011: StructuralRole.WALL_NORTHWEST_DIAGONAL,
            0b0100: StructuralRole.WALL_WEST_END,
            0b0101: StructuralRole.WALL_NORTHEAST_DIAGONAL,
            0b0110: StructuralRole.WALL_HORIZONTAL,
            0b0111: StructuralRole.WALL_SOUTH_T,
            0b1000: StructuralRole.WALL_NORTH_END,
            0b1001: StructuralRole.WALL_VERTICAL,
            0b1010: StructuralRole.WALL_SOUTHWEST_DIAGONAL,
            0b1011: StructuralRole.WALL_EAST_T,
            0b1100: StructuralRole.WALL_SOUTHEAST_DIAGONAL,
            0b1101: StructuralRole.WALL_WEST_T,
            0b1110: StructuralRole.WALL_NORTH_T,
            0b1111: StructuralRole.WALL_INTERSECTION,
        }
        value = sum((1 << index) for index, present in enumerate(cardinal) if present)
        return role_by_mask[value].value

    @staticmethod
    def _mountain_role(mask: StructuralMask) -> str:
        cardinal = sum(1 for name in ("north", "south", "east", "west") if name in mask.matched_neighbors)
        if cardinal >= 4:
            return StructuralRole.MOUNTAIN_CENTER.value
        if cardinal >= 2:
            return StructuralRole.MOUNTAIN_CORNER.value
        if cardinal == 1:
            return StructuralRole.MOUNTAIN_EDGE.value
        return StructuralRole.MOUNTAIN_INSIDE.value

    @staticmethod
    def _neighbor_coords(coord: TileCoord) -> tuple[TileCoord, ...]:
        return tuple(TileCoord(coord.x + dx, coord.y + dy, coord.z) for dx, dy in NEIGHBOR_OFFSETS.values())

    @staticmethod
    def _mask_from_occupancy(coord: TileCoord, occupancy: set[TileCoord]) -> StructuralMask:
        matched = tuple(
            name
            for name, (dx, dy) in NEIGHBOR_OFFSETS.items()
            if TileCoord(coord.x + dx, coord.y + dy, coord.z) in occupancy
        )
        return StructuralMask(
            sum(MASK_BITS[name] for name in matched),
            tuple(sorted(matched, key=lambda item: MASK_BITS[item])),
        )

    def _dirty_chunks(self, coords: Iterable[TileCoord]) -> tuple[tuple[int, int, int], ...]:
        return tuple(sorted({(coord.x // self._chunk_size, coord.y // self._chunk_size, coord.z) for coord in coords}))

    @staticmethod
    def _deterministic_item(item_ids: tuple[int, ...], mask: int, coord: TileCoord) -> int:
        if not item_ids:
            raise ValueError("structural rule has no items")
        return item_ids[(mask + coord.x + coord.y + coord.z) % len(item_ids)]


def _stack_has_structural_source(stack: TileStack, source: str, known_ids: set[int] | None = None) -> bool:
    for item in stack.items:
        if not isinstance(item, dict):
            continue
        if item.get("source") == source and str(item.get("role", "")).startswith(("wall", "mountain")):
            return True
        if known_ids:
            try:
                if int(item.get("id", -1)) in known_ids:
                    return True
            except (TypeError, ValueError):
                pass
    return False
