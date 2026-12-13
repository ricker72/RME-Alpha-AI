# Project Architecture Skill

> **RME Alpha AI — Skill: Arquitectura del Proyecto**
>
> Nivel: Especializado  
> Dominio: Mantener la coherencia arquitectónica al desarrollar nuevas funcionalidades en RME Alpha AI.  
> Basado en: `MCP_ARCHITECTURE.md` (Fase 2), `workspace_core/interfaces.py` (ICoreEngine, DTOs), `workspace_core/services.py` (fachada de servicios), `workspace_core/adapter.py` (frontera del Core), `mcp_server.py` (servidor MCP existente), `mcp_server_core/` (arquitectura modular nueva).

---

## 1. Descripción

Esta Skill establece los principios y procedimientos para mantener la coherencia arquitectónica al desarrollar nuevas funcionalidades en RME Alpha AI y en su servidor MCP. Está basada en la arquitectura real del proyecto, no en suposiciones.

---

## 2. Objetivo

Permitir que un agente autorizado desarrolle nuevas funcionalidades respetando:

- La separación de capas: UI → WorkspaceServices → ICoreEngine → adapter → Core certificado.
- El principio de que el servidor MCP no importa el Core certificado directamente.
- La interfaz estable `ICoreProjectAdapter` del Project Adapter Layer.
- Los niveles de permiso (READ/WRITE/EXECUTE/ADMIN) y la lista permitida de operaciones.
- La protección de archivos críticos del proyecto.

---

## 3. Instrucciones de uso

1. **Leer primero** `MCP_ARCHITECTURE.md` para entender el diseño modular del servidor MCP.
2. **Leer** `workspace_core/interfaces.py` para entender los DTOs y protocolos (`ICoreEngine`, `ICoreProjectAdapter`, `CommandResult`, etc.).
3. **No importar** `workspace_core.adapter` ni el Core certificado directamente desde el servidor MCP; usar `WorkspaceServices` / `ICoreProjectAdapter`.
4. **Registrar nuevas herramientas** en el `ToolRegistry` (o en `mcp_server_bridge.py` vía `register_tool`) con esquema de entrada/salida, categoría, nivel de permiso y handler.
5. **Validar parámetros** con `ValidationEngine` y autorizar con `SecurityLayer` antes de ejecutar.
6. **Registrar cada operación** en `OperationTracker` para trazabilidad.

---

## 4. Contexto del proyecto

### Arquitectura de capas (UI → Core)

```
Cliente MCP (STDIO)
    │
    ▼
mcp_server.py  (proxy STDIO, JSON-RPC 2.0, 14 herramientas originales)
    │
    ▼
workspace_ipc.LocalIpcBridge  (loopback TCP 127.0.0.1:37421, token efímero, rme/auth)
    │
    ▼
Qt process (RME Alpha AI)
    │
    ▼
WorkspaceServices (fachada agregada: Project, Map, AI, Validator, Knowledge, Asset, Diagnostics...)
    │
    ▼
ICoreEngine (interfaz estable en workspace_core/interfaces.py)
    │
    ▼
BaseWorkspaceEngine (workspace_core/adapter.py)
    │
    ▼
Core certificado del Agente RME (opcional; modo Null si no disponible)
```

### Arquitectura modular del MCP Server (`mcp_server_core/`)

| Módulo | Responsabilidad |
|---|---|
| `server.py` | MCP Server Core: inicialización, capacidades, despacho, sesiones. |
| `interfaces.py` | DTOs y Protocolos estables (ICoreProjectAdapter, CommandResult, SecurityDecision, etc.). |
| `tool_registry.py` | Registro de herramientas MCP. |
| `resource_registry.py` | Registro de resources MCP. |
| `prompt_registry.py` | Registro de prompts MCP. |
| `command_execution_engine.py` | Ejecución controlada de operaciones. |
| `project_context_manager.py` | Contexto del proyecto. |
| `file_system_manager.py` | Operaciones de archivos con protecciones. |
| `build_integration.py` | Integración con build/testing. |
| `diagnostics_engine.py` | Diagnósticos y métricas. |
| `validation_engine.py` | Validación de parámetros. |
| `security_layer.py` | Niveles de permiso y control de acceso. |
| `logging_system.py` | Registro estructurado de operaciones. |
| `error_handling.py` | Códigos de error estandarizados. |
| `response_management.py` | Respuestas MCP estructuradas. |
| `project_adapter/rme_adapter.py` | Puente a RME Alpha AI vía WorkspaceServices. |

### Principio fundamental de no acoplamiento

El servidor MCP se comunica con el proyecto a través de interfaces bien definidas (`ICoreProjectAdapter` → `WorkspaceServices` → `ICoreEngine`), evitando acoplamientos innecesarios. Nuevas herramientas se añaden al `ToolRegistry` sin reconstruir toda la arquitectura.

---

## 5. Procedimientos

### 5.1 Añadir una nueva herramienta MCP

1. **Definir el esquema** de entrada y salida (JSON Schema).
2. **Elegir la categoría** (A–G del master prompt) y el nivel de permiso (READ/WRITE/EXECUTE/ADMIN).
3. **Crear el handler** que delegue en `WorkspaceServices` o `ICoreProjectAdapter`.
4. **Registrar la herramienta** en `mcp_server_bridge.py` mediante `register_tool()` o en `_register_bridge_default_tools()` de `mcp_server.py`.
5. **Verificar** que la herramienta aparezca en `tools/list` y que se pueda ejecutar con `tools/call`.

### 5.2 Añadir un nuevo módulo al servidor MCP

1. **Crear el archivo** en `mcp_server_core/` siguiendo el patrón de los módulos existentes (interfaz en `interfaces.py`, implementación en su propio archivo).
2. **Actualizar `mcp_server_core/__init__.py`** si es necesario exportar el nuevo módulo.
3. **Integra** el nuevo módulo en `mcp_server_bridge.py` o en `mcp_server.py` según corresponda.

### 5.3 Modificar el Project Adapter Layer

1. **No modificar** `workspace_core/adapter.py` directamente desde el servidor MCP; el adapter ya existe en el proyecto.
2. **Extender** `mcp_server_core/project_adapter/rme_adapter.py` para añadir nuevos métodos que deleguen en `WorkspaceServices`.
3. **Mantener** la interfaz `ICoreProjectAdapter` estable; no cambiar firmas de métodos existentes.

### 5.4 Validar antes de aplicar cambios

1. **Validar parámetros** con `ValidationEngine.validate_tool_args()`.
2. **Verificar permisos** con `SecurityLayer.can_execute()`.
3. **Verificar rutas** con `SecurityLayer.validate_file_path()` (para operaciones de archivo).
4. **Verificar archivos críticos** con `SecurityLayer.is_critical_file()`.

---

## 6. Restricciones

- **No importar el Core certificado directamente**: el servidor MCP nunca importa `workspace_core.adapter` ni los paquetes del Core (`core/editor/`, `core/world_engine/`). Toda interacción pasa por `WorkspaceServices` / `ICoreProjectAdapter`.
- **No modificar archivos críticos**: `mcp_server.py`, `workspace_core/interfaces.py`, `workspace_core/services.py`, `workspace_core/adapter.py`, `main.py`, `pyproject.toml`, etc. están protegidos por `McpSecurity` (bloqueo `RME-MCP-CRITICAL-FILE`).
- **No duplicar funcionalidades**: no crear módulos que dupliquen el renderer, Planner, brushes, catálogos u OTBM del Core.
- **No inventar capacidades**: cada herramienta debe conectar a una función real de `WorkspaceServices` o del adapter; no simular resultados.
- **Fail-closed**: operaciones no autorizadas, parámetros inválidos o rutas fuera de directorios permitidos se rechazan por defecto.
- **Modo Null**: si el Core certificado no está disponible, ciertas operaciones (export OTBM) están bloqueadas (`RULE-33-C`).

---

## 7. Herramientas MCP relacionadas

| Herramienta | Propósito |
|---|---|
| `rme_get_project_structure` | Estructura de directorios y archivos. |
| `rme_get_project_modules` | Lista de módulos Python. |
| `rme_get_project_configuration` | Archivos de configuración (`pyproject.toml`, `requirements.txt`). |
| `rme_get_status` | Estado del servidor y proyecto. |
| `rme_get_full_report` | Reporte completo de diagnósticos. |
| `rme_get_diagnostics` | Diagnósticos crudos del engine. |
| `rme_get_operation_logs` | Logs de operaciones MCP (auditoría). |
| `rme_search_code` | Buscar texto en archivos fuente. |
| `rme_read_file` | Leer archivos de texto. |

---

## 8. Ejemplos prácticos

### Ejemplo 1: Añadir una nueva herramienta MCP

```python
# En mcp_server.py, dentro de _register_bridge_default_tools():
self.bridge.register_tool(
    name="rme_nueva_herramienta",
    description="Descripción de la nueva herramienta",
    input_schema={"type": "object", "properties": {"param": {"type": "string"}}, "required": ["param"]},
    output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}, "message": {"type": "string"}}},
    category="Project Intelligence",
    permission_level=PermissionLevel.READ,
    handler=self._handle_nueva_herramienta,
)
```

### Ejemplo 2: Consultar la arquitectura de interfaces

```json
{
  "name": "rme_read_file",
  "arguments": {
    "path": "workspace_core/interfaces.py"
  }
}
```

### Ejemplo 3: Verificar que el Core está listo

```json
{
  "name": "rme_get_status",
  "arguments": {}
}
```

Verificar `core_ready: true` antes de intentar operaciones de mapa.

---

## 9. Criterios de validación

- El agente conoce las capas de arquitectura: UI → WorkspaceServices → ICoreEngine → adapter → Core certificado.
- El agente sabe que el servidor MCP no importa el Core certificado directamente.
- El agente conoce la interfaz `ICoreProjectAdapter` como el puente estable hacia el proyecto.
- El agente sabe registrar nuevas herramientas con esquema, categoría, permiso y handler.
- El agente sabe validar parámetros y permisos antes de ejecutar operaciones.
- El agente sabe que los archivos críticos están protegidos contra escritura vía MCP.

---

*Skill generada durante la Fase 7 del MCP Server universal para RME Alpha AI. Basada exclusivamente en código fuente real del repositorio y en `MCP_ARCHITECTURE.md` (Fase 2).*
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
