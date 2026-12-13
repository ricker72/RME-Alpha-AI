def test_semantic_materializer_boundary_is_explicit():
    # The adapter must expose a named certified boundary rather than allowing
    # Workspace to fall back to direct tile writes.
    from workspace_core.adapter import CertifiedCoreAdapter
    assert hasattr(CertifiedCoreAdapter, "apply_semantic_plan")


def test_semantic_materializer_requires_certified_selection():
    from workspace_core.adapter import CertifiedCoreAdapter

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    result = adapter.apply_semantic_plan(
        {"materials": {"ground": {"family": "official-ground"}}},
        brush_definitions=(),
    )
    assert not result.ok
    assert result.blocker == "SEMANTIC-SELECTION"


def test_semantic_materializer_uses_official_brush_and_one_transaction():
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.editor.material_models import BrushDefinition
    from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    calls = []

    class Snapshot:
        pass

    brush = BrushDefinition(
        id="grass.certified",
        name="Certified grass",
        category="terrain",
        tileset="grass",
        brush_type="ground",
        material_type="ground",
        ground_ids=(321,),
        enabled=True,
    )
    adapter.capture_edit_snapshot = lambda coords: CoreOperationResult(True, "snapshot", Snapshot())
    adapter.get_tile_stack = lambda x, y, z: TileStack(TileCoord(x, y, z), ground_id=321)
    adapter.paint_brush = lambda coords, brush_data: calls.append(("paint", tuple(coords), brush_data.tile_id)) or CoreOperationResult(True, "painted")
    adapter.commit_edit_transaction = lambda snapshot, label: calls.append(("commit", label)) or CoreOperationResult(True, "committed")
    adapter.restore_edit_snapshot = lambda snapshot: calls.append(("rollback",)) or CoreOperationResult(True, "rolled back")

    result = adapter.apply_semantic_plan(
        {"materials": {"ground": {"family": "grass.certified"}}},
        target_coords=(TileCoord(10, 20, 7), TileCoord(11, 20, 7)),
        brush_definitions=(brush,),
    )
    assert result.ok
    assert calls[0] == ("paint", (TileCoord(10, 20, 7), TileCoord(11, 20, 7)), 321)
    assert calls[1][0] == "commit"
    assert not any(call[0] == "rollback" for call in calls)


def test_semantic_materializer_routes_borders_through_certified_solver():
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.editor.material_models import BrushDefinition
    from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    calls = []
    brush = BrushDefinition(
        id="stone.certified",
        name="Certified stone",
        category="terrain",
        tileset="stone",
        brush_type="ground",
        material_type="ground",
        ground_ids=(111,),
        border_ids=(222,),
        enabled=True,
    )

    class Solver:
        def create_preview(self, request):
            calls.append(("preview", request.source_coord, request.material.id))
            return type("Proposal", (), {"valid": True})()

    class Snapshot:
        pass

    adapter.capture_edit_snapshot = lambda coords: calls.append(("snapshot", tuple(coords))) or CoreOperationResult(True, "snapshot", Snapshot())
    adapter.get_tile_stack = lambda x, y, z: TileStack(TileCoord(x, y, z), ground_id=100)
    adapter.apply_borders = lambda proposal: calls.append(("border",)) or CoreOperationResult(True, "border")
    adapter.commit_edit_transaction = lambda snapshot, label: calls.append(("commit",)) or CoreOperationResult(True, "committed")
    adapter.restore_edit_snapshot = lambda snapshot: calls.append(("rollback",)) or CoreOperationResult(True, "rolled back")

    result = adapter.apply_semantic_plan(
        {"construction_layers": ["borders"], "materials": {"borders": {"family": "stone.certified"}}},
        target_coords=(TileCoord(10, 20, 7),),
        brush_definitions=(brush,),
        border_solver=Solver(),
    )
    assert result.ok
    assert ("preview", TileCoord(10, 20, 7), "stone.certified") in calls
    assert ("border",) in calls
    assert ("commit",) in calls


def test_semantic_materializer_routes_walls_through_structural_engine():
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.editor.material_models import BrushDefinition
    from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    calls = []
    brush = BrushDefinition(
        id="wall.certified",
        name="Certified wall",
        category="architecture",
        tileset="stone",
        brush_type="wall",
        material_type="wall",
        wall_ids=(333,),
        enabled=True,
    )

    class Structural:
        def create_preview(self, request):
            calls.append(("preview", request.center_coord, request.structural_kind.value))
            return type("Proposal", (), {"valid": True})()

    class Snapshot:
        pass

    adapter.capture_edit_snapshot = lambda coords: CoreOperationResult(True, "snapshot", Snapshot())
    adapter.get_tile_stack = lambda x, y, z: TileStack(TileCoord(x, y, z), ground_id=100, items=({"role": "wall_vertical", "structural": True},))
    adapter.apply_structural_brush = lambda proposal: calls.append(("structural",)) or CoreOperationResult(True, "wall")
    adapter.commit_edit_transaction = lambda snapshot, label: calls.append(("commit",)) or CoreOperationResult(True, "committed")
    adapter.restore_edit_snapshot = lambda snapshot: calls.append(("rollback",)) or CoreOperationResult(True, "rolled back")

    result = adapter.apply_semantic_plan(
        {"construction_layers": ["walls"], "materials": {"walls": {"family": "wall.certified"}}},
        target_coords=(TileCoord(10, 20, 7),),
        brush_definitions=(brush,),
        structural_engine=Structural(),
    )
    assert result.ok
    assert ("preview", TileCoord(10, 20, 7), "wall") in calls
    assert ("structural",) in calls
    assert ("commit",) in calls


def test_semantic_materializer_validates_vertical_connector_walkability():
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.editor.material_models import BrushDefinition
    from workspace_core.interfaces import CoreOperationResult, TileCoord

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    calls = []
    brush = BrushDefinition(
        id="stairs.certified", name="Certified stairs", category="structure",
        tileset="stone", brush_type="item", material_type="item", item_ids=(444,), enabled=True,
    )
    adapter.get_tile_state = lambda coord: type("State", (), {"walkable": False})()
    adapter.capture_edit_snapshot = lambda coords: CoreOperationResult(True, "snapshot", object())
    adapter.restore_edit_snapshot = lambda snapshot: calls.append("rollback") or CoreOperationResult(True, "rolled back")

    result = adapter.apply_semantic_plan(
        {"construction_layers": ["vertical_connectors"], "materials": {"vertical_connectors": {"family": "stairs.certified"}}},
        target_coords=(TileCoord(10, 20, 7),), brush_definitions=(brush,),
    )
    assert not result.ok
    assert result.blocker == "CONNECTOR-NON-WALKABLE"
    assert calls == ["rollback"]


def test_semantic_materializer_generates_house_id_and_metadata():
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    calls = []
    coord = TileCoord(10, 20, 7)
    written = {"value": False}

    class Metadata:
        class Services:
            def _allocate_id(self):
                return 9001
        services = Services()
        def upsert_record(self, kind, payload):
            calls.append((kind, payload))
            written["value"] = True
            return CoreOperationResult(True, "saved", payload)
        def list_records(self, kind):
            return [payload for entry in calls if len(entry) == 2 and entry[0] == kind for payload in (entry[1],)]

    adapter.get_tile_state = lambda value: type("State", (), {"walkable": True})()
    adapter.get_tile_stack = lambda x, y, z: TileStack(
        TileCoord(x, y, z), ground_id=100,
        house_id=9001 if written["value"] else None, walkable=True,
    )
    adapter.capture_edit_snapshot = lambda coords: CoreOperationResult(True, "snapshot", object())
    adapter.replace_tile_stack = lambda stack: calls.append(("tile", stack.house_id)) or CoreOperationResult(True, "tile")
    adapter.commit_edit_transaction = lambda snapshot, label: calls.append(("commit",)) or CoreOperationResult(True, "committed")
    adapter.restore_edit_snapshot = lambda snapshot: calls.append(("rollback",)) or CoreOperationResult(True, "rolled back")

    result = adapter.apply_semantic_plan(
        {"construction_layers": ["houses"], "house": {"name": "AI House"}},
        target_coords=(coord,), brush_definitions=(), house_metadata=Metadata(),
    )
    assert result.ok
    assert ("tile", 9001) in calls
    assert ("houses", {"name": "AI House", "house_id": 9001, "x": 10, "y": 20, "z": 7,
                        "min_x": 10, "min_y": 20, "max_x": 10, "max_y": 20, "rent": 0}) in calls


def test_semantic_materializer_rejects_house_overlap_before_snapshot():
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    coord = TileCoord(10, 20, 7)
    adapter.get_tile_stack = lambda x, y, z: TileStack(TileCoord(x, y, z), ground_id=100, house_id=42)
    called = []
    adapter.capture_edit_snapshot = lambda coords: called.append("snapshot") or CoreOperationResult(True, "snapshot", object())

    class Metadata:
        def list_records(self, kind):
            return [{"house_id": 42, "name": "Existing"}]
        class Services:
            def _allocate_id(self):
                return 99
        services = Services()

    result = adapter.apply_semantic_plan(
        {"construction_layers": ["houses"], "house": {"name": "New House"}},
        target_coords=(coord,), brush_definitions=(), house_metadata=Metadata(),
    )
    assert not result.ok
    assert result.blocker == "HOUSE-OVERLAP"
    assert called == []


def test_semantic_materializer_commits_catalog_spawn_with_construction():
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.editor.material_models import BrushDefinition
    from workspace_core.interfaces import CoreOperationResult, TileCoord, TileStack

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    coord = TileCoord(10, 20, 7)
    calls = []
    brush = BrushDefinition(
        id="grass.certified", name="Certified grass", category="terrain",
        tileset="grass", brush_type="ground", material_type="ground",
        ground_ids=(321,), enabled=True,
    )
    adapter.get_tile_state = lambda value: type("State", (), {"walkable": True})()
    adapter.get_tile_stack = lambda x, y, z: TileStack(TileCoord(x, y, z), ground_id=321)
    adapter.capture_edit_snapshot = lambda coords: CoreOperationResult(True, "snapshot", object())
    adapter.paint_brush = lambda coords, data: calls.append(("paint", tuple(coords))) or CoreOperationResult(True, "paint")
    adapter.replace_tile_stack = lambda stack: calls.append(("spawn", stack.spawn)) or CoreOperationResult(True, "spawn")
    adapter.commit_edit_transaction = lambda snapshot, label: calls.append(("commit", label)) or CoreOperationResult(True, "commit")
    adapter.restore_edit_snapshot = lambda snapshot: calls.append(("rollback",)) or CoreOperationResult(True, "rollback")

    result = adapter.apply_semantic_plan(
        {
            "construction_layers": ["ground"],
            "materials": {"ground": {"family": "grass.certified"}},
            "gameplay": {"spawn_preview": [{"coord": (10, 20, 7), "monster": "Rat", "radius": 2, "spawntime": 90}]},
        },
        target_coords=(coord,), brush_definitions=(brush,), creature_catalog=({"name": "Rat"},),
    )
    assert result.ok
    assert result.payload["spawns"] == 1
    assert calls[-1][0] == "commit"
    assert not any(call[0] == "rollback" for call in calls)


def test_semantic_materializer_rejects_unknown_catalog_spawn():
    from workspace_core.adapter import CertifiedCoreAdapter
    from workspace_core.interfaces import TileCoord

    adapter = object.__new__(CertifiedCoreAdapter)
    adapter._diagnostics = []
    result = adapter.apply_semantic_plan(
        {"construction_layers": ["houses"], "gameplay": {"spawn_preview": [{"coord": (10, 20, 7), "monster": "Invented Creature"}]}},
        target_coords=(TileCoord(10, 20, 7),), creature_catalog=({"name": "Rat"},),
    )
    assert not result.ok
    assert result.blocker == "MONSTER-CATALOG"
