# rme-mcp-code-improvement-refactor

name: rme-mcp-code-improvement-refactor
description: Propone refactorizaciones seguras del servidor MCP de RME Alpha AI que no rompan contratos de API, tipos, esquemas de herramientas MCP ni flujos de aprobación certificados. Se activa cuando se solicita mejorar la estructura, legibilidad o mantenibilidad de `mcp_server.py`, `workspace_ipc.py` o archivos relacionados sin cambiar el comportamiento externo.

instructions:
# Propósito

Este sub-skill atómico propone refactorizaciones seguras del servidor MCP de RME Alpha AI. Su regla de oro: ningún cambio debe romper contratos de API, tipos, esquemas de herramientas (`inputSchema`) ni flujos de aprobación certificados. No cubre nuevas funcionalidades, solo mejoras internas.

## Cuando activar

- Se solicita refactorizar `mcp_server.py` o `workspace_ipc.py` sin cambiar el comportamiento externo.
- Se quiere mejorar la legibilidad, mantenibilidad o estructura del dispatcher MCP (`call`, `dispatch`).
- Se necesita reducir duplicación entre `rme_approve_proposal` y `rme_approve_proposal_block`.
- Se quiere simplificar la gestión de previews, eventos o métricas de escenario.

## Pasos accionables

1. **Inventario de contratos que NO se pueden romper:**
   - Nombres de herramientas MCP expuestos (`rme_open_map`, `rme_planner_query`, `rme_create_proposal`, `rme_approve_proposal`, `rme_reject_proposal`, `rme_list_proposal_blocks`, `rme_prepare_proposal_preview`, `rme_prepare_proposal_preview_region`, `rme_preview_proposal_block`, `rme_approve_proposal_block`, `rme_cli_validate_request`, `rme_cli_generate_batch`, `rme_cli_execute_request`).
   - Esquemas de entrada (`inputSchema`): campos requeridos, tipos, restricciones (`minLength`, `minimum`, `required`).
   - Nombres de métodos JSON-RPC: `initialize`, `ping`, `notifications/initialized`, `tools/list`, `tools/call`, `resources/list`, `resources/read`, `prompts/list`.
   - URI de recursos: `rme://workspace/status`, `rme://workspace/audit`.
   - Bloqueadores (`blocker`): `RME-AI-PROPOSAL-OWNED`, `RME-AI-DIFF-MISSING`, `RME-AI-PREVIEW-BUSY`, `RME-AI-PREVIEW-TIMEOUT`, `RME-AI-REGION-UNSUPPORTED`.
   - Variables de entorno: `RME_MCP_ALLOW_APPROVAL`, `RME_IPC_HOST`, `RME_IPC_PORT`, `RME_IPC_TOKEN`, `RME_AI_PREVIEW_TIMEOUT_SECONDS`, `RME_IPC_OPERATION_TIMEOUT_SECONDS`.

2. **Candidatos a refactorización segura:**
   - **Unificar puertas de aprobación:** `rme_approve_proposal` y `rme_approve_proposal_block` comparten la misma validación de `WRITE_CONFIRM_ENV` y `_require_proposal_owner`. Extraer a un método privado `_check_approval_gate(client_name)`.
   - **Unificar obtención de bloques:** `rme_list_proposal_blocks`, `rme_preview_proposal_block` y `rme_approve_proposal_block` llaman a `_current_blocks()`. Ya existe `_current_blocks()`; verificar que se use consistentemente.
   - **Simplificar `_result`:** `_jsonable` y `_result` ya existen; verificar que todas las herramientas los usen para serializar respuestas.
   - **Extraer lógica de preview:** La lógica de timeout y callback de `rme_prepare_proposal_preview` puede extraerse a un método privado `_run_preview_with_timeout()`.

3. **Refactorizaciones PROHIBIDAS (rompen contratos):**
   - Cambiar nombres de herramientas MCP expuestas.
   - Cambiar campos `required` de cualquier `inputSchema`.
   - Cambiar nombres de bloqueadores (`blocker`).
   - Cambiar el comportamiento de `dispatch` para métodos JSON-RPC existentes.
   - Cambiar variables de entorno requeridas por clientes externos.

4. **Validación post-refactor:**
   - Ejecutar `tests/test_mcp_proposal_ownership.py`, `tests/test_mcp_ipc_security.py`, `tests/test_mcp_proxy_recovery.py` y `tests/test_mcp_ipc_certified_integration.py`.
   - Verificar que `mcp_server.py` compila (`python -m py_compile`).
   - Confirmar que no aparezcan advertencias de tipo ni conflictos.

## Criterios de éxito

- Se listan candidatos de refactorización con archivo, línea y justificación.
- Cada candidato incluye una descripción del cambio interno y qué contratos se preservan.
- Se identifican explícitamente las refactorizaciones prohibidas por romper contratos MCP.
- Se especifica la estrategia de pruebas para validar que el comportamiento externo no cambie.
- Las propuestas se entregan al skill principal `rme-mcp-server-review` para consolidación.

---

Referencias opcionales: `mcp_server.py` (líneas 111-113 `_result`, 188-192 `_current_blocks`, 244-250 `rme_approve_proposal`, 344-350 `rme_approve_proposal_block`), `workspace_ipc.py`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
