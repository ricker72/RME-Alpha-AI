#!/usr/bin/env python3
# Smoke-test end-to-end para el pipeline RME-DSL-1.0
# Ejecuta: DB -> dataset.jsonl -> RME-DSL-1.0 -> validación -> ejecución MCP

import sys
import os
import json
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

print("=" * 60)
print("  RME-DSL-1.0 Smoke Test End-to-End")
print("=" * 60)
print()

failures = []

# Paso 1: Verificar que materials.db existe
print("[1/6] Verificando materials.db...")
db_found = False
for db_path in ['resources/materials/materials.db', 'resources/data-15.33/materials.db', 'resources/data-15.30/materials.db']:
    if os.path.exists(db_path):
        db_found = True
        break
if not db_found:
    print("  ERROR: No se encontró materials.db")
    failures.append("materials.db no encontrado")
else:
    print("  OK: materials.db encontrado")

# Paso 2: Verificar que el catálogo de brushes carga
print("[2/6] Verificando catálogo de brushes...")
try:
    from rme_alpha.brushes_catalog import BrushesCatalog
    cat = BrushesCatalog()
    cat.load()
    brushes = cat.get_all_brushes()
    brush_count = len(brushes)
    print("  OK: " + str(brush_count) + " brushes cargados")
    assert brush_count > 0, "No hay brushes"
    assert 'void' in brushes, 'Brush void no encontrado'
except Exception as e:
    print("  ERROR: " + str(e))
    failures.append("Catálogo de brushes: " + str(e))

# Paso 3: Verificar que el validador DSL funciona
print("[3/6] Verificando validador DSL...")
try:
    from rme_alpha.dsl_validator import DSLValidator
    from rme_alpha.brushes_catalog import BrushesCatalog
    cat = BrushesCatalog()
    cat.load()
    v = DSLValidator(cat)
    
    dsl_valido = {
        'dsl': 'RME-DSL-1.0',
        'meta': {'biome': 'swamp_dark', 'style_profile': 'classic_tibia', 'chunk_size': [16, 16]},
        'layers': {
            'ground': {'primary_brush': 'void', 'secondary_brushes': []},
            'spawns': {'profile': 'balanced', 'level_range': [1, 10], 'creatures': ['Swamp Troll']},
        },
    }
    ok, errs = v.validate(dsl_valido)
    assert ok, "DSL válido rechazado: " + str(errs)
    
    dsl_invalido = {'dsl': 'WRONG', 'meta': {}, 'layers': {}}
    ok, errs = v.validate(dsl_invalido)
    assert not ok, "DSL inválido debería ser rechazado"
    assert len(errs) > 0
    print("  OK: Validador DSL funcional")
except Exception as e:
    print("  ERROR: " + str(e))
    failures.append("Validador DSL: " + str(e))

# Paso 4: Verificar que el ejecutor DSL funciona
print("[4/6] Verificando ejecutor DSL...")
try:
    from rme_alpha.dsl_executor import execute_dsl, MCPClient
    from rme_alpha.brushes_catalog import BrushesCatalog
    cat = BrushesCatalog()
    cat.load()
    
    calls = []
    def fake_paint_ground(brush, coverage):
        calls.append(('paint_ground', brush, coverage))
        return {'painted': True}
    def fake_configure_spawns(profile, level_range, creatures, biome):
        calls.append(('configure_spawns', profile, level_range, creatures, biome))
        return {'spawns': profile}
    
    mcp = MCPClient()
    mcp.register('paint_ground', fake_paint_ground)
    mcp.register('configure_spawns', fake_configure_spawns)
    
    dsl = {
        'dsl': 'RME-DSL-1.0',
        'meta': {'biome': 'swamp_dark', 'style_profile': 'classic_tibia', 'chunk_size': [16, 16]},
        'layers': {
            'ground': {'primary_brush': 'void', 'secondary_brushes': []},
            'spawns': {'profile': 'balanced', 'level_range': [1, 10], 'creatures': ['Swamp Troll']},
        },
    }
    report = execute_dsl(dsl, catalog=cat, mcp_client=mcp)
    assert report['success'], "Ejecución falló: " + str(report['errors'])
    assert len(calls) > 0, "No se ejecutaron operaciones MCP"
    layers_count = len(report['executed_layers'])
    calls_count = len(calls)
    print("  OK: " + str(layers_count) + " capas ejecutadas, " + str(calls_count) + " operaciones MCP")
except Exception as e:
    print("  ERROR: " + str(e))
    failures.append("Ejecutor DSL: " + str(e))

# Paso 5: Verificar pipeline completo DB -> dataset.jsonl
print("[5/6] Verificando pipeline DB -> dataset.jsonl...")
try:
    from scripts.db_to_dataset import step1_id_to_brush, step2_reverse_prompt, step3_export_jsonl
    from rme_alpha.brushes_catalog import BrushesCatalog
    
    cat = BrushesCatalog()
    cat.load()
    
    chunks = [{
        'chunk_id': 1,
        'meta': {'biome': 'swamp_dark', 'style_profile': 'classic_tibia', 'chunk_size': [16, 16]},
        'layers': {'ground': {'primary_brush': 'muddy_floor', 'secondary_brushes': [{'brush': 'swamp_water', 'coverage': 0.25}]}},
        'items': [{'item_id': 100}, {'item_id': 1}],
    }]
    
    chunks = step1_id_to_brush(chunks, cat)
    chunks = step2_reverse_prompt(chunks)
    
    with tempfile.NamedTemporaryFile(mode='w', suffix='.jsonl', delete=False) as f:
        tmp_path = f.name
    
    count = step3_export_jsonl(chunks, tmp_path)
    assert count == 1, "Esperaba 1 registro, obtuve " + str(count)
    
    with open(tmp_path, 'r') as f:
        line = f.readline()
        record = json.loads(line)
        assert record['messages'][0]['role'] == 'system'
        assert record['messages'][1]['role'] == 'user'
        assert record['messages'][2]['role'] == 'assistant'
        assert 'RME-DSL-1.0' in record['messages'][2]['content']
    
    os.unlink(tmp_path)
    print("  OK: " + str(count) + " registro(s) exportado(s) a JSONL ChatML")
except Exception as e:
    print("  ERROR: " + str(e))
    failures.append("Pipeline JSONL: " + str(e))

# Paso 6: Verificar integración con mcp_server_bridge y generation_integration
print("[6/6] Verificando integración con MCP bridge y generation_integration...")
try:
    import sys
    sys.path.insert(0, ".")
    from mcp_server_bridge import McpServerBridge
    from generation_integration import dsl_translate_prompt, dsl_validate_and_execute, dsl_generate_system_prompt
    print("  OK: Imports de mcp_server_bridge y generation_integration exitosos")
    
    result = dsl_translate_prompt('Crea un pantano oscuro', biome='swamp_dark')
    assert result['status'] == 'ready'
    assert result['biome'] == 'swamp_dark'
    print("  OK: dsl_translate_prompt funcional")
    
    sp = dsl_generate_system_prompt('swamp_dark')
    assert 'Contexto de brushes' in sp
    print("  OK: dsl_generate_system_prompt funcional")
except Exception as e:
    print("  ERROR: " + str(e))
    failures.append("Integración MCP: " + str(e))

print()
print("=" * 60)
if failures:
    print("  SMOKE TEST FALLÓ:")
    for f in failures:
        print("    - " + f)
    sys.exit(1)
else:
    print("  SMOKE TEST COMPLETADO: TODOS LOS PASOS PASARON")
print("=" * 60)
