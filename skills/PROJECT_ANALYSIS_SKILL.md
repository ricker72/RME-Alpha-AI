# Project Analysis Skill

> **RME Alpha AI — Skill: Análisis de Proyecto**
>
> Nivel: Especializado  
> Dominio: Comprensión de arquitectura, módulos, dependencias y convenciones del proyecto RME Alpha AI.  
> Basado en: `PROJECT_ARCHITECTURE_ANALYSIS.md` (Fase 1), código fuente real de `workspace_core/`, `mcp_server.py`, `main.py`, `mainwindow.py`.

---

## 1. Descripción

Esta Skill permite a un agente de IA comprender la arquitectura interna, los módulos, las dependencias y las convenciones de codificación del proyecto RME Alpha AI. Proporciona una guía estructurada para explorar el código fuente sin asumir funcionalidades inexistentes.

RME Alpha AI es un editor de mapas para OpenTibia escrito en Python 3.11+ con PySide6 (Qt). No usa un motor gráfico de terceros; renderiza tiles y sprites de Tibia sobre Qt/OpenGL mediante su propio motor de renderizado en `workspace_core/rendering/`. El Core certificado del Agente RME (`core/editor/workspace_agent_service.py`, `core/world_engine/world_engine.py`) es opcional: si no se encuentra vía `RME_AGENT_CORE_PATH`, el sistema opera en modo **Null** (demo).

---

## 2. Objetivo

Permitir que cualquier agente autorizado (Codex, Claude, Cursor, OpenCode) comprenda:

- Qué tecnologías usa el proyecto y en qué versión.
- Cómo está organizado el directorio raíz y cada subdirectorio importante.
- Cuáles son los sistemas principales y cómo se comunican entre sí.
- Qué herramientas MCP están disponibles para consultar el proyecto.
- Qué restricciones de seguridad se aplican (archivos críticos, path traversal, niveles de permiso).

---

## 3. Instrucciones de uso

1. **Leer primero** `PROJECT_ARCHITECTURE_ANALYSIS.md` en la raíz del workspace para obtener el diagnóstico técnico completo.
2. **Usar las herramientas MCP** de Project Intelligence para consultar información en tiempo real:
   - `rme_get_project_structure` — estructura de directorios y archivos.
   - `rme_get_project_configuration` — contenido de `pyproject.toml`, `requirements.txt`, `README.md`, etc.
   - `rme_get_project_modules` — lista de módulos Python.
   - `rme_search_code` — buscar texto en archivos fuente.
   - `rme_read_file` — leer el contenido de un archivo de texto.
3. **No asumir** qué motor, framework o lenguaje usa el proyecto; verificar siempre con las herramientas anteriores.
4. **Respetar las convenciones** de nomenclatura y estilo observadas en el código real (snake_case para funciones y variables, PascalCase para clases, comentarios en español en la mayoría de archivos).

---

## 4. Contexto del proyecto

| Elemento | Valor real |
|---|---|
| Nombre del producto | RME Alpha AI |
| Versión | 1.0.5-alpha (GUI), MCP Server 0.2.0 |
| Lenguaje | Python 3.11+ |
| Framework GUI | PySide6 >= 6.8, < 7 |
| Build / empaquetado | PyInstaller >= 6, < 7 |
| HTTP cliente | requests >= 2.31, < 3 |
| Lua bindings | lupa >= 2.0 |
| Tests | pytest |
| Protocolo MCP | Implementación propia (JSON-RPC 2.0 sobre STDIO + loopback TCP) |
| Puerto IPC por defecto | `127.0.0.1:37421` |
| Formato de mapa | OTBM (OpenTibia Binary Map) |
| Asset profiles soportados | 15.24 Targuna, 15.30, 15.33, 15.33.b21348 |

### Directorios clave

```
workspace_core/     # Servicios, adaptador, interfaces, editor, rendering, brushes, material_sync
panels/             # Docks y diálogos de la GUI (MCP control, AI, spawns, tiles, etc.)
viewport/           # Control del viewport renderizado
widgets/            # Widgets reutilizables
scripts/            # Utilidades de release, diagnóstico, empaquetado
tests/              # Suite pytest (incluye test_mcp_*.py)
resources/          # Árboles versionados data-15.30 / data-15.33 / materials
docs/               # Documentación MCP (integración, seguridad)
.agents/skills/     # Skill rme-opentibia-code-guardian (obligatoria pre-vuelo)
.cursor/rules/      # Regla Cursor del Code Guardian
```

---

## 5. Procedimientos

### 5.1 Explorar la arquitectura general

1. Ejecutar `rme_get_project_structure` para obtener la lista de archivos y directorios.
2. Ejecutar `rme_get_project_configuration` para leer `pyproject.toml` y `requirements.txt`.
3. Leer `PROJECT_ARCHITECTURE_ANALYSIS.md` para el diagnóstico técnico.
4. Identificar los sistemas principales: `ProjectService`, `MapService`, `AIService`, `ValidatorService`, `KnowledgeService`, `AssetService`, `DiagnosticsService` en `workspace_core/services.py`.

### 5.2 Comprender las convenciones de código

1. Leer un archivo representativo, por ejemplo `workspace_core/interfaces.py` (DTOs y protocolos).
2. Observar que los nombres de funciones usan `snake_case`, las clases `PascalCase`.
3. Observar que los comentarios y docstrings están en español.
4. Verificar que no se importa el Core certificado directamente; todo pasa por `workspace_core/adapter.py`.

### 5.3 Identificar puntos de extensión

1. Las herramientas MCP se registran en `mcp_server.py` (método `_register_bridge_default_tools`) y en `mcp_server_bridge.py` (`register_tool`).
2. El Project Adapter Layer es `mcp_server_core/project_adapter/rme_adapter.py`, que implementa `ICoreProjectAdapter`.
3. Los nuevos módulos del servidor MCP van en `mcp_server_core/`.

---

## 6. Restricciones

- No importar `workspace_core.adapter` ni el Core certificado directamente desde el servidor MCP; usar `WorkspaceServices` / `ICoreProjectAdapter`.
- No modificar archivos críticos del proyecto (`mcp_server.py`, `workspace_core/interfaces.py`, `workspace_core/services.py`, `workspace_core/adapter.py`, `main.py`, `pyproject.toml`, etc.) sin pasar por la validación de `McpSecurity` (archivos críticos bloqueados).
- No inventar IDs de ítem, materiales, brushes ni reglas OTBM; usar solo catálogos oficiales y brush engines certificados.
- El Core certificado es opcional; si no está disponible, el sistema opera en modo Null y operaciones como export OTBM están bloqueadas (`RULE-33-C`).

---

## 7. Herramientas MCP relacionadas

| Herramienta | Propósito |
|---|---|
| `rme_get_project_structure` | Estructura de directorios y archivos del workspace. |
| `rme_get_project_configuration` | Contenido de archivos de configuración (`pyproject.toml`, `requirements.txt`, etc.). |
| `rme_get_project_modules` | Lista de módulos Python del proyecto. |
| `rme_search_code` | Buscar texto en archivos fuente. |
| `rme_read_file` | Leer contenido de un archivo de texto. |
| `rme_get_status` | Estado en vivo del servidor y proyecto (Core, mapa, mundo, auditoría). |
| `rme_get_full_report` | Reporte completo de diagnósticos del workspace. |
| `rme_get_diagnostics` | Diagnósticos crudos del engine. |

---

## 8. Ejemplos prácticos

### Ejemplo 1: Obtener la estructura del proyecto

```json
{
  "name": "rme_get_project_structure",
  "arguments": {}
}
```

Respuesta esperada: lista de archivos con tipo, ruta relativa y tamaño, limitada a 5000 entradas.

### Ejemplo 2: Buscar todas las definiciones de herramientas MCP

```json
{
  "name": "rme_search_code",
  "arguments": {
    "pattern": "def _handle_",
    "path": "mcp_server.py"
  }
}
```

### Ejemplo 3: Leer la configuración del proyecto

```json
{
  "name": "rme_read_file",
  "arguments": {
    "path": "pyproject.toml"
  }
}
```

---

## 9. Criterios de validación

- El agente puede listar al menos los 15 directorios principales del proyecto.
- El agente identifica correctamente que el lenguaje principal es Python 3.11+ y el GUI es PySide6.
- El agente sabe que `workspace_core/adapter.py` es la única frontera permitida hacia el Core certificado.
- El agente sabe que los archivos críticos están protegidos contra escritura vía MCP.
- El agente no afirma capacidades que no existan en el código (ej. no afirma que existe exportación directa de OTBM sin Core certificado).

---

*Skill generada durante la Fase 7 del MCP Server universal para RME Alpha AI. Basada exclusivamente en código fuente real del repositorio.*
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
