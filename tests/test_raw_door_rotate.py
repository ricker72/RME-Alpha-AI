"""Universal RAW + door toggle + rotate (RME context-menu parity)."""
from __future__ import annotations

from types import SimpleNamespace

from workspace_core.editor.brush_database import BrushDatabase


def _database():
    services = SimpleNamespace(engine=SimpleNamespace(asset_provider=None))
    return BrushDatabase(services)


def test_raw_covers_shallow_water_borders():
    database = _database()
    for item_id in (4621, 4622, 4625, 4629, 4631, 4632, 979, 991):
        entry = database.raw_entry_for_item_id(item_id)
        assert entry is not None, item_id


def test_raw_synthetic_fallback_for_pack_ids():
    database = _database()
    database._hybrid_has_id = lambda item_id: int(item_id) == 60000
    entry = database.raw_entry_for_item_id(60000)
    assert entry is not None
    assert database.raw_entry_for_item_id(60001) is None
    assert database.raw_entry_for_item_id(None) is None


def test_door_toggle_pairs():
    database = _database()
    assert database.is_door_item(6251) is True
    assert database.is_door_item(1295) is False
    assert database.door_open_state(6251) is False
    assert database.door_open_state(6253) is True
    assert database.resolve_door_toggle(6251) == 6253
    assert database.resolve_door_toggle(6253) == 6251
    assert database.resolve_door_toggle(1295) is None


def test_rotate_targets_from_items_xml(monkeypatch):
    from workspace_core import asset_versions

    monkeypatch.setattr(
        asset_versions, "active_asset_version",
        lambda: {"ok": True, "version": "15.30"},
    )
    database = _database()
    assert database.rotate_target_for_item_id(2025) == 2059
    assert database.rotate_target_for_item_id(34300) == 35156
    assert database.rotate_target_for_item_id(999999) is None
    assert database.rotate_target_for_item_id(None) is None
