# rme-mcp-protocol-design

name: rme-mcp-protocol-design
description: Diseña nuevas herramientas, recursos y prompts MCP para el servidor de RME Alpha AI, respetando el alcance semántico sin exponer escritura directa de IDs, nodos OTBM, stacks, archivos arbitrarios ni comandos del sistema. Se activa cuando se solicita ampliar la superficie MCP del proyecto.

instructions:
# Propósito

Este skill diseña la ampliación del protocolo MCP de RME Alpha AI. Su objetivo es definir nuevas herramientas, recursos y prompts que expongan solo acciones relevantes para el agente, siguiendo los principios de Anthropic: pocas y precisas, con nombres claros, errores auto-corregibles y descripciones tan detalladas como documentación para un nuevo compañero. No cubre implementación de código de producción; solo diseño de contratos.

## Cuando activar

- Se solicita diseñar una nueva herramienta MCP para RME Alpha AI.
- Se quiere definir un nuevo recurso MCP (URI `rme://...`).
- Se necesita crear un prompt MCP (`prompts/list`) para guiar al cliente.
- Se quiere ampliar la superficie MCP sin romper herramientas existentes.

## Pasos accionables

1. **Definir el alcance de la nueva acción:**
   - Seleccionar solo acciones relevantes para el agente; no convertir cada endpoint de una API interna en una herramienta MCP.
   - Verificar que la acción no requiera escritura directa de IDs, nodos OTBM, stacks, archivos arbitrarios o comandos del sistema.
   - Confirmar que la acción encaje en el camino certificado: Planner → materiales → brush engine → transacción atómica → validación OTBM → QA visual → aprobación humana.

2. **Diseñar la herramienta MCP:**
   - Nombre en formato `rme_<accion>` (snake_case, descriptivo).
   - `description`: clara, en tercera persona, indicando qué hace y cuándo usarla.
   - `inputSchema`: campos con tipos JSON Schema, restricciones (`minLength`, `minimum`, `required`), y descripción de cada campo.
   - `outputSchema` implícito: estructura de retorno con `ok`, `message`, `blocker`, `payload` (coherente con `_result` en `mcp_server.py`).
   - Bloqueador (`blocker`) específico si aplica (ej. `RME-AI-<ACCION>-BLOQUEADO`).

3. **Diseñar recursos MCP (opcional):**
   - URI en formato `rme://workspace/<recurso>`.
   - `name`, `mimeType` (`application/json`).
   - Descripción de qué se expone (solo lectura).

4. **Diseñar prompts MCP (opcional):**
   - Nombre en `prompts/list`.
   - `description` que guíe al cliente para pedir una acción concreta con alcance explícito.

5. **Documentar errores auto-corregibles:**
   - Cada error debe incluir suficiente contexto para que el agente sepa qué parámetro falta o qué condición no se cumplió.
   - Ejemplo: `"blocker": "RME-AI-NEW-TOOL-MISSING-COORDINATES", "message": "Se requieren coordenadas dentro del mapa abierto"`.

6. **Validar contra contratos existentes:**
   - No cambiar nombres, esquemas o bloqueadores de herramientas ya expuestas.
   - Mantener compatibilidad con el dispatcher `dispatch` / `call` de `mcp_server.py`.
   - Respetar la política de aprobación actual ("never ask for approval" o con `confirm` si corresponde).

## Criterios de éxito

- Se entrega un diseño de herramienta MCP con nombre, descripción, `inputSchema`, `outputSchema` implícito y bloqueadores.
- Se especifican recursos y prompts MCP si aplica.
- Los errores incluyen mensajes auto-corregibles.
- El diseño respeta el alcance semántico (no escritura directa no certificada).
- El diseño se entrega al skill principal `rme-mcp-server-review` o al usuario para revisión antes de implementar (Fase 2 del protocolo de desarrollo).

---

Referencias opcionales: `mcp_server.py` (métodos `tools`, `dispatch`, `call`), `docs/RME_ALPHA_AI_MCP_INTEGRATION.md`, `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
