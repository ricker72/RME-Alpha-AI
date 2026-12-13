# Build & Testing Skill

> **RME Alpha AI — Skill: Compilación y Pruebas**
>
> Nivel: Especializado  
> Dominio: Compilar, validar y probar el proyecto RME Alpha AI.  
> Basado en: `mcp_build_system.py` (BuildSystem, flujo de 12 pasos), `rme_batch_cli.py` (CLI segura), `pyproject.toml` (configuración pytest), `mcp_server.py` (herramientas de Build & Testing).

---

## 1. Descripción

Esta Skill permite a un agente de IA construir, validar y probar funcionalidades del proyecto RME Alpha AI siguiendo un flujo estructurado de 12 pasos. Incluye ejecución de build seguro vía `rme_batch_cli.py`, ejecución de pruebas con pytest, y ejecución de linters (ruff/flake8).

---

## 2. Objetivo

Permitir que un agente autorizado:

- Ejecute el sistema de construcción inteligente (BuildSystem) con 12 pasos para una instrucción dada.
- Ejecute builds validados a través de la CLI segura (`rme_batch_cli.py`).
- Ejecute el suite de pruebas del proyecto (pytest).
- Ejecute linters (ruff/flake8) si están disponibles.
- Consulte el estado y resultados de operaciones de construcción.

---

## 3. Instrucciones de uso

1. **Para construir una funcionalidad**: usar `rme_execute_build_instruction` con una instrucción en lenguaje natural. El BuildSystem ejecuta 12 pasos automáticamente.
2. **Para validar una especificación CLI**: usar `rme_run_build` con una operación permitida (`open_map`, `planner_query`, `create_proposal`).
3. **Para ejecutar pruebas**: usar `rme_run_tests` sobre `tests/` o un archivo específico.
4. **Para ejecutar linter**: usar `rme_run_linter` (intenta ruff primero, luego flake8).
5. **Para consultar resultados**: usar `rme_get_build_operation`, `rme_get_recent_build_operations`, `rme_get_build_operations_by_status`, `rme_get_build_operation_count`.

---

## 4. Contexto del proyecto

### Flujo de 12 pasos del BuildSystem

| Paso | Descripción |
|---|---|
| 1. Recibir | Instrucción recibida y validada (no vacía). |
| 2. Analizar | Categorizar la solicitud (map, spawn, house, town, waypoint, build, test, validate). |
| 3. Contexto | Obtener estado del proyecto (Core ready, mapa cargado, metadatos del mundo). |
| 4. Identificar archivos | Determinar archivos y módulos afectados según la categoría detectada. |
| 5. Dependencias | Analizar imports de los archivos afectados. |
| 6. Diseñar | Definir el enfoque de solución (certified_path). |
| 7. Generar | Generar cambios propuestos (previa a aplicación). |
| 8. Validar | Verificar compatibilidad (archivos existen, no faltan). |
| 9. Aplicar | Aplicar cambios atómicos (si `auto_apply=true`), con rollback ante fallo. |
| 10. Pruebas | Ejecutar pytest sobre el proyecto. |
| 11. Regresiones | Verificar que no haya regresiones (tests pasaron). |
| 12. Informe | Entregar reporte completo de resultados. |

### Operaciones permitidas en rme_batch_cli.py

| Operación | Descripción |
|---|---|
| `open_map` | Abrir un archivo `.otbm` existente. |
| `planner_query` | Consultar conocimiento del Planner. |
| `create_proposal` | Crear una propuesta semántica de mapa. |

`MAX_REQUEST_CHARS = 4000` para peticiones de planner y create_proposal.

### Configuración de pruebas (`pyproject.toml`)

```
testpaths = ["tests"]
python_files = ["test_*.py"]
addopts = "--tb=short"
markers = ["integration: requiere el Core certificado y un fixture OTBM controlado"]
```

### Tests existentes relacionados con MCP

| Archivo | Descripción |
|---|---|
| `tests/test_mcp_proposal_ownership.py` | Propiedad de propuesta entre clientes MCP (6 tests). |
| `tests/test_mcp_ipc_security.py` | Seguridad del puente IPC (4 tests). |
| `tests/test_mcp_ipc_certified_integration.py` | Integración con Core certificado (opt-in, requiere `RME_RUN_CERTIFIED_INTEGRATION=1`). |

---

## 5. Procedimientos

### 5.1 Ejecutar una instrucción de construcción

```json
{
  "name": "rme_execute_build_instruction",
  "arguments": {
    "instruction": "Añadir un nuevo tile de ground en el área norte del mapa",
    "auto_apply": false
  }
}
```

El BuildSystem ejecuta los 12 pasos y devuelve `operation_id`, `status`, `steps`, `files_affected`, `changes_summary`, `errors`, `duration_ms`.

### 5.2 Ejecutar un build validado

```json
{
  "name": "rme_run_build",
  "arguments": {
    "operation": "create_proposal",
    "request": "Proponer un cambio seguro en el mapa de Venore"
  }
}
```

La operación debe ser una de: `open_map`, `planner_query`, `create_proposal`.

### 5.3 Ejecutar pruebas

```json
{
  "name": "rme_run_tests",
  "arguments": {
    "path": "tests/test_mcp_proposal_ownership.py"
  }
}
```

Sin `path`, ejecuta todo `tests/`.

### 5.4 Ejecutar linter

```json
{
  "name": "rme_run_linter",
  "arguments": {
    "path": "mcp_server.py"
  }
}
```

Intenta `ruff check` primero, luego `flake8`. Si ninguno está disponible, retorna error `RME-MCP-LINTER-NOT-AVAILABLE`.

### 5.5 Consultar una operación de construcción

```json
{
  "name": "rme_get_build_operation",
  "arguments": {
    "operation_id": "uuid-de-la-operacion"
  }
}
```

### 5.6 Listar operaciones recientes

```json
{
  "name": "rme_get_recent_build_operations",
  "arguments": {
    "limit": 10
  }
}
```

### 5.7 Filtrar por estado

```json
{
  "name": "rme_get_build_operations_by_status",
  "arguments": {
    "status": "ok",
    "limit": 10
  }
}
```

Estados posibles: `ok`, `error`, `blocked`, `rolled_back`.

---

## 6. Restricciones

- **Operaciones permitidas**: solo `open_map`, `planner_query`, `create_proposal` en `rme_run_build`.
- **MAX_REQUEST_CHARS**: 4000 caracteres máximo para `planner_query` y `create_proposal`.
- **Timeout de build**: 120 segundos máximo.
- **Timeout de pruebas**: 300 segundos máximo.
- **Timeout de linter**: 60 segundos máximo.
- **Modo Null**: si el Core certificado no está disponible, ciertas operaciones de mapa están bloqueadas.
- **Pruebas de integración certificada**: requieren `RME_RUN_CERTIFIED_INTEGRATION=1` y fixtures OTBM reales; se omiten por defecto.

---

## 7. Herramientas MCP relacionadas

| Categoría | Herramientas |
|---|---|
| Construcción inteligente | `rme_execute_build_instruction` |
| Consulta de operaciones | `rme_get_build_operation`, `rme_get_recent_build_operations`, `rme_get_build_operations_by_status`, `rme_get_build_operation_count` |
| Build CLI | `rme_run_build` |
| Pruebas | `rme_run_tests` |
| Linter | `rme_run_linter` |
| Crítico | `rme_run_critic` |
| Validación | `rme_validate_project`, `rme_get_validation_report` |
| Logs de operaciones | `rme_get_operation_logs` |

---

## 8. Ejemplos prácticos

### Ejemplo 1: Ejecutar instrucción de construcción sin aplicar

```json
{
  "name": "rme_execute_build_instruction",
  "arguments": {
    "instruction": "Crear una casa en el área central del mapa",
    "auto_apply": false
  }
}
```

### Ejemplo 2: Ejecutar pruebas de propiedad de propuesta MCP

```json
{
  "name": "rme_run_tests",
  "arguments": {
    "path": "tests/test_mcp_proposal_ownership.py"
  }
}
```

### Ejemplo 3: Consultar operaciones fallidas

```json
{
  "name": "rme_get_build_operations_by_status",
  "arguments": {
    "status": "error",
    "limit": 20
  }
}
```

### Ejemplo 4: Ejecutar build de planner query

```json
{
  "name": "rme_run_build",
  "arguments": {
    "operation": "planner_query",
    "query": "¿Cuál es el mejor terreno para una casa en zona de bosque?"
  }
}
```

---

## 9. Criterios de validación

- El agente sabe que `rme_execute_build_instruction` ejecuta 12 pasos y devuelve `operation_id`.
- El agente sabe que las operaciones permitidas en `rme_run_build` son solo `open_map`, `planner_query`, `create_proposal`.
- El agente sabe consultar el estado de una operación con `rme_get_build_operation`.
- El agente sabe que `rme_run_tests` ejecuta pytest y puede fallar por timeout (300s).
- El agente sabe que el linter intenta ruff primero, luego flake8.

---

*Skill generada durante la Fase 7 del MCP Server universal para RME Alpha AI. Basada exclusivamente en código fuente real del repositorio.*
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
