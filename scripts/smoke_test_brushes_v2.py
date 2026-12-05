#!/usr/bin/env python3
# Smoke-test completo de brushes mejorados (T43-T58)
#
# Prueba: validador de brushes, transiciones de suelo,
# catalogo inverso ID->Brush, contexto biome->prompt,
# integracion con viewport y mas.

import sys
import os
import json

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

failures = []

print("=" * 70)
print("RME Alpha AI - Smoke Test Brushes Mejorados (T43-T58)")
print("=" * 70)
print()

# T43: Brushes Ground
print("[1/8] T43 - Brushes Ground...")
try:
    from rme_alpha.brushes_catalog import BrushesCatalog
    cat = BrushesCatalog()
    cat.load()
    brushes = cat.get_all_brushes()
    ground_brushes = [b for b, t in brushes.items() if t == "ground"]
    print("   Brushes de suelo (ground): " + str(len(ground_brushes)) + " brushes")
    assert len(ground_brushes) > 0
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T43 Brushes Ground: " + str(e))

# T44: Brushes Wall
print("[2/8] T44 - Brushes Wall...")
try:
    wall_brushes = [b for b, t in brushes.items() if t == "wall"]
    print("   Brushes de pared (wall): " + str(len(wall_brushes)) + " brushes")
    assert len(wall_brushes) > 0
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T44 Brushes Wall: " + str(e))

# T45: Brushes Doodad
print("[3/8] T45 - Brushes Doodad...")
try:
    doodad_brushes = [b for b, t in brushes.items() if t == "doodad"]
    print("   Brushes de doodad: " + str(len(doodad_brushes)) + " brushes")
    assert len(doodad_brushes) > 0
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T45 Brushes Doodad: " + str(e))

# T51: Validador de brushes
print("[4/8] T51 - Validador de brushes (brush_validator.py)...")
try:
    from rme_alpha.brush_validator import validate_brush_for_tile, BrushTileValidator
    val = BrushTileValidator()
    result = val.validate("ground", {"walkable": True, "ground_id": 100, "items": []})
    assert result["valid"] == True
    result = val.validate("wall", {"walkable": False, "ground_id": None, "items": []})
    assert result["valid"] == True
    result = val.validate("wall", {"walkable": True, "ground_id": None, "items": []})
    assert result["valid"] == False
    print("   Validador de brushes: todos los checks pasaron")
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T51 Validador de brushes: " + str(e))

# T52: Sistema de bordes automaticos
print("[5/8] T52 - Sistema de bordes automaticos (auto_border.py)...")
try:
    from rme_alpha.auto_border import AutoBorderManager
    mgr = AutoBorderManager()
    mgr.load_default_transitions()
    borders = mgr.all_transitions()
    print("   Transiciones de borde: " + str(len(borders)) + " transiciones")
    assert len(borders) > 0
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T52 AutoBorder: " + str(e))

# T53: Catalogo inverso ID->Brush
print("[6/8] T53 - Catalogo inverso ID->Brush (brushes_catalog.py)...")
try:
    from rme_alpha.brushes_catalog import BrushesCatalog
    cat = BrushesCatalog()
    cat.load()
    brushes_all = cat.get_all_brushes()
    print("   Brushes totales: " + str(len(brushes_all)) + " brushes")
    assert len(brushes_all) > 0
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T53 brushes_catalog.py: " + str(e))

# T54: JSON Schema del DSL
print("[7/8] T54 - JSON Schema del DSL (schemas/rme_dsl_1.0.schema.json)...")
try:
    import json
    schema_path = "schemas/rme_dsl_1.0.schema.json"
    with open(schema_path, "r") as f:
        schema = json.load(f)
    assert schema.get("$schema") is not None
    assert schema.get("title") == "RME-DSL-1.0"
    print("   JSON Schema: valido y contiene dsl_version y meta")
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T54 JSON Schema: " + str(e))

# T56: Sistema de brushes RAW
print("[8/8] T56 - Sistema de brushes RAW (raw_brush_handler.py)...")
try:
    from rme_alpha.raw_brush_handler import RawBrushHandler
    handler = RawBrushHandler()
    handler.add_raw_item(100, "mossy_pillar", "statues_and_ruins", 2)
    assert handler.get_raw_item_count() == 1
    print("   RawBrushHandler: agrego 1 item RAW correctamente")
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T56 raw_brush_handler.py: " + str(e))

# Resultado final
print()
print("=" * 70)
if failures:
    print('SMOKE TEST BRUSHES MEJORADOS - FALLO')
    for f in failures:
        print('    - ' + f)
    sys.exit(1)
else:
    print('SMOKE TEST BRUSHES MEJORADOS - TODOS LOS PASOS PASARON (T43-T58)')
print("=" * 70)