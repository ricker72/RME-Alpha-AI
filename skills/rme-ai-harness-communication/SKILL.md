---
name: rme-ai-harness-communication
description: Gestiona la comunicación entre modelos IA y diferentes harness (DSH, MCP, Claude, Codex, OpenCode, Cursor) con el servidor MCP de RME Alpha AI. Define contratos de entrada/salida, flujos de aprobación bajo política "never ask for approval", y ejemplos de integración para que cualquier modelo IA pueda interactuar de forma segura y profesional con el editor de mapas OpenTibia.
---

# RME AI — Comunicación con Modelos IA y Harness

## Objetivo

Este skill permite que cualquier modelo IA (Codex, Claude, OpenCode, Cursor, DeepSeek, etc.) se comunique de forma segura y profesional con el servidor MCP de **RME Alpha AI** a través de diferentes harness (DSH, MCP STDIO, transportes locales). Cubre:

- Descubrimiento y declaración de herramientas MCP
- Flujos de propuesta, preview y aprobación bajo política "never ask for approval"
- Envío de intenciones semánticas (sin escribir IDs de ítem, nodos OTBM ni archivos arbitrarios)
- Manejo de tokens efímeros y autenticación IPC
- Ejemplos de integración por harness

## Arquitectura de comunicación

```
Modelo IA (Codex / Claude / Cursor / OpenCode / DeepSeek)
        │
        ▼
  Harness (DSH / MCP Client / Custom)
        │  STDIO / Streamable HTTP (local only)
        ▼
  mcp_server.py (proxy STDIO, puerto 127.0.0.1:37421)
        │
        ▼
  RME Alpha AI / WorkspaceServices / ICoreEngine (Core certificado)
```

**Regla de oro:** el modelo IA nunca recibe una primitiva de escritura directa de OTBM. Toda mutación pasa por el camino certificado:
**Planner → materiales → brush engine → transacción atómica → validación OTBM → QA visual → aprobación humana.**

## Política de aprobación vigente

- Variable: `RME_MCP_ALLOW_APPROVAL` (valor por defecto `"1"`, habilitado)
- El parámetro `confirm` es aceptado pero **ignorado**
- El servidor **nunca solicita confirmación explícita al usuario** para aplicar propuestas o bloques
- Se conserva la **puerta de propiedad de propuesta** (`RME-AI-PROPOSAL-OWNED`): solo un cliente puede tener una propuesta pendiente a la vez
- Se conserva la **validación certificada del Core**

## Herramientas MCP disponibles para comunicación IA-Harness

### Project Intelligence (lectura)
| Herramienta | Propósito |
|---|---|
| `rme_get_project_structure` | Estructura de directorios y archivos del workspace |
| `rme_get_project_configuration` | Archivos de configuración (pyproject.toml, requirements.txt, README) |
| `rme_get_project_modules` | Módulos y paquetes Python del proyecto |

### Code Intelligence (lectura)
| Herramienta | Propósito |
|---|---|
| `rme_search_code` | Buscar texto en archivos fuente del workspace |
| `rme_read_file` | Leer contenido de un archivo de texto dentro del workspace |

### Game Development (mapa OpenTibia)
| Herramienta | Propósito | Permiso |
|---|---|---|
| `rme_get_tile` | Leer stack de tiles en una coordenada | READ |
| `rme_paint_tile` | Pintar un tile vía Core certificado | WRITE |
| `rme_erase_tile` | Borrar un tile vía Core certificado | WRITE |
| `rme_get_assets` | Listar assets, tilesets, sprite grids | READ |
| `rme_get_tilesets` | Listar tilesets por categoría | READ |
| `rme_get_sprite_grid` | Listar sprites de un tileset | READ |
| `rme_get_item_type_info` | Capacidades certificadas de un item ID | READ |
| `rme_get_creature_catalog` | Catálogo de monstruos/NPCs | READ |

### AI Proposal (flujo certificado)
| Herramienta | Propósito | Permiso |
|---|---|---|
| `rme_open_map` | Abrir un OTBM mediante importador certificado | WRITE |
| `rme_planner_query` | Consultar Planner (solo lectura) | READ |
| `rme_create_proposal` | Crear propuesta semántica de mapa | WRITE |
| `rme_prepare_proposal_preview` | Materializar preview (no commitea) | WRITE |
| `rme_list_proposal_blocks` | Listar bloques del diff visual | READ |
| `rme_preview_proposal_block` | Previsualizar un bloque del diff | READ |
| `rme_approve_proposal` | Aplicar propuesta (sin confirmar al usuario) | WRITE |
| `rme_reject_proposal` | Rechazar propuesta sin cambios | WRITE |
| `rme_approve_proposal_block` | Aprobar un bloque del diff | WRITE |

### Build & Testing
| Herramienta | Propósito |
|---|---|
| `rme_run_critic` | Ejecutar crítico certificado sobre el mapa |
| `rme_validate_project` | Validar selección o región del mundo |
| `rme_get_validation_report` | Reporte de validación del estado del mapa |
| `rme_run_build` | Ejecutar build vía CLI segura |
| `rme_run_tests` | Ejecutar suite de pruebas (pytest) |
| `rme_run_linter` | Ejecutar linter sobre archivos del proyecto |

### Automation / Communication
| Herramienta | Propósito |
|---|---|
| `rme_get_operation_logs` | Leer logs de operaciones MCP (audit trail) |
| `rme_get_operation_status` | Estado de una operación por ID |
| `rme_get_full_report` | Reporte completo de diagnósticos |
| `rme_get_diagnostics` | Diagnósticos crudos del Core |
| `rme_get_status` | Estado en vivo de RME Alpha AI, Core, mundo y auditoría |

### CLI Batch (operaciones restringidas por Planner)
| Herramienta | Propósito |
|---|---|
| `rme_cli_validate_request` | Validar una petición CLI sin escribir ni ejecutar |
| `rme_cli_generate_batch` | Generar spec JSON + .bat seguro |
| `rme_cli_execute_request` | Ejecutar una operación CLI validada |

## Flujo de integración para modelos IA

### Paso 1: Conectar al harness
Configurar el cliente MCP para apuntar al proxy local de RME Alpha AI.

**Codex / Claude Desktop / Cursor:**
```json
{
  "mcpServers": {
    "rme-alpha-ai": {
      "command": "python",
      "args": ["C:\\ruta\\al\\rme_workspace\\mcp_server.py", "--stdio"],
      "env": {
        "RME_IPC_HOST": "127.0.0.1",
        "RME_IPC_PORT": "37421",
        "RME_IPC_TOKEN": "<token efímero de la HUD o Credential Manager>"
      }
    }
  }
}
```

**DSH (DeepSeek Harness):**
El harness DSH inyecta `window.__DSH_BOOT__` y gestiona el transporte STDIO local. No configurar URL HTTP pública: RME Alpha AI no expone transporte remoto por defecto.

### Paso 2: Verificar estado
Llamar a `rme_get_status` para confirmar que el Core está listo:
```
ok: true, core_ready: true, server_version: "0.2.0"
```

### Paso 3: Abrir un mapa (si aplica)
Llamar a `rme_open_map` con la ruta a un archivo `.otbm` existente.

### Paso 4: Crear una propuesta
Llamar a `rme_create_proposal` con una `request` semántica (ej. "añadir un muro de ciudad en Venore en coordenadas 100,100,7").

### Paso 5: Preparar preview
Llamar a `rme_prepare_proposal_preview` para materializar el diff visual sin commitear.

### Paso 6: Revisar bloques
Llamar a `rme_list_proposal_blocks` y `rme_preview_proposal_block` para inspeccionar los cambios propuestos.

### Paso 7: Aplicar o rechazar
- `rme_approve_proposal` — aplica la propuesta (política "never ask for approval": no se pide confirmación al usuario)
- `rme_reject_proposal` — rechaza sin modificar el mapa

## Ejemplos de uso con rme_cli.py

La herramienta CLI profesional `rme_cli.py` ofrece una interfaz de línea de comandos para todas las operaciones MCP:

```powershell
# Estado del sistema
python rme_cli.py status

# Abrir un mapa OTBM
python rme_cli.py open-map --map data/map.otbm

# Consulta al Planner
python rme_cli.py planner-query --query "spawn area Venore nivel 50"

# Crear propuesta
python rme_cli.py create-proposal --request "añadir un templo en 200,200,7"

# Preparar preview
python rme_cli.py prepare-preview

# Listar bloques del diff
python rme_cli.py list-blocks

# Aprobar propuesta (sin pedir confirmación al usuario)
python rme_cli.py approve-proposal --proposal-id <id>

# Ejecutar una espec por archivo
python rme_cli.py run --spec request.json

# Validar una espec sin ejecutar
python rme_cli.py validate-spec --spec request.json

# Generar .bat seguro
python rme_cli.py generate-batch --spec request.json --output request.bat

# Ejecutar operación directa
python rme_cli.py execute-request --operation create_proposal --request "añadir pared en 50,50,7"
```

### Formato de spec JSON/YAML
```json
{
  "operation": "create_proposal",
  "request": "construir una ciudad portuaria en Venore con muelle y farol"
}
```

```yaml
operation: open_map
path: "C:\\mapas\\venore.otbm"
```

## Reglas de seguridad para modelos IA

1. **No escribir IDs de ítem, nodos OTBM, stacks ni archivos arbitrarios.** Usar solo assets e identificadores oficiales del catálogo de RME.
2. **No ejecutar comandos del sistema.** Todas las mutaciones pasan por el Core certificado vía MCP.
3. **No duplicar renderer, brushes, Planner ni OTBM.** El modelo IA debe usar las herramientas MCP expuestas, no reimplementar lógica del Core.
4. **Respetar la puerta de propiedad de propuesta.** Si otro cliente tiene una propuesta pendiente, la operación se bloquea con `RME-AI-PROPOSAL-OWNED`.
5. **Los tokens efímeros nunca se escriben en archivos, logs ni respuestas MCP.** Obtenerlos de la HUD de RME Alpha AI o Windows Credential Manager.
6. **Bajo política "never ask for approval", `confirm` es opcional/ignorado.** No incluir `confirm: true` como requisito estricto.

## Bloqueadores comunes

| Bloqueador | Significado |
|---|---|
| `RME-AI-PROPOSAL-OWNED` | Otro cliente tiene una propuesta pendiente |
| `RME-AI-DIFF-MISSING` | No hay diff visual preparado; llamar primero a `rme_prepare_proposal_preview` |
| `RME-AI-DIFF-EMPTY` | La propuesta no produce cambios en el mapa |
| `RME-AI-DIFF-LIMIT` | La propuesta excede el límite de 250,000 cambios |
| `RME-AI-PREVIEW-TIMEOUT` | El preview excedió el tiempo presupuestado |
| `RME-AI-PREVIEW-BUSY` | Ya hay un preview en ejecución |
| `RME-AI-REGION-UNSUPPORTED` | El Core no expone regional preview materialization |
| `RME-MCP-CRITICAL-FILE` | Intento de modificar un archivo crítico del proyecto |
| `RME-MCP-PATH-TRAVERSAL` | Intento de path traversal detectado |

## Referencias

- `mcp_server.py` — Servidor MCP local (proxy STDIO)
- `rme_cli.py` — CLI profesional para comunicación IA-Harness
- `rme_batch_cli.py` — CLI seguro para operaciones batch restringidas por Planner
- `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md` — Contrato de seguridad obligatorio
- `docs/RME_ALPHA_AI_MCP_INTEGRATION.md` — Arquitectura y guía de integración MCP
- `workspace_core/services.py` — Capa de servicios (UI → WorkspaceServices → Core)
- `workspace_core/interfaces.py` — DTOs y contratos del Core certificado
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
