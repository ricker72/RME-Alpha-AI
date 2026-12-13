# scripts/smoke_test_cipsoft.py
#!/usr/bin/env python3
# Smoke-test end-to-end para funcionalidades CipSoft (T21-T28)
# Prueba: biomas jerárquicos, zonificación urbana, plantillas estructurales,
# transiciones de suelo, ecosistema de spawns, reachability, preview layer,
# bucle de retroalimentación humana.

import sys
import os
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

failures = []

print("=" * 70)
print("  RME Alpha AI — Smoke Test Nivel CipSoft (T21-T28)")
print("=" * 70)
print()

# ── T21: Biome definitions ──
print("[1/8] T21 — Biome definitions jerárquica...")
try:
    from rme_alpha.biome_definitions import BiomeDefinitions, normalize_biome
    cat = BiomeDefinitions()
    assert cat.has('swamp_dark')
    bd = cat.get('swamp_dark')
    assert bd.ground_primary == 'dark_swamp'
    assert bd.parent_biome == 'swamp'
    norm = normalize_biome('swamp_dark', cat)
    assert norm['name'] == 'Swamp Dark'
    print("  OK: Biome definitions funcionan (herencia padre->hijo)")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T21 Biome definitions: " + str(e))

# ── T22: Urban zoning ──
print("[2/8] T22 — Urban zoning templates...")
try:
    from rme_alpha.urban_zoning import (
        generate_tibian_city, generate_venore_style_city,
        city_layout_to_dsl_meta, URBAN_ZONES,
    )
    assert len(URBAN_ZONES) >= 9
    city = generate_tibian_city('TestCity', 64, 64)
    assert len(city.zones) >= 3
    layers = city.to_dsl_layers()
    assert 'ground' in layers
    assert 'structures' in layers
    meta = city_layout_to_dsl_meta('TestCity', 'city', city)
    assert meta['town'] == 'TestCity'
    print("  OK: Urban zoning genera ciudades con zonas funcionales")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T22 Urban zoning: " + str(e))

# ── T23: Structural templates ──
print("[3/8] T23 — Structural templates library...")
try:
    from rme_alpha.structural_templates import (
        TemplateLibrary, place_structure, StructuralTemplate,
    )
    lib = TemplateLibrary()
    assert len(lib.list_ids()) >= 7
    assert lib.has('bridge_wood_10x3')
    assert lib.has('temple_small_12x12')
    assert lib.has('ship_wood_6x4')
    layers = {'ground': {'primary_brush': 'grass', 'secondary_brushes': []},
              'structures': [], 'nature_and_doodads': []}
    layers = place_structure(layers, 'temple_small_12x12', 10, 10, lib)
    assert len(layers['structures']) > 0
    print(f"  OK: {len(lib.list_ids())} plantillas estructurales (puentes, templos, varcos, torres, mazmorras, casas)")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T23 Structural templates: " + str(e))

# ── T24: Ground transitions ──
print("[4/8] T24 — Ground transitions DSL...")
try:
    from rme_alpha.ground_transitions import (
        GroundTransitionManager, build_ground_layer,
    )
    manager = GroundTransitionManager()
    manager.load()
    assert len(manager.all_transitions()) > 0
    tb = manager.get_transition_brush('venore_swamp', 'grass', 'all')
    assert tb is not None
    ground = build_ground_layer('venore_swamp',
                                secondary_brushes=[{'brush': 'grass', 'coverage': 0.25}],
                                manager=manager)
    assert ground['primary_brush'] == 'venore_swamp'
    assert 'transitions' in ground
    print(f"  OK: {len(manager.all_transitions())} transiciones de suelo cargadas")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T24 Ground transitions: " + str(e))

# ── T25: Spawn ecosystem ──
print("[5/8] T25 — Ecosistema de spawns con dificultad...")
try:
    from rme_alpha.spawn_ecosystem import SpawnEcosystem
    eco = SpawnEcosystem(seed=42)
    spawns = eco.get_spawns_for_biome('swamp_dark', 'balanced')
    assert len(spawns) > 0
    spawn = eco.get_spawn_for_level('swamp_dark', 30, 'balanced')
    assert spawn is not None
    layer = eco.generate_spawn_layer('swamp_dark', 'balanced', 16, 16)
    assert len(layer) > 0
    dsl_spawns = eco.to_dsl_spawns('swamp_dark', 'balanced')
    assert 'profile' in dsl_spawns
    assert 'creatures' in dsl_spawns
    print(f"  OK: Spawns para {len(spawns)} criaturas, perfil balanced, nivel {dsl_spawns['level_range']}")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T25 Spawn ecosystem: " + str(e))

# ── T26: Reachability ──
print("[6/8] T26 — Reachability validator...")
try:
    from rme_alpha.reachability import ReachabilityValidator, validate_dsl_reachability
    validator = ReachabilityValidator()
    grid = [['grass' for _ in range(10)] for _ in range(10)]
    result = validator.validate_grid(grid, 0, 0)
    assert result['reachable'] == True
    # Con muro
    grid2 = [['grass' for _ in range(10)] for _ in range(10)]
    for y in range(10):
        grid2[y][5] = 'stone_wall'
    result2 = validator.validate_grid(grid2, 0, 0)
    assert result2['reachable'] == False
    assert len(result2['unreachable_zones']) > 0
    print(f"  OK: Reachability detecta zonas inaccesibles ({len(result2['unreachable_cells'])} celdas, {len(result2['unreachable_zones'])} zonas)")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T26 Reachability: " + str(e))

# ── T27: Preview layer ──
print("[7/8] T27 — Preview layer (no mutar mapa)...")
try:
    from rme_alpha.preview_layer import create_preview, preview_and_validate
    preview = create_preview(16, 16)
    dsl_layers = {
        'ground': {'primary_brush': 'muddy_floor', 'secondary_brushes': []},
        'structures': [],
        'spawns': {'profile': 'balanced', 'level_range': [1, 10], 'creatures': []},
    }
    result = preview.apply_dsl(dsl_layers, validate_reachability=True)
    assert result['valid'] == True
    render = preview.get_render_data()
    assert render is not None
    assert render['applied'] == False
    target_map = {'layers': {}}
    commit = preview.commit(target_map)
    assert commit['success'] == True
    assert preview.is_applied() == True
    print("  OK: Preview layer aplica DSL, valida reachability, hace commit")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T27 Preview layer: " + str(e))

# ── T28: Human feedback ──
print("[8/8] T28 — Bucle de retroalimentación humana...")
try:
    import tempfile
    tmp_db = tempfile.mktemp(suffix='.sqlite3')
    from rme_alpha.human_feedback import HumanFeedbackLoop
    loop = HumanFeedbackLoop(tmp_db)
    dsl_snap = {'dsl': 'RME-DSL-1.0', 'meta': {'biome': 'swamp_dark'}, 'layers': {}}
    fid = loop.add_feedback(
        map_id='cipsoft_test_map',
        user_rating=5,
        comment='Mapa excelente, buen diseño',
        tags=['excelente', 'buen_diseno'],
        dsl_snapshot=dsl_snap,
        biome='swamp_dark',
        profile='balanced',
    )
    assert fid is not None
    avg = loop.get_average_rating('swamp_dark', 'balanced')
    assert avg == 5.0
    adjustments = loop.get_learned_adjustments('swamp_dark', 'balanced')
    assert adjustments['total_ratings'] == 1
    try:
        os.unlink(tmp_db)
    except Exception:
        pass
    print(f"  OK: Feedback almacenado, calificación promedio {avg}, reglas aprendidas")
except Exception as e:
    print(f"  ERROR: {e}")
    failures.append("T28 Human feedback: " + str(e))

# ── Resultado final ──
print()
print("=" * 70)
if failures:
    print("  SMOKE TEST CIP SOFT — FALLÓ")
    for f in failures:
        print("    - " + f)
    sys.exit(1)
else:
    print("  SMOKE TEST CIP SOFT — TODOS LOS PASOS PASARON (T21-T28)")
print("=" * 70)
