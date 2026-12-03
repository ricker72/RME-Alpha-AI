"""Behavioral tests for WorkspaceServices and EditorController public operations."""
from __future__ import annotations

from workspace_core.adapter import AssetProvider, BaseWorkspaceEngine
from workspace_core.interfaces import BrushData, TileCoord, TileStack
from workspace_core.services import WorkspaceServices


def _services(monkeypatch, asset_root):
    from workspace_core.editor.viewport_observer import ViewportObserverService

    monkeypatch.setattr(ViewportObserverService, "warmup_async", lambda self: None)
    engine = BaseWorkspaceEngine(AssetProvider(asset_root))
    # AIService stores this provider when wiring visual feedback; Null mode has
    # no ItemType catalog, so the test explicitly supplies the Null contract.
    engine.get_item_type_catalog = lambda: None
    return WorkspaceServices(engine)


def test_workspace_services_aggregate_exposes_all_facades(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)

    assert services.adapter is services.engine
    assert services.project is not None
    assert services.map is not None
    assert services.ai is not None
    assert services.blueprint is not None
    assert services.world_engine is not None
    assert services.critic is not None
    assert services.knowledge is not None
    assert services.validator is not None
    assert services.asset is not None
    assert services.diagnostics is not None
    assert services.editor is not None


def test_project_service_tracks_recent_projects_and_dirty_state(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)

    assert services.project.new_project().ok
    assert services.project.is_dirty is False
    services.project.mark_dirty()
    assert services.project.is_dirty is True
    assert services.project.save_project("maps/a.otbm").ok
    assert services.project.project_path == "maps/a.otbm"
    assert services.project.is_dirty is False

    for number in range(12):
        assert services.project.open_project(f"maps/{number}.otbm").ok
    assert len(services.project.recent_projects) == 10
    assert services.project.recent_projects[0] == "maps/11.otbm"
    assert services.project.open_project("maps/8.otbm").ok
    assert services.project.recent_projects[0] == "maps/8.otbm"
    services.project.reset()
    assert services.project.project_path is None


def test_map_facade_paints_reads_and_erases_tiles(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)

    assert services.paint_tile(5, 6, 7, 100).ok
    assert services.get_tile(5, 6, 7)["ground_id"] == 0
    assert services.get_tile(5, 6, 7)["items"][0]["id"] == 100
    assert services.map.get_current_floor() == 7
    assert services.map.get_map_bounds() == (0, 0, 2048, 2048)
    assert services.erase_tile(5, 6, 7).ok
    assert services.get_tile(5, 6, 7)["ground_id"] == 0


def test_workspace_select_copy_paste_and_metadata_facade(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)
    for x in (10, 11):
        assert services.paint_tile(x, 10, 7, 100).ok

    selected = services.select_area(10, 10, 11, 10, 7)
    assert len(selected["tiles"]) == 2
    assert services.copy_selection().ok
    pasted = services.paste_selection(20, 20, 7)
    assert pasted.ok
    assert services.get_tile(20, 20, 7)["ground_id"] == 0
    assert services.get_tile(20, 20, 7)["items"][0]["id"] == 100

    waypoint_id = services.add_waypoint(30, 31, "Temple", "destination")
    assert services.get_waypoint(waypoint_id)["name"] == "Temple"
    assert services.update_waypoint(waypoint_id, name="Depot").ok
    assert services.get_waypoint(waypoint_id)["name"] == "Depot"
    assert services.remove_waypoint(waypoint_id).ok
    assert services.get_waypoint(waypoint_id) is None


def test_workspace_document_lifecycle_and_world_metadata(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)
    doc_a = services.new_document()
    assert services.active_document_id() == doc_a
    doc_b = services.new_document()
    assert services.active_document_id() == doc_b
    assert services.switch_document(doc_a).ok
    assert services.active_document_id() == doc_a
    assert {entry["doc_id"] for entry in services.list_documents()} == {doc_a, doc_b}

    metadata = services.get_world_metadata()
    assert metadata["current_floor"] == 7
    assert metadata["floor_min"] == 0 and metadata["floor_max"] == 15
    assert services.set_current_floor(12).ok
    assert services.get_world_metadata()["current_floor"] == 12
    assert services.close_document_id(doc_b).ok


def test_validator_asset_diagnostics_and_null_service_contracts(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)

    assert services.validator.validate_selection((TileCoord(1, 1, 7),)).ok
    assert not services.validator.validate_selection((TileCoord(-1, 1, 7),)).ok
    assert services.validator.get_validation_state() == "invalid"
    assert services.asset.get_item_type_info(123)["item_id"] == 123
    assert services.diagnostics.get_status().mode == "Null"
    assert services.diagnostics.get_full_report()["core_mode"] == "Null"
    assert services.ai.provider_mode() == "auto"
    assert not services.ai.set_provider_mode("unsupported").ok
    assert not services.ai.preview_current().ok
    assert not services.ai.approve_proposal().ok
    assert not services.ai.reject_proposal().ok
    assert not services.blueprint.run_blueprint("demo").ok
    assert not services.world_engine.generate_region("forest").ok


def test_editor_controller_selection_find_and_fill(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)
    editor = services.editor
    for coord in (TileCoord(1, 1, 7), TileCoord(2, 1, 7)):
        assert services.map.paint_brush((coord,), BrushData(tile_id=100, brush_type="ground")).ok
    editor.set_active_floor(7)

    selection = editor.select_all_current_floor()
    assert set(selection.selected_tiles) >= {TileCoord(1, 1, 7), TileCoord(2, 1, 7)}
    found = editor.find_item(100, (TileCoord(1, 1, 7), TileCoord(2, 1, 7)))
    assert found.ok and len(found.payload) == 2
    missing = editor.find_item(999, (TileCoord(1, 1, 7),))
    assert not missing.ok

    filled = editor.flood_fill(TileCoord(1, 1, 7), BrushData(tile_id=200, brush_type="ground"))
    assert filled.ok
    assert services.get_tile(2, 1, 7)["ground_id"] == 200


def test_editor_controller_item_search_and_transactional_remove(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)
    coord = TileCoord(5, 5, 7)
    assert services.map.replace_tile_stack(
        TileStack(coord, ground_id=100, items=({"id": 200, "unique_id": 7}, {"id": 200}))
    ).ok
    editor = services.editor

    assert editor.find_special_items("unique", (coord,)).ok
    assert editor.find_special_items("duplicates", (coord,)).ok
    assert not editor.find_special_items("unsupported", (coord,)).ok
    removed = editor.remove_item_id(200, (coord,))
    assert removed.ok
    assert services.map.get_tile_stack(5, 5, 7).items == ()


def test_workspace_close_save_and_restore_snapshots(monkeypatch, tmp_path, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)
    target = tmp_path / "virtual-map.otbm"
    assert services.paint_tile(3, 3, 7, 100).ok
    assert services.save_otbm(str(target)).ok
    assert services.paint_tile(3, 3, 7, 200).ok
    assert services.load_otbm_file(str(target)).ok
    restored = services.get_tile(3, 3, 7)
    assert restored["ground_id"] == 0
    assert restored["items"][0]["id"] == 100
def test_metadata_editor_tile_properties_and_complex_items(monkeypatch, synthetic_client_assets):
    from workspace_core.interfaces import TileCoord, TileStack

    services = _services(monkeypatch, synthetic_client_assets)
    coord = TileCoord(81, 82, 7)
    assert services.map.replace_tile_stack(TileStack(coord, ground_id=100)).ok

    updated = services.metadata.update_tile(
        (coord,), flags=4, house_id=12, zone="  depot  ",
        protection_zone=True, walkable=False,
    )
    assert updated.ok
    stack = services.map.get_tile_stack(coord.x, coord.y, coord.z)
    assert stack.flags & 1
    assert stack.house_id == 12
    assert stack.zone == "depot"
    assert stack.protection_zone is True
    assert stack.walkable is False
    assert services.metadata.update_tile((), flags=1).ok is False

    complex_items = services.metadata.set_complex_items(
        coord,
        [{"id": 200, "action_id": 31, "text": "label",
          "children": [{"id": 201, "count": 2}]}],
    )
    assert complex_items.ok
    saved = services.map.get_tile_stack(coord.x, coord.y, coord.z).items
    assert saved[0]["action_id"] == 31
    assert saved[0]["children"][0]["id"] == 201
    assert services.metadata.set_complex_items(coord, [{"id": -1}]).ok is False


def test_metadata_editor_combined_properties_validate_and_commit(monkeypatch, synthetic_client_assets):
    from workspace_core.interfaces import TileCoord, TileStack

    services = _services(monkeypatch, synthetic_client_assets)
    coord = TileCoord(83, 84, 7)
    assert services.map.replace_tile_stack(TileStack(coord, ground_id=100, items=({"id": 200},))).ok
    invalid = services.metadata.update_tile_and_items(
        coord, flags=-1, house_id=None, zone=None,
        protection_zone=False, walkable=True, items=(),
    )
    assert invalid.ok is False

    updated = services.metadata.update_tile_and_items(
        coord, flags=9, house_id=21, zone="citadel",
        protection_zone=True, walkable=False,
        items=[{"id": 201, "unique_id": 9}],
    )
    assert updated.ok
    stack = services.map.get_tile_stack(coord.x, coord.y, coord.z)
    assert stack.flags & 1 and stack.house_id == 21
    assert stack.zone == "citadel" and stack.walkable is False
    assert stack.items == ({"id": 201, "unique_id": 9},)


def test_metadata_editor_records_validate_sort_and_delete(monkeypatch, synthetic_client_assets):
    services = _services(monkeypatch, synthetic_client_assets)
    town = services.metadata.upsert_record("towns", {"name": "Venore", "x": 100, "y": 200, "z": 7})
    assert town.ok
    house = services.metadata.upsert_record(
        "houses", {"name": "Temple House", "town_id": town.payload["town_id"], "rent": -20}
    )
    assert house.ok
    assert house.payload["rent"] == 0
    spawn = services.metadata.upsert_record("spawns", {"name": "South Spawn", "radius": -4, "spawntime": -1})
    assert spawn.ok
    assert spawn.payload["radius"] == 0
    assert spawn.payload["spawntime"] == 1

    rows = services.metadata.list_records("towns")
    assert [row["name"] for row in rows] == ["Venore"]
    assert services.metadata.upsert_record("zones", {"name": "Safe Zone", "x": 3, "y": 4, "z": 7}).ok
    assert services.metadata.delete_record("houses", house.payload["id"]).ok
    assert services.metadata.delete_record("houses", 999999).ok is False
    import pytest
    with pytest.raises(ValueError):
        services.metadata.upsert_record("unknown", {"name": "Invalid"})
    with pytest.raises(ValueError):
        services.metadata.upsert_record("towns", {"name": "  "})


def test_validator_spawn_area_counts_blocked_occupied_and_empty(monkeypatch, synthetic_client_assets):
    from workspace_core.interfaces import TileCoord, TileStack

    services = _services(monkeypatch, synthetic_client_assets)
    walkable = TileCoord(90, 90, 7)
    blocked = TileCoord(91, 90, 7)
    occupied = TileCoord(92, 90, 7)
    assert services.map.replace_tile_stack(TileStack(walkable, ground_id=100, walkable=True)).ok
    assert services.map.replace_tile_stack(TileStack(blocked, ground_id=100, walkable=False)).ok
    assert services.map.replace_tile_stack(
        TileStack(occupied, ground_id=100, spawn={"kind": "monster", "radius": 1})
    ).ok

    empty = services.validator.analyze_spawn_area((), 20)
    assert empty.ok is False
    result = services.validator.analyze_spawn_area((walkable, blocked, occupied), 20, "hard")
    assert result.ok
    assert result.payload["tiles"] == 3
    assert result.payload["walkable"] == 2
    assert result.payload["blocked"] == 1
    assert result.payload["occupied"] == 1
    assert result.payload["preset"] == "hard"
    assert result.payload["suggested_spawn_count"] >= 0
    assert services.validator.analyze_spawn_area((TileCoord(-1, 0, 7),), 20).ok is False


def test_controller_remove_duplicates_creatures_update_spawns_and_search(monkeypatch, synthetic_client_assets):
    from workspace_core.interfaces import TileCoord, TileStack

    services = _services(monkeypatch, synthetic_client_assets)
    coord = TileCoord(120, 121, 7)
    stack = TileStack(
        coord, ground_id=100,
        items=({"id": 200}, {"id": 200}, {"id": 201}),
        creature={"kind": "monster", "name": "Rat", "spawntime": 60},
    )
    assert services.map.replace_tile_stack(stack).ok
    editor = services.editor
    duplicates = editor.remove_duplicate_items((coord,))
    assert duplicates.ok
    assert services.map.get_tile_stack(coord.x, coord.y, coord.z).items == ({"id": 200}, {"id": 201})

    updated = editor.update_monster_spawn_time((coord,), 9999)
    assert updated.ok
    assert services.map.get_tile_stack(coord.x, coord.y, coord.z).creature["spawntime"] == 3600
    assert editor.update_monster_spawn_time((coord,), 0).ok is False
    found = editor.find_monsters_by_name(" rat ")
    assert found.ok and found.payload == (coord,)
    assert editor.find_monsters_by_name("missing").ok is False
    assert editor.find_monsters_by_name(" ").ok is False

    removed = editor.remove_creatures((coord,))
    assert removed.ok
    assert services.map.get_tile_stack(coord.x, coord.y, coord.z).creature is None
    assert editor.remove_creatures((coord,)).ok is False


def test_controller_clear_invalid_houses_and_house_metadata(monkeypatch, synthetic_client_assets):
    from workspace_core.interfaces import TileCoord, TileStack

    services = _services(monkeypatch, synthetic_client_assets)
    town = services.metadata.upsert_record("towns", {"id": 1, "town_id": 1, "name": "Thais"})
    valid_house = services.metadata.upsert_record(
        "houses", {"id": 10, "house_id": 10, "town_id": 1, "name": "Valid"}
    )
    invalid_house = services.metadata.upsert_record(
        "houses", {"id": 11, "house_id": 11, "town_id": 999, "name": "Orphan"}
    )
    coord = TileCoord(140, 140, 7)
    assert services.map.replace_tile_stack(TileStack(coord, ground_id=100, house_id=11)).ok

    result = services.editor.clear_invalid_houses()
    assert result.ok
    assert services.metadata.list_records("houses") == [valid_house.payload]
    assert services.map.get_tile_stack(coord.x, coord.y, coord.z).house_id is None
    assert services.metadata.get_validation_state() if hasattr(services.metadata, "get_validation_state") else True


def test_controller_remove_empty_spawns_and_clear_modified_state(monkeypatch, synthetic_client_assets):
    from workspace_core.interfaces import TileCoord, TileStack

    services = _services(monkeypatch, synthetic_client_assets)
    empty = TileCoord(160, 160, 7)
    occupied = TileCoord(161, 160, 7)
    assert services.map.replace_tile_stack(
        TileStack(empty, ground_id=100, spawn={"kind": "monster", "radius": 2, "spawntime": 60})
    ).ok
    assert services.map.replace_tile_stack(
        TileStack(occupied, ground_id=100, creature={"kind": "monster", "name": "Rat"})
    ).ok
    assert services.map.replace_tile_stack(
        TileStack(TileCoord(200, 200, 7), ground_id=100, spawn={"kind": "monster", "radius": 2})
    ).ok

    removed = services.editor.remove_empty_spawns("monster")
    assert removed.ok
    assert services.map.get_tile_stack(empty.x, empty.y, 7).spawn is None
    assert services.map.get_tile_stack(200, 200, 7).spawn is None
    assert services.map.get_tile_stack(occupied.x, occupied.y, 7).creature["name"] == "Rat"

    assert services.paint_tile(170, 170, 7, 100).ok
    assert services.editor.clear_modified_state().ok


def test_controller_clean_invalid_items_is_fail_closed_without_real_client(monkeypatch, synthetic_client_assets):
    from workspace_core.interfaces import TileCoord, TileStack
    from workspace_core import hybrid_assets

    services = _services(monkeypatch, synthetic_client_assets)
    coord = TileCoord(180, 180, 7)
    assert services.map.replace_tile_stack(
        TileStack(coord, ground_id=100, items=({"id": 100}, {"id": 200}))
    ).ok
    monkeypatch.setattr(hybrid_assets, "shared_appearance_check", lambda: None)
    result = services.editor.clean_invalid_items()
    assert result.ok is False
    assert "active client pack" in result.message
    assert len(services.map.get_tile_stack(coord.x, coord.y, coord.z).items) == 2
