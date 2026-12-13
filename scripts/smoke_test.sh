#!/usr/bin/env bash
# Smoke-test end-to-end para el pipeline RME-DSL-1.0
# Ejecuta: DB → dataset.jsonl → RME-DSL-1.0 → validación → ejecución MCP

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKSPACE_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

cd "$WORKSPACE_ROOT"

echo "========================================"
echo "  RME-DSL-1.0 Smoke Test End-to-End"
echo "========================================"
echo ""

# Paso 1: Verificar que materials.db existe
echo "[1/6] Verificando materials.db..."
if [ ! -f "resources/materials/materials.db" ] && [ ! -f "resources/data-15.33/materials.db" ]; then
    echo "ERROR: No se encontró materials.db"
    exit 1
fi
echo "  OK: materials.db encontrado"

# Paso 2: Verificar que el catálogo de brushes carga
echo "[2/6] Verificando catálogo de brushes..."
python -c "
from rme_alpha.brushes_catalog import BrushesCatalog
cat = BrushesCatalog()
cat.load()
brushes = cat.get_all_brushes()
print(f"  OK: {len(brushes)} brushes cargados")
assert len(brushes) > 0, "No hay brushes"
assert 'void' in brushes, 'Brush void no encontrado'
"
echo "  OK: Catálogo de brushes funcional"

# Paso 3: Verificar que el validador DSL funciona
echo "[3/6] Verificando validador DSL..."
python -c "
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
assert ok, f"DSL válido rechazado: {errs}"

dsl_invalido = {'dsl': 'WRONG', 'meta': {}, 'layers': {}}
ok, errs = v.validate(dsl_invalido)
assert not ok, "DSL inválido debería ser rechazado"
assert len(errs) > 0
print("  OK: Validador DSL funcional")
"
echo "  OK: Validador DSL funcional"

# Paso 4: Verificar que el ejecutor DSL funciona
echo "[4/6] Verificando ejecutor DSL..."
python -c "
from rme_alpha.dsl_executor import execute_dsl, MCPClient
from rme_alpha.brushes_catalog import BrushesCatalog
cat = BrushesCatalog()
cat.load()

calls = []
def fake_paint_ground(brush, coverage):
    calls.append(('paint_ground', brush, coverage))
    return {'painted': True}

mcp = MCPClient()
mcp.register('paint_ground', fake_paint_ground)

dsl = {
    'dsl': 'RME-DSL-1.0',
    'meta': {'biome': 'swamp_dark', 'style_profile': 'classic_tibia', 'chunk_size': [16, 16]},
    'layers': {
        'ground': {'primary_brush': 'void', 'secondary_brushes': []},
        'spawns': {'profile': 'balanced', 'level_range': [1, 10], 'creatures': ['Swamp Troll']},
    },
}
report = execute_dsl(dsl, catalog=cat, mcp_client=mcp)
assert report['success'], f"Ejecución falló: {report["errors"]}"
assert len(calls) > 0, "No se ejecutaron operaciones MCP"
print(f"  OK: {len(report["executed_layers"])} capas ejecutadas, {len(calls)} operaciones MCP")
"
echo "  OK: Ejecutor DSL funcional"

# Paso 5: Verificar pipeline completo DB → dataset.jsonl
echo "[5/6] Verificando pipeline DB → dataset.jsonl..."
python -c "
import sys, os, json, tempfile
sys.path.insert(0, ".")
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
assert count == 1, f"Esperaba 1 registro, obtuve {count}"

with open(tmp_path, 'r') as f:
    line = f.readline()
    record = json.loads(line)
    assert record['messages'][0]['role'] == 'system'
    assert record['messages'][1]['role'] == 'user'
    assert record['messages'][2]['role'] == 'assistant'
    assert 'RME-DSL-1.0' in record['messages'][2]['content']

os.unlink(tmp_path)
print(f"  OK: {count} registro(s) exportado(s) a JSONL ChatML")
"
echo "  OK: Pipeline DB → dataset.jsonl funcional"

# Paso 6: Verificar integración con mcp_server_bridge y generation_integration
echo "[6/6] Verificando integración con MCP bridge y generation_integration..."
python -c "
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
"
echo "  OK: Integración MCP bridge y generation_integration funcional"

echo ""
echo "========================================"
echo "  SMOKE TEST COMPLETADO: TODOS LOS PASOS"
echo "  PASARON"
echo "========================================"
