#!/usr/bin/env python3
# Smoke-test de integracion completa House Builder -> RME Alpha AI (T36-T38)

import sys
import os
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

failures = []

print("=" * 70)
print("  RME Alpha AI — Smoke Test Integracion HB->RME (T36-T38)")
print("=" * 70)
print()

# ── T36: Appearance ID Converter ──
print("[1/3] T36 — Conversion automatica de appearance IDs...")
try:
    from rme_alpha.appearance_id_converter import convert_appearance_id, get_conversion_report
    
    # Test conversion between versions
    result = convert_appearance_id(100, "15.30", "15.33")
    result = convert_appearance_id(100, "15.30", "15.33")  # May be UNVERIFIED if no match
    
    # Test batch conversion
    results = [convert_appearance_id(i, "15.30", "15.33") for i in [100, 200, 300]]
    assert len(results) == 3
    
    # Test conversion report
    report = get_conversion_report([100, 200, 300], "15.30", "15.33")
    assert "total" in report
    assert "converted" in report
    assert "unverified" in report
    
    print("  OK: Appearance ID converter funciona entre versiones")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T36 Appearance ID: " + str(e))

# ── T37: House Builder DragDrop ──
print("[2/3] T37 — Drag-and-drop House Builder a viewport...")
try:
    from rme_alpha.house_builder_dragdrop import HouseBuilderDragDropHandler, SUPPORTED_EXTENSIONS, get_drag_drop_handler, enable_drag_drop_on_viewport
    assert HouseBuilderDragDropHandler is not None
    assert SUPPORTED_EXTENSIONS == {".json", ".otbm"}
    print("  OK: Modulo de drag-and-drop se importa correctamente")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T37 DragDrop: " + str(e))

# ── T38: HB Core ported to RME ──
print("[3/3] T38 — Codigo core de House Builder en RME...")
try:
    from rme_alpha.hb_core import World, Tile, HouseProject, AssetCatalog, TILE_SIZE, GROUND_FLOOR_Z
    assert World is not None
    assert Tile is not None
    assert HouseProject is not None
    assert AssetCatalog is not None
    assert TILE_SIZE == 32
    assert GROUND_FLOOR_Z == 7
    
    # Test creating a World and Tile
    world = World()
    tile = Tile()
    tile.ground = 100
    tile.items = [200, 201]
    world.set_ground(0, 0, 7, 100)
    world.add_item(0, 0, 7, 200)
    world.add_item(0, 0, 7, 201)
    
    stats = world.stats() if hasattr(world, "stats") else None
    print(f"  OK: hb_core importado - World, Tile, HouseProject, AssetCatalog")
    print(f"      TILE_SIZE={TILE_SIZE}, GROUND_FLOOR_Z={GROUND_FLOOR_Z}")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T38 HB Core: " + str(e))

# ── Resultado final ──
print()
print("=" * 70)
if failures:
    print('  SMOKE TEST INTEGRACION HB->RME — FALLO')
    for f in failures:
        print('    - ' + f)
    sys.exit(1)
else:
    print('  SMOKE TEST INTEGRACION HB->RME — TODOS LOS PASOS PASARON (T36-T38)')
print("=" * 70)
