from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import re
from typing import Any, Iterable

from workspace_core.editor.brush_pattern_engine import BrushPatternEngine
from workspace_core.editor.material_models import BrushDefinition
from workspace_core.editor.material_rule_engine import MaterialRuleEngine
from workspace_core.interfaces import CoreOperationResult, TileCoord


@dataclass(frozen=True)
class BrushProbability:
    item_id: int
    weight: int
    offset: tuple[int, int, int] = (0, 0, 0)
    source: str = "item"


@dataclass(frozen=True)
class VariationRule:
    id: str
    probabilities: tuple[BrushProbability, ...]
    weight: int = 1


@dataclass(frozen=True)
class CompositeBlock:
    """One RME ``CompositeBlock``: all tiles/items of a single alternative."""

    chance: int
    items: tuple[BrushProbability, ...]


@dataclass(frozen=True)
class AlternativeRule:
    """RME AlternativeBlock: independent single and composite chance pools."""

    id: str
    single_items: tuple[BrushProbability, ...] = ()
    single_chance: int = 0
    composite_blocks: tuple[CompositeBlock, ...] = ()
    composite_chance: int = 0

    @property
    def total_chance(self) -> int:
        return self.single_chance + self.composite_chance


@dataclass(frozen=True)
class DensityRule:
    numerator: int
    denominator: int

    def allows(self, seed: int, coord: TileCoord) -> bool:
        if self.denominator <= 0:
            return True
        value = _stable_int(f"density:{seed}:{coord.x}:{coord.y}:{coord.z}") % self.denominator
        return value < max(0, min(self.numerator, self.denominator))


@dataclass(frozen=True)
class GrowthRule:
    id: str
    expansion_steps: int = 0
    branch_chance: int = 0
    max_radius: int = 0
    source: str = "brush_database"


@dataclass(frozen=True)
class SpacingRule:
    distance: int = 1
    source: str = "brush_database"


@dataclass(frozen=True)
class RandomSeed:
    value: int
    deterministic_key: str


@dataclass(frozen=True)
class ClusterDefinition:
    center: TileCoord
    coords: tuple[TileCoord, ...]
    density: DensityRule
    spacing: int = 1
    growth_rule: GrowthRule | None = None


@dataclass(frozen=True)
class PlacementCandidate:
    coord: TileCoord
    item_id: int
    weight: int
    source_brush_id: str
    role: str = "doodad"
    source_rule: str = ""
    # Non-empty for items of one RME composite block; the adapter must accept
    # or reject every member together (gui.cpp:1796-1809).
    group: str = ""


@dataclass(frozen=True)
class DoodadDefinition:
    brush_definition: BrushDefinition
    family: str
    probabilities: tuple[BrushProbability, ...]
    density: DensityRule
    variations: tuple[VariationRule, ...] = ()
    alternatives: tuple[AlternativeRule, ...] = ()
    source_file: str = ""
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class NatureDefinition:
    brush_definition: BrushDefinition
    family: str
    density: DensityRule
    cluster_size: int = 1
    source_file: str = ""


@dataclass(frozen=True)
class RandomDefinition:
    brushes: tuple[BrushDefinition, ...]
    probabilities: tuple[tuple[str, int], ...]
    seed: RandomSeed
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class RandomDiagnostics:
    entries: tuple[str, ...] = ()


@dataclass(frozen=True)
class DoodadProposal:
    brush_definition: BrushDefinition
    coords: tuple[TileCoord, ...]
    candidates: tuple[PlacementCandidate, ...]
    affected_coords: tuple[TileCoord, ...]
    dirty_chunks: tuple[tuple[int, int, int], ...]
    valid: bool
    diagnostics: tuple[str, ...]
    seed: RandomSeed
    density: DensityRule
    # RME ``alt`` (ShiftDown() || AltDown()) forces both on_blocking and
    # on_duplicate (editor.cpp:1423-1467). Workspace reserves Shift for
    # selection, so only Alt is propagated.
    force_placement: bool = False


DoodadPreview = DoodadProposal


@dataclass(frozen=True)
class DoodadResult:
    ok: bool
    proposal: DoodadProposal
    affected_coords: tuple[TileCoord, ...]
    dirty_chunks: tuple[tuple[int, int, int], ...]
    diagnostics: tuple[str, ...] = ()


@dataclass
class _Diagnostics:
    entries: list[str] = field(default_factory=list)

    def append(self, message: str) -> None:
        if message not in self.entries:
            self.entries.append(message)

    def as_tuple(self) -> tuple[str, ...]:
        return tuple(self.entries)


class NatureGenerationEngine:
    def __init__(
        self,
        pattern_engine: BrushPatternEngine | None = None,
        material_rule_engine: MaterialRuleEngine | None = None,
        chunk_size: int = 64,
    ) -> None:
        self._pattern_engine = pattern_engine or BrushPatternEngine()
        self._material_rule_engine = material_rule_engine or MaterialRuleEngine.from_catalog(None)
        self._chunk_size = chunk_size

    def generate(
        self,
        brush: BrushDefinition,
        center: TileCoord,
        *,
        size: int,
        shape: str,
        seed: RandomSeed,
        family: str,
        probabilities: tuple[BrushProbability, ...],
        density: DensityRule,
        growth_rule: GrowthRule,
        spacing_rule: SpacingRule,
        source_file: str,
        diagnostics: tuple[str, ...] = (),
    ) -> DoodadPreview:
        placement = self._pattern_engine.footprint(center, size, shape)
        cluster = self.cluster(brush, center, placement.ordered_coords, seed, family, density, growth_rule, spacing_rule)
        filtered = self.apply_density(cluster.coords, density, seed)
        spaced = self.apply_spacing(filtered, spacing_rule)
        candidates = self.weighted_placement(brush, spaced, probabilities, seed, source_file)
        affected = tuple(dict.fromkeys(candidate.coord for candidate in candidates))
        valid = bool(candidates) and bool(probabilities)
        proposal_diagnostics = (
            "nature_generation_pipeline=BrushDefinition>MaterialRuleEngine>BrushPatternEngine>ClusterDefinition>GrowthRule>DensityRule>SpacingRule>WeightedBrushSelection>WorkspaceServices>CertifiedCoreAdapter",
            "nature_generation_engine_enabled",
            f"family={family}",
            f"growth_rule={growth_rule.id}",
            f"density={density.numerator}/{density.denominator}",
            f"spacing={spacing_rule.distance}",
            f"seed={seed.value}",
        )
        if not probabilities:
            proposal_diagnostics = proposal_diagnostics + (f"doodad_probability_missing: {brush.id}",)
        return DoodadProposal(
            brush_definition=brush,
            coords=spaced,
            candidates=candidates,
            affected_coords=affected,
            dirty_chunks=self._dirty_chunks(affected),
            valid=valid,
            diagnostics=tuple(dict.fromkeys(proposal_diagnostics + diagnostics + placement.diagnostics)),
            seed=seed,
            density=density,
        )

    def cluster(
        self,
        brush: BrushDefinition,
        center: TileCoord,
        base_coords: tuple[TileCoord, ...],
        seed: RandomSeed,
        family: str,
        density: DensityRule,
        growth_rule: GrowthRule,
        spacing_rule: SpacingRule,
    ) -> ClusterDefinition:
        coords = list(base_coords)
        accepted = set(base_coords)
        frontier = list(base_coords)
        max_radius = max(0, growth_rule.max_radius)
        steps = max(0, growth_rule.expansion_steps)
        chance = max(0, min(100, growth_rule.branch_chance))
        for step in range(steps):
            next_frontier: list[TileCoord] = []
            for coord in frontier:
                for neighbor in self._neighbors(coord):
                    if neighbor in accepted:
                        continue
                    if max_radius and max(abs(neighbor.x - center.x), abs(neighbor.y - center.y)) > max_radius:
                        continue
                    key = f"growth:{seed.value}:{brush.id}:{family}:{center.x}:{center.y}:{center.z}:{len(base_coords)}:{step}:{neighbor.x}:{neighbor.y}:{neighbor.z}"
                    if _stable_int(key) % 100 >= chance:
                        continue
                    accepted.add(neighbor)
                    coords.append(neighbor)
                    next_frontier.append(neighbor)
            frontier = next_frontier
            if not frontier:
                break
        return ClusterDefinition(center, tuple(coords), density, spacing_rule.distance, growth_rule)

    def apply_density(self, coords: tuple[TileCoord, ...], density: DensityRule, seed: RandomSeed) -> tuple[TileCoord, ...]:
        return tuple(coord for coord in coords if density.allows(seed.value, coord))

    def apply_spacing(self, coords: tuple[TileCoord, ...], spacing_rule: SpacingRule) -> tuple[TileCoord, ...]:
        distance = max(1, int(spacing_rule.distance or 1))
        if distance == 1:
            return coords
        accepted: list[TileCoord] = []
        for coord in coords:
            if all(max(abs(coord.x - other.x), abs(coord.y - other.y)) >= distance for other in accepted):
                accepted.append(coord)
        return tuple(accepted)

    def weighted_placement(
        self,
        brush: BrushDefinition,
        coords: tuple[TileCoord, ...],
        probabilities: tuple[BrushProbability, ...],
        seed: RandomSeed,
        source_file: str,
    ) -> tuple[PlacementCandidate, ...]:
        candidates: list[PlacementCandidate] = []
        for coord in coords:
            probability = RandomBrushEngine.weighted_choice(probabilities, seed.value, coord)
            if probability is None:
                continue
            target = TileCoord(coord.x + probability.offset[0], coord.y + probability.offset[1], coord.z + probability.offset[2])
            candidates.append(
                PlacementCandidate(
                    coord=target,
                    item_id=probability.item_id,
                    weight=probability.weight,
                    source_brush_id=brush.id,
                    source_rule=source_file,
                )
            )
        return tuple(candidates)

    def _dirty_chunks(self, coords: Iterable[TileCoord]) -> tuple[tuple[int, int, int], ...]:
        return tuple(sorted({(coord.x // self._chunk_size, coord.y // self._chunk_size, coord.z) for coord in coords}))

    @staticmethod
    def _neighbors(coord: TileCoord) -> tuple[TileCoord, ...]:
        return (
            TileCoord(coord.x + 1, coord.y, coord.z),
            TileCoord(coord.x - 1, coord.y, coord.z),
            TileCoord(coord.x, coord.y + 1, coord.z),
            TileCoord(coord.x, coord.y - 1, coord.z),
        )


class DoodadBrushEngine:
    def __init__(
        self,
        services: Any,
        pattern_engine: BrushPatternEngine | None = None,
        material_rule_engine: MaterialRuleEngine | None = None,
        chunk_size: int = 64,
    ) -> None:
        self._services = services
        self._pattern_engine = pattern_engine or BrushPatternEngine()
        catalog = getattr(getattr(services, "editor", None), "brush_database", None)
        self._material_rule_engine = material_rule_engine or MaterialRuleEngine.from_catalog(getattr(catalog, "_catalog", None))
        self._chunk_size = chunk_size
        self._diagnostics = _Diagnostics(["doodad_engine_enabled"])

    def preview(
        self,
        brush: BrushDefinition,
        center: TileCoord,
        *,
        size: int = 1,
        shape: str = "square",
        seed: int | None = None,
        density: DensityRule | None = None,
        spacing: int = 1,
        variation: int | None = None,
        alt: bool = False,
    ) -> DoodadPreview:
        placement = self._pattern_engine.footprint(center, size, shape)
        random_seed = self.seed(brush, center, seed)
        # RME uses thickness as a buffer object count with a floor of one
        # (gui.cpp:1752-1753,1851-1875), not as a per-tile probability. Only
        # the explicit slider density (controller.py:1760-1763) may use the
        # old per-tile gate; a thickness declared by the material must follow
        # the counting path so composites such as turtle emit every piece.
        custom_density = density is not None or (
            brush.thickness_num > 0 and brush.thickness_den > 0
        )
        definition = self._definition_for(brush, density)
        probabilities = definition.probabilities
        alternatives = definition.alternatives
        variation_count = (
            len(alternatives) if alternatives else max(1, len(definition.variations))
        )
        selected_variation = 0
        if variation_count > 1:
            selected_variation = (
                int(variation) % variation_count
                if variation is not None
                else random_seed.value % variation_count
            )
        if alternatives:
            probabilities = _probabilities_for_alternative(alternatives[selected_variation])
        elif definition.variations:
            probabilities = definition.variations[selected_variation].probabilities
        coords = self._apply_spacing(placement.ordered_coords, spacing)
        custom_coords: set[TileCoord] | None = None
        if custom_density and coords:
            denominator = max(1, int(definition.density.denominator))
            radius = max(0, (max(1, int(size)) - 1) // 2)
            if str(shape).lower() == "circle":
                brush_area = 1 if radius == 0 else (5 if radius == 1 else int(0.5 + radius * radius * 3.141592653589793))
            else:
                brush_area = (2 * radius) * (2 * radius) + 1
            object_range = int(brush_area * max(0, definition.density.numerator) / denominator)
            random_extra = (
                _stable_int(f"thickness-count:{random_seed.value}:{brush.id}:{len(coords)}") % object_range
                if object_range > 0 else 0
            )
            final_count = min(len(coords), max(1, object_range + random_extra))
            ordered = sorted(
                coords,
                key=lambda coord: _stable_int(
                    f"thickness-position:{random_seed.value}:{brush.id}:{coord.x}:{coord.y}:{coord.z}"
                ),
            )
            custom_coords = set(ordered[:final_count])
        candidates: list[PlacementCandidate] = []
        used: set[TileCoord] = set()
        diagnostics: list[str] = [
            "doodad_preview_created",
            f"family={definition.family}",
            f"density={definition.density.numerator}/{definition.density.denominator}",
            f"seed={random_seed.value}",
            f"variation={selected_variation}/{max(1, variation_count)}",
            f"custom_thickness_count={len(custom_coords)}" if custom_coords is not None else "brush_thickness_default",
        ]
        if not probabilities:
            diagnostics.append(f"doodad_probability_missing: {brush.id}")
        for coord in coords:
            if custom_coords is not None:
                if coord not in custom_coords:
                    continue
            elif not definition.density.allows(random_seed.value, coord):
                continue
            if alternatives:
                selected = alternatives[selected_variation]
                roll_key = f"composite:{random_seed.value}:{coord.x}:{coord.y}:{coord.z}"
                composite = (
                    _choose_composite(selected, random_seed.value, coord)
                    if selected.composite_chance > 0 else None
                )
                use_composite = (
                    composite is not None
                    and _roll(selected.total_chance, roll_key) <= selected.composite_chance
                )
                if use_composite and composite is not None:
                    targets = tuple(
                        TileCoord(
                            coord.x + item.offset[0],
                            coord.y + item.offset[1],
                            coord.z + item.offset[2],
                        )
                        for item in composite.items
                    )
                    if any(target in used for target in targets):
                        # Deterministic analogue of RME's empty-tile retry
                        # (gui.cpp:1797-1809,1830-1834); no global RNG here.
                        diagnostics.append("composite_collision_skipped: buffer tile occupied")
                        continue
                    group = f"composite:{selected.id}:{coord.x}:{coord.y}:{coord.z}"
                    for item, target in zip(composite.items, targets):
                        candidates.append(
                            PlacementCandidate(
                                coord=target,
                                item_id=item.item_id,
                                weight=item.weight,
                                source_brush_id=brush.id,
                                source_rule=definition.source_file,
                                group=group,
                            )
                        )
                        used.add(target)
                    diagnostics.append(f"composite_selected={selected.id}")
                    continue
                probability = _choose_single(selected, random_seed.value, coord)
            else:
                probability = RandomBrushEngine.weighted_choice(probabilities, random_seed.value, coord)
            if probability is None:
                continue
            target = TileCoord(coord.x + probability.offset[0], coord.y + probability.offset[1], coord.z + probability.offset[2])
            if target in used:
                diagnostics.append("single_collision_skipped: buffer tile occupied")
                continue
            candidates.append(
                PlacementCandidate(
                    coord=target,
                    item_id=probability.item_id,
                    weight=probability.weight,
                    source_brush_id=brush.id,
                    source_rule=definition.source_file,
                )
            )
            used.add(target)
        affected = tuple(dict.fromkeys(candidate.coord for candidate in candidates))
        dirty = self._dirty_chunks(affected)
        valid = bool(candidates) and bool(probabilities)
        return DoodadProposal(
            brush_definition=brush,
            coords=coords,
            candidates=tuple(candidates),
            affected_coords=affected,
            dirty_chunks=dirty,
            valid=valid,
            diagnostics=tuple(dict.fromkeys(diagnostics + list(definition.diagnostics) + list(placement.diagnostics))),
            seed=random_seed,
            density=definition.density,
            force_placement=bool(alt),
        )

    def validate(self, proposal: DoodadProposal) -> CoreOperationResult:
        if not proposal.valid:
            return CoreOperationResult(False, "; ".join(proposal.diagnostics) or "doodad proposal invalid", proposal)
        for candidate in proposal.candidates:
            stack = self._services.map.get_tile_stack(candidate.coord.x, candidate.coord.y, candidate.coord.z)
            if stack.protection_zone:
                return CoreOperationResult(False, f"doodad target protected at {candidate.coord.x},{candidate.coord.y},{candidate.coord.z}", proposal)
        return CoreOperationResult(True, "doodad proposal valid", proposal)

    def commit(self, proposal: DoodadProposal) -> DoodadResult:
        validation = self.validate(proposal)
        if not validation.ok:
            return DoodadResult(False, proposal, (), proposal.dirty_chunks, proposal.diagnostics + (validation.message,))
        result = self._services.apply_doodad_brush(proposal)
        payload = getattr(result, "payload", None)
        payload_diagnostics = tuple(payload.get("diagnostics", ()) if isinstance(payload, dict) else ())
        return DoodadResult(result.ok, proposal, proposal.affected_coords, proposal.dirty_chunks, tuple(dict.fromkeys(proposal.diagnostics + payload_diagnostics)))

    def cluster(self, center: TileCoord, *, size: int = 3, density: DensityRule | None = None, spacing: int = 1) -> ClusterDefinition:
        density = density or DensityRule(1, 1)
        coords = self._apply_spacing(self._pattern_engine.footprint(center, size, "circle").ordered_coords, spacing)
        return ClusterDefinition(center, coords, density, spacing)

    def diagnostics(self) -> tuple[str, ...]:
        return self._diagnostics.as_tuple()

    def seed(self, brush: BrushDefinition, center: TileCoord, seed: int | None = None) -> RandomSeed:
        key = f"{brush.id}:{center.x}:{center.y}:{center.z}:{seed if seed is not None else 'auto'}"
        value = int(seed) if seed is not None else _stable_int(key)
        return RandomSeed(value, key)

    def _definition_for(self, brush: BrushDefinition, density: DensityRule | None = None) -> DoodadDefinition:
        family = self._family_for(brush)
        alternatives = _alternatives_for_brush(brush)
        probabilities, source = _probabilities_for_brush(brush, alternatives)
        variations = _variations_for_brush(brush, alternatives)
        parsed_density = density or _density_from_brush(brush)
        effective = _probabilities_for_alternative(alternatives[0]) if alternatives else probabilities
        diagnostics = () if effective else ("doodad_probability_missing",)
        return DoodadDefinition(
            brush,
            family,
            probabilities,
            parsed_density,
            variations=variations,
            alternatives=alternatives,
            source_file=source,
            diagnostics=diagnostics,
        )

    def _family_for(self, brush: BrushDefinition) -> str:
        family = self._material_rule_engine.family_for_material(brush)
        if family is not None:
            return family.family
        source = brush.source_file.lower()
        for name in ("forest", "desert", "swamp", "snow", "mountain", "lava", "city", "cave", "ruins"):
            if name in source or name in brush.name.lower():
                return name
        return "doodad"

    def _dirty_chunks(self, coords: Iterable[TileCoord]) -> tuple[tuple[int, int, int], ...]:
        return tuple(sorted({(coord.x // self._chunk_size, coord.y // self._chunk_size, coord.z) for coord in coords}))

    @staticmethod
    def _apply_spacing(coords: tuple[TileCoord, ...], spacing: int) -> tuple[TileCoord, ...]:
        spacing = max(1, int(spacing or 1))
        if spacing == 1:
            return coords
        return tuple(coord for coord in coords if coord.x % spacing == 0 and coord.y % spacing == 0)


class NatureBrushEngine(DoodadBrushEngine):
    def __init__(
        self,
        services: Any,
        pattern_engine: BrushPatternEngine | None = None,
        material_rule_engine: MaterialRuleEngine | None = None,
        generation_engine: NatureGenerationEngine | None = None,
        chunk_size: int = 64,
    ) -> None:
        super().__init__(services, pattern_engine, material_rule_engine, chunk_size)
        self._generation_engine = generation_engine or NatureGenerationEngine(self._pattern_engine, self._material_rule_engine, chunk_size)

    def preview(self, brush: BrushDefinition, center: TileCoord, **kwargs: Any) -> DoodadPreview:
        size = int(kwargs.pop("size", 3))
        shape = str(kwargs.pop("shape", "circle"))
        explicit_seed = kwargs.pop("seed", None)
        density = kwargs.pop("density", None)
        spacing = kwargs.pop("spacing", None)
        definition = self._definition_for(brush, density)
        growth_rule = self._growth_rule_for(brush, definition.family, size)
        spacing_rule = self._spacing_rule_for(brush, spacing)
        proposal = self._generation_engine.generate(
            brush,
            center,
            size=size,
            shape=shape,
            seed=self.seed(brush, center, explicit_seed),
            family=definition.family,
            probabilities=definition.probabilities,
            density=definition.density,
            growth_rule=growth_rule,
            spacing_rule=spacing_rule,
            source_file=definition.source_file,
            diagnostics=definition.diagnostics,
        )
        diagnostics = proposal.diagnostics + ("nature_preview_created",)
        return DoodadProposal(
            proposal.brush_definition,
            proposal.coords,
            proposal.candidates,
            proposal.affected_coords,
            proposal.dirty_chunks,
            proposal.valid,
            tuple(dict.fromkeys(diagnostics)),
            proposal.seed,
            proposal.density,
        )

    def vegetation(self, brush: BrushDefinition, center: TileCoord, **kwargs: Any) -> DoodadPreview:
        return self.preview(brush, center, **kwargs)

    def rocks(self, brush: BrushDefinition, center: TileCoord, **kwargs: Any) -> DoodadPreview:
        return self.preview(brush, center, **kwargs)

    def decorations(self, brush: BrushDefinition, center: TileCoord, **kwargs: Any) -> DoodadPreview:
        return self.preview(brush, center, **kwargs)

    def _growth_rule_for(self, brush: BrushDefinition, family: str, size: int) -> GrowthRule:
        database = getattr(getattr(self._services, "editor", None), "brush_database", None)
        resolver = getattr(database, "growth_rule_for", None)
        if callable(resolver):
            return resolver(brush, family, size)
        return GrowthRule(brush.id, 0, 0, size, "missing_brush_database")

    def _spacing_rule_for(self, brush: BrushDefinition, spacing: int | None = None) -> SpacingRule:
        database = getattr(getattr(self._services, "editor", None), "brush_database", None)
        resolver = getattr(database, "spacing_rule_for", None)
        if callable(resolver):
            return resolver(brush, spacing)
        return SpacingRule(max(1, int(spacing or 1)), "missing_brush_database")


class RandomBrushEngine:
    def __init__(self, brush_database: Any | None = None) -> None:
        self._brush_database = brush_database
        self._diagnostics = _Diagnostics(["random_engine_enabled"])

    def seed(self, brush: BrushDefinition | str, coord: TileCoord, seed: int | None = None) -> RandomSeed:
        brush_id = brush.id if isinstance(brush, BrushDefinition) else str(brush)
        key = f"{brush_id}:{coord.x}:{coord.y}:{coord.z}:{seed if seed is not None else 'auto'}"
        return RandomSeed(int(seed) if seed is not None else _stable_int(key), key)

    def choose(self, brushes: tuple[BrushDefinition, ...], coord: TileCoord, seed: int | None = None) -> BrushDefinition | None:
        if not brushes:
            self._diagnostics.append("random_brush_missing")
            return None
        weighted = tuple((brush, max(1, len(brush.item_ids or brush.doodad_ids or (brush.icon_item_id,)))) for brush in brushes)
        total = sum(weight for _brush, weight in weighted)
        value = self.seed("brush-choice", coord, seed).value % total
        running = 0
        for brush, weight in weighted:
            running += weight
            if value < running:
                return brush
        return weighted[-1][0]

    @staticmethod
    def weighted_choice(probabilities: tuple[BrushProbability, ...], seed: int, coord: TileCoord) -> BrushProbability | None:
        if not probabilities:
            return None
        total = sum(max(0, probability.weight) for probability in probabilities)
        if total <= 0:
            return probabilities[0]
        value = _stable_int(f"choice:{seed}:{coord.x}:{coord.y}:{coord.z}") % total
        running = 0
        for probability in probabilities:
            running += max(0, probability.weight)
            if value < running:
                return probability
        return probabilities[-1]

    def preview(self, brushes: tuple[BrushDefinition, ...], coord: TileCoord, seed: int | None = None) -> RandomDefinition:
        random_seed = self.seed("random-preview", coord, seed)
        probabilities = tuple((brush.id, max(1, len(brush.item_ids or brush.doodad_ids or (brush.icon_item_id,)))) for brush in brushes)
        return RandomDefinition(brushes, probabilities, random_seed)

    def commit(self, *_args: Any, **_kwargs: Any) -> CoreOperationResult:
        return CoreOperationResult(False, "RandomBrushEngine commit requires concrete brush engine proposal")

    def diagnostics(self) -> tuple[str, ...]:
        return self._diagnostics.as_tuple()


def _grammar_for_brush(brush: BrushDefinition) -> dict[str, object] | None:
    grammar = brush.parameters.get("rme_grammar") if brush.parameters else None
    return grammar if isinstance(grammar, dict) else None


def _alternatives_for_brush(brush: BrushDefinition) -> tuple[AlternativeRule, ...]:
    grammar = _grammar_for_brush(brush)
    if grammar is not None:
        parsed = _alternatives_from_grammar(grammar)
        if parsed:
            return parsed
    ids = tuple(int(item_id) for item_id in (brush.doodad_ids or brush.item_ids) if item_id is not None)
    if not ids:
        return ()
    return (
        AlternativeRule(
            "default",
            tuple(BrushProbability(item_id, 1, source="fallback_parameter") for item_id in ids),
            single_chance=len(ids),
        ),
    )


def _probabilities_for_brush(
    brush: BrushDefinition,
    alternatives: tuple[AlternativeRule, ...] | None = None,
) -> tuple[tuple[BrushProbability, ...], str]:
    rules = alternatives if alternatives is not None else _alternatives_for_brush(brush)
    probabilities: list[BrushProbability] = []
    for rule in rules:
        probabilities.extend(_probabilities_for_alternative(rule))
    return tuple(probabilities), brush.source_file


def _probabilities_for_alternative(rule: AlternativeRule) -> tuple[BrushProbability, ...]:
    items = list(rule.single_items)
    for block in rule.composite_blocks:
        items.extend(block.items)
    return tuple(items)


def _variations_for_brush(
    brush: BrushDefinition,
    alternatives: tuple[AlternativeRule, ...] | None = None,
) -> tuple[VariationRule, ...]:
    rules = alternatives if alternatives is not None else _alternatives_for_brush(brush)
    return tuple(VariationRule(rule.id, _probabilities_for_alternative(rule)) for rule in rules)


def _alternatives_from_grammar(grammar: dict[str, object]) -> tuple[AlternativeRule, ...]:
    """Parse the lossless RME grammar with ``doodad_brush.cpp:229-238`` ordering.

    RME loads every ``<alternate>`` first, then appends the brush's direct
    ``<item>``/``<composite>`` children to the LAST alternative block. The
    loader stores those direct children as a synthetic ``default`` record at
    index 0, so it is merged back into the final alternate here.
    """
    raw = grammar.get("alternatives", ())
    records = tuple(node for node in raw if isinstance(node, dict)) if isinstance(raw, (list, tuple)) else ()
    if not records:
        return ()
    default = records[0] if str(records[0].get("tag", "")).lower() == "default" else None
    alternates = list(records[1:] if default is not None else records)
    if not alternates:
        alternates = [default or records[0]]
    elif default is not None:
        merged = dict(alternates[-1])
        merged["children"] = tuple(_children(alternates[-1])) + tuple(_children(default))
        alternates[-1] = merged
    return tuple(_alternative_from_record(index, record) for index, record in enumerate(alternates))


def _alternative_from_record(index: int, record: dict[str, object]) -> AlternativeRule:
    single_items: list[BrushProbability] = []
    composite_blocks: list[CompositeBlock] = []
    single_chance = 0
    composite_chance = 0
    for child in _children(record):
        tag = str(child.get("tag", "")).lower()
        attrs = _attributes(child)
        if tag == "item":
            if "chance" not in attrs:
                continue  # RME warns and skips item nodes without chance (doodad_brush.cpp:81-84)
            item_id = _int_or_none(attrs.get("id"))
            if item_id is None:
                continue
            chance = max(0, _int_or_none(attrs.get("chance")) or 0)
            single_items.append(BrushProbability(item_id, chance, source="parsed_item"))
            single_chance += chance
        elif tag == "composite":
            if "chance" not in attrs:
                continue  # RME warns and skips composite nodes without chance (doodad_brush.cpp:101-104)
            composite_chance += max(0, _int_or_none(attrs.get("chance")) or 0)
            items: list[BrushProbability] = []
            for tile in _children(child):
                if str(tile.get("tag", "")).lower() != "tile":
                    continue
                tile_attrs = _attributes(tile)
                offset = (
                    _int_or_none(tile_attrs.get("x")) or 0,
                    _int_or_none(tile_attrs.get("y")) or 0,
                    _int_or_none(tile_attrs.get("z")) or 0,
                )
                for item in _children(tile):
                    if str(item.get("tag", "")).lower() != "item":
                        continue
                    item_id = _int_or_none(_attributes(item).get("id"))
                    if item_id is not None:
                        items.append(BrushProbability(item_id, 0, offset, "parsed_composite"))
            if items:
                # RME stores the cumulative ceiling in CompositeBlock::chance.
                composite_blocks.append(CompositeBlock(composite_chance, tuple(items)))
    return AlternativeRule(
        f"alternate:{index}",
        tuple(single_items),
        single_chance,
        tuple(composite_blocks),
        composite_chance,
    )


def _children(node: dict[str, object]) -> tuple[dict[str, object], ...]:
    value = node.get("children", ())
    return tuple(child for child in value if isinstance(child, dict)) if isinstance(value, (list, tuple)) else ()


def _attributes(node: dict[str, object]) -> dict[str, object]:
    value = node.get("attributes", {})
    return value if isinstance(value, dict) else {}


def _roll(total: int, key: str) -> int:
    """Deterministic analogue of RME ``random(1, total)`` (gui.cpp:1792)."""
    return 1 + _stable_int(key) % total if total > 0 else 0


def _choose_single(rule: AlternativeRule, seed: int, coord: TileCoord) -> BrushProbability | None:
    roll = _roll(rule.single_chance, f"single:{seed}:{coord.x}:{coord.y}:{coord.z}")
    for probability in rule.single_items:
        if roll <= probability.weight:
            return probability
        roll -= probability.weight
    return None


def _choose_composite(rule: AlternativeRule, seed: int, coord: TileCoord) -> CompositeBlock | None:
    roll = _roll(rule.composite_chance, f"composite-block:{seed}:{coord.x}:{coord.y}:{coord.z}")
    for block in rule.composite_blocks:
        if roll <= block.chance:
            return block
    return None


def _density_from_brush(brush: BrushDefinition) -> DensityRule:
    if brush.thickness_den > 0 and brush.thickness_num > 0:
        return DensityRule(brush.thickness_num, brush.thickness_den)
    text = str(brush.parameters.get("thickness", "")) if brush.parameters else ""
    match = re.match(r"(\d+)/(\d+)", text)
    if match:
        return DensityRule(int(match.group(1)), int(match.group(2)))
    return DensityRule(1, 1)


def _stable_int(text: str) -> int:
    digest = hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()
    return int(digest[:16], 16)


def _int_or_none(value: object) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None
