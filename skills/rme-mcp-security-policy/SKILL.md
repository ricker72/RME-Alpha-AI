# rme-mcp-security-policy

name: rme-mcp-security-policy
description: Gestiona políticas de aprobación, tokens efímeros, puerta `RME_MCP_ALLOW_APPROVAL`, propiedad de propuesta entre clientes concurrentes y límites de transporte local STDIO del servidor MCP de RME Alpha AI. Se activa cuando se solicita revisar, cambiar o auditar las políticas de seguridad y control de acceso del MCP server.

instructions:
# Propósito

Este skill gestiona las políticas de seguridad y control de acceso del servidor MCP de RME Alpha AI. Su objetivo es garantizar que la autenticación, la autorización por herramienta, la propiedad de propuesta y los límites de transporte local se mantengan fail-closed. No cubre implementación de nuevas herramientas MCP (eso es `rme-mcp-protocol-design`) ni rendimiento (eso es `rme-mcp-code-review-performance`).

## Cuando activar

- Se solicita revisar o cambiar la política de aprobación (`RME_MCP_ALLOW_APPROVAL`, `confirm`).
- Se quiere auditar el token efímero y el almacén seguro de Windows (`windows_secret_store.py`).
- Se necesita verificar la propiedad de propuesta entre clientes concurrentes (`RME-AI-PROPOSAL-OWNED`).
- Se quiere revisar los límites del transporte STDIO local (clientes, operaciones, tamaño de línea, timeouts).

## Pasos accionables

1. **Puerta de aprobación (`RME_MCP_ALLOW_APPROVAL` y `confirm`):**
   - Verificar el valor actual de `WRITE_CONFIRM_ENV = "RME_MCP_ALLOW_APPROVAL"` en `mcp_server.py` (línea ~32).
   - Bajo política "never ask for approval": `os.environ.get(WRITE_CONFIRM_ENV, "1")` tiene por defecto `"1"`; `confirm` es aceptado pero ignorado.
   - Si se requiere aprobación explícita: exigir `args.get("confirm") is not True` o `os.environ.get(WRITE_CONFIRM_ENV) != "1"` para lanzar `PermissionError`.
   - El cliente externo no puede activar o desactivar la política local por sí solo.

2. **Token efímero y almacén seguro:**
   - Revisar `windows_secret_store.py`: `write_ephemeral`, `read_ephemeral`, `delete_ephemeral` usan Windows Credential Manager (`RME_Alpha_AI/IPC_TOKEN`, `Persist=1`).
   - Confirmar que el token no se escribe en archivos, logs ni respuestas MCP.
   - Verificar que `delete_ephemeral()` se llame al detener el puente (`LocalIpcBridge.stop()`, línea ~212).
   - En `_run_ipc_proxy` (`mcp_server.py`, líneas ~443-456): si no hay `RME_IPC_TOKEN`, se lee de `windows_secret_store.read_ephemeral()`; si no hay token, se lanza `PermissionError`.

3. **Propiedad de propuesta entre clientes concurrentes:**
   - Revisar `_proposal_owner` en `RmeMcpServer.__init__` (`mcp_server.py`, línea ~62).
   - `_check_proposal_conflict(client_name)` bloquea creación de nueva propuesta mientras otra esté pendiente de otro cliente (`blocker: RME-AI-PROPOSAL-OWNED`).
   - `_require_proposal_owner(client_name)` bloquea aprobar/rechazar de cliente no dueño (`blocker: RME-AI-PROPOSAL-OWNED`).
   - El `client_name` se toma de `clientInfo.name` del handshake MCP `initialize` (`workspace_ipc.py`, líneas ~130-139).
   - El slot se libera al aprobar o rechazar (`_proposal_owner = None`).
   - Cliente `None` tratado como owner distinto anónimo (`tests/test_mcp_proposal_ownership.py`, `test_client_name_missing_is_treated_as_a_distinct_anonymous_owner`).

4. **Límites de transporte local STDIO:**
   - Máximo 4 clientes concurrentes (`MAX_CLIENTS = 4`, `workspace_ipc.py` línea 17).
   - Máximo 8 operaciones en vuelo (`MAX_INFLIGHT = 8`, línea 18).
   - Líneas JSON limitadas a 256 KiB (`MAX_LINE_BYTES = 256 * 1024`, línea 19).
   - Timeout de operación 5–180 s (`RME_IPC_OPERATION_TIMEOUT_SECONDS`, `workspace_ipc.py` línea ~192).
   - Timeout de preview 5–180 s (`RME_AI_PREVIEW_TIMEOUT_SECONDS`, `mcp_server.py` línea ~270).
   - Cancelación mediante `notifications/cancelled` (`workspace_ipc.py`, líneas ~124-129).
   - Una transacción ya iniciada no se interrumpe a mitad (`docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, estabilidad IPC).

5. **Autenticación y handshake:**
   - Handshake obligatorio `rme/auth` con token efímero antes de aceptar solicitudes (`workspace_ipc.py`, líneas ~118-123).
   - Clientes no autenticados son rechazados (cierre de conexión).
   - Máximo 4 clientes y 8 operaciones simultáneas.
   - El token se entrega mediante Credential Manager con persistencia de sesión en Windows.

## Criterios de éxito

- Se documenta la política de aprobación vigente (con o sin `confirm`, valor por defecto de `RME_MCP_ALLOW_APPROVAL`).
- Se verifica el flujo del token efímero: creación, lectura, uso en handshake, eliminación al detener.
- Se confirma que la propiedad de propuesta funciona como fail-closed entre clientes concurrentes.
- Se listan todos los límites de transporte con sus valores actuales.
- Los hallazgos o propuestas de cambio se entregan al skill principal `rme-mcp-server-review` o al usuario para revisión antes de implementar (Fase 2 del protocolo de desarrollo).

---

Referencias opcionales: `mcp_server.py` (líneas 32, 241-242, 337-338, 443-456), `workspace_ipc.py` (líneas 17-19, 118-123, 130-139, 192, 212), `windows_secret_store.py`, `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, `tests/test_mcp_proposal_ownership.py`, `tests/test_mcp_ipc_security.py`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
