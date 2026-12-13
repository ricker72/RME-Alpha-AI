# rme-mcp-code-review-architecture

name: rme-mcp-code-review-architecture
description: Evalúa el acoplamiento, la cohesión y las violaciones de principios SOLID en el servidor MCP de RME Alpha AI y su relación con el Core certificado. Revisa las fases de implementación (contrato y observabilidad → propuesta segura → plugins firmados → mutación aprobada) y la separación de responsabilidades entre proxy MCP, dispatcher Qt, WorkspaceServices e ICoreEngine. Se activa cuando se solicita revisar la arquitectura del MCP server o su integración con el Core.

instructions:
# Propósito

Este sub-skill atómico audita la arquitectura del servidor MCP de RME Alpha AI. No cubre vulnerabilidades de seguridad, rendimiento detallado ni calidad de pruebas; esos temas pertenecen a otros sub-skills. Su entrega es un diagnóstico de acoplamiento, cohesión, deuda técnica y cumplimiento de las fases del proyecto.

## Cuando activar

- Se solicita revisar la arquitectura de `mcp_server.py` o `workspace_ipc.py`.
- Se quiere evaluar el acoplamiento entre proxy MCP, dispatcher Qt, `WorkspaceServices` e `ICoreEngine`.
- Se necesita verificar el cumplimiento de las 4 fases de implementación del MCP (contrato → propuesta segura → plugins firmados → mutación aprobada).
- Se quiere identificar violaciones de principios SOLID o deuda técnica en la capa MCP.

## Pasos accionables

1. **Separación de responsabilidades:**
   - Verificar que `mcp_server.py` actúe solo como proxy STDIO y no inicie un Core alternativo (`main()` termina con error si el puente IPC no está disponible, líneas ~473-487).
   - Confirmar que `workspace_ipc.py` desplace las operaciones al hilo propietario de Qt mediante `_QtCommandDispatcher` (líneas ~22-41).
   - Validar que los threads de red no llamen al Core directamente (`docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, estabilidad IPC).

2. **Fases de implementación:**
   - Fase 1 — contrato y observabilidad: esquema MCP versionado, `capabilities`, sesiones, auditoría, perfiles de permiso. Solo lectura de estado y propuestas no aplicadas (`docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, líneas 59-65).
   - Fase 2 — propuesta segura: conectar propuestas externas a `AIService.preview_external`, sin llamar directamente al Core ni a escritores OTBM (líneas 67-71).
   - Fase 3 — plugins firmados: manifiesto, permisos, ciclo de vida fallido-cerrado, registro de auditoría (líneas 73-77).
   - Fase 4 — mutación aprobada: solo herramientas con evidencia de runtime, pruebas de autorización, rollback/transaction boundary, validación OTBM y prueba visual real (líneas 79-83).

3. **Acoplamiento y dependencias:**
   - Revisar que `RmeMcpServer` dependa de `WorkspaceServices` (fachada UI → servicios → `ICoreEngine`) y no duplique renderer, brushes, Planner o OTBM.
   - Confirmar que `workspace_core/services.py` sea la fachada y `workspace_core/adapter.py` la frontera del Core y transacciones certificadas.

4. **Principios SOLID:**
   - **Responsabilidad única:** `RmeMcpServer` debe solo despachar métodos MCP; la lógica de negocio reside en `services.ai` y `services.engine`.
   - **Abierto/cerrado:** nuevas herramientas MCP se añaden sin modificar el dispatcher existente (`dispatch` / `call`).
   - **Inversión de dependencia:** el MCP server depende de interfaces (`WorkspaceServices`, `CoreOperationResult`), no de implementaciones concretas del Core.

5. **Deuda técnica y límites actuales:**
   - Transporte solo STDIO local; no HTTP ni escucha remota (`docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, líneas 97-103).
   - Un solo `RmeMcpServer` por instancia de UI: cuello de botella centralizado para estado de propuestas y auditoría.
   - Plugins solo en modo descubrimiento; no se activan automáticamente (`docs/RME_ALPHA_AI_MCP_INTEGRATION.md`, líneas 202-208).

## Criterios de éxito

- Se emite un diagnóstico de acoplamiento y cohesión del MCP server.
- Se identifica el cumplimiento o incumplimiento de las 4 fases de implementación.
- Se listan violaciones de principios SOLID con archivo y línea.
- Se identifica deuda técnica en la capa MCP.
- Los hallazgos se entregan al skill principal `rme-mcp-server-review` para consolidación.

---

Referencias opcionales: `workspace_core/services.py`, `workspace_core/adapter.py`, `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`, `docs/RME_ALPHA_AI_MCP_INTEGRATION.md`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
