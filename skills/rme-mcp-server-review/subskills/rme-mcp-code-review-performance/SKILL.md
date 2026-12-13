# rme-mcp-code-review-performance

name: rme-mcp-code-review-performance
description: Identifica cuellos de botella de rendimiento en el servidor MCP de RME Alpha AI: serialización de previews en `ThreadPoolExecutor`, timeouts de preview e IPC, límites de clientes y operaciones en vuelo, y métricas de escenario y auditoría. Se activa cuando se solicita revisar el rendimiento del MCP server o del puente IPC local.

instructions:
# Propósito

Este sub-skill atómico audita el rendimiento y la escalabilidad del servidor MCP de RME Alpha AI. No cubre vulnerabilidades de seguridad, arquitectura general ni calidad de pruebas; esos temas pertenecen a otros sub-skills. Su entrega es un listado de cuellos de botella con archivo, línea, impacto estimado y recomendación de mitigación.

## Cuando activar

- Se solicita revisar el rendimiento de `mcp_server.py` o `workspace_ipc.py`.
- Se quiere analizar la serialización de previews (`_preview_executor`, `max_workers=1`).
- Se necesita evaluar los límites de clientes (4) y operaciones en vuelo (8) bajo carga concurrente.
- Se quiere revisar las métricas de escenario (`record_stage_metrics`, `stage_summary`) y su impacto en el HUD.

## Pasos accionables

1. **Serialización de previews:**
   - Verificar que `_preview_executor = ThreadPoolExecutor(max_workers=1)` serialice todas las previews (`mcp_server.py`, línea ~63).
   - Confirmar que solo una preview corra a la vez (`_preview_running`, bloqueo `_preview_lock`).
   - Evaluar impacto: bajo carga de múltiples clientes, las previews se encolan y aumentan la latencia percibida.

2. **Timeouts de preview e IPC:**
   - Revisar `RME_AI_PREVIEW_TIMEOUT_SECONDS` (default 120 s, clamp 5–180 s) en `mcp_server.py` (línea ~270).
   - Revisar `RME_IPC_OPERATION_TIMEOUT_SECONDS` (default 120 s, clamp 5–180 s) en `workspace_ipc.py` (línea ~192).
   - Confirmar que un preview timed-out se anule y no sea elegible para aprobación (`visual.current = None`, líneas ~286-292).

3. **Límites de concurrencia:**
   - Verificar `MAX_CLIENTS = 4` y `MAX_INFLIGHT = 8` en `workspace_ipc.py` (líneas 17-18).
   - Confirmar uso de `BoundedSemaphore` para clientes y operaciones (`_clients`, `_inflight`).
   - Evaluar rechazo con error `-32002` cuando la cola está llena (`workspace_ipc.py`, línea ~141).

4. **Métricas de escenario y auditoría:**
   - Revisar `record_stage_metrics` y `stage_summary` en `mcp_server.py` (líneas ~73-109).
   - Confirmar que el buffer de eventos esté acotado a 200 entradas (`del self._events[:-200]`, línea ~71).
   - Evaluar que `stage_summary` devuelva las últimas 8 etapas (`list(rows.values())[-8:]`).

5. **Dispatcher Qt:**
   - Verificar que las llamadas al Core se despachen en el hilo propietario de Qt mediante `_QtCommandDispatcher` y `command_requested.emit` (`workspace_ipc.py`, líneas ~189-191).
   - Confirmar que los threads de red no llamen al Core directamente.

## Criterios de éxito

- Se listan cuellos de botella con archivo y línea.
- Cada cuello de botella incluye impacto estimado (alta latencia, rechazo de clientes, bloqueo de preview).
- Se identifican candidatos para paralelización o ajuste de límites.
- Los hallazgos se entregan al skill principal `rme-mcp-server-review` para consolidación.

---

Referencias opcionales: `docs/RME_ALPHA_AI_MCP_INTEGRATION.md` (límites de advertencia, métricas), `tests/test_mcp_ipc_security.py`, `tests/test_mcp_proxy_recovery.py`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
