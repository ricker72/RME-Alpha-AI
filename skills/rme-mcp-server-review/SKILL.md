# rme-mcp-server-review

name: rme-mcp-server-review
description: Revisa el servidor MCP de RME Alpha AI (`mcp_server.py`, `workspace_ipc.py`, paneles/HUD, docs de seguridad e integración) y su integración con el Core certificado de OpenTibia. Se activa cuando se solicita analizar, modificar o auditar el servidor MCP, las herramientas expuestas, el flujo de aprobación o la seguridad del puente IPC local.

instructions:
# Propósito

Este skill revisa el servidor MCP de RME Alpha AI (`RME_Alpha_AI`) como un todo cohesivo. Su objetivo es garantizar que el puente MCP STDIO local, el flujo de aprobación, la propiedad de propuesta entre clientes concurrentes y la documentación de seguridad e integración estén alineados con las fases del proyecto (contrato y observabilidad → propuesta segura → plugins firmados → mutación aprobada) y que no existan rutas de escritura directa hacia el Core ni hacia archivos `.otbm`.

## Cuando activar

- El usuario pide analizar `mcp_server.py`, `workspace_ipc.py`, `panels/mcp_control_dock.py` o los docs `RME_ALPHA_AI_MCP_*.md`.
- Se solicita modificar herramientas MCP expuestas (`rme_approve_proposal`, `rme_create_proposal`, `rme_cli_*`, etc.).
- Se quiere auditar el flujo de aprobación (`RME_MCP_ALLOW_APPROVAL`, `confirm`, propiedad de propuesta `RME-AI-PROPOSAL-OWNED`).
- Se necesita revisar la seguridad del puente IPC loopback (`127.0.0.1:37421`, token efímero, `windows_secret_store.py`).

## Pasos accionables

1. **Leer la fuente obligatoria antes de emitir hallazgos:**
   - `mcp_server.py` — servidor, herramientas, proxy IPC, política de aprobación.
   - `workspace_ipc.py` — autenticación `rme/auth`, límites (4 clientes, 8 operaciones, 256 KiB), dispatcher Qt.
   - `panels/mcp_control_dock.py` — HUD de control, puerta de permisos (`permission_gate`).
   - `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md` — contrato de seguridad obligatorio.
   - `docs/RME_ALPHA_AI_MCP_INTEGRATION.md` — arquitectura, herramientas, flujo seguro.
   - `tests/test_mcp_*.py` — pruebas de propiedad, seguridad IPC, recuperación de proxy.

2. **Verificar que no existan primitivas de escritura directa:**
   - Ninguna herramienta MCP expuesta debe permitir escribir IDs, nodos OTBM, stacks, archivos arbitrarios o comandos del sistema.
   - Toda mutación debe pasar por el camino certificado: Planner → materiales → brush engine → transacción atómica → validación OTBM → QA visual → aprobación humana.

3. **Revisar la puerta de aprobación:**
   - Bajo la política "never ask for approval", `RME_MCP_ALLOW_APPROVAL` está habilitado por defecto (`"1"`); `confirm` es opcional/ignorado.
   - La propiedad de propuesta (`RME-AI-PROPOSAL-OWNED`) sigue siendo la última línea de defensa: solo el cliente dueño puede aprobar/rechazar.

4. **Ejecutar sub-skills por perspectiva:**
   - `rme-mcp-code-review-security`: vulnerabilidades, autenticación, exposición de datos.
   - `rme-mcp-code-review-performance`: cuellos de botella, timeouts, límites de clientes/operaciones.
   - `rme-mcp-code-review-architecture`: acoplamiento, fases de implementación, separación de responsabilidades.
   - `rme-mcp-code-review-testing`: cobertura, casos borde, calidad de aserciones.
   - `rme-mcp-code-improvement-refactor`: refactor seguro que no rompa contratos MCP.

5. **Validar contratos de herramienta:**
   - Los `inputSchema` expuestos son la única documentación máquina-legible para clientes externos; cambios silenciosos rompen integraciones.

## Criterios de éxito

- Se emite un diagnóstico breve sobre el flujo actual del MCP server.
- Se identifican riesgos, efectos secundarios y cuellos de botella.
- Se respetan las 4 fases del protocolo de desarrollo (análisis → plan → validación → implementación).
- No se rompen contratos de API, tipos ni interfaces de herramientas MCP existentes.
- Los hallazgos se agrupan por perspectiva (seguridad, rendimiento, arquitectura, testing, refactor) y se entregan al usuario antes de cualquier cambio de código.

---

Referencias opcionales: `workspace_core/services.py`, `workspace_core/adapter.py`, `windows_secret_store.py`, `runtime_metrics.py`.
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
