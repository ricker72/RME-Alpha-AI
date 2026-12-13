#!/usr/bin/env python3
# Smoke-test end-to-end para integracion House Builder -> RME Alpha AI (T31-T34)

import sys
import os
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

failures = []

print("=" * 70)
print("  RME Alpha AI - Smoke Test House Builder Integration (T31-T34)")
print("=" * 70)
print()

# T31: House Builder Adapter
print("[1/4] T31 - House Builder Adapter (World <-> TileState)...")
try:
    from rme_alpha.house_builder_adapter import HouseBuilderAdapter
    world = {"tiles": {(0, 0, 7): {"ground": 100, "items": [200, 201]}, (1, 0, 7): {"ground": 100}, (0, 1, 7): {"ground": 101, "items": [300]}}}
    tss = HouseBuilderAdapter.world_to_tile_states(world, 10, 20, 7)
    assert len(tss) == 3
    assert tss[0].coord.x == 10
    assert tss[0].ground_id == 100
    assert tuple(tss[0].items) == (200, 201)
    json_str = HouseBuilderAdapter.world_to_json(world, "Test House", "Swamp", "Test notes")
    data = json.loads(json_str)
    assert data["format"] == "house-builder-exchange"
    assert len(data["tiles"]) == 3
    world2 = HouseBuilderAdapter.json_to_world(json_str, 0, 0, 0)
    assert len(world2["tiles"]) == 3
    snap = HouseBuilderAdapter.world_to_clipboard_snapshot(world, 0, 0, 0, "Test")
    assert snap["tile_count"] == 3
    print("  OK: Adapter convierte World <-> TileState <-> JSON correctamente")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T31 Adapter: " + str(e))

# T32: House Builder Dock
print("[2/4] T32 - House Builder Dock Panel...")
try:
    from rme_alpha.house_builder_dock import HouseBuilderDock, HB_DEFAULT_PATHS
    assert HouseBuilderDock is not None
    assert len(HB_DEFAULT_PATHS) >= 2
    print("  OK: HouseBuilderDock se importa correctamente")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T32 Dock: " + str(e))

# T33: MainWindow Registration
print("[3/4] T33 - Registro en mainwindow.py...")
try:
    mw_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "mainwindow.py")
    with open(mw_path, "r") as f:
        mw_content = f.read()
    assert "from rme_alpha.house_builder_dock import HouseBuilderDock" in mw_content
    assert "_house_builder_dock" in mw_content
    assert "_open_house_builder" in mw_content
    assert "House Builder" in mw_content
    print("  OK: mainwindow.py tiene import, dock, menu y metodo _open_house_builder")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T33 MainWindow: " + str(e))

# T34: Clipboard Copy/Paste
print("[4/4] T34 - Clipboard Copy/Paste HB <-> RME...")
try:
    from rme_alpha.house_builder_adapter import HouseBuilderAdapter
    from workspace_core.interfaces import TileCoord, TileState
    from workspace_core.editor.clipboard_engine import ClipboardBuffer, ClipboardSnapshot, ClipboardEntry, TileStateSnapshot
    world = {"tiles": {(0, 0, 7): {"ground": 100, "items": [200]}, (1, 1, 7): {"ground": 101, "items": [201, 202]}}}
    snap = HouseBuilderAdapter.world_to_clipboard_snapshot(world, 5, 5, 7, "TestMap")
    assert snap["tile_count"] == 2
    entries = []
    min_x, min_y, min_z = snap["bounds"][0], snap["bounds"][1], snap["bounds"][2]
    for entry in snap["entries"]:
        ts = TileState(coord=TileCoord(entry["relative_x"] + min_x, entry["relative_y"] + min_y, entry["relative_z"] + min_z), ground_sprite=None, item_count=len(entry["snapshot"].get("items", [])), walkable=entry["snapshot"].get("ground_id") is not None, ground_id=entry["snapshot"].get("ground_id"), items=tuple(entry["snapshot"].get("items", [])), flags=entry["snapshot"].get("flags", 0))
        ce = ClipboardEntry(source_coord=TileCoord(0, 0, 0), relative_x=entry["relative_x"], relative_y=entry["relative_y"], relative_z=entry["relative_z"], snapshot=TileStateSnapshot.from_tile_state(ts))
        entries.append(ce)
    clipboard = ClipboardBuffer()
    snapshot_obj = ClipboardSnapshot(entries=tuple(entries), metadata=None)
    clipboard.store(snapshot_obj)
    assert clipboard.has_data
    assert clipboard.snapshot.tile_count == 2
    target_states = clipboard.snapshot.tile_states_for_target(TileCoord(100, 200, 7))
    assert len(target_states) == 2
    assert target_states[0].coord.x == 100
    assert target_states[1].coord.x == 101
    print("  OK: Clipboard copy/paste HB <-> RME funciona correctamente")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T34 Clipboard: " + str(e))

print()
print("=" * 70)
if failures:
    print("  SMOKE TEST HOUSE BUILDER - FALLO")
    for f in failures:
        print("    - " + f)
    sys.exit(1)
else:
    print("  SMOKE TEST HOUSE BUILDER - TODOS LOS PASOS PASARON (T31-T34)")
print("=" * 70)
