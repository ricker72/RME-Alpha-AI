# rme-mcp-code-review-testing

name: rme-mcp-code-review-testing
description: Evalúa la cobertura, la calidad de las aserciones y los casos borde de las pruebas del servidor MCP de RME Alpha AI (`tests/test_mcp_*.py`). Revisa mocks de `AIService` y `WorkspaceServices`, pruebas de propiedad de propuesta entre clientes, seguridad IPC y recuperación de proxy. Se activa cuando se solicita revisar las pruebas del MCP server o proponer nuevas pruebas de integración.

instructions:
# Propósito

Este sub-skill atómico audita la calidad de las pruebas del servidor MCP de RME Alpha AI. No cubre vulnerabilidades de seguridad, rendimiento ni arquitectura general; esos temas pertenecen a otros sub-skills. Su entrega es un informe de cobertura, casos borde faltantes, calidad de aserciones y recomendaciones de pruebas adicionales.

## Cuando activar

- Se solicita revisar `tests/test_mcp_proposal_ownership.py`, `tests/test_mcp_ipc_security.py`, `tests/test_mcp_proxy_recovery.py` o `tests/test_mcp_ipc_certified_integration.py`.
- Se quiere evaluar la calidad de los mocks de `AIService` y `WorkspaceServices`.
- Se necesita identificar casos borde no cubiertos (cliente anónimo, preview timeout, múltiples clientes concurrentes).
- Se quiere proponer nuevas pruebas de integración para el flujo de aprobación o el puente IPC.

## Pasos accionables

1. **Cobertura de pruebas existentes:**
   - `tests/test_mcp_proposal_ownership.py`: propiedad de propuesta entre clientes (`RME-AI-PROPOSAL-OWNED`), mismo cliente itera su propia propuesta, otro cliente no puede aprobar, dueño libera el slot al aprobar/rechazar, cliente anónimo tratado como owner distinto.
   - `tests/test_mcp_ipc_security.py`: cliente no autenticado rechazado, token erróneo rechazado, clientes autenticados consultan sin estado cruzado, operaciones acotadas y serializadas.
   - `tests/test_mcp_proxy_recovery.py`: caída del proxy no cierra el puente ni cambia el mapa; recuperación con segundo proxy.
   - `tests/test_mcp_ipc_certified_integration.py`: integración con Core real, aprobación certificada (`RME_MCP_ALLOW_APPROVAL=1`).

2. **Qualidad de mocks:**
   - Verificar que `_AiStub` imite `AiProposal` y `CoreOperationResult` de `workspace_core.interfaces` (`tests/test_mcp_proposal_ownership.py`, líneas 26-52).
   - Confirmar que `current_proposal` y `current_diff` se expongan como propiedades para simular el estado del servidor.

3. **Casos borde y faltantes:**
   - Cliente `client_name=None` tratado como owner distinto (`test_client_name_missing_is_treated_as_a_distinct_anonymous_owner`).
   - Preview con timeout: verificar que un preview caducado no sea elegible para aprobación.
   - Múltiples clientes concurrentes intentando crear propuestas simultáneamente.
   - Cliente que se desconecta mientras tiene una propuesta pendiente (liberación del slot).
   - `rme_approve_proposal` y `rme_approve_proposal_block` sin `confirm` bajo política "never ask for approval".
   - `rme_cli_*` con operaciones fuera de `ALLOWED_OPERATIONS`.

4. **Calidad de aserciones:**
   - Verificar que las pruebas aserrien `ok`, `blocker`, `message` y estado del `current_proposal`/`current_diff`.
   - Confirmar que se usen `assert` específicas, no solo comprobaciones de verdad.
   - Revisar que las pruebas limpien el estado entre casos (nuevo servidor por prueba).

5. **Entorno de prueba:**
   - Confirmar `QT_QPA_PLATFORM=offscreen` y `RME_MCP_ALLOW_APPROVAL=1` como variables de entorno requeridas (`tests/test_mcp_proposal_ownership.py`, líneas 17-18).
   - Verificar que las pruebas de IPC usen puertos efímeros (`port=0`) y `QCoreApplication` con `processEvents` en hilo separado.

## Criterios de éxito

- Se emite un informe de cobertura de las pruebas MCP existentes.
- Se listan casos borde faltantes con escenario y impacto.
- Se evalúa la calidad de los mocks de `AIService` y `WorkspaceServices`.
- Se proponen pruebas adicionales para cubrir los casos borde identificados.
- Los hallazgos se entregan al skill principal `rme-mcp-server-review` para consolidación.

---

Referencias opcionales: `tests/test_mcp_*.py`, `workspace_core/interfaces.py`, `workspace_core/services.py`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
