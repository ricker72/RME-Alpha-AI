# MCP_ARCHITECTURE.md

> **RME Alpha AI — Arquitectura del MCP Server universal (Fase 2)**
>
> Estado: **Diseño** — Arquitectura modular, extensible y desacoplada del código principal del proyecto.
> Basada en el análisis real de la Fase 1 (PROJECT_ARCHITECTURE_ANALYSIS.md).

---

## 1. Visión general

El MCP Server de RME Alpha AI se rediseña como una **infraestructura modular y autónoma** que se comunica con el proyecto a través de interfaces bien definidas. El objetivo es que el servidor pueda mantenerse, evolucionar y probarse de forma independiente del código principal de RME Alpha AI, sin crear un sistema monolítico ni depender de un único agente de IA.

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    CLIENTES MCP (Codex, Claude, Cursor, OpenCode)      │
└─────────────────────────────────────────────────────────────────────────┘
                                 │ STDIO / Streamable HTTP
                                 ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                         MCP SERVER CORE                                 │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐   │
│  │  Server     │  │  Command    │  │  Response   │  │  Error      │   │
│  │  (dispatch) │  │  Execution  │  │  Management │  │  Handling   │   │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐   │
│  │ Tool        │  │ Resource    │  │ Prompt      │  │ Validation  │   │
│  │ Registry    │  │ Registry    │  │ Registry    │  │ Engine      │   │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐   │
│  │ Project     │  │ File System │  │ Build       │  │ Diagnostics │   │
│  │ Context     │  │ Manager     │  │ Integration │  │ Engine      │   │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘   │
│  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐  ┌─────────────┐   │
│  │ Security    │  │ Logging     │  │ Operation   │  │ (events)    │   │
│  │ Layer       │  │ System      │  │ Tracker     │  │             │   │
│  └─────────────┘  └─────────────┘  └─────────────┘  └─────────────┘   │
└─────────────────────────────────────────────────────────────────────────┘
                                 │ Interfaces bien definidas (DTOs, Protocolos)
                                 ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                   PROJECT ADAPTER LAYER                                 │
│  ┌───────────────────────────────────────────────────────────────────┐  │
│  │  rme_adapter.py — único punto de conexión con WorkspaceServices   │  │
│  │  y ICoreEngine de RME Alpha AI (sin importar el Core directamente)│  │
│  └───────────────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────────────┘
                                 │ WorkspaceServices → ICoreEngine → Core certificado
                                 ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    RME ALPHA AI (proyecto real)                         │
│  WorkspaceServices → adapter.py → BaseWorkspaceEngine → Core certificado│
│  (modo Certified o Null si el Core no está disponible)                  │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Módulos y responsabilidades

Cada módulo tiene una responsabilidad única y claramente definida. Se comunican entre sí mediante DTOs (data transfer objects) e interfaces estables (`Protocol` de Python).

### 2.1 MCP Server Core (`server.py`)

**Responsabilidad:** Orquestar el ciclo de vida del servidor MCP: inicialización, negociación de capacidades (`initialize`), despacho de métodos (`tools/call`, `resources/read`, `prompts/list`, `ping`) y gestión de sesiones.

**No contiene:** lógica de negocio del proyecto, validación de parámetros específica, ejecución de comandos del sistema ni acceso a archivos. Eso delega en otros módulos.

**Interfaz pública:**
- `initialize(params) -> ServerCapabilities`
- `dispatch(method, params, client_name) -> Any`
- `stop() -> None`

---

### 2.2 Project Adapter Layer (`project_adapter/rme_adapter.py`)

**Responsabilidad:** Único puente entre el MCP Server Core y el proyecto RME Alpha AI. Traduce llamadas genéricas del servidor en operaciones reales sobre `WorkspaceServices` / `ICoreEngine`.

**Regla de oro:** el servidor MCP **nunca** importa `workspace_core.adapter` ni el Core certificado directamente. Toda interacción pasa por este adaptador, que a su vez usa `WorkspaceServices` (fachada pública ya existente).

**Por qué existe:** permite cambiar el proyecto subyacente (o usar un mock en tests) sin tocar el servidor MCP.

**Interfaz pública (ICoreProjectAdapter):**
- `get_status() -> ProjectStatus`
- `open_map(path) -> OperationResult`
- `read_tile(x, y, z) -> TileInfo`
- `paint_tile(x, y, z, tile_id) -> OperationResult`
- `erase_tile(x, y, z) -> OperationResult`
- `get_assets() -> AssetsInfo`
- `get_tilesets(category_id) -> TilesetList`
- `get_sprite_grid(tileset_id) -> SpriteList`
- `get_item_type_info(item_id) -> ItemTypeInfo`
- `get_creature_catalog(kind) -> CreatureCatalog`
- `run_critic() -> CriticResult`
- `validate_selection(coords) -> ValidationResult`
- `generate_validation_report() -> ValidationReport`
- `get_full_report() -> FullReport`
- `get_diagnostics() -> DiagnosticsList`
- `execute_blueprint(plan) -> OperationResult`
- `export_otbm(destination) -> OperationResult`
- `get_operation_logs(limit) -> OperationLogList`
- `get_operation_status(operation_id) -> OperationRecord`

---

### 2.3 Tool Registry (`tool_registry.py`)

**Responsabilidad:** Registro declarativo de herramientas MCP. Cada herramienta declara:
- `name`, `description`
- `input_schema` (JSON Schema de entrada)
- `output_schema` (JSON Schema de salida)
- `category` (A–G del master prompt)
- `permission_level` (READ/WRITE/EXECUTE/ADMIN)
- `handler` (callable que ejecuta la operación)
- `destructive` (bool)
- `requires_open_map` (bool)

**Interfaz pública:**
- `register(tool) -> None`
- `get(name) -> ToolDefinition | None`
- `list_tools() -> list[ToolDefinition]`
- `to_mcp_list() -> list[dict]` (para `tools/list`)

---

### 2.4 Resource Registry (`resource_registry.py`)

**Responsabilidad:** Registro de recursos MCP (URIs legibles por clientes). Permite descubrir y leer recursos expuestos por el servidor.

**Recursos iniciales:**
- `mcp://workspace/status` — estado en vivo del servidor y proyecto
- `mcp://workspace/audit` — últimos N eventos de auditoría
- `mcp://workspace/structure` — estructura de directorios del proyecto
- `mcp://workspace/configuration` — configuración del proyecto
- `mcp://workspace/assets` — assets del cliente Tibia activos
- `mcp://workspace/diagnostics` — diagnósticos del Core

**Interfaz pública:**
- `list_resources() -> list[Resource]`
- `read_resource(uri) -> ResourceContent`

---

### 2.5 Prompt Registry (`prompt_registry.py`)

**Responsabilidad:** Registro de prompts MCP (plantillas de interacción guiada). Los clientes pueden descubrirlos y usarlos para generar solicitudes estructuradas.

**Prompts iniciales:**
- `mcp_safe_map_change` — solicitar un cambio de mapa restringido por el Planner con alcance explícito
- `mcp_create_game_component` — crear un componente de juego (ground, wall, house, spawn)
- `mcp_inspect_tile` — inspeccionar un tile con contexto completo
- `mcp_validate_and_build` — validar una región antes de construir

**Interfaz pública:**
- `list_prompts() -> list[Prompt]`
- `get_prompt(name) -> PromptDefinition`
- `render_prompt(name, args) -> str`

---

### 2.6 Command Execution Engine (`command_execution_engine.py`)

**Responsabilidad:** Ejecutar operaciones autorizadas del proyecto de forma controlada. Recibe una orden (nombre de herramienta + argumentos), valida permisos, ejecuta vía el Project Adapter y devuelve un resultado estructurado.

**Características:**
- Operaciones atómicas cuando el adaptador lo soporte (snapshot → aplicar → commit, con rollback ante fallo)
- Timeout configurable por operación
- Registro de cada ejecución en el Operation Tracker
- No ejecuta comandos del sistema arbitrarios

**Interfaz pública:**
- `execute(tool_name, args, client_name) -> CommandResult`
- `cancel(operation_id) -> bool`
- `get_status(operation_id) -> OperationStatus`

---

### 2.7 Project Context Manager (`project_context_manager.py`)

**Responsabilidad:** Mantener el contexto del proyecto visible para el servidor: mapa cargado, selección activa, documento actual, metadatos del mundo, activos disponibles, estado de validación.

**Interfaz pública:**
- `get_context() -> ProjectContext`
- `refresh_context() -> None`
- `get_map_metadata() -> MapMetadata`
- `get_selection() -> SelectionInfo`

---

### 2.8 File System Manager (`file_system_manager.py`)

**Responsabilidad:** Operaciones de lectura/escritura de archivos dentro del workspace, con estrictas protecciones:
- Validación de rutas (no path traversal)
- Lista de directorios permitidos (por defecto solo la raíz del workspace)
- Protección de archivos críticos del proyecto (nunca se modifican vía MCP)
- Sanitización de argumentos

**Interfaz pública:**
- `read_file(path) -> FileContent`
- `create_file(path, content) -> OperationResult`
- `edit_file(path, old_string, new_string) -> OperationResult`
- `delete_file(path) -> OperationResult`
- `rename_file(old_path, new_path) -> OperationResult`
- `list_directory(path) -> DirectoryListing`
- `validate_path(path) -> PathDecision`

---

### 2.9 Build Integration (`build_integration.py`)

**Responsabilidad:** Integrar el servidor con las herramientas de compilación y testing del proyecto: `pyproject.toml`, `rme_batch_cli.py`, pytest, PyInstaller.

**Operaciones soportadas:**
- `run_build` — generar .bat seguro y ejecutar (solo operaciones permitidas: open_map, planner_query, create_proposal)
- `run_tests` — ejecutar pytest sobre `tests/`
- `run_linter` — (pendiente de integración con flake8/ruff si existe)
- `validate_project` — validar selección o región del mundo
- `inspect_build_errors` — leer logs de build
- `inspect_test_results` — leer resultados de pytest

**Interfaz pública:**
- `run_build(spec) -> BuildResult`
- `run_tests(path) -> TestResult`
- `validate_project(bounds) -> ValidationResult`
- `get_build_errors() -> BuildErrorList`

---

### 2.10 Diagnostics Engine (`diagnostics_engine.py`)

**Responsabilidad:** Agregar y exponer diagnósticos del servidor y del proyecto: métricas de proceso (RAM/CPU), estado del Core, advertencias, historial de eventos de auditoría, bloqueos activos.

**Interfaz pública:**
- `get_status() -> ServerStatus`
- `get_metrics() -> ProcessMetrics`
- `get_diagnostics() -> DiagnosticList`
- `get_full_report() -> FullReport`

---

### 2.11 Validation Engine (`validation_engine.py`)

**Responsabilidad:** Validar parámetros de entrada de cada herramienta antes de ejecutar. Reglas:
- Tipos correctos (int, str, bool, list)
- Rangos válidos (coordenadas dentro de 0–65535, z 0–15)
- No vacío para strings obligatorios
- Longitudes máximas para peticiones (MAX_REQUEST_CHARS = 4000)
- Rutas dentro de directorios permitidos

**Interfaz pública:**
- `validate_tool_args(tool_name, args) -> ValidationDecision`
- `validate_coordinates(x, y, z) -> CoordinateDecision`
- `validate_file_path(path) -> PathDecision`

---

### 2.12 Security Layer (`security_layer.py`)

**Responsabilidad:** Control de acceso y autorización. Niveles de permiso:
- **READ:** consulta e inspección (solo lectura)
- **WRITE:** creación y modificación de archivos y tiles
- **EXECUTE:** ejecución de comandos y herramientas autorizadas
- **ADMIN:** operaciones administrativas y configuración del servidor

**Mecanismos:**
- Lista permitida de operaciones (fail-closed: desconocido = denegado)
- Protección de archivos críticos del proyecto
- Protección contra path traversal
- Token de sesión (reutiliza el token IPC existente de `windows_secret_store`)
- Registro de decisiones de autorización para auditoría
- No expone secretos en logs ni respuestas

**Interfaz pública:**
- `can_execute(tool_name, user_level) -> SecurityDecision`
- `validate_path(path) -> PathDecision`
- `is_critical_file(path) -> bool`

---

### 2.13 Logging System (`logging_system.py`)

**Responsabilidad:** Registro estructurado de operaciones, eventos, errores y métricas. Usa `logging` de Python con formateo JSON opcional. Nunca escribe secretos, tokens ni credenciales.

**Interfaz pública:**
- `log_operation(operation_id, event, details) -> None`
- `log_error(operation_id, error, blocker) -> None`
- `get_recent_logs(limit) -> list[LogEntry]`

---

### 2.14 Error Handling (`error_handling.py`)

**Responsabilidad:** Gestión centralizada de errores. Convierte excepciones en respuestas MCP estructuradas sin exponer tracebacks internos, secretos ni rutas del sistema.

**Códigos de error estandarizados:**
- `RME-MCP-TOOL-NOT-ALLOWED`
- `RME-MCP-INSUFFICIENT-PERMISSION`
- `RME-MCP-INVALID-PARAMETER`
- `RME-MCP-PATH-TRAVERSAL`
- `RME-MCP-PATH-OUTSIDE-ALLOWED`
- `RME-MCP-CRITICAL-FILE`
- `RME-MCP-OPERATION-ERROR`
- `RME-MCP-OPERATION-NOT-FOUND`
- `RME-MCP-READ-ERROR`, `RME-MCP-WRITE-ERROR`, `RME-MCP-DELETE-ERROR`, `RME-MCP-RENAME-ERROR`

**Interfaz pública:**
- `handle_error(exc, context) -> ErrorResponse`
- `format_blocker(blocker, message) -> dict`

---

### 2.15 Response Management (`response_management.py`)

**Responsabilidad:** Construir respuestas MCP estructuradas y consistentes: `{"ok", "message", "blocker", "payload", "operation_id"}` para herramientas y `{"contents": [...]}` para resources.

**Interfaz pública:**
- `success(message, payload, operation_id) -> dict`
- `failure(message, blocker, payload, operation_id) -> dict`
- `mcp_tool_response(result) -> dict` (para `tools/call`)
- `mcp_resource_response(uri, mime_type, text) -> dict` (para `resources/read`)

---

### 2.16 Operation Tracker (`operations.py`)

**Responsabilidad:** Registro acotado en memoria de todas las operaciones MCP ejecutadas (id, agente, herramienta, archivos afectados, estado, errores, resultado, duración). Ya implementado en `mcp_operations.py`.

**Interfaz pública:**
- `start_operation(...) -> operation_id`
- `finish_operation(operation_id, status, ...) -> None`
- `get_operation(operation_id) -> dict | None`
- `get_recent(limit) -> list[dict]`

---

## 3. Flujo de ejecución de una herramienta MCP

```
Cliente MCP
    │
    ▼
tools/call {name, arguments}
    │
    ▼
MCP Server Core (dispatch)
    │
    ├─► Validation Engine: validar argumentos
    │
    ├─► Security Layer: verificar permiso (READ/WRITE/EXECUTE/ADMIN)
    │
    ├─► Operation Tracker: iniciar operación (operation_id)
    │
    ├─► Command Execution Engine: ejecutar vía Project Adapter
    │       │
    │       ▼
    │   Project Adapter Layer (rme_adapter)
    │       │
    │       ▼
    │   WorkspaceServices / ICoreEngine (RME Alpha AI)
    │       │
    │       ▼
    │   Core certificado (o modo Null)
    │
    ├─► Command Execution Engine: capturar resultado
    │
    ├─► Operation Tracker: finalizar operación (ok/error/blocked)
    │
    ├─► Response Management: construir respuesta estructurada
    │
    ▼
Cliente MCP ← respuesta {ok, message, blocker, payload, operation_id}
```

---

## 4. Principios de diseño

1. **No acoplamiento innecesario:** el servidor MCP no importa `workspace_core.adapter` ni el Core certificado directamente. Toda interacción pasa por `Project Adapter Layer`.
2. **Interfaces estables:** los módulos se comunican mediante DTOs y `Protocol`. Se puede reemplazar cualquier módulo sin romper los demás.
3. **Fail-closed:** una operación no autorizada, con parámetros inválidos o fuera de los directorios permitidos se rechaza por defecto.
4. **Operaciones atómicas:** cuando el adaptador lo soporte, las modificaciones del mapa usan snapshot → aplicar → commit con rollback ante fallo.
5. **Extensibilidad:** nuevas herramientas se registran en `Tool Registry` sin modificar el Core del servidor.
6. **No inventar capacidades:** cada herramienta conecta a una función real de `WorkspaceServices` o del adaptador; no se simulan resultados.
7. **Seguridad por defecto:** archivos críticos protegidos, path traversal bloqueado, credenciales nunca expuestas.

---

## 5. Estructura de directorios propuesta

```
mcp_server/
├── mcp_server.py                    # Punto de entrada (STDIO, compatibilidad con el existente)
├── mcp_operations.py                # OperationTracker (ya implementado)
├── mcp_security.py                  # Security Layer (ya implementado)
├── mcp_tools_registry.py            # Tool Registry (ya implementado)
├── MCP_ARCHITECTURE.md              # Este documento
├── mcp_server_core/                 # Nuevo paquete modular del servidor
│   ├── __init__.py
│   ├── interfaces.py                # DTOs y Protocolos (ICoreProjectAdapter, etc.)
│   ├── server.py                    # MCP Server Core
│   ├── tool_registry.py             # Tool Registry (duplicación controlada o reexportación)
│   ├── resource_registry.py         # Resource Registry
│   ├── prompt_registry.py           # Prompt Registry
│   ├── command_execution_engine.py  # Command Execution Engine
│   ├── project_context_manager.py   # Project Context Manager
│   ├── file_system_manager.py       # File System Manager
│   ├── build_integration.py         # Build Integration
│   ├── diagnostics_engine.py        # Diagnostics Engine
│   ├── validation_engine.py         # Validation Engine
│   ├── security_layer.py            # Security Layer (reexporta mcp_security.py)
│   ├── logging_system.py            # Logging System
│   ├── error_handling.py            # Error Handling
│   ├── response_management.py       # Response Management
│   └── project_adapter/
│       ├── __init__.py
│       └── rme_adapter.py           # Adaptador a RME Alpha AI (WorkspaceServices)
├── docs/
│   ├── MCP_TOOLS_REFERENCE.md
│   ├── MCP_RESOURCES_REFERENCE.md
│   ├── MCP_PROMPTS_REFERENCE.md
│   ├── MCP_SECURITY.md
│   ├── MCP_CONFIGURATION.md
│   ├── MCP_CLIENT_INTEGRATION.md
│   ├── MCP_DEVELOPMENT_GUIDE.md
│   └── MCP_TROUBLESHOOTING.md
└── tests/
    └── test_mcp_architecture.py     # Pruebas de la nueva arquitectura
```

---

## 6. Criterios de aceptación de la Fase 2

- [ ] `MCP_ARCHITECTURE.md` define responsabilidad de cada uno de los 16 módulos
- [ ] Paquete `mcp_server_core/` creado con módulos separados (no monolítico)
- [ ] Interfaces/Protocolos definidos en `interfaces.py`
- [ ] `Project Adapter Layer` conecta con `WorkspaceServices` sin importar el Core directamente
- [ ] El servidor puede inicializarse y listar herramientas usando la nueva arquitectura
- [ ] Compatibilidad total con las 14 herramientas originales de `mcp_server.py`
- [ ] Documentación de los 12 archivos de referencia pendiente (Fase 9)

---

*Documento de diseño de la Fase 2. Basado en el análisis real del proyecto RME Alpha AI (Fase 1). No se inventan capacidades ni funcionalidades inexistentes.*