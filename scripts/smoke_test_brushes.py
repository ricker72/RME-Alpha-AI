#!/usr/bin/env python3
# Smoke-test para el sistema de brushes de RME Alpha AI (T43-T48)

import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

failures = []

print("=" * 70)
print("RME Alpha AI - Smoke Test Brushes (T43-T48)")
print("=" * 70)
print()

# ── T43: BrushState default brush ──
print("[1/5] T43 - BrushState default brush...")
try:
    from widgets.brush_state import BrushState
    bs = BrushState()
    bd = bs.to_brush_data()
    assert bd.tile_id is not None, "tile_id no debería ser None"
    assert bd.brush_type is not None, "brush_type no debería ser None"
    print("   OK: BrushState inicializa con brush por defecto")
    print("      tile_id=" + str(bd.tile_id) + ", brush_type=" + str(bd.brush_type))
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T43 BrushState: " + str(e))

# ── T44: Wall brush ──
print("[2/5] T44 - Wall brush import...")
try:
    from workspace_core.brushes.wall_brush import WallBrush
    assert WallBrush is not None
    print("   OK: WallBrush se importa correctamente")
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T44 WallBrush: " + str(e))

# ── T45: Doodad brush ──
print("[3/5] T45 - Doodad brush import...")
try:
    from workspace_core.brushes.doodad_brush import DoodadBrush
    assert DoodadBrush is not None
    print("   OK: DoodadBrush se importa correctamente")
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T45 DoodadBrush: " + str(e))

# ── T46: Carpet/Table brushes ──
print("[4/5] T46 - Carpet/Table brushes import...")
try:
    from workspace_core.brushes.carpet_brush import CarpetBrush
    from workspace_core.brushes.table_brush import TableBrush
    assert CarpetBrush is not None
    assert TableBrush is not None
    print("   OK: CarpetBrush y TableBrush se importan correctamente")
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T46 Carpet/Table: " + str(e))

# ── T47: Random/Replace brushes ──
print("[5/5] T47 - Random/Replace brushes import...")
try:
    from workspace_core.brushes.random_brush import RandomBrush
    from workspace_core.brushes.replace_brush import ReplaceBrush
    assert RandomBrush is not None
    assert ReplaceBrush is not None
    print("   OK: RandomBrush y ReplaceBrush se importan correctamente")
except Exception as e:
    print("   ERROR: " + str(e))
    failures.append("T47 Random/Replace: " + str(e))

# ── Resultado final ──
print()
print("=" * 70)
if failures:
    print('SMOKE TEST BRUSHES - FALLO')
    for f in failures:
        print('    - ' + f)
    sys.exit(1)
else:
    print('SMOKE TEST BRUSHES - TODOS LOS PASOS PASARON (T43-T47)')
print("=" * 70)
