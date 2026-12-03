# CHANGELOG

## [0.2.0] — Mejora del MCP Server (Fase 2-7)

### Añadido
- `mcp_operations.py`: `OperationTracker` para registro y trazabilidad de cada operación MCP (operation_id, agente solicitante, herramienta, archivos afectados, estado, errores, resultado, duración).
- `mcp_security.py`: `McpSecurity` con niveles de permiso READ/WRITE/EXECUTE/ADMIN, lista permitida de operaciones, validación de parámetros, protección contra path traversal y protección de archivos críticos del proyecto.
- `mcp_tools_registry.py`: `ToolRegistry` y `McpToolDefinition` para declarar herramientas con esquemas de entrada/salida, categoría y nivel de permiso.
- `mcp_notifications.py`: `NotificationManager` y `McpNotification` para el sistema de notificaciones MCP (Flujo B: Proyecto → Agente IA).
- `mcp_event_bus.py`: `ProjectEventBus` y `ProjectEvent` para el bus de eventos del proyecto.
- `mcp_build_system.py`: `BuildSystem` y `BuildOperationRecord` para el sistema de construcción inteligente con flujo de 12 pasos (recibir, analizar, contexto, identificar archivos, dependencias, diseñar, generar, validar, aplicar atómico, pruebas, regresiones, informe).
- `mcp_server_core/` — paquete modular del servidor MCP (18 módulos):
  - `interfaces.py`: DTOs y Protocolos estables (ICoreProjectAdapter, CommandResult, SecurityDecision, etc.)
  - `server.py`: MCP Server Core (inicialización, capacidades, despacho, sesiones)
  - `tool_registry.py`, `resource_registry.py`, `prompt_registry.py`: registros de herramientas, resources y prompts
  - `command_execution_engine.py`: ejecución controlada de operaciones con cancelación y estado
  - `project_context_manager.py`: contexto del proyecto (mapa, selección, metadatos, assets)
  - `file_system_manager.py`: operaciones de archivos con protecciones (path traversal, archivos críticos)
  - `build_integration.py`: integración con build/testing (rme_batch_cli, pytest)
  - `diagnostics_engine.py`: diagnósticos y métricas de proceso
  - `validation_engine.py`: validación de parámetros (tipos, rangos, coordenadas 0–65535, z 0–15)
  - `security_layer.py`: niveles READ/WRITE/EXECUTE/ADMIN, lista permitida, protección de rutas
  - `logging_system.py`: registro estructurado de operaciones (sin secretos)
  - `error_handling.py`: códigos de error estandarizados, respuestas sin tracebacks
  - `response_management.py`: respuestas MCP estructuradas (tools/call, resources/read)
  - `project_adapter/rme_adapter.py`: puente único a RME Alpha AI vía WorkspaceServices (sin importar el Core directamente)
- `mcp_server_bridge.py`: ensamblador que conecta `mcp_server.py` con `mcp_server_core/`. Registra las herramientas nuevas en el bridge modular y las expone vía `dispatch_tool_call()`. Integra `NotificationManager`, `ProjectEventBus` y `BuildSystem` para comunicación bidireccional y construcción inteligente.
- `skills/` — 8 Skills especializadas para agentes de IA:
  - `skills/PROJECT_ANALYSIS_SKILL.md` — comprensión de arquitectura, módulos, dependencias y convenciones.
  - `skills/GAME_DEVELOPMENT_SKILL.md` — crear, modificar y extender sistemas del videojuego (mapa, tiles, spawns, criaturas, casas, assets).
  - `skills/CODE_MODIFICATION_SKILL.md` — procedimientos seguros para modificar código existente (archivos críticos protegidos, path traversal).
  - `skills/ASSET_MANAGEMENT_SKILL.md` — formatos, recursos y procesos de administración de assets del cliente Tibia.
  - `skills/BUILD_TESTING_SKILL.md` — compilar, validar y probar el proyecto (BuildSystem, pytest, linter).
  - `skills/MCP_INTEGRATION_SKILL.md` — utilizar herramientas, resources y prompts disponibles en el servidor MCP.
  - `skills/DEBUGGING_SKILL.md` — detectar errores, analizar trazas y proponer soluciones.
  - `skills/PROJECT_ARCHITECTURE_SKILL.md` — mantener la coherencia arquitectónica al desarrollar nuevas funcionalidades.
- 32 herramientas MCP totales (14 originales + 18 nuevas):
  - **Project Intelligence:** `rme_get_project_structure`, `rme_get_project_configuration`, `rme_get_project_modules`
  - **Code Intelligence:** `rme_search_code`, `rme_read_file`
  - **Project Modification:** `rme_create_file`, `rme_edit_file`, `rme_delete_file`, `rme_rename_file`
  - **Game Development:** `rme_get_tile`, `rme_paint_tile`, `rme_erase_tile`, `rme_get_assets`, `rme_get_tilesets`, `rme_get_sprite_grid`, `rme_get_item_type_info`, `rme_get_creature_catalog`
  - **Build & Testing:** `rme_run_critic`, `rme_validate_project`, `rme_get_validation_report`, `rme_execute_build_instruction`, `rme_get_build_operation`, `rme_get_recent_build_operations`, `rme_get_build_operations_by_status`, `rme_get_build_operation_count`, `rme_run_build`, `rme_run_tests`, `rme_run_linter`
  - **Automation:** `rme_get_operation_logs`, `rme_get_operation_status`
  - **Project Communication:** `rme_get_full_report`, `rme_get_diagnostics`
- Métodos MCP de notificación (Flujo B: Proyecto → Agente):
  - `notifications/register` — registrar cliente MCP para recibir notificaciones
  - `notifications/subscribe` — suscribirse a tipos de evento específicos
  - `notifications/pop` — obtener notificaciones pendientes (patrón long-polling sobre STDIO)
  - `notifications/ping` — actualizar último ping del cliente
  - `notifications/pending` — contar notificaciones pendientes
- Cada operación MCP se registra con tracking automático (inicio/fin, duración, estado, archivos afectados).
- Decisión de seguridad fail-closed por herramienta antes de ejecutar cualquier operación.

### Cambiado
- `mcp_server.py`: versión 0.1.0 → 0.2.0.
- `mcp_server.py`: `RmeMcpServer.__init__` inicializa `OperationTracker`, `McpSecurity`, `ToolRegistry` y `McpServerBridge`; registra las herramientas en el bridge mediante `_register_bridge_default_tools()`.
- `mcp_server.py`: `tools()` devuelve las 14 herramientas originales + las nuevas del bridge (sin duplicación).
- `mcp_server.py`: `call()` despacha las nuevas herramientas mediante `_op()` y delega al bridge modular para herramientas registradas en `mcp_server_core/`.
- `mcp_server.py`: `dispatch()` maneja métodos de notificación MCP (`notifications/subscribe`, `notifications/pop`, `notifications/register`, `notifications/ping`, `notifications/pending`).
- `mcp_server.py`: `_op()` usa el nivel de permiso requerido por cada herramienta (READ/WRITE/EXECUTE/ADMIN) en lugar de READ por defecto.
- `mcp_security.py`: `EXECUTE_TOOLS` incluye `rme_execute_build_instruction`. `READ_TOOLS` incluye herramientas de consulta de build.
- `mcp_server_core/security_layer.py`: añadido `permission_for_tool()`.
- Todas las 14 herramientas originales mantienen su comportamiento exacto (compatibilidad total).
- Política de sesión "never ask for approval" preservada (`RME_MCP_ALLOW_APPROVAL` habilitado por defecto, `confirm` aceptado pero ignorado).
- Puerta de propiedad de propuesta (`RME-AI-PROPOSAL-OWNED`) preservada.

### Tests
- `tests/test_mcp_proposal_ownership.py`: 6 passed (sin regresiones).
- `tests/test_mcp_ipc_security.py`: 4 passed (sin regresiones).

### Notas
- El servidor sigue siendo un proxy STDIO hacia el proceso Qt de RME Alpha AI por IPC autenticado; no inicia un Core alternativo.
- Los archivos críticos del proyecto (mcp_server.py, workspace_core/*, main.py, pyproject.toml, etc.) están protegidos contra escritura vía MCP.
- Las notificaciones se entregan mediante patrón long-polling: el cliente consulta `notifications/pop` para recibir eventos del proyecto. En transporte STDIO, el servidor también puede enviar notificaciones proactivas a stdout.
- El sistema de construcción inteligente (BuildSystem) registra cada operación con operation_id, agente, herramienta, archivos, cambios, estado, errores y resultado. Las operaciones se ejecutan con patrón atómico (snapshot → aplicar → commit, con rollback ante fallo).
- Cada Skill incluye: Descripción, Objetivo, Instrucciones de uso, Contexto del proyecto, Procedimientos, Restricciones, Herramientas MCP relacionadas, Ejemplos prácticos y Criterios de validación. Todas las Skills documentan conocimientos reales del proyecto.
