# PROJECT_ARCHITECTURE_ANALYSIS.md

> **RME Alpha AI — Auditoría y análisis del proyecto (Fase 1 del MCP Server universal)**
>
> Estado: **Completado** — Análisis basado exclusivamente en código fuente real del repositorio.
> No se inventan funcionalidades ni capacidades inexistentes.

---

## 1. Resumen ejecutivo

**Producto:** RME Alpha AI (versión 1.0.5-alpha, nombre del ejecutable: `RME_Alpha_AI.exe`)  
**Autor:** @ricker72 (Agente RME)  
**Licencia:** MIT  
**Tipo de producto:** Editor de mapas para OpenTibia impulsado por IA, con GUI PySide6 (Qt) y puente MCP local (STDIO).  
**Tecnología principal:** Python 3.11+, PySide6 >= 6.8, requests, lupa, PyInstaller (build).  
**Motor de juego / engine:** No usa un motor gráfico de terceros. Renderiza tiles y sprites de Tibia sobre Qt/OpenGL mediante su propio `workspace_core/rendering`. El Core certificado del Agente RME (`core/editor/workspace_agent_service.py`, `core/world_engine/world_engine.py`) se resuelve en tiempo de ejecución vía `RME_AGENT_CORE_PATH` y opera en modo **Null** (demo) si no está disponible.

Ya existe un servidor MCP parcial en `mcp_server.py` (STDIO, proxy hacia el proceso Qt por IPC autenticado en loopback TCP). La Fase 1 delimita exactamente qué existe, qué falta y cómo extenderlo sin romper la arquitectura actual.

---

## 2. Identificación de tecnologías

| Categoría | Tecnología / archivo | Detalle |
|---|---|---|
| Lenguaje principal | Python 3.11+ | `pyproject.toml` (`requires-python = ">=3.11"`) |
| Framework GUI | PySide6 >= 6.8, < 7 | Ventana principal, viewports, docks, diálogos RME |
| Build / empaquetado | PyInstaller >= 6, < 7 | `build_release.py`, `rme_workspace.spec`, ejecutable portable ~400 MiB |
| HTTP cliente | requests >= 2.31, < 3 | Proveedores de IA (Ollama, OpenRouter, PaxSenix) |
| Lua bindings | lupa >= 2.0 | Lectura de `monster/` y `npc/` Lua del servidor del usuario |
| Serialización / datos | JSON, XML, SQLite | OTBM, items.xml, tilesets, brushs, borders, planner_knowledge.sqlite3 |
| Protocolo MCP | Implementación propia (no usa SDK oficial de MCP) | `mcp_server.py` + `workspace_ipc.py` (JSON-RPC 2.0 sobre STDIO + loopback TCP) |
| IPC local | TCP loopback `127.0.0.1:37421` + token efímero | `workspace_ipc.LocalIpcBridge`, `windows_secret_store` (Credential Manager) |
| Persistencia de mapas | OTBM (OpenTibia Binary Map) | Importación/exportación certificada, gate de 512 MiB, rate limiting |
| Assets del cliente Tibia | `appearances-*.dat`, `catalog-content.json`, `Tibia.dat`/`.spr` | No están incluidos por motivos legales; se piden en el primer inicio |
| Tests | pytest | `tests/` con marcadores `integration` (requieren Core certificado y fixture OTBM) |
| Secretos | Variables de entorno / Windows Credential Manager | `secret_guard.py` audita antes de empaquetar |

---

## 3. Organización de directorios (raíz del Workspace)

```
RME Alpha AI workspace root
├── mcp_server.py                 # Servidor MCP parcial (STDIO -> IPC proxy)
├── main.py                       # Punto de entrada del editor Qt
├── mainwindow.py                 # Ventana principal (205 kB)
├── workspace_ipc.py              # Puente IPC autenticado (loopback TCP)
├── rme_batch_cli.py              # CLI segura (solo open_map/planner_query/create_proposal)
├── generation_integration.py     # Orquestación de bloques de revisión del diff visual
├── generation_governance.py      # Gobernanza de generación (BlockReview, QualityScore, ...)
├── runtime_metrics.py            # Métricas de proceso (RAM/CPU, umbrales)
├── windows_secret_store.py       # Token efímero en Credential Manager
├── secret_guard.py               # Auditoría de credenciales antes de publicar
├── app_theme.py, style_profile.py, res.py, fix.py, mat.py, sub.py, sub2.py, sub3.py
├── build_release.py, rme_workspace.spec, pyproject.toml, requirements.txt
├── README.md, ReleaseNotes.md, MANUAL_USUARIO.md
├── docs/
│   ├── RME_ALPHA_AI_MCP_INTEGRATION.md
│   └── RME_ALPHA_AI_MCP_SECURITY_DESIGN.md
├── workspace_core/               # Capa de servicios y frontera del Core certificado
│   ├── interfaces.py             # DTOs + protocolos ICoreEngine / EP / WGL / PH
│   ├── services.py               # Fachada agregada (Project, Map, AI, Validator, ...)
│   ├── adapter.py                # Único módulo que importa el Core certificado (4000+ líneas)
│   ├── runtime.py                # Descubrimiento de rutas (Core, assets, materiales, planner)
│   ├── editor/                   # Motores de brushes, IA visual, mutación atómica, catálogos
│   ├── rendering/                # Motor de renderizado propio (mapa, sprites, aparencias)
│   ├── brushes/                  # Brushes certificados (ground, wall, door, house, spawn, ...)
│   ├── material_sync/            # Sincronización de assets desde carpeta del cliente Tibia
│   └── ...
├── panels/                       # Docks y diálogos de la GUI (MCP control, AI, spawns, tiles, ...)
├── viewport/                     # Control del viewport renderizado
├── widgets/                      # Widgets reutilizables
├── scripts/                      # Utilidades de release, diagnóstico, empaquetado
├── tests/                        # Suite pytest (incluye test_mcp_*.py)
├── resources/                    # Árboles versionados data-15.30 / data-15.33 / materials
│   ├── items.xml, tilesets.xml, brushs.xml, borders.xml, materials.xml
│   └── ... (miles de XML de assets)
├── dist_current/                 # Build actual
├── .agents/skills/               # Skill rme-opentibia-code-guardian (obligatoria pre-vuelo)
├── .cursor/rules/                # Regla Cursor del Code Guardian
├── __pycache__/, .pytest_cache/, .github/, .opencode/
```

---

## 4. Arquitectura general

### 4.1 Capas (desde la GUI hacia el Core)

```
Usuario / Cliente MCP (Codex, Claude Desktop, OpenCode, Cursor)
        |
        v
mcp_server.py  (RmeMcpServer)  --STDIO JSON-RPC 2.0-->  workspace_ipc.LocalIpcBridge
        |                                                  (loopback TCP 127.0.0.1:37421,
        |                                                  token efímero, rme/auth)
        v                                                  v
Qt process (RME Alpha AI)  -->  WorkspaceServices (workspace_core/services.py)
        |                                                  |
        v                                                  v
ICoreEngine (workspace_core/interfaces.py)  -->  BaseWorkspaceEngine (adapter.py)
        |                                                  |
        v                                                  v
Certified Agente RME Core (core/editor, core/world_engine)  [opcional; modo Null si falta]
```

**Principio clave:** la UI y el MCP **nunca** importan el Core directamente. Toda comunicación pasa por `workspace_core/adapter.py`, que es la única frontera permitida. El MCP es un **proxy**: no inicia un Core alternativo; si RME Alpha AI no está abierta o el puente IPC no está disponible, termina con error (código 2).

### 4.2 Servicios expuestos por `WorkspaceServices`

| Servicio | Responsabilidad |
|---|---|
| `ProjectService` | Nuevo/abrir/guardar proyecto, metadata, dirty flag, recientes |
| `MapService` | Abrir OTBM, chunks, pisos, pintar, borrar, snapshots atómicos, transacciones, export OTBM/LUA, undo/redo, selección, copiar/pegar/mover/rotar/espejar |
| `AIService` | Propuestas de IA (generate/preview/approve/reject), proveedor IA, API keys, diff visual |
| `BlueprintService` | Ejecutar blueprints |
| `WorldEngineService` | Generar región por prompt |
| `CriticService` | Ejecutar critic y obtener puntuación |
| `KnowledgeService` | Consultas al Planner con evidencia de apariencias / mundo OTBM / assets del cliente |
| `ValidatorService` | Validar selección, tile, región, mundo; análisis de áreas de spawn; monstruos sugeridos (solo preview) |
| `AssetService` | Assets, tilesets, sprite grid, categorías de terreno, color minimap, info de tipo de ítem |
| `DiagnosticsService` | Estado del Core, estadísticas, reporte completo |
| `editor.EditorController` | Control del editor activo |
| `creature_catalog.CreatureCatalogLoader` | Catálogo de monstruos/NPCs (1834 monstruos + 1080 NPCs del registro oficial) |
| `metadata.MetadataEditorService` | Registros de towns, houses, spawns, npcs, zones, waypoints |
| `viewport_observer.ViewportObserverService` | Observador de viewport |

---

## 5. Sistemas principales y módulos

### 5.1 Motor de propuestas de IA (`workspace_core/editor/ai_visual_proposal.py`)

- `AIVisualProposalEngine` construye un **diff visual no mutante** (`AIVisualDiff`) a partir de una `AiProposal`.
- Límite de 250 000 cambios (`max_changes`).
- Validación de cada entrada contra el Core (`validate_selection`, protección de zonas, ground id 9999 rechazado).
- **Aplicación atómica:** captura snapshot (`capture_edit_snapshot`), aplica `replace_tile_stack`, pasa por `visual_gate` (ViewportVisualFeedbackLoop), confirma con `commit_edit_transaction`, y rollback completo ante cualquier fallo (`RME-ATOMIC-ROLLBACK`).
- `apply_selected()` permite aprobar solo un bloque de revisión (chunk 16×16), manteniendo el resto para revisión posterior.

### 5.2 Puente de mutación certificada (`workspace_core/editor/certified_map_mutation_bridge.py`)

- `CertifiedMapMutationBridge` copia de stacks `TileStack` editables al `WorldModel` certificado, con journal para rollback ante fallo.
- Normaliza atributos de ítem (action_id, unique_id, text, description, count, duration, decaying_state, written_by, charges) desde las claves numéricas del OTB.

### 5.3 Adaptador del Core (`workspace_core/adapter.py`)

- `BaseWorkspaceEngine(ICoreEngine)` — implementación real (modo "Certified" si el Core está disponible, "Null"/demo si no).
- `AssetProvider` — lee `catalog-content.json`, resuelve `appearances-*.dat` vía `AppearanceProvider`, genera tilesets y sprites paginados (máx. 48 por tileset).
- Soporte multi-documento (paridad RME: un tab = un documento con su propio mundo + undo/redo).
- Motores de aplicación: bordes (`apply_borders`), brushes estructurales (`apply_structural_brush`), planes semánticos (`apply_semantic_plan`).
- Pintado validado: cada `paint_tiles` / `paint_brush` pasa `validate_tile_placement` antes de mutar.

### 5.4 IPC y seguridad (`workspace_ipc.py`, `mcp_server.py`)

- `LocalIpcBridge`: servidor TCP loopback, hasta 4 clientes concurrentes, 8 operaciones en vuelo, líneas JSON limitadas a 256 KiB, timeout 5–180 s, cancelación vía `notifications/cancelled`.
- Autenticación `rme/auth` con token efímero (32 bytes, `secrets.token_urlsafe`) guardado en Windows Credential Manager vía `windows_secret_store`.
- `RmeMcpServer` expone 13 herramientas MCP (ver sección 6), 2 resources (`rme://workspace/status`, `rme://workspace/audit`) y 1 prompt (`rme_safe_map_change`).
- **Propiedad de propuesta entre clientes:** un solo slot de propuesta pendiente; bloqueo `RME-AI-PROPOSAL-OWNED` para clientes ajenos; mismo cliente puede iterar.
- **Política de sesión "never ask for approval":** `RME_MCP_ALLOW_APPROVAL` habilitado por defecto ("1"); `confirm` aceptado pero ignorado; no se pide confirmación explícita al usuario. Se conserva la puerta de propiedad y la validación certificada.

### 5.5 CLI segura (`rme_batch_cli.py`)

- Operaciones permitidas: `open_map`, `planner_query`, `create_proposal`.
- Genera `.bat` validado que invoca a `mcp_server.py --stdio` pasando el token por entorno.
- `MAX_REQUEST_CHARS = 4000`. No acepta comandos del sistema ni escritura directa de OTBM.

### 5.6 Renderizado y assets

- `workspace_core/rendering/`: `render_engine.py`, `map_drawer.py`, `appearance_resolver.py`, `sprite_sheet_resolver.py`, `texture_cache.py`, `outfit_template.py`, `async_sheet_loader.py`, `gl_compat.py`, `art_provider.py`.
- Brushes certificados en `workspace_core/brushes/`: terrain, wall, door, carpet, table, doodad, house, spawn, monster, npc, waypoint, teleport, rope, magic effect, flood fill, border, mountain, random, replace, eraser, raw, protection zone, no pvp, house exit, stair.
- Assets versionados bajo `resources/`: `data-15.30`, `data-15.33`, `materials`, árboles de brushs/borders/tilesets, `items.xml`.
- Sincronización de materiales (`workspace_core/material_sync/`): escanea carpeta del cliente Tibia, reporta `dead_refs` vs `new_ids`, escribe solo con diff confirmado y `.bak`, `resources/materials` (15.24 base) es intocable.

---

## 6. Inventario de herramientas MCP existentes (mcp_server.py)

| Herramienta | Categoría | Lectura/Escritura | Descripción |
|---|---|---|---|
| `rme_get_status` | Project Intelligence | Lectura | Estado Core, mapa, mundo, auditoría, métricas |
| `rme_open_map` | Project Intelligence | Lectura (abrir OTBM) | Abre un `.otbm` existente vía importador certificado |
| `rme_planner_query` | Code Intelligence / Project Intelligence | Lectura | Consulta conocimiento del Planner, sin mutación |
| `rme_create_proposal` | Project Modification / Game Development | Escritura (propuesta) | Genera propuesta semántica sujeta a Planner y validación |
| `rme_approve_proposal` | Project Modification | Escritura (aplicar) | Aplica propuesta previa (política never-ask) |
| `rme_reject_proposal` | Project Modification | Escritura | Rechaza propuesta sin modificar el mapa |
| `rme_list_proposal_blocks` | Code Intelligence | Lectura | Lista bloques de revisión del diff visual actual |
| `rme_prepare_proposal_preview` | Project Modification | Lectura (preview) | Previsualiza propuesta sin commit |
| `rme_prepare_proposal_preview_region` | Project Modification | Lectura (preview regional) | Previsualización regional acotada |
| `rme_preview_proposal_block` | Code Intelligence | Lectura | Previsualiza un bloque del diff |
| `rme_approve_proposal_block` | Project Modification | Escritura (bloque) | Aprueba un bloque certificado |
| `rme_cli_validate_request` | Build & Testing | Lectura | Valida especificación CLI sin escribir ni ejecutar |
| `rme_cli_generate_batch` | Build & Testing | Escritura (archivos .spec/.bat) | Genera JSON spec y BAT seguro |
| `rme_cli_execute_request` | Automation / Build & Testing | Escritura (vía proxy) | Ejecuta operación CLI validada vía MCP |

**Resources:**
- `rme://workspace/status` — estado en vivo
- `rme://workspace/audit` — últimos 200 eventos de auditoría

**Prompts:**
- `rme_safe_map_change` — solicita un cambio de mapa restringido por el Planner con alcance explícito

---

## 7. Oportunidades de integración MCP

El proyecto ya tiene una base sólida de MCP, pero el servidor actual es un **proxy parcial** enfocado en propuestas de mapa. Para cumplir el objetivo del MCP Server universal (lectura, escritura, creación, modificación, build, testing, diagnóstico, comunicación bidireccional), las oportunidades son:

| Área | Estado actual | Oportunidad |
|---|---|---|
| Project Info / Structure | Parcial (`rme_get_status`, `rme_open_map`) | Expandir a estructura completa de directorios, módulos, dependencias, configuración |
| Code Intelligence | Nulo en MCP | `search_code`, `read_file`, `inspect_class/function/module`, `analyze_code`, `find_references/dependencies`, `detect_code_issues` |
| Project Modification | Parcial (solo propuestas de mapa) | `create_file`, `edit_file`, `patch_file`, `delete_file`, `rename_file`, `create_module/class/function`, `modify_configuration` |
| Game Development | Parcial (propuestas de tiles, spawns, criaturas) | `inspect_game_system`, `create/modify_game_component`, `inspect/create_game_asset`, `inspect/create_game_object`, `inspect/create/modify_scene`, `inspect_game_entities/events/resources` |
| Build & Testing | Parcial (CLI validado) | `run_build`, `run_tests`, `validate_project`, `run_linter`, `inspect_build_errors/test_results`, `run_diagnostics` |
| Automation | Parcial (CLI batch) | `execute_project_command`, `execute_workflow`, `run_script`, `create_automation`, `inspect_automation`, `get_operation_status` |
| Project Communication | Parcial (events internos en memoria) | `send/receive/publish_project_event`, `get_project_events`, `get_operation_result`, `get_execution_logs` |
| Transporte | STDIO local + IPC loopback | Añadir Streamable HTTP para acceso remoto/multiusuario (opcional, con autenticación) |
| Skills | Nulas | Las 8 Skills requeridas (Project Analysis, Game Development, Code Modification, Asset Management, Build & Testing, MCP Integration, Debugging, Project Architecture) |
| Documentación | 2 docs MCP existentes | Los 12 documentos requeridos (README, arquitectura, referencia de tools/resources/prompts, seguridad, configuración, integración cliente, guía desarrollo, troubleshooting, changelog) |
| Tests MCP | 3 tests existentes (`test_mcp_proposal_ownership.py`, `test_mcp_ipc_security.py`, `test_mcp_ipc_certified_integration.py`) | Ampliar a pruebas de descubrimiento de tools/resources/prompts, validación de parámetros, escritura de archivos, protección de directorios, recuperación ante fallos |

---

## 8. Riesgos y restricciones

1. **Dependencia del Core certificado:** El adapter (`workspace_core/adapter.py`) intenta resolver `core/editor/workspace_agent_service.py` y `core/world_engine/world_engine.py`. Si no se encuentra (`RME_AGENT_CORE_PATH`), opera en modo **Null** (demo) y operaciones como `export_otbm` están bloqueadas (`RULE-33-C`). El MCP proxy tampoco inicia un Core alternativo; falla si RME Alpha AI no está abierto.
2. **Token efímero:** El token de IPC vive solo en memoria y Credential Manager. Cada ejecución de RME genera uno nuevo. El cliente MCP debe obtenerlo de la HUD o del almacén seguro; no debe escribirse en archivos ni logs.
3. **Un solo slot de propuesta de IA:** Solo puede haber una propuesta pendiente a la vez. Otros clientes quedan bloqueados con `RME-AI-PROPOSAL-OWNED` hasta aprobar/rechazar.
4. **No hay transporte HTTP remoto por defecto:** Solo STDIO local. Cualquier acceso remoto requiere fase separada de firma, aislamiento y autenticación.
5. **No inventar IDs de ítem, materiales, brushes ni reglas OTBM:** Toda propuesta debe ir por catálogos oficiales, materiales certificados y brush engines. Nunca escribir IDs directamente.
6. **Tamaño de distribución:** Gate de 95 MiB para GitHub; los binarios (~400 MiB) se publican vía GitHub Releases, nunca en Git.
7. **Credenciales:** `secret_guard.py` debe ejecutarse antes de empaquetar; las claves solo en variables de entorno o almacén del SO.
8. **Licencia de assets:** Los assets del cliente Tibia (`appearances-*.dat`, `Tibia.dat/.spr`) no están incluidos por motivos legales; el usuario debe proveerlos.

---

## 9. Propuesta de arquitectura MCP (Fase 2+)

Mantener el servidor independientemente del código principal cuando sea viable, comunicándose mediante interfaces bien definidas:

```
MCP Server Core (nuevo paquete mcp_server_core/)
├── server.py              -- Bucle MCP (STDIO + Streamable HTTP opcional)
├── capability_negotiation.py -- Handshake, initialize, capacidades
├── tool_registry.py       -- Registro y dispatch de herramientas
├── resource_registry.py   -- Registro y lectura de resources
├── prompt_registry.py     -- Registro de prompts
├── command_execution_engine.py -- Ejecución validada de operaciones
├── project_context_manager.py -- Contexto del proyecto (estructura, código, assets)
├── file_system_manager.py -- Lectura/escritura con protección (path traversal, directorios autorizados)
├── build_integration.py   -- Integración con build/tests/linter del proyecto
├── diagnostics_engine.py  -- Diagnósticos y métricas
├── validation_engine.py   -- Validación de parámetros y operaciones
├── security_layer.py      -- Niveles READ/WRITE/EXECUTE/ADMIN, lista permitida, auditoría
├── logging_system.py      -- Registro de operaciones y eventos
├── error_handling.py      -- Gestión de errores sin exponer secretos
└── response_management.py -- Respuestas estructuradas MCP

Project Adapter Layer (adapta a RME Alpha AI existente)
├── rme_adapter.py         -- Mapea llamadas MCP -> WorkspaceServices / ICoreEngine
├── rme_map_adapter.py     -- Operaciones de mapa (abrir OTBM, chunks, tiles, spawns)
├── rme_ai_adapter.py      -- Propuestas de IA (create/preview/approve/reject/blocks)
├── rme_cli_adapter.py     -- CLI batch (validate/generate/execute)
└── rme_ipc_adapter.py     -- Puente IPC existente (workspace_ipc, mcp_server.py)

Bidirectional Communication
├── event_bus.py           -- Bus de eventos internos del proyecto
├── notification_bridge.py -- Notificaciones hacia clientes MCP (Resources + Notifications)
└── operation_tracker.py   -- Trazabilidad de operaciones (id, agente, tool, archivos, estado, errores, resultado)
```

**Principio fundamental:** el MCP Server comunica con RME Alpha AI a través de `WorkspaceServices` y `ICoreEngine` (ya definidos en `interfaces.py`), sin acoplamiento directo al Core interno. Nuevas herramientas se añaden al `Tool Registry` sin reconstruir la arquitectura.

---

## 10. Criterios de aceptación de la Fase 1

- [x] Lenguaje identificado: Python 3.11+
- [x] Frameworks y dependencias identificados: PySide6, requests, lupa, PyInstaller
- [x] Motor de juego identificado: renderizado propio sobre Qt/OpenGL; Core certificado opcional (modo Null si falta)
- [x] Arquitectura general identificada: capas UI -> WorkspaceServices -> ICoreEngine -> adapter -> Core certificado
- [x] Organización de directorios mapeada
- [x] Sistemas principales identificados: propuestas de IA, mutación atómica, puente certificado, adaptador, IPC, CLI, renderizado, assets, material sync
- [x] Módulos y subsistemas catalogados (services, editor, rendering, brushes, material_sync, panels, viewport, widgets)
- [x] Interfaces de usuario identificadas: PySide6 GUI, paneles, docks, HUDs
- [x] Sistemas de almacenamiento identificados: OTBM, XML, JSON, SQLite, Credential Manager
- [x] Formatos de archivo identificados: .otbm, .xml, .json, .dat, .spr, .lua, .py, .bat
- [x] Sistemas de comunicación identificados: STDIO MCP, IPC loopback TCP, token efímero, rme/auth
- [x] Herramientas de compilación identificadas: PyInstaller, build_release.py, rme_workspace.spec
- [x] Sistemas de pruebas identificados: pytest, tests/ (marcador integration)
- [x] Dependencias externas identificadas: cliente Tibia assets (no bundleados), Ollama/OpenRouter/PaxSenix (opcionales)
- [x] Puntos de entrada identificados: main.py, mcp_server.py, rme_batch_cli.py
- [x] APIs internas identificadas: interfaces.py (ICoreEngine, DTOs), services.py, adapter.py
- [x] Interfaces de extensión identificadas: plugin discovery (manifiesto, hash, firma, aislamiento), aún sin ejecución
- [x] Herramientas MCP existentes inventariadas (13 tools, 2 resources, 1 prompt)
- [x] Oportunidades de integración catalogadas por categoría (A–G del master prompt)
- [x] Riesgos y restricciones documentados
- [x] Propuesta de arquitectura modular para Fase 2+

---

## 11. Estado y siguiente fase

**Fase 1 — Auditoría y análisis: COMPLETADA.**  
El proyecto es RME Alpha AI, un editor de mapas OpenTibia en Python/PySide6 con un servidor MCP parcial ya implementado (`mcp_server.py`) que funciona como proxy STDIO hacia el proceso Qt por IPC autenticado. Existen pruebas de propiedad de propuesta, seguridad IPC y integración certificada.

**Siguiente: Fase 2 — Diseño de arquitectura MCP.**  
Diseñar la arquitectura modular (MCP Server Core, Project Adapter Layer, Tool Registry, Resource Registry, Prompt Registry, Command Execution Engine, Project Context Manager, File System Manager, Build Integration, Diagnostics Engine, Validation Engine, Security Layer, Logging System, Error Handling, Response Management) respetando el principio de no acoplamiento innecesario y reutilizando `WorkspaceServices` / `ICoreEngine` como frontera hacia el proyecto real.

---

*Documento generado durante la Fase 1 del MCP Server universal para RME Alpha AI. Basado exclusivamente en código fuente real del repositorio ubicado en `C:\Users\samatha\Videos\rme_workspace\rme_workspace`.*