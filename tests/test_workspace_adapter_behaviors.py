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
    assert engine.get_status().validation_state == "not run"
    assert engine.save_project().ok


def test_open_null_map_is_explicitly_non_destructive(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)

    result = engine.open_otbm("maps/nonexistent-fixture.otbm")

    assert result.ok
    assert "Null/Test" in result.message
    assert engine.get_map_metadata().width == 2048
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
def test_asset_provider_catalog_categories_sprite_pages_and_manifest(synthetic_client_assets, monkeypatch):
    provider = AssetProvider(synthetic_client_assets)

    assert provider.available()
    assert provider.official_appearances_available()
    manifest = provider.manifest()
    assert manifest["available"] is True
    assert manifest["official_appearances"] is True
    assert manifest["sprite_sheets"] == 3

    categories = provider.categories()
    appearance_category = next(item for item in categories if item.id == "appearance_category_1")
    pages = provider.tilesets(appearance_category.id)
    assert pages and pages[0].category_id == appearance_category.id
    appearance_sprites = provider.sprites(pages[0].id)
    assert any(sprite.id == "100" for sprite in appearance_sprites)

    sheet_sets = provider.tilesets("sprite_type_0")
    assert sheet_sets
    sheet_sprites = provider.sprites(sheet_sets[0].id)
    assert sheet_sprites
    assert sheet_sprites[0].sprite_ref["sprite_id"] == 1
    assert provider.sprite_ref_for_tile_id(100)["appearance_id"] == 100
    assert provider.sprite_ref_for_tile_id(999999) is None
    monkeypatch.setattr(provider, "_load_minimap_colors", lambda: {})
    assert provider.minimap_color_for_tile_id(999999) == 0


def test_asset_provider_sprite_type_fallback_and_missing_catalog(tmp_path):
    import json
    from workspace_core.adapter import AssetProvider

    root = tmp_path / "sprite-only"
    root.mkdir()
    (root / "catalog-content.json").write_text(json.dumps([
        {"type": "sprite", "file": "sheet.bmp", "spritetype": 4,
         "firstspriteid": 200, "lastspriteid": 205},
    ]), encoding="utf-8")
    provider = AssetProvider(root)
    assert provider.available() is True
    assert provider.official_appearances_available() is False
    tilesets = provider.tilesets("sprite_type_4")
    assert len(tilesets) == 1
    tileset = provider.tilesets("sprite_type_4")[0]
    sprites = provider.sprites(tileset.id)
    assert [int(sprite.id) for sprite in sprites] == list(range(200, 206))
    assert provider.sprites("unknown-tileset") == []
    assert provider.tilesets("appearance_category_99") == []

    missing = AssetProvider(tmp_path / "missing")
    assert missing.categories() == []
    assert missing.tilesets() == []
    assert missing.sprites("not-found") == []
    assert missing.manifest()["catalog_entries"] == 0


def test_asset_provider_minimap_color_database_and_invalid_database(tmp_path, synthetic_client_assets):
    import sqlite3
    from workspace_core.adapter import AssetProvider

    database = tmp_path / "planner.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE items (item_id INTEGER, appearance_id INTEGER)")
        connection.execute("CREATE TABLE appearance_flags (appearance_id INTEGER, automap_color INTEGER)")
        connection.execute("INSERT INTO items VALUES (100, 100)")
        connection.execute("INSERT INTO appearance_flags VALUES (100, 42)")
    assert AssetProvider._load_minimap_colors_from_database(database) == {100: 42}
    assert AssetProvider._load_minimap_colors_from_database(tmp_path / "absent.sqlite3") == {}

    invalid = tmp_path / "invalid.sqlite3"
    invalid.write_text("not a database", encoding="utf-8")
    assert AssetProvider._load_minimap_colors_from_database(invalid) == {}


def test_null_engine_multi_document_parking_and_reactivation(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    first = engine.new_document()
    a = TileCoord(101, 102, 7)
    assert engine.paint_brush((a,), BrushData(tile_id=100, brush_type="ground")).ok
    assert engine.set_active_document_path("maps/first.otbm") is None

    second = engine.new_document()
    assert engine.get_tile_stack(a.x, a.y, a.z).ground_id is None
    b = TileCoord(201, 202, 7)
    assert engine.paint_brush((b,), BrushData(tile_id=200, brush_type="ground")).ok
    assert engine.switch_document(first).ok
    assert engine.get_tile_stack(a.x, a.y, a.z).ground_id == 100
    assert engine.get_tile_stack(b.x, b.y, b.z).ground_id is None

    inventory = {row["doc_id"]: row for row in engine.list_documents()}
    assert inventory[first]["active"] is True
    assert inventory[second]["active"] is False
    assert inventory[second]["project_path"] is None
    assert engine.active_document_id() == first
    assert engine.switch_document("missing-document").ok is False
    assert engine.close_document_id(second).ok
    assert engine.close_document_id("missing-document").ok is False


def test_null_engine_delete_modes_protection_and_paste(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    ground = TileCoord(301, 301, 7)
    protected = TileCoord(302, 301, 7)
    target = TileCoord(303, 301, 7)
    assert engine.replace_tile_stack(TileStack(ground, ground_id=100, items=({"id": 200}, {"id": 201}))).ok
    assert engine.replace_tile_stack(TileStack(protected, ground_id=100, items=({"id": 200},), protection_zone=True)).ok

    deleted = engine.delete_selection((ground, protected), "clear_top_item")
    assert deleted.ok
    assert engine.get_tile_stack(ground.x, ground.y, ground.z).items == ({"id": 200},)
    assert engine.get_tile_stack(protected.x, protected.y, protected.z).items == ({"id": 200},)

    clear = engine.delete_selection((ground, protected), "clear_items_only")
    assert clear.ok
    assert engine.get_tile_stack(ground.x, ground.y, ground.z).items == ()
    assert engine.get_tile_stack(protected.x, protected.y, protected.z).items == ({"id": 200},)
    assert engine.copy_selection((ground,)).ok
    assert engine.paste_selection(target).ok
    assert engine.get_tile_stack(target.x, target.y, target.z).ground_id == 100
    assert engine.paste_tile_states(()) .ok is False
    assert engine.delete_selection((protected,), "clear_tile_stack").ok
    assert engine.get_tile_stack(protected.x, protected.y, protected.z).ground_id == 100


def test_null_engine_document_bounds_floor_cache_and_export_state(synthetic_client_assets):
    engine = _engine(synthetic_client_assets)
    seeded = TileCoord(1, 1, 7)
    assert engine.paint_tiles((seeded,), _sprite(100)).ok
    chunk = engine.get_map_chunk(0, 0, 7, 4, 4)
    assert chunk.width == 4 and chunk.height == 4
    assert len(chunk.tiles) == 1
    assert chunk.tiles[0].coord == seeded
    engine.get_map_chunk(0, 0, 7, 16, 16)
    assert engine.get_visible_bounds() == (0, 0, 16, 16)
    assert engine.get_map_bounds() == (0, 0, 2048, 2048)

    assert engine.set_layer_visible("Ground", False).ok
    assert engine.set_layer_visible("Not a layer", True).ok is False
    state = engine.capture_export_state()
    engine.restore_export_state({**state, "export_state": "idle", "project_path": "maps/restored.otbm"})
    assert engine.get_map_metadata().source_path == "maps/restored.otbm"
    assert engine.get_status().export_state == "idle"
    assert engine.get_assets()["official_appearances"] is True
