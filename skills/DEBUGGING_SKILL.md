# Debugging Skill

> **RME Alpha AI — Skill: Depuración**
>
> Nivel: Especializado  
> Dominio: Detectar errores, analizar trazas y proponer soluciones en RME Alpha AI.  
> Basado en: `workspace_core/services.py` (DiagnosticsService, CriticService, ValidatorService), `workspace_core/adapter.py` (diagnósticos del engine), `mcp_server.py` (eventos de auditoría, stage metrics), `runtime_metrics.py` (métricas de proceso), `log.txt` (log de la aplicación), `mcp_operations.py` (OperationTracker).

---

## 1. Descripción

Esta Skill permite a un agente de IA detectar errores, analizar trazas y proponer soluciones en el proyecto RME Alpha AI. Proporciona procedimientos para consultar diagnósticos del Core, métricas de proceso, eventos de auditoría, logs de operaciones MCP y resultados del critic.

---

## 2. Objetivo

Permitir que un agente autorizado:

- Consulte el estado del Core y del proyecto (`rme_get_status`).
- Obtenga diagnósticos crudos del engine (`rme_get_diagnostics`).
- Obtenga un reporte completo (`rme_get_full_report`).
- Ejecute el critic para validar el mapa (`rme_run_critic`).
- Consulte logs de operaciones MCP (`rme_get_operation_logs`).
- Revise métricas de proceso (RAM/CPU) y advertencias.
- Analice eventos de auditoría del servidor MCP.

---

## 3. Instrucciones de uso

1. **Consultar el estado general**: `rme_get_status` devuelve `core_ready`, `map_loaded`, `ai_state`, `validation_state`, `blocker`, métricas y eventos recientes.
2. **Obtener diagnósticos del engine**: `rme_get_diagnostics` devuelve los strings de diagnóstico del Core.
3. **Obtener reporte completo**: `rme_get_full_report` devuelve estado del Core, estadísticas, tiles, undo/redo, propuestas, chunks cambiados.
4. **Ejecutar el critic**: `rme_run_critic` devuelve puntuación y diagnósticos (tiles inválidos con id 9999, etc.).
5. **Validar una selección o región**: `rme_validate_project` o `rme_get_validation_report`.
6. **Revisar logs de operaciones MCP**: `rme_get_operation_logs` devuelve las operaciones ejecutadas con estado, errores y duración.
7. **Consultar el log de la aplicación**: leer `log.txt` en la raíz del workspace.

---

## 4. Contexto del proyecto

### CoreStatus (estado del Core)

| Campo | Tipo | Descripción |
|---|---|---|
| mode | str | "Certified" o "Null" |
| ready | bool | Si el Core está listo |
| validation_state | str | Estado de validación del mapa |
| ai_state | str | Estado de la IA (idle, proposing, etc.) |
| export_state | str | Estado de exportación |
| map_size | tuple[int, int] | Tamaño del mapa (ancho, alto) |
| chunks_loaded | int | Chunks cargados |
| blocker | str | Bloqueador activo, si existe |

### Diagnósticos del engine

Los diagnósticos son strings acumulados en `engine._diagnostics`. Ejemplos:
- `"PMX-06 adapter initialized"`
- `"Active Appearance Database: appearances-15.33.b21348.dat"`
- `"Chunk loaded: x=128 y=128 z=7 w=256 h=256"`
- `"paint_accepted: tiles=5"`
- `"atomic_snapshot_captured: tiles=10"`
- `"atomic_transaction_committed: tiles=10"`

### Métricas de proceso (`runtime_metrics.py`)

| Métrica | Descripción |
|---|---|
| process_rss_mb | Memoria RSS del proceso (MB) |
| process_cpu_percent | CPU del proceso (%) |
| ollama_rss_mb | Memoria de Ollama (MB) |
| ollama_cpu_percent | CPU de Ollama (%) |
| limits | Umbrales de advertencia configurables |

Variables de entorno para umbrales:
- `RME_METRICS_RAM_WARNING_MB` (default 2048)
- `RME_METRICS_CPU_WARNING_PERCENT` (default 85)
- `RME_METRICS_OLLAMA_RAM_WARNING_MB` (default 4096)
- `RME_METRICS_OLLAMA_CPU_WARNING_PERCENT` (default 95)

### Eventos de auditoría del MCP

El servidor MCP registra eventos en `self._events` (últimos 200):
- `map_open`: apertura de OTBM
- `planner_query`: consulta al Planner
- `proposal_created`, `proposal_rejected`, `proposal_approved`: ciclo de vida de propuestas
- `proposal_preview_prepared`: preview de propuesta
- `proposal_blocked`: bloqueo por propiedad de propuesta (`RME-AI-PROPOSAL-OWNED`)
- `mcp_operation_done`, `mcp_operation_error`, `mcp_operation_blocked`: operaciones de herramientas

### Bloqueadores comunes

| Bloqueador | Significado |
|---|---|
| `RME-AI-PROPOSAL-OWNED` | Otro cliente tiene una propuesta pendiente. |
| `RME-AI-DIFF-MISSING` | No hay diff visual preparado; llamar primero a `rme_prepare_proposal_preview`. |
| `RME-AI-DIFF-EMPTY` | La propuesta no produce cambios en el mapa. |
| `RME-AI-DIFF-LIMIT` | La propuesta excede el límite de 250,000 cambios. |
| `RME-AI-PREVIEW-TIMEOUT` | El preview excedió el tiempo presupuestado. |
| `RME-AI-PREVIEW-BUSY` | Ya hay un preview en ejecución. |
| `RME-AI-REGION-UNSUPPORTED` | El Core no expone `materialize_ai_preview_region`. |
| `RME-AI-DIFF-VALIDATION` | El diff contiene errores de validación. |
| `RME-AI-DIFF-STALE` | El diff está obsoleto (el tile cambió desde que se preparó). |
| `RME-AI-ATOMIC-APPLY` | Error en la aplicación atómica (rollback ejecutado). |
| `RME-ATOMIC-ROLLBACK` | Error durante el rollback. |
| `RME-ATOMIC-SNAPSHOT` | Error capturando snapshot atómico. |
| `RME-MCP-TOOL-NOT-ALLOWED` | La herramienta no está en la lista permitida. |
| `RME-MCP-INSUFFICIENT-PERMISSION` | El cliente no tiene el nivel de permiso requerido. |
| `RME-MCP-PATH-TRAVERSAL` | Intento de path traversal detectado. |
| `RME-MCP-CRITICAL-FILE` | Intento de modificar un archivo crítico del proyecto. |
| `RULE-33-C` | Export bloqueado en modo Null (Core certificado no disponible). |

---

## 5. Procedimientos

### 5.1 Consultar el estado del servidor y proyecto

```json
{
  "name": "rme_get_status",
  "arguments": {}
}
```

Verificar `core_ready`, `map_loaded`, `validation_state`, `blocker`.

### 5.2 Obtener diagnósticos del engine

```json
{
  "name": "rme_get_diagnostics",
  "arguments": {}
}
```

### 5.3 Obtener reporte completo

```json
{
  "name": "rme_get_full_report",
  "arguments": {}
}
```

### 5.4 Ejecutar el critic

```json
{
  "name": "rme_run_critic",
  "arguments": {}
}
```

El resultado incluye `score` (0.0 a 1.0) y `diagnostics` con tiles inválidos (id 9999).

### 5.5 Revisar logs de operaciones MCP

```json
{
  "name": "rme_get_operation_logs",
  "arguments": {
    "limit": 50
  }
}
```

### 5.6 Leer el log de la aplicación

```json
{
  "name": "rme_read_file",
  "arguments": {
    "path": "log.txt"
  }
}
```

---

## 6. Restricciones

- **No exponer secretos**: los errores y logs nunca deben incluir tokens, API keys ni credenciales.
- **Modo Null**: si el Core certificado no está disponible, `core_ready` es false y operaciones como export OTBM están bloqueadas (`RULE-33-C`).
- **Un solo slot de propuesta**: si otro cliente tiene una propuesta pendiente, se bloquea con `RME-AI-PROPOSAL-OWNED`.
- **Logs de aplicación**: `log.txt` puede contener advertencias de items no encontrados en `items.otb`; son informativos, no necesariamente errores críticos.

---

## 7. Herramientas MCP relacionadas

| Herramienta | Propósito |
|---|---|
| `rme_get_status` | Estado del Core, mapa, mundo, auditoría, métricas. |
| `rme_get_diagnostics` | Diagnósticos crudos del engine. |
| `rme_get_full_report` | Reporte completo de diagnósticos. |
| `rme_run_critic` | Ejecutar critic y obtener puntuación/diagnósticos. |
| `rme_validate_project` | Validar una selección o región. |
| `rme_get_validation_report` | Reporte de validación del mapa. |
| `rme_get_operation_logs` | Logs de operaciones MCP (auditoría). |
| `rme_read_file` | Leer `log.txt` u otros archivos de texto. |
| `rme_get_project_structure` | Estructura del proyecto para localizar archivos de log. |

---

## 8. Ejemplos prácticos

### Ejemplo 1: Consultar estado general

```json
{
  "name": "rme_get_status",
  "arguments": {}
}
```

Revisar `blocker` para saber si hay algún problema activo.

### Ejemplo 2: Ejecutar critic para validar el mapa

```json
{
  "name": "rme_run_critic",
  "arguments": {}
}
```

Si `score` es bajo o hay `diagnostics` con `severity: error`, hay problemas en el mapa.

### Ejemplo 3: Revisar logs de operaciones recientes

```json
{
  "name": "rme_get_operation_logs",
  "arguments": {
    "limit": 20
  }
}
```

Buscar entradas con `status: "error"` o `status: "blocked"`.

### Ejemplo 4: Leer el log de la aplicación

```json
{
  "name": "rme_read_file",
  "arguments": {
    "path": "log.txt"
  }
}
```

Buscar líneas con `[Warning]` o `[Error]`.

---

## 9. Criterios de validación

- El agente sabe consultar `rme_get_status` e interpretar `core_ready`, `map_loaded`, `validation_state`, `blocker`.
- El agente sabe ejecutar `rme_run_critic` e interpretar el `score` y `diagnostics`.
- El agente sabe revisar `rme_get_operation_logs` para encontrar operaciones con errores.
- El agente sabe leer `log.txt` para encontrar advertencias y errores de la aplicación.
- El agente conoce los bloqueadores comunes (`RME-AI-PROPOSAL-OWNED`, `RULE-33-C`, `RME-AI-DIFF-EMPTY`, etc.).

---

*Skill generada durante la Fase 7 del MCP Server universal para RME Alpha AI. Basada exclusivamente en código fuente real del repositorio.*
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
