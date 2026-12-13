#!/usr/bin/env python3
# Smoke-test end-to-end para integracion House Builder -> RME Alpha AI (T31-T34)

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

failures = []

print("=" * 70)
print("RME Alpha AI - Brush Diagnostico (T42)")
print("=" * 70)
print()

# 1. Check brush catalog
print("[1/5] Verificando catalogo de brushes...")
try:
    from rme_alpha.brushes_catalog import BrushesCatalog, UNVERIFIED
    cat = BrushesCatalog()
    cat.load()
    brushes = cat.get_all_brushes()
    print("   Brushes cargados: " + str(len(brushes)))

    # Check brush types
    from collections import Counter
    types = Counter(brushes.values())
    print("   Tipos de brush: " + str(dict(types)))

    # Check for unverified items
    raw_items = cat.get_raw_item_ids()
    print("   Items RAW (sin brush): " + str(len(raw_items)))

    # Test lookup for common brushes
    test_ids = [100, 200, 300, 16316, 4635, 618, 309, 16317, 407]
    print("   Lookup de items de prueba:")
    for iid in test_ids:
        name, btype = cat.lookup(iid)
        print("      item_id=" + str(iid) + " -> brush=" + name + ", type=" + btype)
except Exception as e:
    print("   ERROR: " + str(e))

# 2. Check brush_state
print("\n[2/5] Verificando brush_state...")
try:
    from widgets.brush_state import BrushState, RME_BRUSH_FOOTPRINTS
    bs = BrushState()
    print("   Categoria inicial: " + str(bs.category))
    print("   Tileset inicial: " + str(bs.tileset))
    print("   Sprite inicial: " + str(bs.sprite))
    print("   Brush size inicial: " + str(bs._brush_size))
    print("   Brush type inicial: " + str(bs._brush_type))

    # Check to_brush_data output
    bd = bs.to_brush_data()
    print("   BrushData.tile_id: " + str(bd.tile_id))
    print("   BrushData.brush_type: " + str(bd.brush_type))
    print("   BrushData.items: " + str(bd.items))
except Exception as e:
    print("   ERROR: " + str(e))

# 3. Check map_scene paint validation logic
print("\n[3/5] Verificando logica de validacion de paint en map_scene...")
try:
    # Simulate the validation logic from map_scene.py line 3147
    semantic_without_sprite = {
        "optional-border", "pz", "no-pvp", "logout", "pvp", "house",
        "house-exit", "waypoint", "zone", "monster", "npc",
        "spawn-monster", "spawn-npc",
        "door-normal", "door-locked", "door-magic", "door-quest",
        "door-hatch", "window-normal",
    }

    # Test with no tile_id (should be rejected)
    class MockBrush:
        def __init__(self, tile_id, brush_type, tileset_id=None):
            self.tile_id = tile_id
            self.brush_type = brush_type
            self.tileset_id = tileset_id

    test_cases = [
        (None, "ground"),
        (None, "wall"),
        (100, "ground"),
        (200, "doodad"),
        (None, "door-normal"),
    ]

    for tile_id, btype in test_cases:
        brush = MockBrush(tile_id, btype)
        would_pass = brush.tile_id is not None or brush.brush_type in semantic_without_sprite
        status = "PASS" if would_pass else "REJECT"
        print("   tile_id=" + str(tile_id) + ", brush_type=" + btype + " -> " + status)
except Exception as e:
    print("   ERROR: " + str(e))

# 4. Check materials.db for brush data
print("\n[4/5] Verificando materials.db para datos de brushes...")
try:
    import sqlite3
    db_paths = [
        "resources/materials/materials.db",
        "resources/data-15.33/materials.db",
        "resources/data-15.30/materials.db",
    ]
    db_path = None
    for p in db_paths:
        if os.path.exists(p):
            db_path = p
            break

    if db_path:
        conn = sqlite3.connect(db_path)
        cur = conn.cursor()

        # Check brushes table
        cur.execute("SELECT COUNT(*) FROM brushes")
        print("   Brushes en materials.db: " + str(cur.fetchone()[0]))

        # Check brush types
        cur.execute("SELECT type, COUNT(*) FROM brushes GROUP BY type")
        print("   Brush types: " + str(dict(cur.fetchall())))

        # Check brush_items
        cur.execute("SELECT COUNT(*) FROM brush_items")
        print("   brush_items entries: " + str(cur.fetchone()[0]))

        # Check tilesets
        cur.execute("SELECT COUNT(*) FROM tilesets")
        print("   Tilesets en materials.db: " + str(cur.fetchone()[0]))

        conn.close()
    else:
        print("   materials.db no encontrado")
except Exception as e:
    print("   ERROR: " + str(e))

# 5. Summary of likely issues
print("\n[5/5] Resumen de problemas probables:")
print("   1. No hay brush seleccionado por defecto al iniciar")
print("   2. El usuario debe seleccionar un sprite específico en SpriteGrid")
print("   3. Si tile_id es None y brush_type no está en semantic_without_sprite, paint se rechaza")
print("   4. Algunos brushes pueden tener tile_id invalido o no existente en materials.db")
print("   5. La validación de ground/wall puede rechazar pintar en tiles incorrectos")

print("\n" + "=" * 70)
print("Diagnostico T42 completado")
print("=" * 70)
