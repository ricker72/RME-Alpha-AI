"""Behavioral coverage for the Null workspace adapter and its edit transactions."""
from __future__ import annotations

from workspace_core.adapter import AssetProvider, BaseWorkspaceEngine, NullCoreEngine
from workspace_core.interfaces import (
    BrushData,
    SpriteEntry,
    TileCoord,
    TileStack,
    TileState,
)


def _engine(asset_root):
    return BaseWorkspaceEngine(AssetProvider(asset_root))


def _sprite(tile_id: int) -> SpriteEntry:
    return SpriteEntry(str(tile_id), f"Tile {tile_id}", "fixture-ground")


def test_null_engine_status_and_default_world(synthetic_client_assets):
    engine = NullCoreEngine(AssetProvider(synthetic_client_assets))

    status = engine.get_status()

    assert status.mode == "Null"
    assert status.ready is True
    assert status.map_size == (2048, 2048)
    assert engine.get_current_floor() == 7
    assert "NullCoreEngine" in engine.engine_info()


def test_project_lifecycle_and_editor_metadata_are_copied(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    metadata = {"town": {"name": "Fixture", "tags": ["safe"]}}

    assert engine.load_project("maps/fixture.otbm").ok
    engine.set_editor_metadata(metadata)
    metadata["town"]["tags"].append("changed")
    assert engine.save_project().ok
    assert engine._editor_metadata == {"town": {"name": "Fixture", "tags": ["safe"]}}
    assert engine.set_active_document_path("maps/renamed.otbm") is None
    assert engine.get_map_metadata().source_path == "maps/renamed.otbm"
    assert engine.close_document().ok
    assert engine.get_tile_stack(1, 1, 7).ground_id is None
    assert engine.get_status().validation_state == "not run"


def test_open_null_map_is_explicitly_non_destructive(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)

    result = engine.open_otbm("maps/nonexistent-fixture.otbm")

    assert result.ok
    assert "Null/Test" in result.message
    assert engine.get_map_metadata().width == 8192
    assert "nonexistent-fixture.otbm" in engine.get_diagnostics()[-1]


def test_paint_tiles_populates_chunk_and_supports_undo_redo(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    coords = (TileCoord(2, 3, 7), TileCoord(3, 3, 7))

    painted = engine.paint_tiles(coords, _sprite(100))
    assert painted.ok
    assert [engine.get_tile_stack(c.x, c.y, c.z).ground_id for c in coords] == [100, 100]
    assert engine.get_floor_tile_coords(7) == coords

    chunk = engine.get_map_chunk(0, 0, 7, 8, 8)
    assert chunk.width == 8 and chunk.height == 8
    assert {state.ground_id for state in chunk.tiles} == {100}
    assert engine.get_visible_bounds() == (0, 0, 8, 8)
    assert engine.get_status().chunks_loaded == 1

    assert engine.undo().ok
    assert all(engine.get_tile_stack(c.x, c.y, c.z).ground_id is None for c in coords)
    assert engine.redo().ok
    assert all(engine.get_tile_stack(c.x, c.y, c.z).ground_id == 100 for c in coords)


def test_ground_brush_preserves_existing_stack_metadata(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    coord = TileCoord(10, 11, 7)
    original = TileStack(
        coord,
        ground_id=100,
        items=({"id": 200, "subtype": 2},),
        creature={"name": "rat"},
        house_id=42,
        flags=4,
        walkable=False,
        protection_zone=True,
    )
    assert engine.replace_tile_stack(original).ok

    result = engine.paint_brush((coord,), BrushData(tile_id=200, brush_type="ground"))

    assert result.ok
    current = engine.get_tile_stack(10, 11, 7)
    assert current.ground_id == 200
    assert current.items == original.items
    assert current.creature == original.creature
    assert current.house_id == 42
    assert current.flags == 4
    assert current.protection_zone is True


def test_item_brush_replaces_same_source_role_without_duplicates(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    coord = TileCoord(20, 20, 7)
    assert engine.paint_brush((coord,), BrushData(tile_id=200, brush_type="item")).ok
    assert engine.paint_brush((coord,), BrushData(tile_id=201, brush_type="item")).ok

    items = engine.get_tile_stack(20, 20, 7).items
    assert len(items) == 1
    assert items[0]["id"] == 201
    assert items[0]["role"] == "item"


def test_brush_rejects_missing_id_and_out_of_bounds_coordinates(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    coord = TileCoord(1, 1, 7)

    no_id = engine.paint_brush((coord,), BrushData(tile_id=None))
    bad_coord = engine.paint_brush((TileCoord(-1, 1, 7),), BrushData(tile_id=100))

    assert not no_id.ok
    assert "no selected" in no_id.message
    assert not bad_coord.ok
    assert "outside" in bad_coord.message.lower()
    assert engine.get_tile_stack(1, 1, 7).ground_id is None


def test_atomic_edit_commit_undo_and_redo_restore_exact_state(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    coord = TileCoord(30, 30, 7)
    assert engine.paint_brush((coord,), BrushData(tile_id=100, brush_type="ground")).ok
    checkpoint = engine.capture_edit_snapshot((coord,))
    assert checkpoint.ok

    assert engine.replace_tile_stack(TileStack(coord, ground_id=200, items=({"id": 201},))).ok
    committed = engine.commit_edit_transaction(checkpoint.payload, "fixture atomic replacement")
    assert committed.ok
    assert engine.get_tile_stack(30, 30, 7).ground_id == 200

    history = engine.get_action_history()
    assert history[-1].operation == "atomic"
    assert history[-1].label == "fixture atomic replacement"
    assert engine.undo().ok
    assert engine.get_tile_stack(30, 30, 7).ground_id == 100
    assert engine.redo().ok
    restored = engine.get_tile_stack(30, 30, 7)
    assert restored.ground_id == 200
    assert restored.items == ({"id": 201},)


def test_snapshot_restore_rolls_back_uncommitted_changes(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    coord = TileCoord(31, 31, 7)
    assert engine.paint_brush((coord,), BrushData(tile_id=100, brush_type="ground")).ok
    snapshot = engine.capture_edit_snapshot((coord,)).payload

    assert engine.paint_brush((coord,), BrushData(tile_id=200, brush_type="ground")).ok
    assert engine.restore_edit_snapshot(snapshot).ok
    assert engine.get_tile_stack(31, 31, 7).ground_id == 100


def test_snapshot_validation_fails_closed_for_invalid_objects(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)

    assert not engine.restore_edit_snapshot({"not": "a snapshot"}).ok
    assert not engine.commit_edit_transaction({"not": "a snapshot"}).ok


def test_move_selection_rejects_empty_and_occupied_destinations(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    source = TileCoord(40, 40, 7)
    assert not engine.move_selection((), 1, 0).ok
    assert engine.paint_brush((source,), BrushData(tile_id=100, brush_type="ground")).ok
    assert engine.paint_brush((TileCoord(41, 40, 7),), BrushData(tile_id=200, brush_type="ground")).ok

    blocked = engine.move_selection((source,), 1, 0)
    assert not blocked.ok
    moved = engine.move_selection((source,), 0, 1)
    assert moved.ok
    assert engine.get_tile_stack(40, 41, 7).ground_id == 100
    assert engine.get_tile_stack(40, 40, 7).ground_id is None
    assert engine.undo().ok
    assert engine.get_tile_stack(40, 40, 7).ground_id == 100


def test_copy_paste_and_delete_modes_preserve_unrelated_metadata(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    source = TileCoord(50, 50, 7)
    stack = TileStack(source, ground_id=100, items=({"id": 200},), creature={"name": "rat"})
    assert engine.replace_tile_stack(stack).ok
    assert engine.copy_selection((source,)).ok
    assert engine.paste_selection(TileCoord(52, 50, 7)).ok
    copied = engine.get_tile_stack(52, 50, 7)
    assert copied.ground_id == 100 and copied.items == stack.items

    clear_items = engine.delete_selection((source,), "clear_items_only")
    assert clear_items.ok
    after_items = engine.get_tile_stack(50, 50, 7)
    assert after_items.ground_id == 100
    assert after_items.items == ()
    assert after_items.creature == {"name": "rat"}

    invalid = engine.delete_selection((source,), "not-a-delete-mode")
    assert not invalid.ok


def test_transform_tile_states_rejects_empty_input_and_moves_state(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    source = TileCoord(60, 60, 7)
    target = TileCoord(61, 60, 7)
    assert engine.paint_brush((source,), BrushData(tile_id=100, brush_type="ground")).ok
    state = TileState(
        coord=target, ground_sprite=None, item_count=0, walkable=True,
        ground_id=200, items=({"id": 201},),
    )

    assert not engine.transform_tile_states((), (state,)).ok
    result = engine.transform_tile_states((source,), (state,))
    assert result.ok
    assert engine.get_tile_stack(60, 60, 7).ground_id is None
    assert engine.get_tile_stack(61, 60, 7).ground_id == 200


def test_fill_replace_and_change_floor_boundaries(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    assert engine.fill_area((70, 70, 72, 71), 7, BrushData(tile_id=100, brush_type="ground")).ok
    assert engine.get_tile_stack(70, 70, 7).ground_id == 100
    assert engine.get_tile_stack(71, 70, 7).ground_id == 100
    assert engine.get_tile_stack(72, 70, 7).ground_id is None

    assert engine.replace_tile(TileCoord(70, 70, 7), BrushData(tile_id=200, brush_type="ground")).ok
    assert engine.get_tile_stack(70, 70, 7).ground_id == 200
    clamped = engine.change_floor(99)
    assert clamped.ok and clamped.payload == 15
    assert engine.get_current_floor() == 15
    assert engine.change_floor(-4).payload == 0


def test_layer_visibility_and_null_export_governance(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    layers = {layer.name: layer.visible for layer in engine.get_layers()}
    assert "Ground" in layers
    assert engine.set_layer_visible("Ground", False).ok
    assert engine.get_layers()[0].name == "Ground"
    assert not engine.export_otbm("ignored.otbm").ok
    assert engine.get_status().export_state == "blocked"
    assert not engine.export_lua("ignored.lua").ok


def test_null_mode_reports_diagnostics_and_statistics(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    assert engine.get_statistics()["tiles"] == 0
    assert engine.get_diagnostics()
    assert engine.validate_world_region((0, 0, 64, 64)).ok
    assert not engine.validate_world_region((-1, 0, 10, 10)).ok
