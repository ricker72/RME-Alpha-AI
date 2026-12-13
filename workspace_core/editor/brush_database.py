from __future__ import annotations

from typing import Any

from workspace_core.editor.palette_models import (
    ALL_RAW_TILESET_ID,
    PaletteCategory,
    PaletteEntry,
    RME_PALETTE_CATEGORIES,
)
from workspace_core.editor.material_models import BrushDefinition
from workspace_core.editor.material_rule_engine import MaterialRuleEngine
from workspace_core.editor.rme_material_loader import RmeMaterialLoader
from workspace_core.interfaces import BrushData, SpriteEntry
from workspace_core.editor.doodad_brush_engine import GrowthRule, SpacingRule


class BrushDatabase:
    """RME-like central brush registry facade over Workspace assets."""

    BRUSH_TYPES: dict[str, str] = {
        "terrain": "ground",
        "doodad": "doodad",
        "items": "item",
        "creatures": "creature",
        "npc": "npc",
        "spawns": "spawn",
        "houses": "house",
        "waypoints": "waypoint",
        "zones": "zone",
        "raw": "raw",
    }

    def __init__(self, services: Any) -> None:
        self._services = services
        self._catalog = RmeMaterialLoader().load()
        self._rule_engine = MaterialRuleEngine.from_catalog(self._catalog)
        # Hybrid filter: single shared appearances check for the active pack.
        # Permissive rule (brush visible when >=1 id exists); tilesets with
        # zero visible brushes are hidden in entries/tileset queries. Loader
        # diagnostics are preserved untouched (tests + transparency).
        from workspace_core.hybrid_assets import (
            brush_is_visible,
            hybrid_summary,
            shared_appearance_check,
            shared_appearance_item_ids,
            visible_tilesets,
        )

        self._hybrid_has_id = shared_appearance_check()
        self._hybrid_item_ids = shared_appearance_item_ids()
        self._hybrid_brush_is_visible = brush_is_visible
        self._hybrid_summary_fn = hybrid_summary
        self._hybrid_visible_tilesets_fn = visible_tilesets
        visible = [
            brush for brush in self._catalog.brushes
            if brush_is_visible(brush, self._hybrid_has_id)
        ]
        self._hybrid_visible_brush_ids: frozenset[str] = frozenset(
            brush.id for brush in visible
        )
        self._hybrid_hidden_count = len(self._catalog.brushes) - len(visible)
        self._ground_brush_by_item_id: dict[int, BrushDefinition] = {}
        self._raw_brush_by_item_id: dict[int, BrushDefinition] = {}
        # R1: on-demand RAW definitions (map items outside the XML tilesets)
        # join the aggregate palette instead of staying invisible.
        self._extra_raw_definitions: dict[int, BrushDefinition] = {}
        self._all_raw_definitions_cache: tuple[BrushDefinition, ...] | None = None
        self._all_raw_entries_cache: tuple[PaletteEntry, ...] | None = None
        self._material_brushes_by_item_id: dict[int, list[BrushDefinition]] = {}
        self._wall_member_context: dict[int, tuple[BrushDefinition, str]] = {}
        self._door_item_ids: set[int] = set()
        self._wall_doors: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
        self._wall_plain: dict[tuple[str, str], list[int]] = {}
        for definition in self._catalog.brushes:
            if definition.brush_type != "raw":
                for item_id in self._definition_item_ids(definition):
                    bucket = self._material_brushes_by_item_id.setdefault(item_id, [])
                    if definition not in bucket:
                        bucket.append(definition)
            if definition.brush_type == "ground":
                for item_id in definition.ground_ids or definition.item_ids:
                    self._ground_brush_by_item_id.setdefault(int(item_id), definition)
            if definition.brush_type == "raw":
                for item_id in definition.item_ids or (definition.icon_item_id,):
                    if item_id is not None:
                        self._raw_brush_by_item_id.setdefault(int(item_id), definition)
            if definition.brush_type in {"wall", "wall decoration"}:
                self._index_wall_members(definition)

    def categories(self) -> list[PaletteCategory]:
        return list(RME_PALETTE_CATEGORIES)

    def all_brush_definitions(self) -> list[BrushDefinition]:
        """Every catalog brush (powers the Jump-to-Brush live search)."""
        return list(self._catalog.brushes)

    @property
    def catalog(self):
        """Authoritative material catalog for the active workspace profile."""
        return self._catalog

    def version_brush_definitions(self) -> list[BrushDefinition]:
        """Hybrid-visible brushes for the active appearances-*.dat pack.

        Planner, AI Studio and the semantic materializer resolve families
        against this view (never against the full unfiltered catalog), so
        any client version — curated or unknown — only yields materials
        whose ids exist in its own appearances-*.dat. Without a configured
        pack the full catalog is returned (best-effort, headless use).
        """
        if self._hybrid_has_id is None:
            return list(self._catalog.brushes)
        return [
            brush for brush in self._catalog.brushes
            if brush.id in self._hybrid_visible_brush_ids
        ]

    def raw_brush_definitions(self) -> list[BrushDefinition]:
        """Raw (item) brushes only (powers Jump-to-Item name search)."""
        return [d for d in self._catalog.brushes if d.brush_type == "raw"]

    def catalog_summary(self) -> dict[str, int]:
        return self._catalog.summary()

    def export_tilesets_xml(self) -> str:
        """Serialize raw tileset contents (RME Export Tilesets parity).

        Round-trips the tilesets/*.xml schema: one <tileset> per tileset
        with raw <item id/fromid/toid> entries. See
        rme_material_loader.dump_tilesets_xml.
        """
        from workspace_core.editor.rme_material_loader import dump_tilesets_xml

        return dump_tilesets_xml(self._catalog)

    def corpse_item_ids(self) -> frozenset[int]:
        """Item ids of the materials "Corpses" tileset (RME parity).

        RME's Remove Corpses matches g_materials.isInTileset(item,
        "Corpses") — membership in the tileset named Corpses, not a flag.
        """
        names = {tileset.id: tileset.name for tileset in self._catalog.tilesets}
        ids: set[int] = set()
        for brush in self._catalog.brushes:
            if str(getattr(brush, "brush_type", "")) != "raw":
                continue
            if str(names.get(brush.tileset, "")).casefold() != "corpses":
                continue
            for item_id in tuple(getattr(brush, "item_ids", ()) or ()):
                try:
                    value = int(item_id)
                except (TypeError, ValueError):
                    continue
                if value > 0:
                    ids.add(value)
        return frozenset(ids)

    def hybrid_status(self) -> dict[str, Any]:
        """Visible/hidden counts for the active appearances-*.dat filter."""
        total_tilesets = len({brush.tileset for brush in self._catalog.brushes})
        visible_tilesets = len(
            {brush.tileset for brush in self._catalog.brushes
             if brush.id in self._hybrid_visible_brush_ids}
        )
        return {
            "filtered": self._hybrid_has_id is not None,
            "total_brushes": len(self._catalog.brushes),
            "visible_brushes": len(self._hybrid_visible_brush_ids),
            "hidden_brushes": self._hybrid_hidden_count,
            "total_tilesets": total_tilesets,
            "visible_tilesets": visible_tilesets,
            "summary": self._hybrid_summary_fn(
                len(self._catalog.brushes),
                len(self._hybrid_visible_brush_ids),
                total_tilesets,
                visible_tilesets,
            ),
        }

    def palette_pages(self):
        return list(self._catalog.pages)

    def ground_brush_for_item_id(self, item_id: int | None) -> BrushDefinition | None:
        if item_id is None:
            return None
        return self._ground_brush_by_item_id.get(int(item_id))

    def raw_entry_for_item_id(
        self, item_id: int | None, *, allow_unknown: bool = False
    ) -> PaletteEntry | None:
        if item_id is None:
            return None
        try:
            wanted = int(item_id)
        except (TypeError, ValueError):
            return None
        definition = self._raw_brush_by_item_id.get(wanted)
        if definition is not None:
            return self.entry_from_brush(definition)
        has_id = self._hybrid_has_id
        verified: bool | None = None
        if has_id is not None:
            try:
                verified = bool(has_id(wanted))
            except Exception:
                verified = False
            if not verified and not allow_unknown:
                return None
        return self._synthetic_raw_entry(wanted, verified=verified)

    def all_raw_brush_definitions(self) -> list[BrushDefinition]:
        """Every RAW definition visible for the active pack (RME TILESET_RAW).

        RME's ``populateRawBrushes`` walks every ItemType and adds one RAWBrush
        per id (materials.cpp:105-131). Here the ids come from the certified
        material XML plus the active appearances-*.dat object namespace; no id
        is invented and the shared hybrid filter still applies.
        """
        if self._all_raw_definitions_cache is not None:
            return list(self._all_raw_definitions_cache)
        by_item_id: dict[int, BrushDefinition] = {}
        for definition in self._catalog.brushes:
            if (
                definition.brush_type != "raw"
                or definition.id not in self._hybrid_visible_brush_ids
            ):
                continue
            for item_id in definition.item_ids or (definition.icon_item_id,):
                if item_id is not None and int(item_id) not in by_item_id:
                    by_item_id[int(item_id)] = definition
        # These ids were read from the active appearances-*.dat itself, so
        # they are already verified by the shared pack check.
        for item_id in self._hybrid_item_ids:
            if item_id in by_item_id:
                continue
            definition = self._synthetic_raw_definition(item_id, verified=True)
            if definition is not None:
                by_item_id[item_id] = definition
        for item_id, definition in self._extra_raw_definitions.items():
            by_item_id.setdefault(item_id, definition)
        ordered = tuple(by_item_id[key] for key in sorted(by_item_id))
        self._all_raw_definitions_cache = ordered
        return list(ordered)

    def _synthetic_raw_entry(
        self, item_id: int, *, verified: bool | None = None
    ) -> PaletteEntry | None:
        definition = self._synthetic_raw_definition(item_id, verified=verified)
        return self.entry_from_brush(definition) if definition is not None else None

    def _synthetic_raw_definition(
        self, item_id: int, *, verified: bool | None = None
    ) -> BrushDefinition | None:
        """RAW definition for a real id absent from the XML material catalog.

        The id comes from the active map or the certified appearance pack, so
        nothing is invented. Such entries join the aggregate RAW tileset and
        are reachable from Select RAW (map_display.cpp:2350-2362).
        """
        try:
            wanted = int(item_id)
        except (TypeError, ValueError):
            return None
        if not 1 <= wanted <= 0xFFFF:
            return None
        cached = self._extra_raw_definitions.get(wanted)
        if cached is not None:
            return cached
        from workspace_core.editor.material_models import (
            BrushBehaviorRef,
            BrushDefinition,
            BrushIconRef,
        )

        icon = BrushIconRef(wanted, wanted, {"appearance_id": wanted})
        if verified is True:
            diagnostic = "synthetic raw entry verified in active pack"
        elif verified is False:
            diagnostic = "synthetic raw entry outside active appearance pack"
        else:
            diagnostic = "synthetic raw entry (no pack configured)"
        definition = BrushDefinition(
            id=f"raw:synthetic-{wanted}",
            name=f"Raw item {wanted}",
            category="raw",
            tileset=ALL_RAW_TILESET_ID,
            brush_type="raw",
            material_type="raw",
            item_ids=(wanted,),
            icon_item_id=wanted,
            appearance_id=wanted,
            sprite_ref=icon.sprite_ref,
            source_file="synthetic:appearances",
            behavior_key="rme.raw",
            parameters={"item_ids": (wanted,)},
            diagnostics=(diagnostic,),
            icon=icon,
            behavior=BrushBehaviorRef("rme.raw", {"item_ids": (wanted,)}, ("raw",), ("fallback",)),
        )
        self._extra_raw_definitions[wanted] = definition
        self._all_raw_definitions_cache = None
        self._all_raw_entries_cache = None
        return definition

    def material_brush_for_item_id(
        self,
        item_id: int | None,
        brush_types: tuple[str, ...] = (),
    ) -> BrushDefinition | None:
        if item_id is None:
            return None
        candidates = self._material_brushes_by_item_id.get(int(item_id), ())
        if not brush_types:
            return candidates[0] if candidates else None
        allowed = {value.casefold() for value in brush_types}
        if "door" in allowed and int(item_id) in self._door_item_ids:
            context = self._wall_member_context.get(int(item_id))
            if context is not None:
                return context[0]
        return next(
            (definition for definition in candidates if definition.brush_type.casefold() in allowed),
            None,
        )

    @classmethod
    def _definition_item_ids(cls, definition: BrushDefinition) -> set[int]:
        ids = {
            int(value)
            for value in (*definition.ground_ids, *definition.item_ids)
            if value is not None and int(value) > 0
        }
        if definition.icon_item_id is not None and int(definition.icon_item_id) > 0:
            ids.add(int(definition.icon_item_id))

        def collect(value: Any) -> None:
            if isinstance(value, dict):
                attributes = value.get("attributes")
                if isinstance(attributes, dict):
                    try:
                        item_id = int(attributes.get("id", 0) or 0)
                    except (TypeError, ValueError):
                        item_id = 0
                    if item_id > 0:
                        ids.add(item_id)
                for nested in value.values():
                    collect(nested)
            elif isinstance(value, (list, tuple)):
                for nested in value:
                    collect(nested)

        collect(definition.parameters.get("rme_grammar", {}))
        return ids

    def resolve_door_item(self, current_item_id: int, door_type: str) -> int | None:
        context = self._wall_member_context.get(int(current_item_id))
        if context is None:
            return None
        definition, alignment = context
        candidates = self._wall_doors.get((definition.id, alignment, door_type), ())
        if not candidates:
            return None
        current_open = False
        for values in self._wall_doors.values():
            current = next((entry for entry in values if int(entry.get("id", 0) or 0) == int(current_item_id)), None)
            if current is not None:
                current_open = bool(current.get("open", False))
                break
        exact = next((entry for entry in candidates if bool(entry.get("open", False)) == current_open), None)
        selected = exact or candidates[0]
        return int(selected.get("id", 0) or 0) or None

    def resolve_plain_wall(self, current_item_id: int) -> int | None:
        """Return the normal wall member for a door's exact family/alignment."""
        context = self._wall_member_context.get(int(current_item_id))
        if context is None:
            return None
        definition, alignment = context
        candidates = self._wall_plain.get((definition.id, alignment), ())
        return int(candidates[0]) if candidates else None

    def is_door_item(self, item_id: int | None) -> bool:
        """True when the id is a door member of a wall brush family."""
        try:
            return int(item_id) in self._door_item_ids
        except (TypeError, ValueError):
            return False

    def door_open_state(self, item_id: int | None) -> bool | None:
        """Open flag of one door item, None when it is not a known door.

        Reads the same walls.xml <door type open> index as the wall engine
        (RME DoorBrush::switchDoor parity): no invented open/closed pairs.
        """
        if item_id is None:
            return None
        try:
            wanted = int(item_id)
        except (TypeError, ValueError):
            return None
        if wanted not in self._door_item_ids:
            return None
        for values in self._wall_doors.values():
            entry = next(
                (row for row in values if int(row.get("id", 0) or 0) == wanted),
                None,
            )
            if entry is not None:
                return bool(entry.get("open", False))
        return False

    def resolve_door_toggle(self, item_id: int | None) -> int | None:
        """Sibling door id with the flipped open flag (same wall/type).

        RME MapCanvas::OnSwitchDoor parity: a closed door swaps to its open
        variant and vice versa. None when the family has no counterpart.
        """
        if item_id is None:
            return None
        try:
            wanted = int(item_id)
        except (TypeError, ValueError):
            return None
        context = self._wall_member_context.get(wanted)
        if context is None:
            return None
        definition, alignment = context
        for (definition_id, entry_alignment, _kind), values in self._wall_doors.items():
            if definition_id != definition.id or entry_alignment != alignment:
                continue
            current = next(
                (row for row in values if int(row.get("id", 0) or 0) == wanted),
                None,
            )
            if current is None:
                continue
            flipped = next(
                (
                    row
                    for row in values
                    if bool(row.get("open", False)) != bool(current.get("open", False))
                ),
                None,
            )
            if flipped is not None:
                return int(flipped.get("id", 0) or 0) or None
        return None

    def rotate_target_for_item_id(self, item_id: int | None) -> int | None:
        """Rotate target (rotateto) for one item, None when not roteable.

        RME Item::doRotate parity: rotation swaps the id to rotateTo.
        Targets come from the versioned items.xml
        (items_xml_for_version → <attribute key="rotateto">), cached per
        file; the appearances "rotate" flag alone carries no target, so it
        is never used to invent one.
        """
        if item_id is None:
            return None
        try:
            wanted = int(item_id)
        except (TypeError, ValueError):
            return None
        table = self._rotateto_table()
        return table.get(wanted)

    def _rotateto_table(self) -> dict[int, int]:
        cached = getattr(self, "_rotateto_cache", None)
        try:
            from workspace_core.asset_versions import (
                active_asset_version,
                items_xml_for_version,
            )

            info = active_asset_version() or {}
            path = items_xml_for_version(info.get("version"))
        except Exception:
            path = None
        key = str(path) if path is not None else ""
        if isinstance(cached, tuple) and cached[0] == key:
            return cached[1]
        table: dict[int, int] = {}
        try:
            import xml.etree.ElementTree as _ET

            if path is not None:
                root = _ET.parse(str(path)).getroot()
                for element in root.iter("item"):
                    sources: list[int] = []
                    try:
                        single = int(element.get("id", 0) or 0)
                    except (TypeError, ValueError):
                        single = 0
                    if single > 0:
                        sources.append(single)
                    else:
                        try:
                            start = int(element.get("fromid", 0) or 0)
                            end = int(element.get("toid", 0) or 0)
                        except (TypeError, ValueError):
                            start = end = 0
                        if start > 0 and end >= start:
                            sources.extend(range(start, min(end, start + 512) + 1))
                    if not sources:
                        continue
                    for attribute in element.findall("attribute"):
                        if str(attribute.get("key") or "").casefold() == "rotateto":
                            try:
                                target = int(attribute.get("value", 0) or 0)
                            except (TypeError, ValueError):
                                continue
                            if target > 0:
                                for source in sources:
                                    table.setdefault(source, target)
        except Exception:
            table = {}
        self._rotateto_cache = (key, table)
        return table

    def _index_wall_members(self, definition: BrushDefinition) -> None:
        grammar = dict(definition.parameters.get("rme_grammar", {}) or {})
        for wall in grammar.get("wall_parts", ()) or ():
            attributes = dict(wall.get("attributes", {}) or {})
            alignment = str(attributes.get("type", "")).strip().lower()
            if not alignment:
                continue
            for child in wall.get("children", ()) or ():
                values = dict(child.get("attributes", {}) or {})
                item_id = int(values.get("id", 0) or 0)
                if item_id <= 0:
                    continue
                self._wall_member_context.setdefault(item_id, (definition, alignment))
                tag = str(child.get("tag", "")).strip().lower()
                if tag == "item":
                    self._wall_plain.setdefault((definition.id, alignment), []).append(item_id)
                elif tag == "door":
                    self._door_item_ids.add(item_id)
                    kind = str(values.get("type", "")).strip().lower()
                    if kind:
                        self._wall_doors.setdefault((definition.id, alignment, kind), []).append(values)

    def material_categories(self, page_id: str):
        for page in self._catalog.pages:
            if page.id == page_id:
                return list(page.categories)
        return []

    def brush_categories(self) -> list[str]:
        return [category.id for category in self.categories()]

    def entries_for_tileset(self, tileset_id: str, category_id: str | None = None) -> list[PaletteEntry]:
        if tileset_id == ALL_RAW_TILESET_ID:
            if self._all_raw_entries_cache is None:
                # RAW entries are presentation-only: the rule engine is not
                # needed for a raw item id, and calling it for ~34k entries
                # would stall the palette. The brush definition is preserved.
                self._all_raw_entries_cache = tuple(
                    self._raw_entry_from_definition(definition)
                    for definition in self.all_raw_brush_definitions()
                )
            return list(self._all_raw_entries_cache)
        material_entries = [
            self.entry_from_brush(brush)
            for brush in self._catalog.brushes
            if brush.tileset == tileset_id and (category_id is None or brush.tileset.startswith(f"{category_id}:"))
            and brush.id in self._hybrid_visible_brush_ids
        ]
        if material_entries:
            return material_entries
        if category_id != "raw" and self._is_material_tileset_id(tileset_id):
            return []
        entries: list[PaletteEntry] = []
        category = category_id or self._category_from_tileset(tileset_id)
        brush_type = self.BRUSH_TYPES.get(category, "paint")
        for sprite in self._services.asset.get_sprite_grid(tileset_id):
            entries.append(self.entry_from_sprite(sprite, category, brush_type))
        return entries

    def brushes_for_tileset(self, tileset_id: str) -> list[PaletteEntry]:
        return self.entries_for_tileset(tileset_id)

    def _raw_entry_from_definition(self, brush: BrushDefinition) -> PaletteEntry:
        """Lightweight PaletteEntry for the aggregate RAW grid.

        Same fields that the grid consumes as ``entry_from_brush``, but raw
        items have no material rules to describe (materials.cpp:105-131).
        """
        sprite_ref = self._sprite_ref_for_appearance(brush.icon_item_id) or brush.sprite_ref
        sprite_id = (
            self._int_or_none(sprite_ref.get("sprite_id"))
            if isinstance(sprite_ref, dict)
            else None
        )
        return PaletteEntry(
            id=brush.id,
            name=brush.name,
            category="raw",
            tileset=ALL_RAW_TILESET_ID,
            brush_type="raw",
            item_id=brush.icon_item_id,
            appearance_id=brush.appearance_id,
            sprite_id=sprite_id,
            icon_ref=sprite_ref,
            tooltip=self._tooltip(
                brush.name,
                brush.icon_item_id,
                brush.appearance_id,
                sprite_id,
                brush.category,
            ),
            is_brush=False,
            is_raw_item=True,
            material_id=brush.id,
            material_name=brush.name,
            behavior_key=brush.behavior_key,
            parameters=dict(brush.parameters),
            enabled=brush.enabled,
            diagnostics=tuple(brush.diagnostics),
            source_file=brush.source_file,
            source_format=brush.source_format,
            brush_definition=brush,
            sprite=SpriteEntry(
                str(brush.icon_item_id or brush.id),
                brush.name,
                ALL_RAW_TILESET_ID,
                sprite_ref,
            ),
        )

    def entry_from_brush(self, brush: BrushDefinition) -> PaletteEntry:
        sprite_ref = self._sprite_ref_for_appearance(brush.icon_item_id) or brush.sprite_ref
        diagnostics = tuple(brush.diagnostics)
        rule_result = self._rule_engine.describe_material(brush)
        rule_diagnostics = tuple(rule_result.diagnostics)
        if rule_diagnostics:
            diagnostics = diagnostics + rule_diagnostics
        structural_kind = self._rule_engine.structural_kind_for(brush)
        structural_rules = self._rule_engine.structural_rules_for(brush, structural_kind) if structural_kind else ()
        if structural_kind and not structural_rules:
            diagnostics = diagnostics + (f"missing_{structural_kind}_lookup: {brush.id}",)
        if brush.icon_item_id is not None and sprite_ref is None:
            diagnostics = diagnostics + ("official sprite icon unresolved",)
        tooltip = self._tooltip(
            brush.name,
            brush.icon_item_id,
            brush.appearance_id,
            self._int_or_none(sprite_ref.get("sprite_id")) if isinstance(sprite_ref, dict) else None,
            brush.category,
        )
        tooltip = f"{tooltip}\n{self._rule_tooltip(rule_result)}"
        if structural_kind:
            tooltip = (
                f"{tooltip}\nStructural kind: {structural_kind}"
                f"\nStructural roles: {len(structural_rules)}"
                f"\nStructural status: {'rules loaded' if structural_rules else 'missing lookup'}"
            )
        if brush.brush_type == "doodad":
            family = rule_result.family.family if rule_result.family else self._doodad_family_hint(brush)
            tooltip = (
                f"{tooltip}\nDoodad brush: {brush.name}"
                f"\nFamily: {family}"
                f"\nDensity: {brush.parameters.get('thickness', 'source default') if brush.parameters else 'source default'}"
                f"\nProbability: source chance weights"
                f"\nSeed: deterministic per brush + position"
            )
        if diagnostics:
            tooltip = f"{tooltip}\nDiagnostics: {'; '.join(diagnostics)}"
        return PaletteEntry(
            id=brush.id,
            name=brush.name,
            category=self._category_from_tileset(brush.tileset),
            tileset=brush.tileset,
            brush_type=brush.brush_type,
            item_id=brush.icon_item_id,
            appearance_id=brush.appearance_id,
            sprite_id=self._int_or_none(sprite_ref.get("sprite_id")) if isinstance(sprite_ref, dict) else None,
            icon_ref=sprite_ref,
            tooltip=tooltip,
            is_brush=brush.brush_type != "raw",
            is_raw_item=brush.brush_type == "raw",
            material_id=brush.id,
            material_name=brush.name,
            behavior_key=brush.behavior_key,
            parameters=dict(brush.parameters),
            enabled=brush.enabled,
            diagnostics=diagnostics,
            source_file=brush.source_file,
            source_format=brush.source_format,
            brush_definition=brush,
            sprite=SpriteEntry(str(brush.icon_item_id or brush.id), brush.name, brush.tileset, sprite_ref),
        )

    def entry_from_sprite(self, sprite: SpriteEntry, category: str, brush_type: str | None = None) -> PaletteEntry:
        ref = sprite.sprite_ref if isinstance(sprite.sprite_ref, dict) else {}
        item_id = self._int_or_none(sprite.id)
        appearance_id = self._int_or_none(ref.get("appearance_id")) or item_id
        sprite_id = self._int_or_none(ref.get("sprite_id"))
        is_raw = category == "raw"
        tooltip = self._tooltip(sprite.label, item_id, appearance_id, sprite_id, category)
        return PaletteEntry(
            id=f"{category}:{sprite.tileset_id}:{sprite.id}",
            name=sprite.label,
            category=category,
            tileset=sprite.tileset_id,
            brush_type=brush_type or self.BRUSH_TYPES.get(category, "paint"),
            item_id=item_id,
            appearance_id=appearance_id,
            sprite_id=sprite_id,
            icon_ref=sprite.sprite_ref,
            tooltip=tooltip,
            is_brush=not is_raw,
            is_raw_item=is_raw,
            sprite=sprite,
        )

    def growth_rule_for(self, brush: BrushDefinition, family: str | None = None, size: int = 1) -> GrowthRule:
        density = str(brush.parameters.get("thickness", "")) if brush.parameters else ""
        numerator, denominator = self._ratio(density)
        source = brush.source_file or "brush_database"
        expansion_steps = 0
        branch_chance = 0
        if denominator > 1 and numerator > 0:
            expansion_steps = max(1, min(3, int(size) // 2))
            branch_chance = max(5, min(95, int((numerator / denominator) * 100)))
        return GrowthRule(
            id=f"{brush.id}:{family or self._doodad_family_hint(brush)}",
            expansion_steps=expansion_steps,
            branch_chance=branch_chance,
            max_radius=max(1, int(size or 1)),
            source=source,
        )

    def spacing_rule_for(self, brush: BrushDefinition, spacing: int | None = None) -> SpacingRule:
        value = spacing if spacing is not None else brush.parameters.get("spacing") if brush.parameters else None
        return SpacingRule(max(1, self._int_or_none(value) or 1), brush.source_file or "brush_database")

    def create_brush(
        self,
        brush_id: str | None = None,
        sprite: SpriteEntry | None = None,
        entry: PaletteEntry | None = None,
    ) -> BrushData:
        if entry is not None:
            return BrushData(
                tile_id=entry.item_id or entry.appearance_id,
                sprite_ref=entry.icon_ref,
                brush_type=entry.brush_type,
                tileset_id=entry.tileset,
                validation_flags=tuple(entry.diagnostics),
                material_id=entry.material_id,
                brush_definition=entry.brush_definition,
            )
        if sprite is None:
            return BrushData(brush_type=brush_id or "paint")
        tile_id: int | None
        try:
            tile_id = int(sprite.id)
        except ValueError:
            tile_id = None
        return BrushData(
            tile_id=tile_id,
            sprite_ref=sprite.sprite_ref,
            brush_type=brush_id or "paint",
            tileset_id=sprite.tileset_id,
        )

    def _category_from_tileset(self, tileset_id: str) -> str:
        for category in self.brush_categories():
            if tileset_id.startswith(f"{category}:"):
                return category
        return "raw" if "raw" in tileset_id else "terrain"

    @staticmethod
    def _is_material_tileset_id(tileset_id: str) -> bool:
        return tileset_id.startswith(
            (
                "terrain:",
                "doodad:",
                "items:",
                "houses:",
                "creatures:",
                "npc:",
                "waypoints:",
                "zones:",
                "raw:",
            )
        )

    def _sprite_ref_for_appearance(self, appearance_id: int | None) -> Any:
        if appearance_id is None:
            return None
        asset_provider = getattr(getattr(self._services, "engine", None), "asset_provider", None)
        resolver = getattr(asset_provider, "sprite_ref_for_tile_id", None)
        if callable(resolver):
            return resolver(appearance_id)
        return None

    @staticmethod
    def _int_or_none(value: Any) -> int | None:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _tooltip(name: str, item_id: int | None, appearance_id: int | None, sprite_id: int | None, category: str) -> str:
        parts = [name, f"Category: {category}"]
        if item_id is not None:
            parts.append(f"Item: {item_id}")
        if appearance_id is not None:
            parts.append(f"Appearance: {appearance_id}")
        if sprite_id is not None:
            parts.append(f"Sprite: {sprite_id}")
        return "\n".join(parts)

    @staticmethod
    def _rule_tooltip(rule_result: Any) -> str:
        family = rule_result.family
        parts = [
            f"Family: {family.family if family else 'missing'}",
            f"Compatible: {', '.join(rule_result.compatible_families) if rule_result.compatible_families else 'missing'}",
            f"Border group: {rule_result.query.border_group or 'missing'}",
            f"Optional borders: {len(rule_result.optional_borders)}",
            f"Source: {family.source_file if family else 'source_rule_not_found'}",
        ]
        return "\n".join(parts)

    @staticmethod
    def _doodad_family_hint(brush: BrushDefinition) -> str:
        text = f"{brush.name} {brush.source_file}".lower()
        for family in ("forest", "desert", "swamp", "snow", "mountain", "lava", "city", "cave", "ruins"):
            if family in text:
                return family
        return "doodad"

    @staticmethod
    def _ratio(value: str) -> tuple[int, int]:
        if "/" not in value:
            return 1, 1
        left, right = value.split("/", 1)
        try:
            return int(left), max(1, int(right))
        except ValueError:
            return 1, 1


BrushRecord = PaletteEntry
