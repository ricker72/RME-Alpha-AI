from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
import re
import xml.etree.ElementTree as ET

from workspace_core.editor.material_models import BrushDefinition, MaterialCatalog
from workspace_core.runtime import material_root_candidates


EDGE_TO_DIRECTION: dict[str, str] = {
    "n": "north",
    "s": "south",
    "e": "east",
    "w": "west",
    "cnw": "northwest",
    "cne": "northeast",
    "csw": "southwest",
    "cse": "southeast",
    "dnw": "northwest",
    "dne": "northeast",
    "dsw": "southwest",
    "dse": "southeast",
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


@dataclass(frozen=True)
class MaterialFamily:
    material_id: str
    material_name: str
    family: str
    compatible_families: tuple[str, ...] = ()
    border_group: str = ""
    priority: int = 0
    source_file: str = ""
    source_format: str = "rme-material-xml"
    enabled: bool = True
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class MaterialCompatibilityRule:
    material_id: str
    material_name: str
    family: str
    compatible_families: tuple[str, ...]
    priority: int = 0
    source_file: str = ""
    source_format: str = "rme-material-xml"
    enabled: bool = True
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True, order=True)
class BorderLookupKey:
    material_id: str
    border_group: str
    neighbor_mask: int


@dataclass(frozen=True)
class BorderLookupResult:
    material_id: str
    material_name: str
    family: str
    border_group: str
    neighbor_mask: int
    border_item_ids: tuple[int, ...] = ()
    priority: int = 0
    source_file: str = ""
    source_format: str = "rme-material-xml"
    enabled: bool = True
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class BorderLookupTable:
    border_group: str
    border_item_ids: tuple[int, ...]
    edge_items: tuple[tuple[str, int], ...]
    source_file: str
    source_format: str = "rme-material-xml"
    enabled: bool = True
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class OptionalBorderRule:
    material_id: str
    material_name: str
    family: str
    optional_border_item_ids: tuple[int, ...]
    priority: int = 0
    source_file: str = ""
    source_format: str = "rme-material-xml"
    enabled: bool = True
    diagnostics: tuple[str, ...] = ("optional_border_pending",)


@dataclass(frozen=True)
class TransitionRule:
    material_id: str
    material_name: str
    family: str
    transition_from: str
    transition_to: str
    border_group: str
    priority: int = 0
    source_file: str = ""
    source_format: str = "rme-material-xml"
    enabled: bool = True
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class StructuralMaterialRule:
    material_id: str
    material_name: str
    structural_kind: str
    role: str
    item_ids: tuple[int, ...]
    source_file: str = ""
    source_format: str = "rme-material-xml"
    enabled: bool = True
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class MaterialRuleDiagnostics:
    entries: tuple[str, ...] = ()


@dataclass(frozen=True)
class MaterialRuleQuery:
    material_id: str
    material_name: str = ""
    family: str = ""
    border_group: str = ""
    neighbor_mask: int = 0
    transition_from: str = ""
    transition_to: str = ""


@dataclass(frozen=True)
class MaterialRuleResult:
    query: MaterialRuleQuery
    family: MaterialFamily | None = None
    compatible_families: tuple[str, ...] = ()
    border_lookup: BorderLookupResult | None = None
    optional_borders: tuple[OptionalBorderRule, ...] = ()
    transition: TransitionRule | None = None
    diagnostics: tuple[str, ...] = ()


@dataclass(frozen=True)
class MaterialRuleSet:
    families: tuple[MaterialFamily, ...] = ()
    compatibility_rules: tuple[MaterialCompatibilityRule, ...] = ()
    border_lookup_tables: tuple[BorderLookupTable, ...] = ()
    optional_border_rules: tuple[OptionalBorderRule, ...] = ()
    transition_rules: tuple[TransitionRule, ...] = ()
    structural_rules: tuple[StructuralMaterialRule, ...] = ()
    diagnostics: tuple[str, ...] = ()
    source_file: str = ""
    source_format: str = "rme-material-xml"


@dataclass
class _BrushRuleDraft:
    name: str
    brush_type: str
    material_ids: set[str] = field(default_factory=set)
    ground_ids: tuple[int, ...] = ()
    border_groups: tuple[str, ...] = ()
    optional_ids: tuple[int, ...] = ()
    friends: tuple[str, ...] = ()
    transitions: tuple[TransitionRule, ...] = ()
    structural_kind: str = ""
    structural_roles: dict[str, tuple[int, ...]] = field(default_factory=dict)
    source_file: str = ""
    z_order: int = 0


class RmeMaterialRuleLoader:
    """Loads semantic material rules from RME/Canary XML without rendering dependencies."""

    def __init__(self, material_roots: tuple[Path | str, ...] | None = None) -> None:
        roots = material_roots or material_root_candidates()
        self.material_roots = tuple(Path(root) for root in roots)

    def load(self, catalog: MaterialCatalog | None = None) -> MaterialRuleSet:
        cache_key = tuple(str(root) for root in self.material_roots)
        catalog_key = tuple((brush.id, brush.name, brush.source_file) for brush in catalog.brushes) if catalog else ()
        return _load_material_rule_set(cache_key, catalog_key)


class MaterialRuleEngine:
    def __init__(self, rule_set: MaterialRuleSet | None = None) -> None:
        self.rule_set = rule_set or RmeMaterialRuleLoader().load()
        self._families_by_id = {family.material_id: family for family in self.rule_set.families}
        self._families_by_name = {_clean_id(family.material_name): family for family in self.rule_set.families}
        self._compat = {rule.family: set(rule.compatible_families) for rule in self.rule_set.compatibility_rules}
        self._tables = {table.border_group: table for table in self.rule_set.border_lookup_tables}
        self._optional = _group_by_material(self.rule_set.optional_border_rules)
        self._transitions = {(rule.transition_from, rule.transition_to): rule for rule in self.rule_set.transition_rules}
        self._structural_rules = {
            (rule.material_id, rule.structural_kind, rule.role): rule for rule in self.rule_set.structural_rules
        }
        self._structural_by_name = {
            (_clean_id(rule.material_name), rule.structural_kind, rule.role): rule for rule in self.rule_set.structural_rules
        }
        self._diagnostics: list[str] = list(self.rule_set.diagnostics)

    @classmethod
    def from_catalog(cls, catalog: MaterialCatalog | None = None) -> MaterialRuleEngine:
        return cls(RmeMaterialRuleLoader().load(catalog))

    def family_for_material(self, material: BrushDefinition | str) -> MaterialFamily | None:
        material_id = material.id if isinstance(material, BrushDefinition) else str(material)
        family = self._families_by_id.get(material_id)
        if family is None and isinstance(material, BrushDefinition):
            family = self._families_by_name.get(_clean_id(material.name))
        if family is None:
            self._append_diagnostic(f"material_rules_missing: {material_id}")
        return family

    def are_compatible(self, material_a: BrushDefinition | str, material_b: BrushDefinition | str) -> bool:
        family_a = self.family_for_material(material_a)
        family_b = self.family_for_material(material_b)
        if family_a is None or family_b is None:
            return False
        if family_a.family == family_b.family:
            return True
        return family_b.family in self._compat.get(family_a.family, set())

    def lookup_border(self, center_material: BrushDefinition, neighbor_mask: int, border_group: str | None = None) -> BorderLookupResult:
        family = self.family_for_material(center_material)
        groups = (border_group,) if border_group else self._border_groups_for(center_material, family)
        if not groups:
            diagnostic = f"border_group_missing: {center_material.id}"
            self._append_diagnostic(diagnostic)
            return self._missing_border(center_material, family, neighbor_mask, "missing", diagnostic)
        diagnostics: list[str] = []
        for group in groups:
            table = self._tables.get(str(group))
            if table is None:
                diagnostics.append(f"border_group_missing: {group}")
                continue
            selected = _border_items_for_mask(table, neighbor_mask)
            if selected:
                return BorderLookupResult(
                    material_id=center_material.id,
                    material_name=center_material.name,
                    family=family.family if family else _clean_id(center_material.name),
                    border_group=str(group),
                    neighbor_mask=neighbor_mask,
                    border_item_ids=selected,
                    priority=family.priority if family else 0,
                    source_file=table.source_file,
                    diagnostics=tuple(diagnostics),
                )
            diagnostics.append(f"rule_missing: border_group={group} neighbor_mask={neighbor_mask}")
        if not diagnostics:
            diagnostics.append(f"rule_missing: neighbor_mask={neighbor_mask}")
        for diagnostic in diagnostics:
            self._append_diagnostic(diagnostic)
        return self._missing_border(center_material, family, neighbor_mask, str(groups[0]), *diagnostics)

    def lookup_transition(self, material_a: BrushDefinition | str, material_b: BrushDefinition | str) -> TransitionRule | None:
        family_a = self.family_for_material(material_a)
        family_b = self.family_for_material(material_b)
        if family_a is None or family_b is None:
            self._append_diagnostic("transition_missing: material family unavailable")
            return None
        transition = self._transitions.get((family_a.family, family_b.family))
        if transition is None:
            self._append_diagnostic(f"transition_missing: {family_a.family}->{family_b.family}")
        return transition

    def optional_borders_for(self, material: BrushDefinition | str) -> tuple[OptionalBorderRule, ...]:
        material_id = material.id if isinstance(material, BrushDefinition) else str(material)
        rules = self._optional.get(material_id, ())
        if not rules and isinstance(material, BrushDefinition):
            family = self.family_for_material(material)
            if family is not None:
                rules = self._optional.get(family.material_id, ())
        if not rules:
            self._append_diagnostic(f"optional_border_pending: {material_id}")
        return rules

    def lookup_structural_rule(
        self,
        material: BrushDefinition,
        structural_kind: str,
        role: str,
    ) -> StructuralMaterialRule | None:
        rule = self._structural_rules.get((material.id, structural_kind, role))
        if rule is None:
            rule = self._structural_by_name.get((_clean_id(material.name), structural_kind, role))
        if rule is None and role.startswith("wall_corner_"):
            rule = self._structural_rules.get((material.id, structural_kind, "wall_corner"))
            if rule is None:
                rule = self._structural_by_name.get((_clean_id(material.name), structural_kind, "wall_corner"))
        if rule is None and structural_kind == "wall":
            # Exact fallback order from WallBrush::half_border_types.
            fallback_role = {
                "wall_south_end": "wall_vertical",
                "wall_east_end": "wall_horizontal",
                "wall_west_end": "wall_pole",
                "wall_north_end": "wall_pole",
                "wall_northwest_diagonal": "wall_corner",
                "wall_northeast_diagonal": "wall_vertical",
                "wall_south_t": "wall_corner",
                "wall_southwest_diagonal": "wall_horizontal",
                "wall_east_t": "wall_corner",
                "wall_southeast_diagonal": "wall_pole",
                "wall_west_t": "wall_vertical",
                "wall_north_t": "wall_horizontal",
                "wall_intersection": "wall_corner",
            }.get(role)
            if fallback_role:
                rule = self._structural_rules.get((material.id, structural_kind, fallback_role))
                if rule is None:
                    rule = self._structural_by_name.get(
                        (_clean_id(material.name), structural_kind, fallback_role)
                    )
        if rule is None:
            diagnostic = f"missing_{structural_kind}_lookup: {material.id} role={role}"
            self._append_diagnostic(diagnostic)
        return rule

    def structural_rules_for(self, material: BrushDefinition, structural_kind: str | None = None) -> tuple[StructuralMaterialRule, ...]:
        rules = [
            rule
            for rule in self.rule_set.structural_rules
            if (rule.material_id == material.id or _clean_id(rule.material_name) == _clean_id(material.name))
            and (structural_kind is None or rule.structural_kind == structural_kind)
        ]
        if not rules:
            kind = structural_kind or self.structural_kind_for(material) or "structural"
            self._append_diagnostic(f"missing_{kind}_lookup: {material.id}")
        return tuple(rules)

    @staticmethod
    def structural_kind_for(material: BrushDefinition) -> str | None:
        if material.brush_type == "wall" or material.wall_ids:
            return "wall"
        lowered = material.name.lower()
        # RME mountain terrain is a GroundBrush whose silhouette comes from
        # BorderBrush rules. Doodads such as "gems (mountain)" must remain
        # doodads and carpets/items must never be promoted by their label.
        if material.brush_type == "ground" and "mountain" in lowered:
            return "mountain"
        return None

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(self._diagnostics))

    def rule_stats(self) -> dict[str, int]:
        return {
            "families": len(self.rule_set.families),
            "compatibility_rules": len(self.rule_set.compatibility_rules),
            "border_lookup_tables": len(self.rule_set.border_lookup_tables),
            "optional_border_rules": len(self.rule_set.optional_border_rules),
            "transition_rules": len(self.rule_set.transition_rules),
            "structural_rules": len(self.rule_set.structural_rules),
            "diagnostics": len(self.diagnostics()),
        }

    def describe_material(self, material: BrushDefinition) -> MaterialRuleResult:
        family = self.family_for_material(material)
        optional = self.optional_borders_for(material)
        diagnostics: list[str] = []
        if family is None:
            diagnostics.append(f"material_rules_missing: {material.id}")
        if not optional:
            diagnostics.append(f"optional_border_pending: {material.id}")
        border_groups = self._border_groups_for(material, family)
        border = (
            BorderLookupResult(
                material_id=material.id,
                material_name=material.name,
                family=family.family if family else _clean_id(material.name),
                border_group=border_groups[0],
                neighbor_mask=0,
                source_file=family.source_file if family else material.source_file,
                diagnostics=(),
            )
            if border_groups
            else None
        )
        return MaterialRuleResult(
            query=MaterialRuleQuery(
                material_id=material.id,
                material_name=material.name,
                family=family.family if family else "",
                border_group=border.border_group if border else "",
            ),
            family=family,
            compatible_families=family.compatible_families if family else (),
            border_lookup=border,
            optional_borders=optional,
            diagnostics=tuple(dict.fromkeys(diagnostics + list(border.diagnostics if border else ()))),
        )

    def _border_groups_for(self, material: BrushDefinition, family: MaterialFamily | None) -> tuple[str, ...]:
        if family and family.border_group:
            return tuple(part for part in family.border_group.split(",") if part)
        return tuple(str(border_id) for border_id in material.border_ids)

    def _missing_border(
        self,
        material: BrushDefinition,
        family: MaterialFamily | None,
        neighbor_mask: int,
        group: str,
        *diagnostics: str,
    ) -> BorderLookupResult:
        return BorderLookupResult(
            material_id=material.id,
            material_name=material.name,
            family=family.family if family else _clean_id(material.name),
            border_group=group,
            neighbor_mask=neighbor_mask,
            border_item_ids=(),
            diagnostics=tuple(diagnostics),
            enabled=False,
        )

    def _append_diagnostic(self, message: str) -> None:
        if message not in self._diagnostics:
            self._diagnostics.append(message)


@lru_cache(maxsize=2)
def _load_material_rule_set(
    material_roots_text: tuple[str, ...],
    catalog_key: tuple[tuple[str, str, str], ...],
) -> MaterialRuleSet:
    roots = tuple(Path(root) for root in material_roots_text)
    diagnostics: list[str] = []
    files: list[Path] = []
    for root in roots:
        if root.exists():
            files.extend(_collect_xml_files(root, diagnostics))
        else:
            diagnostics.append(f"source_rule_not_found: material root missing: {root}")
    drafts: dict[str, _BrushRuleDraft] = {}
    tables: dict[str, BorderLookupTable] = {}
    for path in dict.fromkeys(files):
        root = _parse_xml(path, diagnostics)
        if root is None:
            continue
        _parse_border_tables(root, path, tables)
        _parse_brush_rules(root, path, drafts)
    _attach_catalog_material_ids(catalog_key, drafts)
    families, compatibility, optional, transitions, structural = _finalize_rules(drafts)
    if not transitions:
        diagnostics.append("source_rule_not_found: transition metadata absent")
    return MaterialRuleSet(
        families=tuple(families),
        compatibility_rules=tuple(compatibility),
        border_lookup_tables=tuple(tables.values()),
        optional_border_rules=tuple(optional),
        transition_rules=tuple(transitions),
        structural_rules=tuple(structural),
        diagnostics=tuple(dict.fromkeys(diagnostics)),
        source_file=";".join(str(root) for root in roots),
    )


def _collect_xml_files(material_root: Path, diagnostics: list[str]) -> tuple[Path, ...]:
    found: dict[Path, None] = {}

    def visit(path: Path) -> None:
        resolved = path.resolve()
        if resolved in found:
            return
        if not path.exists():
            diagnostics.append(f"source_rule_not_found: missing include: {path}")
            return
        found[resolved] = None
        root = _parse_xml(path, diagnostics)
        if root is None:
            return
        for include in root.findall(".//include"):
            include_file = include.attrib.get("file")
            if include_file:
                visit((path.parent / include_file).resolve())

    visit(material_root / "materials.xml")
    for path in material_root.rglob("*.xml"):
        visit(path)
    return tuple(found)


def _parse_xml(path: Path, diagnostics: list[str]) -> ET.Element | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        diagnostics.append(f"source_rule_not_found: read failed: {path}: {exc}")
        return None
    text = re.sub(r"\s--.*?--", "", text)
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#[0-9]+;|#x[0-9a-fA-F]+;)", "&amp;", text)
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        diagnostics.append(f"source_rule_not_found: parse failed: {path}: {exc}")
        return None


def _parse_border_tables(root: ET.Element, path: Path, tables: dict[str, BorderLookupTable]) -> None:
    for border in root.findall(".//border"):
        border_id = border.attrib.get("id")
        if not border_id or not list(border.findall("./borderitem")):
            continue
        edge_items: list[tuple[str, int]] = []
        for item in border.findall("./borderitem"):
            edge = item.attrib.get("edge", "")
            item_id = _int_or_none(item.attrib.get("item"))
            if item_id is not None and edge:
                edge_items.append((edge, item_id))
        tables[str(border_id)] = BorderLookupTable(
            border_group=str(border_id),
            border_item_ids=tuple(item_id for _edge, item_id in edge_items),
            edge_items=tuple(edge_items),
            source_file=str(path),
        )


def _parse_brush_rules(root: ET.Element, path: Path, drafts: dict[str, _BrushRuleDraft]) -> None:
    for element in root.findall(".//brush"):
        name = element.attrib.get("name", "").strip()
        brush_type = element.attrib.get("type", "").strip()
        if not name or not brush_type:
            continue
        key = _clean_id(name)
        draft = drafts.setdefault(key, _BrushRuleDraft(name=name, brush_type=brush_type, source_file=str(path)))
        border_groups: list[str] = list(draft.border_groups)
        transitions: list[TransitionRule] = list(draft.transitions)
        for border in element.findall("./border"):
            border_id = border.attrib.get("id")
            if border_id:
                border_groups.append(str(border_id))
                transition_to = border.attrib.get("to", "").strip()
                if transition_to:
                    transitions.append(
                        TransitionRule(
                            material_id="",
                            material_name=name,
                            family=key,
                            transition_from=key,
                            transition_to=_clean_id(transition_to),
                            border_group=str(border_id),
                            source_file=str(path),
                        )
                    )
        draft.ground_ids = tuple(_ids_from_elements(element.findall("./item")))
        draft.border_groups = tuple(dict.fromkeys(border_groups))
        draft.optional_ids = tuple(dict.fromkeys(list(draft.optional_ids) + _ids_from_elements(element.findall("./optional"))))
        draft.friends = tuple(
            dict.fromkeys(list(draft.friends) + [_clean_id(friend.attrib.get("name", "")) for friend in element.findall("./friend") if friend.attrib.get("name")])
        )
        draft.transitions = tuple(transitions)
        wall_roles = dict(draft.structural_roles)
        for wall in element.findall("./wall"):
            role = _wall_role(wall.attrib.get("type", ""))
            ids = tuple(_ids_from_elements(wall.findall(".//item")))
            if role and ids:
                wall_roles[role] = tuple(dict.fromkeys(wall_roles.get(role, ()) + ids))
        if wall_roles:
            draft.structural_kind = "wall"
            draft.structural_roles = wall_roles
        draft.source_file = str(path)
        draft.z_order = _int_or_none(element.attrib.get("z-order")) or draft.z_order


def _attach_catalog_material_ids(catalog_key: tuple[tuple[str, str, str], ...], drafts: dict[str, _BrushRuleDraft]) -> None:
    for material_id, name, _source_file in catalog_key:
        draft = drafts.get(_clean_id(name))
        if draft is not None:
            draft.material_ids.add(material_id)


def _finalize_rules(
    drafts: dict[str, _BrushRuleDraft],
) -> tuple[
    list[MaterialFamily],
    list[MaterialCompatibilityRule],
    list[OptionalBorderRule],
    list[TransitionRule],
    list[StructuralMaterialRule],
]:
    families: list[MaterialFamily] = []
    compatibility: list[MaterialCompatibilityRule] = []
    optional: list[OptionalBorderRule] = []
    transitions: list[TransitionRule] = []
    structural: list[StructuralMaterialRule] = []
    for key, draft in sorted(drafts.items()):
        material_ids = sorted(draft.material_ids) or [key]
        compatible = tuple(dict.fromkeys((key, *draft.friends)))
        for material_id in material_ids:
            family = MaterialFamily(
                material_id=material_id,
                material_name=draft.name,
                family=key,
                compatible_families=compatible,
                border_group=",".join(draft.border_groups),
                priority=draft.z_order,
                source_file=draft.source_file,
                diagnostics=() if draft.border_groups else ("border_group_missing",),
            )
            families.append(family)
            compatibility.append(
                MaterialCompatibilityRule(
                    material_id=material_id,
                    material_name=draft.name,
                    family=key,
                    compatible_families=compatible,
                    priority=draft.z_order,
                    source_file=draft.source_file,
                )
            )
            if draft.optional_ids:
                optional.append(
                    OptionalBorderRule(
                        material_id=material_id,
                        material_name=draft.name,
                        family=key,
                        optional_border_item_ids=draft.optional_ids,
                        priority=draft.z_order,
                        source_file=draft.source_file,
                    )
                )
            for transition in draft.transitions:
                transitions.append(
                    TransitionRule(
                        material_id=material_id,
                        material_name=draft.name,
                        family=key,
                        transition_from=transition.transition_from,
                        transition_to=transition.transition_to,
                        border_group=transition.border_group,
                        priority=draft.z_order,
                        source_file=transition.source_file,
                    )
                )
            for role, item_ids in sorted(draft.structural_roles.items()):
                structural.append(
                    StructuralMaterialRule(
                        material_id=material_id,
                        material_name=draft.name,
                        structural_kind=draft.structural_kind,
                        role=role,
                        item_ids=item_ids,
                        source_file=draft.source_file,
                    )
                )
    return families, compatibility, optional, transitions, structural


def _border_items_for_mask(table: BorderLookupTable, neighbor_mask: int) -> tuple[int, ...]:
    selected: list[int] = []
    for edge, item_id in table.edge_items:
        direction = EDGE_TO_DIRECTION.get(edge)
        # The XML item is the transition on this side of the center tile.
        # A transition exists when the matching material is absent on that
        # side; selecting matching neighbors mirrored the official orientation.
        if direction is not None and not (neighbor_mask & MASK_BITS[direction]):
            selected.append(item_id)
    return tuple(dict.fromkeys(selected))


def _group_by_material(rules: tuple[OptionalBorderRule, ...]) -> dict[str, tuple[OptionalBorderRule, ...]]:
    grouped: dict[str, list[OptionalBorderRule]] = {}
    for rule in rules:
        grouped.setdefault(rule.material_id, []).append(rule)
    return {key: tuple(value) for key, value in grouped.items()}


def _ids_from_elements(elements: list[ET.Element]) -> list[int]:
    ids: list[int] = []
    for element in elements:
        value = _int_or_none(element.attrib.get("id"))
        if value is not None:
            ids.append(value)
    return ids


def _clean_id(text: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return value or "unnamed"


def _wall_role(value: str) -> str:
    mapping = {
        "horizontal": "wall_horizontal",
        "vertical": "wall_vertical",
        "corner": "wall_corner",
        "pole": "wall_pole",
        "south end": "wall_south_end",
        "east end": "wall_east_end",
        "north end": "wall_north_end",
        "west end": "wall_west_end",
        "south t": "wall_south_t",
        "east t": "wall_east_t",
        "west t": "wall_west_t",
        "north t": "wall_north_t",
        "northwest diagonal": "wall_northwest_diagonal",
        "northeast diagonal": "wall_northeast_diagonal",
        "southwest diagonal": "wall_southwest_diagonal",
        "southeast diagonal": "wall_southeast_diagonal",
        "intersection": "wall_intersection",
        "untouchable": "wall_untouchable",
    }
    return mapping.get(value.strip().lower(), "")


def _int_or_none(value: object) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None
