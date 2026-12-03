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
    assert services.close_world().ok
    assert services.get_tile(3, 3, 7)["ground_id"] == 0
    assert services.load_otbm_file(str(target)).ok
    assert services.get_tile(3, 3, 7)["ground_id"] == 0
    assert services.get_tile(3, 3, 7)["items"][0]["id"] == 100
