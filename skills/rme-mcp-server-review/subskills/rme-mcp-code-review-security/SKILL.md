# rme-mcp-code-review-security

name: rme-mcp-code-review-security
description: Analiza vulnerabilidades de seguridad en el servidor MCP de RME Alpha AI: autenticación por token efímero, propiedad de propuesta (`RME-AI-PROPOSAL-OWNED`), exposición de primitivas de escritura de OTBM, rutas arbitrarias y flujo de aprobación bajo política "never ask for approval". Se activa cuando se solicita revisar la seguridad del MCP server o del puente IPC local.

instructions:
# Propósito

Este sub-skill atómico audita la superficie de seguridad del servidor MCP de RME Alpha AI. No cubre rendimiento, arquitectura general ni calidad de pruebas; esos temas pertenecen a otros sub-skills. Su entrega es un listado de hallazgos de seguridad con nivel de riesgo, archivo afectado y recomendación concreta.

## Cuando activar

- Se solicita revisar vulnerabilidades en `mcp_server.py` o `workspace_ipc.py`.
- Se quiere auditar la autenticación `rme/auth` y el token efímero (`windows_secret_store.py`).
- Se necesita validar que ninguna herramienta MCP permita escritura directa hacia el Core o archivos `.otbm`.
- Se quiere verificar el comportamiento de la puerta de aprobación con `RME_MCP_ALLOW_APPROVAL` y `confirm`.

## Pasos accionables

1. **Autenticación y handshake:**
   - Verificar que `workspace_ipc.py` exija `rme/auth` con token efímero antes de aceptar cualquier operación (`_handle`, línea ~119).
   - Confirmar que el token se entrega vía Windows Credential Manager (`RME_Alpha_AI/IPC_TOKEN`) y nunca se escribe en archivos, logs ni respuestas MCP.
   - Revisar que clientes no autenticados sean rechazados (cierre de conexión en `_handle`).

2. **Propiedad de propuesta (`RME-AI-PROPOSAL-OWNED`):**
   - Verificar que `_check_proposal_conflict` y `_require_proposal_owner` bloqueen a clientes distintos del dueño (`mcp_server.py`, líneas ~123-142).
   - Confirmar que una sola propuesta pendiente a la vez sea el comportamiento por diseño.
   - Revisar que el slot se libere al aprobar o rechazar (`_proposal_owner = None`).

3. **Flujo de aprobación bajo política "never ask for approval":**
   - Verificar que `rme_approve_proposal` y `rme_approve_proposal_block` ya no exijan `confirm: true` ni `RME_MCP_ALLOW_APPROVAL=1` como requisito estricto (`mcp_server.py`, líneas ~244-250 y ~344-350).
   - Confirmar que `os.environ.get(WRITE_CONFIRM_ENV, "1")` tenga por defecto `"1"`.
   - Evaluar riesgo: cualquier cliente autenticado con el token puede aplicar propuestas sin intervención humana. La propiedad de propuesta es ahora la última línea de defensa.

4. **Ausencia de primitivas de escritura directa:**
   - Ninguna herramienta MCP debe permitir escribir IDs, nodos OTBM, stacks, archivos arbitrarios o comandos del sistema.
   - Toda mutación debe pasar por el camino certificado: Planner → materiales → brush engine → transacción atómica → validación OTBM → QA visual → aprobación humana (`docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, contrato obligatorio).

5. **Límites del puente IPC:**
   - Máximo 4 clientes concurrentes (`MAX_CLIENTS`).
   - Máximo 8 operaciones en vuelo (`MAX_INFLIGHT`).
   - Líneas JSON limitadas a 256 KiB (`MAX_LINE_BYTES`).
   - Timeout de operación 5–180 s (`RME_IPC_OPERATION_TIMEOUT_SECONDS`).

## Criterios de éxito

- Se listan hallazgos de seguridad con nivel (crítico / alto / medio / bajo).
- Cada hallazgo cita el archivo y la línea afectada.
- Se identifica si existe alguna ruta de escritura directa no certificada.
- Se evalúa el impacto de quitar el requisito `confirm` en el flujo de aprobación.
- Los hallazgos se entregan al skill principal `rme-mcp-server-review` para consolidación.

---

Referencias opcionales: `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, `tests/test_mcp_ipc_security.py`, `tests/test_mcp_proposal_ownership.py`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
