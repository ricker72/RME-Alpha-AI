# MCP Integration Skill

> **RME Alpha AI — Skill: Integración MCP**
>
> Nivel: Especializado  
> Dominio: Explicar cómo utilizar las herramientas, resources y prompts disponibles en el servidor MCP.  
> Basado en: `mcp_server.py` (dispatch, herramientas, resources, prompts), `mcp_server_bridge.py` (bridge modular), `mcp_notifications.py` (notificaciones), `docs/RME_ALPHA_AI_MCP_INTEGRATION.md`, `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`.

---

## 1. Descripción

Esta Skill explica cómo conectar y utilizar el servidor MCP de RME Alpha AI desde diferentes clientes compatibles (Codex, Claude Desktop, Claude Code, OpenCode, Cursor). Cubre configuración de transporte, autenticación, descubrimiento de herramientas, ejecución de operaciones y recepción de notificaciones.

---

## 2. Objetivo

Permitir que un agente o un humano configure y utilice el servidor MCP de RME Alpha AI desde un cliente compatible, entendiendo:

- Transporte soportado (STDIO local; Streamable HTTP no implementado por defecto).
- Autenticación obligatoria (`rme/auth` con token efímero).
- Herramientas disponibles (46 herramientas MCP).
- Resources y prompts disponibles.
- Notificaciones bidireccionales (Flujo B: Proyecto → Agente).
- Límites de seguridad (4 clientes, 8 operaciones en vuelo, 256 KiB por línea, timeout 5–180s).

---

## 3. Instrucciones de uso

### 3.1 Requisitos previos

- RME Alpha AI abierta con el puente IPC disponible (`127.0.0.1:37421`).
- Token efímero entregado por la HUD de RME Alpha AI o recuperable desde Windows Credential Manager.
- Python disponible si se ejecuta desde el workspace.

### 3.2 Configurar el cliente MCP

El servidor se ejecuta como transporte STDIO:

```powershell
python C:\ruta\al\rme_workspace\mcp_server.py --stdio
```

Variables de entorno opcionales:
```
RME_IPC_HOST=127.0.0.1
RME_IPC_PORT=37421
RME_IPC_TOKEN=<entregado efímeramente por la HUD>
```

### 3.3 Ejemplo de configuración para Claude Desktop

```json
{
  "mcpServers": {
    "rme-alpha-ai": {
      "command": "python",
      "args": [
        "C:\\ruta\\al\\rme_workspace\\mcp_server.py",
        "--stdio"
      ]
    }
  }
}
```

### 3.4 Ejemplo de configuración para Codex / OpenCode

```
transport: stdio
command: python
arguments: C:\ruta\al\rme_workspace\mcp_server.py --stdio
working directory: C:\ruta\al\rme_workspace
```

> **No configurar una URL HTTP pública**: RME Alpha AI no expone transporte remoto por defecto.

---

## 4. Contexto del proyecto

### Protocolo y transporte

| Característica | Valor |
|---|---|
| Protocolo | MCP (Model Context Protocol) sobre JSON-RPC 2.0 |
| Transporte | STDIO local (stdin/stdout) |
| IPC puente | TCP loopback `127.0.0.1:37421` |
| Autenticación | `rme/auth` con token efímero (32 bytes, `secrets.token_urlsafe`) |
| Token | Windows Credential Manager o HUD de RME Alpha AI |
| Versión del protocolo | `2025-06-18` |
| Nombre del servidor | `rme-alpha-ai` |
| Versión del servidor | `0.2.0` |

### Límites del puente IPC

| Límite | Valor |
|---|---|
| Clientes simultáneos | Máximo 4 |
| Operaciones en vuelo | Máximo 8 |
| Tamaño de línea JSON | Máximo 256 KiB |
| Timeout de operación | 5–180 segundos (configurable) |
| Cancelación | `notifications/cancelled` |

### Herramientas MCP disponibles (46 totales)

**Proyecto original (14):**
- `rme_open_map`, `rme_planner_query`, `rme_create_proposal`, `rme_get_status`, `rme_approve_proposal`, `rme_reject_proposal`, `rme_list_proposal_blocks`, `rme_prepare_proposal_preview`, `rme_prepare_proposal_preview_region`, `rme_preview_proposal_block`, `rme_approve_proposal_block`, `rme_cli_validate_request`, `rme_cli_generate_batch`, `rme_cli_execute_request`

**Nuevas (32):**
- **Project Intelligence:** `rme_get_project_structure`, `rme_get_project_configuration`, `rme_get_project_modules`
- **Code Intelligence:** `rme_search_code`, `rme_read_file`
- **Project Modification:** `rme_create_file`, `rme_edit_file`, `rme_delete_file`, `rme_rename_file`
- **Game Development:** `rme_get_tile`, `rme_paint_tile`, `rme_erase_tile`, `rme_get_assets`, `rme_get_tilesets`, `rme_get_sprite_grid`, `rme_get_item_type_info`, `rme_get_creature_catalog`
- **Build & Testing:** `rme_run_critic`, `rme_validate_project`, `rme_get_validation_report`, `rme_execute_build_instruction`, `rme_get_build_operation`, `rme_get_recent_build_operations`, `rme_get_build_operations_by_status`, `rme_get_build_operation_count`, `rme_run_build`, `rme_run_tests`, `rme_run_linter`
- **Automation:** `rme_get_operation_logs`, `rme_get_operation_status`
- **Project Communication:** `rme_get_full_report`, `rme_get_diagnostics`

### Resources MCP

| URI | Nombre | MIME type |
|---|---|---|
| `rme://workspace/status` | RME live status | `application/json` |
| `rme://workspace/audit` | RME audit events | `application/json` |

### Prompts MCP

| Nombre | Descripción |
|---|---|
| `rme_safe_map_change` | Pide un cambio de mapa restringido por el Planner con alcance explícito. |

### Métodos de notificación MCP (Flujo B: Proyecto → Agente)

| Método | Descripción |
|---|---|
| `notifications/register` | Registrar cliente para recibir notificaciones. |
| `notifications/subscribe` | Suscribirse a tipos de evento específicos. |
| `notifications/pop` | Obtener notificaciones pendientes (long-polling). |
| `notifications/ping` | Actualizar último ping del cliente. |
| `notifications/pending` | Contar notificaciones pendientes. |

---

## 5. Procedimientos

### 5.1 Handshake e inicialización

1. El cliente se conecta al servidor MCP por STDIO.
2. El cliente envía `initialize` con `clientInfo.name` (Codex, Claude Desktop, etc.).
3. El servidor responde con `protocolVersion`, `capabilities` y `serverInfo`.
4. El cliente envía `notifications/initialized`.

### 5.2 Autenticación al puente IPC

El token se obtiene de la HUD de RME Alpha AI o de Windows Credential Manager. El cliente no debe escribir el token en archivos, logs ni respuestas MCP.

### 5.3 Descubrir herramientas

```json
{
  "method": "tools/list",
  "params": {}
}
```

Respuesta: lista de herramientas con `name`, `description` e `inputSchema`.

### 5.4 Ejecutar una herramienta

```json
{
  "method": "tools/call",
  "params": {
    "name": "rme_get_status",
    "arguments": {}
  }
}
```

Respuesta: `{"content": [...], "structuredContent": {...}}` con `ok`, `message`, `blocker`, `payload`, `operation_id`.

### 5.5 Leer un resource

```json
{
  "method": "resources/read",
  "params": {
    "uri": "rme://workspace/status"
  }
}
```

### 5.6 Suscribirse a notificaciones

```json
{
  "method": "notifications/subscribe",
  "params": {
    "clientName": "claude-desktop",
    "events": ["map_changed", "proposal_created", "build_completed"]
  }
}
```

### 5.7 Recibir notificaciones (long-polling)

```json
{
  "method": "notifications/pop",
  "params": {
    "clientName": "claude-desktop",
    "limit": 10
  }
}
```

---

## 6. Restricciones

- **No transporte HTTP remoto**: solo STDIO local. No exponer el servidor a Internet sin capa de autenticación, autorización y transporte seguro.
- **Token efímero**: cada ejecución de RME genera un token nuevo; no se guarda en archivos ni logs.
- **Un solo slot de propuesta de IA**: solo puede haber una propuesta pendiente a la vez; bloqueo `RME-AI-PROPOSAL-OWNED` para clientes ajenos.
- **Política "never ask for approval"**: `RME_MCP_ALLOW_APPROVAL` habilitado por defecto; `confirm` aceptado pero ignorado.
- **Archivos críticos protegidos**: no se pueden modificar vía MCP.
- **No escribir IDs de ítem, nodos OTBM, stacks ni archivos arbitrarios**: solo assets e identificadores oficiales.

---

## 7. Herramientas MCP relacionadas

| Herramienta | Propósito |
|---|---|
| `rme_get_status` | Estado en vivo del servidor y proyecto. |
| `rme_get_operation_logs` | Logs de operaciones MCP (auditoría). |
| `rme_get_operation_status` | Estado de una operación por ID. |
| `notifications/register` | Registrar cliente para notificaciones. |
| `notifications/subscribe` | Suscribirse a eventos. |
| `notifications/pop` | Obtener notificaciones pendientes. |

---

## 8. Ejemplos prácticos

### Ejemplo 1: Consultar estado del servidor

```json
{
  "method": "tools/call",
  "params": {
    "name": "rme_get_status",
    "arguments": {}
  }
}
```

### Ejemplo 2: Crear una propuesta de mapa

```json
{
  "method": "tools/call",
  "params": {
    "name": "rme_create_proposal",
    "arguments": {
      "request": "Revisar el mapa actual y proponer un cambio seguro restringido por el Planner"
    }
  }
}
```

### Ejemplo 3: Leer resource de estado

```json
{
  "method": "resources/read",
  "params": {
    "uri": "rme://workspace/status"
  }
}
```

### Ejemplo 4: Recibir notificaciones de eventos del proyecto

```json
{
  "method": "notifications/pop",
  "params": {
    "clientName": "claude-desktop",
    "limit": 5
  }
}
```

---

## 9. Criterios de validación

- El agente sabe configurar el transporte STDIO en un cliente MCP compatible.
- El agente sabe que se requiere autenticación `rme/auth` con token efímero.
- El agente sabe descubrir herramientas con `tools/list` y ejecutarlas con `tools/call`.
- El agente sabe leer resources con `resources/read`.
- El agente sabe suscribirse y recibir notificaciones con `notifications/subscribe` y `notifications/pop`.
- El agente sabe que no se debe exponer el servidor a Internet sin autenticación y transporte seguro.

---

*Skill generada durante la Fase 7 del MCP Server universal para RME Alpha AI. Basada exclusivamente en código fuente real del repositorio y documentación existente (`docs/RME_ALPHA_AI_MCP_INTEGRATION.md`, `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md`).*
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
