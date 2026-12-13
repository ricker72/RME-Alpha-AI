from __future__ import annotations

from collections import deque
from dataclasses import replace
import hashlib
from typing import Any, Iterable

from workspace_core.editor.brush_database import BrushDatabase
from workspace_core.editor.border_solver import BorderRequest, BorderSolver
from workspace_core.editor.border_options import BorderOptionsState
from workspace_core.editor.brush_preview_controller import BrushPreviewController
from workspace_core.editor.brush_pattern_engine import BrushPatternEngine
from workspace_core.editor.clipboard_engine import ClipboardEngine
from workspace_core.editor.connected_item_brush_engine import ConnectedItemBrushEngine
from workspace_core.editor.creature_spawn_brush_engine import CreatureSpawnBrushEngine
from workspace_core.editor.command_manager import CommandManager
from workspace_core.editor.copy_buffer import CopyBuffer
from workspace_core.editor.delete_controller import DeleteController
from workspace_core.editor.doodad_brush_engine import DensityRule, DoodadBrushEngine
from workspace_core.editor.dirty_chunk_manager import DirtyChunkManager
from workspace_core.editor.document_lifecycle import DocumentLifecycle
from workspace_core.editor.map_document import MapDocument
from workspace_core.editor.move_controller import MoveController
from workspace_core.editor.neighbor_aware_commit import NeighborAwareBrushCommit
from workspace_core.editor.palette_manager import PaletteManager
from workspace_core.editor.selection_controller import SelectionController, SelectionSnapshot
from workspace_core.editor.session import EditorSession
from workspace_core.editor.structural_brush_engine import (
    StructuralBrushEngine,
    StructuralKind,
    StructuralRequest,
)
from workspace_core.editor.tileset_manager import TilesetManager
from workspace_core.editor.tool_manager import ToolManager
from workspace_core.editor.transform_controller import TransformController
from workspace_core.editor.viewport_controller import ViewportController
from workspace_core.interfaces import BrushData, CoreOperationResult, TileCoord


class EditorController:
    """High-level editor coordinator above WorkspaceServices."""

    def __init__(self, services: Any) -> None:
        self.services = services
        self.session = EditorSession()
        self.brush_database = BrushDatabase(services)
        self.border_solver = BorderSolver(services, rule_engine=self.brush_database._rule_engine)
        self.border_options = BorderOptionsState()
        self.structural_brush_engine = StructuralBrushEngine(
            services,
            rule_engine=self.brush_database._rule_engine,
        )
        self.doodad_brush_engine = DoodadBrushEngine(
            services,
            material_rule_engine=self.brush_database._rule_engine,
        )
        self.connected_item_brush_engine = ConnectedItemBrushEngine(services)
        self.creature_spawn_brush_engine = CreatureSpawnBrushEngine()
        self.neighbor_commit = NeighborAwareBrushCommit(services)
        self.tileset_manager = TilesetManager(services)
        self.palette_manager = PaletteManager(services)
        self.tool_manager = ToolManager()
        self.command_manager = CommandManager(services)
        self.viewport_controller = ViewportController(services)
        self.brush_preview_controller = BrushPreviewController(services)
        self.dirty_chunk_manager = DirtyChunkManager()
        self.selection_controller = SelectionController(services)
        self.copy_buffer = CopyBuffer()
        self.move_controller = MoveController(services)
        self.clipboard_engine = ClipboardEngine(services)
        self.transform_controller = TransformController(services)
        self.delete_controller = DeleteController(services)
        self.document_lifecycle = DocumentLifecycle(services, self.session)

    @property
    def active_document(self) -> MapDocument | None:
        return self.session.current_map

    def refresh_material_catalog(self) -> dict[str, int]:
        """Rebuild brushes/tilesets/engines for the active client version.

        Live profile switch support: the catalog, rule engine and every
        engine capturing it are recreated from the version-aware material
        root. Session, selection, undo history and open documents stay
        untouched (only material definitions are swapped).
        """
        from workspace_core.editor.tileset_manager import TilesetManager

        self.brush_database = BrushDatabase(self.services)
        rule_engine = self.brush_database._rule_engine
        self.border_solver = BorderSolver(self.services, rule_engine=rule_engine)
        self.structural_brush_engine = StructuralBrushEngine(
            self.services,
            rule_engine=rule_engine,
        )
        self.doodad_brush_engine = DoodadBrushEngine(
            self.services,
            material_rule_engine=rule_engine,
        )
        self.tileset_manager = TilesetManager(self.services)
        return {
            "brushes": len(self.brush_database._catalog.brushes),
            "tilesets": len(self.brush_database._catalog.tilesets),
        }

    def open_map(self, path: str) -> CoreOperationResult:
        result = self.services.load_otbm_file(path)
        if result.ok:
            metadata = self.services.map.get_map_metadata()
            document = MapDocument.from_metadata(metadata, self._adapter_map_index_stats())
            self.session.current_project = path
            self.session.set_map(document)
            self.document_lifecycle.on_document_opened()
            self.viewport_controller.state.floor = metadata.current_floor
        return result

    def close_map(self) -> CoreOperationResult:
        result = self.services.close_world()
        if result.ok:
            self.session.set_map(None)
        return result

    def new_map(self, name: str = "Untitled.otbm", width: int = 64, height: int = 64) -> CoreOperationResult:
        """Create an editable in-memory document through the certified adapter."""
        result = self.services.project.new_project(None)
        if not result.ok:
            return result
        metadata = self.services.map.get_map_metadata()
        document = MapDocument.from_metadata(metadata)
        document.display_name = name
        self.session.current_project = None
        self.session.set_map(document)
        self.document_lifecycle.on_document_opened()
        self.viewport_controller.reset_for_document(metadata)
        return CoreOperationResult(True, "New editable map created", document)

    def set_active_tool(self, tool: str) -> None:
        self.tool_manager.set_active_tool(tool)

    def set_active_brush(self, brush: BrushData) -> None:
        self.session.set_brush(brush)

    def set_active_selection(self, coords: tuple[TileCoord, ...]) -> None:
        self.session.set_selection(coords)

    def set_border_automagic(self, enabled: bool) -> bool:
        self.border_options.set_automagic(enabled)
        return self.border_options.automagic

    def borderize(self, coords: Iterable[TileCoord], label: str = "Borderize Selection") -> CoreOperationResult:
        targets = tuple(dict.fromkeys(coords))
        if not targets:
            return CoreOperationResult(False, f"{label} requires materialized tiles")
        operation = self.neighbor_commit.execute(
            label=label,
            seed_coords=targets,
            mutate=lambda: self._dispatch_borders(targets, None, None, count_transaction=False),
            radius=1,
        )
        return self.command_manager.record_external_commit(operation)

    def randomize_grounds(self, coords: Iterable[TileCoord], label: str = "Randomize Selection") -> CoreOperationResult:
        targets = tuple(dict.fromkeys(coords))
        if not targets:
            return CoreOperationResult(False, f"{label} requires materialized tiles")
        checkpoint = self.services.map.capture_edit_snapshot(targets)
        if not checkpoint.ok:
            return checkpoint
        changed: list[TileCoord] = []
        for coord in targets:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            definition = self.brush_database.ground_brush_for_item_id(stack.ground_id)
            # RME's randomizeSelection reuses GroundBrush::draw
            # (editor.cpp:870-892), so zero-chance members are never variants.
            variants = (
                tuple(item_id for item_id, _weight in self._ground_candidates(definition))
                if definition else ()
            )
            if len(variants) < 2:
                continue
            index = ((coord.x * 73856093) ^ (coord.y * 19349663) ^ (coord.z * 83492791)) % len(variants)
            ground_id = int(variants[index])
            if ground_id == stack.ground_id:
                ground_id = int(variants[(index + 1) % len(variants)])
            result = self.services.map.replace_tile_stack(replace(stack, ground_id=ground_id))
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
            changed.append(coord)
        if not changed:
            return CoreOperationResult(False, "No selected ground has multiple RME variants")
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, label)
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Randomized {len(changed)} ground tile(s)", tuple(changed))
        )

    def create_copy_buffer_from_selection(self) -> SelectionSnapshot:
        snapshot = self.selection_controller.create_snapshot()
        self.copy_buffer.store(snapshot)
        return snapshot

    def select_all_current_floor(self, floor: int | None = None):
        z = self.viewport_controller.state.floor if floor is None else int(floor)
        coords = self.services.map.get_floor_tile_coords(z)
        return self.selection_controller.set_selection(coords, z)

    def flood_fill(
        self,
        seed: TileCoord,
        brush: BrushData,
        *,
        max_tiles: int = 100_000,
    ) -> CoreOperationResult:
        if brush.tile_id is None:
            return CoreOperationResult(False, "Fill requires an active material")
        seed_stack = self.services.map.get_tile_stack(seed.x, seed.y, seed.z)
        if seed_stack.ground_id is None:
            return CoreOperationResult(False, "Fill rejects empty space; select a materialized ground")
        min_x, min_y, max_x, max_y = self.services.map.get_map_bounds()
        wanted = seed_stack.ground_id
        queue = deque((seed,))
        visited: set[tuple[int, int]] = set()
        targets: list[TileCoord] = []
        while queue:
            coord = queue.popleft()
            key = (coord.x, coord.y)
            if key in visited or not (min_x <= coord.x < max_x and min_y <= coord.y < max_y):
                continue
            visited.add(key)
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            if stack.ground_id != wanted:
                continue
            targets.append(coord)
            if len(targets) > max_tiles:
                return CoreOperationResult(False, f"Fill exceeds safety limit ({max_tiles} tiles)")
            queue.extend(
                TileCoord(coord.x + dx, coord.y + dy, coord.z)
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1))
            )
        if not targets:
            return CoreOperationResult(False, "Fill found no matching ground")
        result = self.dispatch_paint_brush(tuple(targets), brush, center=seed)
        if result.ok:
            return CoreOperationResult(True, f"Filled {len(targets)} contiguous tile(s)", tuple(targets))
        return result

    def replace_ground(self, seed: TileCoord, brush: BrushData) -> CoreOperationResult:
        if brush.tile_id is None:
            return CoreOperationResult(False, "Replace requires an active material")
        source_id = self.services.map.get_tile_stack(seed.x, seed.y, seed.z).ground_id
        if source_id is None:
            return CoreOperationResult(False, "Replace source has no ground")
        selection = self.selection_controller.get_selection_state().selected_tiles
        if selection:
            candidates = tuple(coord for coord in selection if coord.z == seed.z)
            scope = "selection"
        else:
            min_x, min_y, max_x, max_y = self.viewport_controller.state.visible_bounds
            candidates = tuple(
                TileCoord(x, y, seed.z)
                for y in range(min_y, max_y)
                for x in range(min_x, max_x)
            )
            scope = "visible viewport"
        targets = tuple(
            coord for coord in candidates
            if self.services.map.get_tile_stack(coord.x, coord.y, coord.z).ground_id == source_id
        )
        if not targets:
            return CoreOperationResult(False, f"Replace found no ground {source_id} in {scope}")
        result = self.dispatch_paint_brush(targets, brush, center=seed)
        if result.ok:
            return CoreOperationResult(True, f"Replaced {len(targets)} tile(s) in {scope}", targets)
        return result

    def find_item(self, item_id: int, coords: Iterable[TileCoord] | None = None) -> CoreOperationResult:
        """Find a server item id in grounds and item stacks without mutating the map."""
        wanted = int(item_id)
        targets = tuple(coords) if coords is not None else self.services.map.get_floor_tile_coords(
            self.viewport_controller.state.floor
        )
        found = tuple(
            coord for coord in targets
            if self._stack_contains_item(self.services.map.get_tile_stack(coord.x, coord.y, coord.z), wanted)
        )
        return CoreOperationResult(
            bool(found),
            f"Found item {wanted} on {len(found)} tile(s)" if found else f"Item {wanted} was not found",
            found,
        )

    def find_special_items(
        self,
        category: str,
        coords: Iterable[TileCoord] | None = None,
    ) -> CoreOperationResult:
        """Implement RME's attribute searches from lossless item data and ItemType flags."""
        wanted = str(category).strip().casefold()
        supported = {"everything", "unique", "action", "container", "writeable", "duplicates"}
        if wanted not in supported:
            return CoreOperationResult(False, f"Unsupported certified search category: {category}")
        targets = tuple(coords) if coords is not None else tuple(
            coord
            for z in range(16)
            for coord in self.services.map.get_floor_tile_coords(z)
        )
        item_type_cache: dict[int, dict[str, Any]] = {}

        def matches(value: Any, kind: str) -> bool:
            mapping = self._item_mapping(value)
            if kind == "unique":
                return int(mapping.get("unique_id", 0) or 0) > 0
            if kind == "action":
                return int(mapping.get("action_id", 0) or 0) > 0
            if kind == "container":
                return bool(mapping.get("children"))
            if kind == "writeable":
                item_id = self._item_id(value)
                if item_id is None:
                    return False
                if item_id not in item_type_cache:
                    item_type_cache[item_id] = self.services.asset.get_item_type_info(item_id)
                return bool(item_type_cache[item_id].get("writeable"))
            return any(matches(value, candidate) for candidate in ("unique", "action", "container", "writeable"))

        found: list[TileCoord] = []
        try:
            for coord in targets:
                stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
                if wanted == "duplicates":
                    ids = [item_id for item_id in (self._item_id(value) for value in stack.items) if item_id is not None]
                    if len(ids) != len(set(ids)):
                        found.append(coord)
                elif any(matches(value, wanted) for value in stack.items):
                    found.append(coord)
        except (KeyError, RuntimeError, TypeError, ValueError) as exc:
            return CoreOperationResult(
                False,
                f"Certified {wanted} search could not read ItemType data: {exc}",
                blocker="RME-ITEMTYPE-SEARCH",
            )
        result = tuple(found)
        return CoreOperationResult(
            bool(result),
            f"Found {wanted} items on {len(result)} tile(s)" if result else f"No {wanted} items were found",
            result,
        )

    def replace_item_id(
        self,
        source_id: int,
        target_id: int,
        coords: Iterable[TileCoord] | None = None,
        label: str = "Replace Items",
    ) -> CoreOperationResult:
        source_id, target_id = int(source_id), int(target_id)
        targets = tuple(coords) if coords is not None else self.services.map.get_floor_tile_coords(
            self.viewport_controller.state.floor
        )
        matches = tuple(
            coord for coord in targets
            if self._stack_contains_item(self.services.map.get_tile_stack(coord.x, coord.y, coord.z), source_id)
        )
        if not matches:
            return CoreOperationResult(False, f"Item {source_id} was not found")
        checkpoint = self.services.map.capture_edit_snapshot(matches)
        if not checkpoint.ok:
            return checkpoint
        changed: list[TileCoord] = []
        for coord in matches:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            ground_id = stack.ground_id
            if ground_id == source_id:
                if self.brush_database.ground_brush_for_item_id(target_id) is None:
                    return self._rollback_atomic(
                        checkpoint.payload,
                        CoreOperationResult(False, f"Item {target_id} is not certified as a GroundBrush ground"),
                    )
                ground_id = target_id
            items = tuple(self._replace_item_value(value, source_id, target_id) for value in stack.items)
            result = self.services.map.replace_tile_stack(replace(stack, ground_id=ground_id, items=items))
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
            changed.append(coord)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, label)
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(changed)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Replaced item {source_id} with {target_id} on {len(changed)} tile(s)", tuple(changed))
        )

    def remove_item_id(
        self,
        item_id: int,
        coords: Iterable[TileCoord],
        label: str = "Remove Item on Selection",
    ) -> CoreOperationResult:
        wanted = int(item_id)
        targets = tuple(dict.fromkeys(coords))
        matches = tuple(
            coord for coord in targets
            if any(self._item_id(value) == wanted for value in self.services.map.get_tile_stack(coord.x, coord.y, coord.z).items)
        )
        if not matches:
            return CoreOperationResult(False, f"Item {wanted} was not found in the selection")
        checkpoint = self.services.map.capture_edit_snapshot(matches)
        if not checkpoint.ok:
            return checkpoint
        for coord in matches:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            items = tuple(value for value in stack.items if self._item_id(value) != wanted)
            result = self.services.map.replace_tile_stack(replace(stack, items=items))
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, label)
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(matches)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Removed item {wanted} from {len(matches)} tile(s)", matches)
        )

    def remove_duplicate_items(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        targets = tuple(dict.fromkeys(coords))
        changed: list[TileCoord] = []
        replacements = []
        for coord in targets:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            seen: set[int] = set()
            items = []
            for value in stack.items:
                item_id = self._item_id(value)
                if item_id is not None and item_id in seen:
                    continue
                if item_id is not None:
                    seen.add(item_id)
                items.append(value)
            if len(items) != len(stack.items):
                changed.append(coord)
                replacements.append(replace(stack, items=tuple(items)))
        if not changed:
            return CoreOperationResult(False, "No duplicated stack items were found in the selection")
        checkpoint = self.services.map.capture_edit_snapshot(changed)
        if not checkpoint.ok:
            return checkpoint
        for stack in replacements:
            result = self.services.map.replace_tile_stack(stack)
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Remove Duplicated Items on Selection")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(changed)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Removed duplicate items from {len(changed)} tile(s)", tuple(changed))
        )

    def remove_creatures(self, coords: Iterable[TileCoord]) -> CoreOperationResult:
        targets = tuple(
            coord for coord in dict.fromkeys(coords)
            if self.services.map.get_tile_stack(coord.x, coord.y, coord.z).creature is not None
        )
        if not targets:
            return CoreOperationResult(False, "No creatures were found in the selection")
        checkpoint = self.services.map.capture_edit_snapshot(targets)
        if not checkpoint.ok:
            return checkpoint
        for coord in targets:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            result = self.services.map.replace_tile_stack(replace(stack, creature=None))
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Remove Monsters on Selection")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(targets)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Removed {len(targets)} creature(s)", targets)
        )

    def update_monster_spawn_time(
        self,
        coords: Iterable[TileCoord],
        spawn_time: int,
    ) -> CoreOperationResult:
        value = int(spawn_time)
        if value < 1 or value > CreatureSpawnBrushEngine.MAX_SPAWN_TIME:
            return CoreOperationResult(False, "Monster spawntime must be between 1 and 3600 seconds")
        targets = tuple(
            coord for coord in dict.fromkeys(coords)
            if self._creature_kind(self.services.map.get_tile_stack(coord.x, coord.y, coord.z).creature) == "monster"
        )
        if not targets:
            return CoreOperationResult(False, "No monsters were found in the selection")
        checkpoint = self.services.map.capture_edit_snapshot(targets)
        if not checkpoint.ok:
            return checkpoint
        for coord in targets:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            creature = dict(stack.creature)
            creature["spawntime"] = value
            result = self.services.map.replace_tile_stack(replace(stack, creature=creature))
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Update Monster Spawntime on Selection")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(targets)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Updated {len(targets)} monster spawntime value(s)", targets)
        )

    def clean_invalid_items(self) -> CoreOperationResult:
        """Map Cleanup parity (RME OnMapCleanup/Map::cleanInvalidTiles).

        Drops stack items whose id does not exist in the active
        appearances pack (RME g_items.isValidID parity). Ground, houses,
        spawns, creatures and zones are untouched. Fail-closed without a
        configured pack: validity cannot be proven, so nothing is removed.
        """
        from workspace_core.hybrid_assets import shared_appearance_check

        has_id = shared_appearance_check()
        if has_id is None:
            return CoreOperationResult(False, "Map Cleanup needs the active client pack")
        coords = tuple(
            coord
            for z in range(16)
            for coord in self.services.map.get_floor_tile_coords(z)
        )
        changed: list[TileCoord] = []
        replacements = []
        removed = 0
        for coord in coords:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            try:
                kept = tuple(
                    value for value in stack.items
                    if (self._item_id(value) is not None and bool(has_id(int(self._item_id(value)))))
                )
            except Exception:
                continue
            if len(kept) != len(tuple(stack.items)):
                removed += len(tuple(stack.items)) - len(kept)
                changed.append(coord)
                replacements.append(replace(stack, items=kept))
        if not changed:
            return CoreOperationResult(False, "No invalid items found on this map")
        checkpoint = self.services.map.capture_edit_snapshot(changed)
        if not checkpoint.ok:
            return checkpoint
        for stack in replacements:
            result = self.services.map.replace_tile_stack(stack)
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Clean Map")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(changed)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Removed {removed} invalid item(s) from {len(changed)} tile(s)", tuple(changed))
        )

    @staticmethod
    def _item_is_complex(value: Any) -> bool:
        """RME Item::isComplex parity: any attribute payload attached."""
        if isinstance(value, int):
            return False
        if isinstance(value, dict):
            payload = value.get("attributes", value)
            if not isinstance(payload, dict):
                return False
            return any(
                payload.get(key) not in (None, "", 0, [], {})
                for key in (
                    "action_id", "unique_id", "aid", "uid", "text",
                    "description", "children", "teleport_destination",
                    "depot_id", "house_door_id",
                )
            )
        return any(
            getattr(value, key, None) not in (None, "", 0, [], {})
            for key in (
                "action_id", "unique_id", "text", "description",
                "children", "teleport_destination", "depot_id", "house_door_id",
            )
        )

    def remove_corpses_on_map(self) -> CoreOperationResult:
        """Remove all corpses parity (RME OnMapRemoveCorpses).

        Matches materials-tileset "Corpses" membership (not a flag) and
        skips complex items (action/unique/text/...) exactly like
        upstream. Whole map, ground included when it is a plain corpse.
        """
        corpse_ids = self.brush_database.corpse_item_ids()
        if not corpse_ids:
            return CoreOperationResult(False, "No Corpses tileset in the material catalog")
        coords = tuple(
            coord
            for z in range(16)
            for coord in self.services.map.get_floor_tile_coords(z)
        )
        changed: list[TileCoord] = []
        replacements = []
        removed = 0
        for coord in coords:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            ground_id = getattr(stack, "ground_id", None)
            try:
                ground_hit = (
                    ground_id is not None and int(ground_id) in corpse_ids
                )
            except (TypeError, ValueError):
                ground_hit = False
            items = tuple(stack.items)
            kept = tuple(
                value for value in items
                if self._item_id(value) not in corpse_ids or self._item_is_complex(value)
            )
            dropped = len(items) - len(kept)
            if ground_hit or dropped:
                removed += dropped + (1 if ground_hit else 0)
                changed.append(coord)
                replacements.append(replace(
                    stack,
                    ground_id=None if ground_hit else ground_id,
                    items=kept,
                ))
        if not changed:
            return CoreOperationResult(False, "No plain corpses found on this map")
        checkpoint = self.services.map.capture_edit_snapshot(changed)
        if not checkpoint.ok:
            return checkpoint
        for stack in replacements:
            result = self.services.map.replace_tile_stack(stack)
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Remove Corpses")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(changed)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Removed {removed} corpse(s) from {len(changed)} tile(s)", tuple(changed))
        )

    def remove_unreachable_tiles(self) -> CoreOperationResult:
        """Remove unreachable tiles parity (RME OnMapRemoveUnreachable).

        No flood fill upstream either: a tile is kept when ANY walkable
        tile exists in the local box (x±10, y±8, z<8 → floors 0..9 else
        z±2 clamped to 7..15). Otherwise the whole tile is erased.
        Blocking here is the workspace walkable flag (RME TILESTATE_BLOCKING
        parity); absent tiles count as not reachable.
        """
        coords = tuple(
            coord
            for z in range(16)
            for coord in self.services.map.get_floor_tile_coords(z)
        )
        if not coords:
            return CoreOperationResult(False, "The map has no materialized tiles")
        walkable = {}
        for coord in coords:
            try:
                stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            except Exception:
                continue
            walkable[(coord.x, coord.y, coord.z)] = bool(getattr(stack, "walkable", True))
        doomed: list[TileCoord] = []
        for coord in coords:
            z = int(coord.z)
            if z < 8:
                z0, z1 = 0, 9
            else:
                z0, z1 = max(z - 2, 7), min(z + 2, 15)
            found = False
            for zz in range(z0, z1 + 1):
                for yy in range(max(0, int(coord.y) - 8), int(coord.y) + 9):
                    for xx in range(max(0, int(coord.x) - 10), int(coord.x) + 11):
                        if walkable.get((xx, yy, zz), False):
                            found = True
                            break
                    if found:
                        break
                if found:
                    break
            if not found:
                doomed.append(coord)
        if not doomed:
            return CoreOperationResult(False, "No unreachable tiles found on this map")
        checkpoint = self.services.map.capture_edit_snapshot(doomed)
        if not checkpoint.ok:
            return checkpoint
        erased = self.services.map.erase_tiles(doomed)
        if not erased.ok:
            return self._rollback_atomic(checkpoint.payload, erased)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Remove Unreachable Tiles")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(doomed)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Removed {len(doomed)} unreachable tile(s)", tuple(doomed))
        )

    def clear_invalid_houses(self) -> CoreOperationResult:
        """Clear invalid houses parity (RME clearInvalidHouseTiles).

        A house is invalid when its town_id names no town: the record is
        deleted and orphan tile house_ids are unassigned. Tiles and items
        are never removed.
        """
        try:
            towns = self.services.metadata.list_records("towns")
            houses = self.services.metadata.list_records("houses")
        except Exception as exc:
            return CoreOperationResult(False, f"Cannot read town/house records: {exc}")
        town_ids = set()
        for town in towns:
            try:
                town_ids.add(int(town.get("town_id", town.get("id", 0)) or 0))
            except (TypeError, ValueError):
                continue
        town_ids.discard(0)
        invalid = [
            house for house in houses
            if int(house.get("town_id", 0) or 0) not in town_ids
        ]
        try:
            live_house_ids = {
                int(house.get("house_id", house.get("id", 0)) or 0)
                for house in houses
                if house not in invalid
            }
        except (TypeError, ValueError):
            return CoreOperationResult(False, "House records carry invalid ids")
        live_house_ids.discard(0)
        coords = tuple(
            coord
            for z in range(16)
            for coord in self.services.map.get_floor_tile_coords(z)
        )
        orphan: list[TileCoord] = []
        replacements = []
        for coord in coords:
            try:
                stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            except Exception:
                continue
            try:
                house_id = int(getattr(stack, "house_id", None) or 0)
            except (TypeError, ValueError):
                continue
            if house_id and house_id not in live_house_ids:
                orphan.append(coord)
                replacements.append(replace(stack, house_id=None))
        if not invalid and not orphan:
            return CoreOperationResult(False, "No invalid houses found on this map")
        checkpoint = self.services.map.capture_edit_snapshot(orphan)
        if not checkpoint.ok:
            return checkpoint
        for house in invalid:
            try:
                record_id = int(house.get("id", 0) or 0)
            except (TypeError, ValueError):
                record_id = 0
            if record_id <= 0:
                return self._rollback_atomic(
                    checkpoint.payload,
                    CoreOperationResult(False, "House record without deletable id"),
                )
            dropped = self.services.metadata.delete_record("houses", record_id)
            if not dropped.ok:
                return self._rollback_atomic(checkpoint.payload, dropped)
        for stack in replacements:
            result = self.services.map.replace_tile_stack(stack)
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Clear Invalid Houses")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(orphan)
        return self.command_manager.record_external_commit(
            CoreOperationResult(
                True,
                f"Cleared {len(invalid)} invalid house(s), unassigned {len(orphan)} tile(s)",
                tuple(orphan),
            )
        )

    def clear_modified_state(self) -> CoreOperationResult:
        """Clear modified-tile marks (RME clearModifiedTileState parity)."""
        return self.services.map.clear_modified_state()

    #: UI guard for monster searches (RME caps at its REPLACE_SIZE
    #: setting; no such setting exists here, so oversized result sets stop
    #: at this documented bound instead of freezing the selection view).
    MAX_FIND_MONSTER_RESULTS = 2000

    def find_monsters_by_name(self, name: str) -> CoreOperationResult:
        """Find placed monsters by type name (RME OnSearchForMonster).

        Case-insensitive match over tile creatures of kind monster, whole
        map. Returns matching coords (capped) for selection + jump.
        """
        wanted = str(name or "").strip().casefold()
        if not wanted:
            return CoreOperationResult(False, "Type a monster name first")
        matches: list[TileCoord] = []
        capped = False
        for z in range(16):
            for coord in self.services.map.get_floor_tile_coords(z):
                try:
                    stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
                except Exception:
                    continue
                creature = getattr(stack, "creature", None)
                if not isinstance(creature, dict):
                    continue
                if str(creature.get("kind", "monster")).casefold() != "monster":
                    continue
                if str(creature.get("name", "")).strip().casefold() != wanted:
                    continue
                if len(matches) >= self.MAX_FIND_MONSTER_RESULTS:
                    capped = True
                    break
                matches.append(coord)
            if capped:
                break
        if not matches:
            return CoreOperationResult(False, f"No '{name.strip()}' found on this map")
        message = f"Found {len(matches)} '{name.strip()}' placement(s)"
        if capped:
            message += f" (limit of {self.MAX_FIND_MONSTER_RESULTS} reached)"
        return CoreOperationResult(True, message, tuple(matches))

    def remove_empty_spawns(self, kind: str) -> CoreOperationResult:
        wanted = "npc" if kind == "npc" else "monster"
        coords = tuple(
            coord
            for z in range(16)
            for coord in self.services.map.get_floor_tile_coords(z)
        )
        stacks = {
            (coord.x, coord.y, coord.z): self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            for coord in coords
        }
        creature_coords = {
            creature_kind: {
                key for key, stack in stacks.items()
                if self._creature_kind(stack.creature) == creature_kind
            }
            for creature_kind in ("monster", "npc")
        }
        empty: list[TileCoord] = []
        for coord in coords:
            spawn = stacks[(coord.x, coord.y, coord.z)].spawn
            if not isinstance(spawn, dict) or str(spawn.get("kind", "monster")) != wanted:
                continue
            radius = max(1, int(spawn.get("radius", 1) or 1))
            occupied = any(
                (coord.x + dx, coord.y + dy, coord.z) in creature_coords[wanted]
                for dy in range(-radius, radius + 1)
                for dx in range(-radius, radius + 1)
            )
            if not occupied:
                empty.append(coord)
        if not empty:
            return CoreOperationResult(False, f"No empty {wanted} spawns were found")
        checkpoint = self.services.map.capture_edit_snapshot(empty)
        if not checkpoint.ok:
            return checkpoint
        for coord in empty:
            stack = stacks[(coord.x, coord.y, coord.z)]
            result = self.services.map.replace_tile_stack(replace(stack, spawn=None))
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, f"Remove Empty {wanted.title()} Spawns")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.dirty_chunk_manager.mark_coords(empty)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Removed {len(empty)} empty {wanted} spawn(s)", tuple(empty))
        )

    @staticmethod
    def _creature_kind(creature: Any) -> str:
        if not isinstance(creature, dict):
            return ""
        return "npc" if str(creature.get("kind", "monster")).casefold() == "npc" else "monster"

    @classmethod
    def _stack_contains_item(cls, stack: Any, item_id: int) -> bool:
        return stack.ground_id == item_id or any(cls._item_id(value) == item_id for value in stack.items)

    @staticmethod
    def _item_id(value: Any) -> int | None:
        if isinstance(value, int):
            return value
        if isinstance(value, dict):
            candidate = value.get("id", value.get("item_id"))
        else:
            candidate = getattr(value, "id", getattr(value, "item_id", None))
        try:
            return int(candidate) if candidate is not None else None
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _item_mapping(value: Any) -> dict[str, Any]:
        if isinstance(value, dict):
            return value
        attributes = getattr(value, "attributes", {})
        attributes = attributes() if callable(attributes) else attributes
        result = dict(attributes or {})
        for key in ("action_id", "unique_id", "text", "description"):
            direct = getattr(value, key, None)
            if direct not in (None, "", 0):
                result[key] = direct
        children = getattr(value, "children", ()) or ()
        if children:
            result["children"] = children
        return result

    @classmethod
    def _replace_item_value(cls, value: Any, source_id: int, target_id: int) -> Any:
        if cls._item_id(value) != source_id:
            return value
        if isinstance(value, int):
            return target_id
        if isinstance(value, dict):
            updated = dict(value)
            key = "id" if "id" in updated else "item_id"
            updated[key] = target_id
            return updated
        try:
            field = "id" if hasattr(value, "id") else "item_id"
            return replace(value, **{field: target_id})
        except (TypeError, ValueError):
            return value

    def cut_selection(self) -> CoreOperationResult:
        coords = self.selection_controller.get_selection_state().selected_tiles
        if not coords:
            return CoreOperationResult(False, "Cut requires a selection")
        checkpoint = self.services.map.capture_edit_snapshot(coords)
        if not checkpoint.ok:
            return checkpoint
        copied = self.clipboard_engine.copy()
        if not copied.ok:
            return copied
        result = self.services.delete_selection(coords, "clear_tile_stack")
        if not result.ok:
            return self._rollback_atomic(checkpoint.payload, result)
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, "Cut selection")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        self.selection_controller.clear_selection()
        self.dirty_chunk_manager.mark_coords(coords)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Cut {len(coords)} tile(s)", coords)
        )

    def set_active_floor(self, floor: int) -> int:
        value = self.viewport_controller.set_floor(floor)
        if self.session.current_map is not None:
            self.session.current_map.metadata = self.services.map.get_map_metadata()
        return value

    def dispatch_paint(self, coord: TileCoord) -> CoreOperationResult:
        result = self.command_manager.paint_tile(coord, self.session.brush_state)
        if result.ok and self.session.current_map is not None:
            self.session.current_map.mark_dirty_chunk(coord.x // 16, coord.y // 16, coord.z)
            self.dirty_chunk_manager.mark_coords((coord,))
        return result

    def dispatch_paint_brush(
        self,
        coords: Iterable[TileCoord],
        brush: BrushData,
        center: TileCoord | None = None,
    ) -> CoreOperationResult:
        """Transactional boundary used by the viewport for a complete gesture."""
        targets = tuple(coords)
        if not targets:
            return CoreOperationResult(False, "Brush command has no target coordinates")
        center = center or targets[len(targets) // 2]
        definition = brush.brush_definition
        tool_type = str(brush.brush_type or "paint")
        semantic_type = str(getattr(definition, "brush_type", brush.brush_type))
        structural_kind = (
            self.brush_database._rule_engine.structural_kind_for(definition)
            if definition is not None
            else None
        )

        if tool_type in {
            "pz", "no-pvp", "logout", "pvp", "house", "house-exit",
            "waypoint", "zone", "monster", "npc", "spawn-monster", "spawn-npc",
        }:
            result = self._dispatch_semantic_tool(targets, brush, center)
        elif tool_type in {
            "door-normal", "door-locked", "door-magic", "door-quest",
            "door-hatch", "window-normal",
        }:
            result = self._dispatch_door_tool(targets, brush)
        elif tool_type == "optional-border":
            result = self._dispatch_borders(targets, brush, definition)
        elif structural_kind == "wall":
            result = self._dispatch_structural(center, brush, definition, structural_kind)
        elif semantic_type == "doodad":
            result = self._dispatch_doodad(center, brush, definition)
        elif brush.brush_type == "border":
            result = self._dispatch_borders(targets, brush, definition)
        elif semantic_type == "ground":
            result = self._dispatch_ground(targets, brush, definition)
        elif semantic_type in {"table", "carpet"} and definition is not None:
            operation = self.neighbor_commit.execute(
                label=f"{semantic_type.title()} + neighbor orientation",
                seed_coords=targets,
                mutate=lambda: self.services.map.paint_brush(targets, brush),
                postprocess=lambda affected: self.connected_item_brush_engine.postprocess(
                    definition, affected
                ),
                radius=1,
            )
            result = self.command_manager.record_external_commit(operation)
        elif semantic_type in {"wall", "mountain", "doodad"}:
            result = CoreOperationResult(False, f"RME BrushDefinition required for {semantic_type} brush")
        else:
            operation = self.neighbor_commit.execute(
                label=f"{semantic_type.replace('_', ' ').title()} brush",
                seed_coords=targets,
                mutate=lambda: self.services.map.paint_brush(targets, brush),
                radius=0,
            )
            result = self.command_manager.record_external_commit(operation)
        if result.ok:
            self.session.set_brush(brush)
            dirty_coords = self._result_affected_coords(result, targets)
            if self.session.current_map is not None:
                for coord in dirty_coords:
                    self.session.current_map.mark_dirty_chunk(coord.x // 16, coord.y // 16, coord.z)
            self.dirty_chunk_manager.mark_coords(dirty_coords)
        return result

    def dispatch_paint_stroke(
        self,
        centers: Iterable[TileCoord],
        brush: BrushData,
    ) -> CoreOperationResult:
        """Commit one drag gesture while retaining every center-sensitive brush call."""
        ordered_centers = tuple(dict.fromkeys(centers))
        if not ordered_centers:
            return CoreOperationResult(False, "Brush stroke has no center coordinates")
        definition = brush.brush_definition
        semantic_type = str(getattr(definition, "brush_type", brush.brush_type or "paint")).lower()
        structural_kind = (
            self.brush_database._rule_engine.structural_kind_for(definition)
            if definition is not None
            else None
        )
        pattern = BrushPatternEngine()

        if structural_kind == "mountain" and semantic_type == "ground":
            # Canary/RME models mountain terrain as GroundBrush plus its
            # inner/outer/optional BorderBrush rules, not as wall members.
            targets = tuple(dict.fromkeys(
                coord
                for center in ordered_centers
                for coord in pattern.footprint(
                    center, brush.size, brush.placement_mode
                ).ordered_coords
            ))
            return self.dispatch_paint_brush(
                targets, brush, center=ordered_centers[-1]
            )

        if structural_kind == "wall":
            base = tuple(dict.fromkeys(
                coord
                for center in ordered_centers
                for coord in pattern.footprint(center, brush.size, brush.placement_mode).ordered_coords
            ))
            snapshot_coords = NeighborAwareBrushCommit.expand(base, 2)

            def mutate_structural() -> CoreOperationResult:
                affected: list[TileCoord] = []
                for center in ordered_centers:
                    request = StructuralRequest(
                        definition,
                        center,
                        structural_kind=StructuralKind(structural_kind),
                        floor=center.z,
                        size=brush.size,
                        shape=brush.placement_mode,
                    )
                    proposal = self.structural_brush_engine.create_preview(request)
                    if not proposal.valid:
                        return CoreOperationResult(
                            False,
                            "; ".join(proposal.diagnostics) or f"RME {structural_kind} stroke invalid",
                            proposal,
                            "RME-STRUCTURAL-STROKE",
                        )
                    committed = self._commit_structural_proposal(proposal, structural_kind)
                    if not committed.ok:
                        return committed
                    affected.extend(proposal.affected_coords)
                return CoreOperationResult(
                    True,
                    f"RME {structural_kind} centers applied",
                    {"affected_coords": tuple(dict.fromkeys(affected))},
                )

            operation = self.neighbor_commit.execute(
                label=f"{structural_kind.title()} atomic stroke",
                seed_coords=snapshot_coords,
                mutate=mutate_structural,
                radius=0,
            )
        elif semantic_type == "doodad":
            if definition is None:
                return CoreOperationResult(False, "RME BrushDefinition required for doodad stroke")
            density = None
            variation = str(brush.variation or "")
            if variation.startswith("thickness:"):
                density = DensityRule(max(1, min(100, int(variation.split(":", 1)[1]))), 100)
            proposals = tuple(
                self.doodad_brush_engine.preview(
                    definition,
                    center,
                    size=brush.size,
                    shape=brush.placement_mode,
                    density=density,
                )
                for center in ordered_centers
            )
            invalid = next((proposal for proposal in proposals if not proposal.valid), None)
            if invalid is not None:
                return CoreOperationResult(
                    False,
                    "; ".join(invalid.diagnostics) or "RME doodad stroke invalid",
                    invalid,
                    "RME-DOODAD-STROKE",
                )
            affected = tuple(dict.fromkeys(
                coord for proposal in proposals for coord in proposal.affected_coords
            ))

            def mutate_doodads() -> CoreOperationResult:
                for proposal in proposals:
                    committed = self._commit_doodad_proposal(proposal)
                    if not committed.ok:
                        return committed
                return CoreOperationResult(
                    True,
                    "RME doodad centers applied",
                    {"affected_coords": affected},
                )

            operation = self.neighbor_commit.execute(
                label="Doodad atomic stroke",
                seed_coords=affected,
                mutate=mutate_doodads,
                radius=0,
            )
        else:
            targets = tuple(dict.fromkeys(
                coord
                for center in ordered_centers
                for coord in pattern.footprint(center, brush.size, brush.placement_mode).ordered_coords
            ))
            return self.dispatch_paint_brush(targets, brush, center=ordered_centers[-1])

        result = self.command_manager.record_external_commit(operation)
        if result.ok:
            self.session.set_brush(brush)
            dirty_coords = self._result_affected_coords(result, ordered_centers)
            if self.session.current_map is not None:
                for coord in dirty_coords:
                    self.session.current_map.mark_dirty_chunk(coord.x // 16, coord.y // 16, coord.z)
            self.dirty_chunk_manager.mark_coords(dirty_coords)
        return result

    def _dispatch_door_tool(
        self,
        targets: tuple[TileCoord, ...],
        brush: BrushData,
    ) -> CoreOperationResult:
        door_type = {
            "door-normal": "normal", "door-locked": "locked",
            "door-magic": "magic", "door-quest": "quest",
            "door-hatch": "hatch_window", "window-normal": "window",
        }[str(brush.brush_type)]
        checkpoint = self.services.map.capture_edit_snapshot(targets)
        if not checkpoint.ok:
            return checkpoint
        changed: list[TileCoord] = []
        for coord in targets:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            items = list(stack.items)
            replaced = False
            for index, value in enumerate(items):
                item_id = self._stack_item_id(value)
                replacement_id = self.brush_database.resolve_door_item(item_id, door_type)
                if replacement_id is None:
                    continue
                if isinstance(value, dict):
                    transformed = dict(value)
                    if "item_id" in transformed and "id" not in transformed:
                        transformed["item_id"] = replacement_id
                    else:
                        transformed["id"] = replacement_id
                    items[index] = transformed
                else:
                    items[index] = replacement_id
                replaced = True
                break
            if not replaced:
                continue
            result = self.services.map.replace_tile_stack(replace(stack, items=tuple(items)))
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
            changed.append(coord)
        if not changed:
            return self._rollback_atomic(
                checkpoint.payload,
                CoreOperationResult(False, f"No compatible {door_type} member exists for the wall alignment"),
            )
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, f"RME {door_type} door tool")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"RME {door_type} transformed {len(changed)} wall tile(s)", tuple(changed))
        )

    @staticmethod
    def _stack_item_id(value: Any) -> int:
        if isinstance(value, dict):
            return int(value.get("id", value.get("item_id", value.get("itemid", 0))) or 0)
        return int(getattr(value, "id", getattr(value, "item_id", value)) or 0)

    #: Tools that paint map flags. Upstream FlagBrush::canDraw/draw
    #: (brush.cpp) require a ground tile; painting flags on empty tiles
    #: produces states RME itself can never create.
    GROUND_REQUIRED_TOOLS = frozenset({"pz", "no-pvp", "logout", "pvp"})

    def _dispatch_semantic_tool(
        self,
        targets: tuple[TileCoord, ...],
        brush: BrushData,
        center: TileCoord,
    ) -> CoreOperationResult:
        """Apply RME tools that mutate tile metadata rather than item stacks."""
        tool = str(brush.brush_type)
        context = str(brush.variation or "")
        entity_tool = tool in {"monster", "npc", "spawn-monster", "spawn-npc"}
        mutation_targets = (center,) if entity_tool else targets
        checkpoint = self.services.map.capture_edit_snapshot(mutation_targets)
        if not checkpoint.ok:
            return checkpoint
        changed: list[TileCoord] = []
        try:
            for coord in mutation_targets:
                stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
                if tool in {"pz", "no-pvp", "logout", "pvp"}:
                    if stack.ground_id is None:
                        return self._rollback_atomic(
                            checkpoint.payload,
                            CoreOperationResult(False, f"RME {tool} tool requires a ground tile"),
                        )
                    flag = {"pz": 0x0001, "no-pvp": 0x0004, "logout": 0x0008, "pvp": 0x0010}[tool]
                    updated = replace(
                        stack,
                        flags=int(stack.flags) | flag,
                        protection_zone=stack.protection_zone or tool == "pz",
                    )
                elif tool == "zone":
                    name = context.removeprefix("zone:").strip()
                    if not name:
                        return self._rollback_atomic(checkpoint.payload, CoreOperationResult(False, "Select a zone first"))
                    updated = replace(stack, zone=name)
                elif tool == "house":
                    house_id = int(context.removeprefix("house:") or 0)
                    if house_id <= 0:
                        return self._rollback_atomic(checkpoint.payload, CoreOperationResult(False, "Select a house first"))
                    updated = replace(stack, house_id=house_id)
                elif tool == "house-exit":
                    result = self._set_house_exit(context, center)
                    if not result.ok:
                        return self._rollback_atomic(checkpoint.payload, result)
                    changed.append(center)
                    break
                elif tool == "waypoint":
                    name = context.removeprefix("waypoint:").strip()
                    waypoint = next((value for value in self.services.get_all_waypoints() if value.get("name") == name), None)
                    if waypoint is None:
                        return self._rollback_atomic(checkpoint.payload, CoreOperationResult(False, "Select a waypoint first"))
                    result = self.services.update_waypoint(int(waypoint["id"]), x=center.x, y=center.y, z=center.z)
                    if not result.ok:
                        return self._rollback_atomic(checkpoint.payload, result)
                    changed.append(center)
                    break
                else:
                    entity_result = self.creature_spawn_brush_engine.apply(stack, tool, context, coord)
                    if not entity_result.ok:
                        return self._rollback_atomic(checkpoint.payload, entity_result)
                    updated = entity_result.payload
                result = self.services.map.replace_tile_stack(updated)
                if not result.ok:
                    return self._rollback_atomic(checkpoint.payload, result)
                changed.append(coord)
        except (TypeError, ValueError) as exc:
            return self._rollback_atomic(checkpoint.payload, CoreOperationResult(False, str(exc)))
        commit = self.services.map.commit_edit_transaction(checkpoint.payload, f"RME {tool} tool")
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"RME {tool} applied to {len(changed)} tile(s)", tuple(changed))
        )

    def _set_house_exit(self, context: str, coord: TileCoord) -> CoreOperationResult:
        house_id = int(context.removeprefix("house:") or 0)
        record = next(
            (value for value in self.services.metadata.list_records("houses")
             if int(value.get("house_id", value.get("id", 0)) or 0) == house_id),
            None,
        )
        if record is None:
            return CoreOperationResult(False, "Select a house first")
        updated = dict(record)
        updated.update({"exit_x": coord.x, "exit_y": coord.y, "exit_z": coord.z})
        return self.services.metadata.upsert_record("houses", updated)

    def dispatch_erase_brush(
        self,
        coords: Iterable[TileCoord],
        brush: BrushData,
    ) -> CoreOperationResult:
        """RME-style ``Brush::undraw`` over the active semantic family.

        The eraser must not discard the complete tile stack. GroundBrush,
        WallBrush, DoodadBrush and RAWBrush each remove only objects owned by
        the active brush and preserve houses, spawns, creatures and attributes.
        """
        targets = tuple(dict.fromkeys(coords))
        if not targets:
            return CoreOperationResult(False, "Erase command has no target coordinates")
        definition = brush.brush_definition
        tool_type = str(brush.brush_type or "raw")
        semantic_tools = {
            "pz", "no-pvp", "logout", "pvp", "house", "house-exit",
            "waypoint", "zone", "monster", "npc", "spawn-monster", "spawn-npc",
            "door-normal", "door-locked", "door-magic", "door-quest",
            "door-hatch", "window-normal", "optional-border",
        }
        semantic_type = (
            tool_type if tool_type in semantic_tools
            else str(getattr(definition, "brush_type", tool_type) or "raw")
        )
        owned_ids = self._owned_item_ids(brush)
        checkpoint = self.services.map.capture_edit_snapshot(targets)
        if not checkpoint.ok:
            return checkpoint

        changed: list[TileCoord] = []
        for coord in targets:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            if semantic_type in {"pz", "no-pvp", "logout", "pvp"}:
                flag = {"pz": 0x0001, "no-pvp": 0x0004, "logout": 0x0008, "pvp": 0x0010}[semantic_type]
                updated = replace(
                    stack,
                    flags=int(stack.flags) & ~flag,
                    protection_zone=False if semantic_type == "pz" else stack.protection_zone,
                )
            elif semantic_type in {
                "door-normal", "door-locked", "door-magic",
                "door-quest", "door-hatch", "window-normal",
            }:
                updated = self._undraw_door_stack(stack)
            elif semantic_type in {"monster", "npc"}:
                updated = self._undraw_creature(stack, semantic_type)
            elif semantic_type in {"spawn-monster", "spawn-npc"}:
                updated = self._undraw_spawn(stack, semantic_type)
            elif semantic_type == "zone":
                updated = stack if stack.zone is None else replace(stack, zone=None)
            elif semantic_type == "house":
                updated = stack if stack.house_id is None else replace(stack, house_id=None)
            else:
                updated = self._undraw_stack(stack, semantic_type, owned_ids)
            if updated == stack:
                continue
            result = self.services.map.replace_tile_stack(updated)
            if not result.ok:
                return self._rollback_atomic(checkpoint.payload, result)
            changed.append(coord)

        if not changed:
            return CoreOperationResult(False, "Active brush does not own anything on the selected tile(s)")
        if self._erase_needs_border_refresh(semantic_type, definition):
            border_targets = self._ground_transaction_coords(changed)
            border_result = self._dispatch_borders(
                border_targets, brush, definition, count_transaction=False
            )
            if not border_result.ok:
                return self._rollback_atomic(checkpoint.payload, border_result)
            changed.extend(
                coord for coord in self._result_affected_coords(border_result, ())
                if coord not in changed
            )
        commit = self.services.map.commit_edit_transaction(
            checkpoint.payload,
            f"Erase {semantic_type} brush",
        )
        if not commit.ok:
            return self._rollback_atomic(checkpoint.payload, commit)
        dirty = tuple(changed)
        self.dirty_chunk_manager.mark_coords(dirty)
        if self.session.current_map is not None:
            for coord in dirty:
                self.session.current_map.mark_dirty_chunk(coord.x // 16, coord.y // 16, coord.z)
        return self.command_manager.record_external_commit(
            CoreOperationResult(True, f"Erased {semantic_type} brush from {len(dirty)} tile(s)", dirty)
        )

    def _erase_needs_border_refresh(self, semantic_type: str, definition) -> bool:
        """Whether an erase must refresh neighbor borders like paint does.

        Upstream, removing wall/ground/border segments re-runs the automagic
        border pass around the hole; without it, erased walls leave stale
        border sprites behind. Entity-only erases (creatures, spawns, flags,
        houses, zones) own no borders and skip the pass.
        """
        if not self.border_options.automagic:
            return False
        family = str(getattr(definition, "brush_type", "") or "").casefold()
        if family in {"wall", "wall decoration", "ground", "border"}:
            return True
        return str(semantic_type or "").casefold() in {
            "wall", "wall decoration", "ground", "border", "optional-border",
        }

    def _undraw_door_stack(self, stack):
        items = list(stack.items)
        for index, value in enumerate(items):
            item_id = self._stack_item_id(value)
            replacement_id = self.brush_database.resolve_plain_wall(item_id)
            if replacement_id is None or replacement_id == item_id:
                continue
            if isinstance(value, dict):
                transformed = dict(value)
                key = "item_id" if "item_id" in transformed and "id" not in transformed else "id"
                transformed[key] = replacement_id
                items[index] = transformed
            else:
                items[index] = replacement_id
            return replace(stack, items=tuple(items))
        return stack

    @staticmethod
    def _entity_kind(value: Any, default: str = "monster") -> str:
        kind = value.get("kind", default) if isinstance(value, dict) else default
        return "npc" if str(kind).casefold() == "npc" else "monster"

    @classmethod
    def _undraw_creature(cls, stack, semantic_type: str):
        """Mirror MonsterBrush/NpcBrush undraw: remove the owned creature only.

        Upstream each creature brush erases its own kind; a monster eraser
        never deletes an NPC (same ownership rule as the paint path's
        RME-MULTI-MONSTER-MODEL guard).
        """
        wanted = "npc" if semantic_type == "npc" else "monster"
        creature = stack.creature
        if creature is None or cls._entity_kind(creature) != wanted:
            return stack
        return replace(stack, creature=None)

    @classmethod
    def _undraw_spawn(cls, stack, semantic_type: str):
        """Mirror SpawnMonsterBrush/SpawnNpcBrush undraw: remove owned spawn."""
        wanted = "npc" if semantic_type == "spawn-npc" else "monster"
        spawn = stack.spawn
        if spawn is None or cls._entity_kind(spawn) != wanted:
            return stack
        return replace(stack, spawn=None)

    @staticmethod
    def _owned_item_ids(brush: BrushData) -> frozenset[int]:
        definition = brush.brush_definition
        values: list[int] = []
        if definition is not None:
            for field in ("item_ids", "ground_ids", "border_ids", "wall_ids", "doodad_ids"):
                values.extend(int(value) for value in (getattr(definition, field, ()) or ()))
        if brush.tile_id is not None:
            values.append(int(brush.tile_id))
        return frozenset(values)

    @staticmethod
    def _undraw_stack(stack, semantic_type: str, owned_ids: frozenset[int]):
        def item_id(value) -> int | None:
            raw = value.get("id") if isinstance(value, dict) else getattr(value, "id", value)
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None

        ground_id = stack.ground_id
        items = tuple(stack.items)
        if semantic_type == "ground":
            if ground_id not in owned_ids:
                return stack
            ground_id = None
        else:
            filtered = tuple(value for value in items if item_id(value) not in owned_ids)
            items = filtered
            if semantic_type in {"raw", "item"} and ground_id in owned_ids:
                ground_id = None
        return replace(stack, ground_id=ground_id, items=items)

    @staticmethod
    def _result_affected_coords(
        result: CoreOperationResult, fallback: tuple[TileCoord, ...]
    ) -> tuple[TileCoord, ...]:
        payload = result.payload
        coords = getattr(payload, "affected_coords", ())
        if not coords and isinstance(payload, dict):
            coords = payload.get("affected_coords", ())
        return tuple(dict.fromkeys(coords or fallback))

    def _dispatch_ground(self, targets, brush, definition) -> CoreOperationResult:
        if definition is None:
            # RAW/direct grounds still cross the certified transaction boundary.
            # Bypassing it leaves WorldModel, undo history and OTBM patches out of
            # sync even though the in-memory MapService appears to have painted.
            result = self.neighbor_commit.execute(
                label="Ground brush",
                seed_coords=targets,
                mutate=lambda: self.services.map.paint_brush(targets, brush),
                radius=0,
            )
            return self.command_manager.record_external_commit(result)

        def paint_material() -> CoreOperationResult:
            changed: list[TileCoord] = []
            for coord in targets:
                item_id = self._ground_variant_for(definition, coord)
                if item_id is None:
                    return CoreOperationResult(
                        False,
                        f"Ground brush {definition.name} has no official material item",
                        blocker="RME-GROUND-MATERIAL",
                    )
                stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
                result = self.services.map.replace_tile_stack(
                    replace(stack, ground_id=item_id)
                )
                if not result.ok:
                    return result
                changed.append(coord)
            return CoreOperationResult(
                True,
                f"Ground brush painted {len(changed)} tile(s)",
                {"affected_coords": tuple(changed)},
            )

        if not self.border_options.automagic:
            result = self.neighbor_commit.execute(
                label="Ground brush",
                seed_coords=targets,
                mutate=paint_material,
                radius=0,
            )
            return self.command_manager.record_external_commit(result)

        def postprocess(affected: tuple[TileCoord, ...]) -> CoreOperationResult:
            return self._dispatch_borders(affected, brush, definition, count_transaction=False)

        result = self.neighbor_commit.execute(
            label="Ground + neighbor auto-border",
            seed_coords=targets,
            mutate=paint_material,
            postprocess=postprocess,
            radius=1,
        )
        return self.command_manager.record_external_commit(result)

    @staticmethod
    def _ground_candidates(definition) -> tuple[tuple[int, int], ...]:
        """Positive-chance ground members, in declared RME order.

        RME accumulates each ``chance`` into a running ceiling and draws with
        ``random(1, total_chance)`` (ground_brush.cpp:167,186,190,549-556). A
        ``chance=\"0\"`` member therefore never wins. The sea brush declares the
        5755-5761 turtle pieces that way (grounds.xml:120-126).
        """
        grammar = dict(definition.parameters.get("rme_grammar", {}) or {})
        weighted = tuple(grammar.get("weighted_items", ()) or ())
        candidates: list[tuple[int, int]] = []
        for record in weighted:
            try:
                item_id = int(record.get("id", 0))
                weight = int(record.get("chance", 0))
            except (AttributeError, TypeError, ValueError):
                continue
            if item_id > 0 and weight > 0:
                candidates.append((item_id, weight))
        if not candidates:
            candidates = [
                (int(item_id), 1)
                for item_id in (definition.ground_ids or definition.item_ids)
                if int(item_id) > 0
            ]
        return tuple(candidates)

    @staticmethod
    def _ground_variant_for(definition, coord: TileCoord) -> int | None:
        """Resolve an RME ground member, never the palette icon/lookid."""
        candidates = EditorController._ground_candidates(definition)
        if not candidates:
            return None
        total = sum(weight for _item_id, weight in candidates)
        key = f"ground:{definition.id}:{coord.x}:{coord.y}:{coord.z}"
        value = 1 + (
            int.from_bytes(hashlib.sha256(key.encode("utf-8")).digest()[:8], "big") % total
        )
        running = 0
        for item_id, weight in candidates:
            running += weight
            if value < running:
                return item_id
        return candidates[0][0]  # RME falls back to border_items.front()

    @staticmethod
    def _ground_transaction_coords(targets) -> tuple[TileCoord, ...]:
        return tuple(
            dict.fromkeys(
                TileCoord(coord.x + dx, coord.y + dy, coord.z)
                for coord in targets
                for dy in (-1, 0, 1)
                for dx in (-1, 0, 1)
            )
        )

    def _rollback_atomic(self, snapshot, failure: CoreOperationResult) -> CoreOperationResult:
        rollback = self.services.map.restore_edit_snapshot(snapshot)
        if not rollback.ok:
            return CoreOperationResult(
                False,
                f"{failure.message}; {rollback.message}",
                {"failure": failure.payload, "rollback": rollback.payload},
                blocker="RME-ATOMIC-ROLLBACK",
            )
        return CoreOperationResult(
            False,
            f"{failure.message}; atomic rollback completed",
            failure.payload,
            blocker=failure.blocker or "RME-GROUND-TRANSACTION",
        )

    def _dispatch_borders(
        self,
        targets,
        brush,
        definition,
        *,
        count_transaction: bool = True,
    ) -> CoreOperationResult:
        if count_transaction:
            operation = self.neighbor_commit.execute(
                label="Border neighbor commit",
                seed_coords=targets,
                mutate=lambda: self._dispatch_borders(
                    targets, brush, definition, count_transaction=False
                ),
                radius=1,
            )
            return self.command_manager.record_external_commit(operation)
        committed = []
        diagnostics: list[str] = []
        for coord in targets:
            stack = self.services.map.get_tile_stack(coord.x, coord.y, coord.z)
            owner = self.brush_database.ground_brush_for_item_id(stack.ground_id)
            if owner is None and definition is not None:
                family_ids = tuple(definition.ground_ids or definition.item_ids)
                if stack.ground_id in family_ids:
                    owner = definition
            if owner is None:
                continue
            proposal = self.border_solver.create_preview(
                BorderRequest(
                    owner,
                    coord,
                    target_ground_id=stack.ground_id,
                    optional=str(brush.brush_type) == "optional-border",
                )
            )
            diagnostics.extend(proposal.diagnostics)
            if not proposal.valid:
                return CoreOperationResult(
                    False,
                    "; ".join(proposal.diagnostics) or "RME border proposal invalid",
                    proposal,
                    blocker="RME-BORDER-POSTPROCESS",
                )
            result = self.border_solver.commit(proposal)
            diagnostics.extend(result.diagnostics)
            if not result.ok:
                return CoreOperationResult(False, "; ".join(result.diagnostics), result)
            committed.extend(result.affected_coords)
        result = CoreOperationResult(
            True,
            f"RME borders applied to {len(committed)} tile(s)",
            {"affected_coords": tuple(dict.fromkeys(committed)), "diagnostics": tuple(dict.fromkeys(diagnostics))},
        )
        return result

    def _dispatch_structural(self, center, brush, definition, kind: str) -> CoreOperationResult:
        if definition is None:
            return CoreOperationResult(False, f"RME BrushDefinition required for {kind} brush")
        request = StructuralRequest(
            definition,
            center,
            structural_kind=StructuralKind(kind),
            floor=center.z,
            size=brush.size,
            shape=brush.placement_mode,
        )
        proposal = self.structural_brush_engine.create_preview(request)
        if not proposal.valid:
            return CoreOperationResult(
                False,
                "; ".join(proposal.diagnostics) or f"RME {kind} proposal invalid",
                proposal,
                "RME-STRUCTURAL-POSTPROCESS",
            )
        operation = self.neighbor_commit.execute(
            label=f"{kind.replace('_', ' ').title()} neighbor commit",
            seed_coords=proposal.affected_coords,
            mutate=lambda: self._commit_structural_proposal(proposal, kind),
            radius=0,
        )
        return self.command_manager.record_external_commit(operation)

    def _commit_structural_proposal(self, proposal, kind: str) -> CoreOperationResult:
        result = self.structural_brush_engine.commit(proposal)
        return CoreOperationResult(
            result.ok,
            f"RME {kind} brush applied" if result.ok else "; ".join(result.diagnostics),
            result,
            None if result.ok else "RME-STRUCTURAL-POSTPROCESS",
        )

    def _dispatch_doodad(self, center, brush, definition) -> CoreOperationResult:
        if definition is None:
            return CoreOperationResult(False, "RME BrushDefinition required for doodad brush")
        density = None
        variation = str(brush.variation or "")
        if variation.startswith("thickness:"):
            density = DensityRule(max(1, min(100, int(variation.split(":", 1)[1]))), 100)
        proposal = self.doodad_brush_engine.preview(
            definition,
            center,
            size=brush.size,
            shape=brush.placement_mode,
            density=density,
            alt="alt" in (getattr(brush, "validation_flags", ()) or ()),
        )
        if not proposal.valid:
            return CoreOperationResult(
                False,
                "; ".join(proposal.diagnostics) or "RME doodad proposal invalid",
                proposal,
                "RME-DOODAD-POSTPROCESS",
            )
        operation = self.neighbor_commit.execute(
            label="Doodad neighbor commit",
            seed_coords=proposal.affected_coords,
            mutate=lambda: self._commit_doodad_proposal(proposal),
            radius=0,
        )
        return self.command_manager.record_external_commit(operation)

    def _commit_doodad_proposal(self, proposal) -> CoreOperationResult:
        result = self.doodad_brush_engine.commit(proposal)
        return CoreOperationResult(
            result.ok,
            "RME doodad brush applied" if result.ok else "; ".join(result.diagnostics),
            result,
            None if result.ok else "RME-DOODAD-POSTPROCESS",
        )

    def refresh_diagnostics(self) -> list[str]:
        self.session.diagnostics = list(self.services.diagnostics.get_diagnostics())
        return list(self.session.diagnostics)

    def _adapter_map_index_stats(self) -> dict[str, Any]:
        getter = getattr(self.services.adapter, "get_map_index_stats", None)
        if callable(getter):
            stats = getter()
            return stats if isinstance(stats, dict) else {}
        return {}
