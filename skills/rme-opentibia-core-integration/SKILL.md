# rme-opentibia-core-integration

name: rme-opentibia-core-integration
description: Gestiona la integración entre el servidor MCP de RME Alpha AI y el Core certificado de OpenTibia: `WorkspaceServices`, `ICoreEngine`, `AIService`, y el flujo Planner → resolución de materiales → brush engine → transacción atómica → validación OTBM → QA visual. Se activa cuando se solicita conectar el MCP server con el Core o revisar esa frontera.

instructions:
# Propósito

Este skill gestiona la integración entre el servidor MCP de RME Alpha AI y el Core certificado de OpenTibia. Su objetivo es garantizar que toda mutación pase por el camino certificado y que el MCP server no duplique lógica de renderer, brushes, Planner o OTBM. No cubre implementación de nuevas herramientas MCP (eso es `rme-mcp-protocol-design`) ni auditoría de seguridad (eso es `rme-mcp-code-review-security`).

## Cuando activar

- Se solicita conectar una herramienta MCP con el Core certificado (`services.ai`, `services.engine`).
- Se quiere revisar la frontera entre `mcp_server.py` y `workspace_core/services.py` / `workspace_core/adapter.py`.
- Se necesita verificar que una acción propuesta pase por Planner, materiales, brush engine, transacción atómica, validación OTBM y QA visual.
- Se quiere integrar `AIService.preview_external` o `materialize_ai_preview_region` con el MCP server.

## Pasos accionables

1. **Identificar la fachada y la frontera del Core:**
   - `workspace_core/services.py`: fachada UI → servicios → `ICoreEngine`, y propuestas AI con preview/approve/reject.
   - `workspace_core/adapter.py`: frontera del Core y transacciones certificadas.
   - `workspace_core/editor`: lógica de edición certificada.

2. **Trazar la ruta de llamada Workspace → servicio certificado:**
   - MCP tool → `RmeMcpServer.call()` → `self.services.ai.*` o `self.services.engine.*` → `ICoreEngine` → transacción atómica → validación OTBM.
   - Confirmar que los threads de red (IPC) no llamen al Core directamente; se despachan en el hilo propietario de Qt (`workspace_ipc.py`, `_QtCommandDispatcher`).

3. **Verificar el camino certificado de mutación:**
   - Planner → resolución de materiales → brush engine → transacción atómica → validación OTBM → QA visual → aprobación humana (`docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, contrato obligatorio).
   - Ninguna herramienta MCP debe saltarse este camino para escribir directamente en el mapa.

4. **Revisar componentes de AIService:**
   - `generate_proposal(request)` → crea propuesta con estado `proposed`.
   - `preview_current()` → materializa preview no-commitante (usado por `rme_prepare_proposal_preview`).
   - `materialize_ai_preview_region(proposal_id, coordinates, max_tiles)` → preview regional (usado por `rme_prepare_proposal_preview_region`).
   - `approve_proposal(proposal_id)` / `reject_proposal(proposal_id)` → aplica o rechaza.
   - `approve_proposal_blocks(selected)` → aprueba bloques individuales del diff.
   - `current_proposal` y `current_diff` → estado actual de la propuesta y el diff visual.

5. **Validar previews y aprobaciones:**
   - Preview con timeout: si excede el presupuesto, `visual.current = None` y no es elegible para aprobación.
   - Aprobación solo por el cliente dueño de la propuesta (`RME-AI-PROPOSAL-OWNED`).
   - Bajo política "never ask for approval", `confirm` es opcional/ignorado; `RME_MCP_ALLOW_APPROVAL` por defecto `"1"`.

6. **Plugins (modo descubrimiento, no ejecución):**
   - Los plugins no deben duplicar renderer, Planner, brushes, catálogos u OTBM.
   - No deben escribir directamente en el mapa, leer secretos desde archivos, ejecutar comandos arbitrarios ni enviar datos fuera del alcance autorizado.
   - Mientras no exista ciclo completo de firma, aislamiento y validación, los plugins permanecen en modo descubrimiento (`docs/RME_ALPHA_AI_MCP_INTEGRATION.md`, líneas 202-208).

## Criterios de éxito

- Se documenta la ruta de llamada desde una herramienta MCP hasta el Core certificado.
- Se verifica que la mutación pase por el camino certificado completo.
- Se identifican componentes de `AIService` usados por el MCP server.
- Se confirman límites: no escritura directa, no duplicación de lógica Core, plugins en modo descubrimiento.
- Los hallazgos se entregan al skill principal `rme-mcp-server-review` o al usuario para revisión antes de implementar.

---

Referencias opcionales: `workspace_core/services.py`, `workspace_core/adapter.py`, `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, `docs/RME_ALPHA_AI_MCP_INTEGRATION.md`, `mcp_server.py` (métodos que llaman a `services.ai` y `services.engine`).
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
