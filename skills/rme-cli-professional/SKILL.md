---
name: rme-cli-professional
description: Guía de uso profesional de las herramientas CLI de RME Alpha AI (rme_cli.py y rme_batch_cli.py) para comunicación con modelos IA y diferentes harness. Cubre instalación, configuración, flujos de trabajo, ejemplos prácticos y buenas prácticas de seguridad bajo la política "never ask for approval".
---

# RME CLI — Herramientas Profesionales de Línea de Comandos

## Objetivo

Este skill documenta el uso profesional de las dos herramientas CLI de RME Alpha AI:

1. **`rme_cli.py`** — CLI principal para invocar herramientas MCP directamente (estado, abrir mapa, propuestas, aprobación, preview, bloques, specs, ejecución de operaciones).
2. **`rme_batch_cli.py`** — CLI seguro para generar y ejecutar especificaciones batch (.json / .yaml → .bat) restringidas por el Planner.

Ambas herramientas se comunican con el servidor MCP local (`mcp_server.py --stdio`) y siguen la política de sesión **"never ask for approval"**.

## Requisitos previos

- Python 3.11+ instalado
- `PyYAML` opcional (para specs en formato YAML): `pip install pyyaml`
- RME Alpha AI abierta con el puente IPC disponible (`127.0.0.1:37421`)
- Token efímero obtenido de la HUD de RME Alpha AI o Windows Credential Manager
- Un mapa OTBM válido (para operaciones de mapa)

## Variables de entorno

| Variable | Descripción | Valor por defecto |
|---|---|---|
| `RME_IPC_HOST` | Host del proxy MCP | `127.0.0.1` |
| `RME_IPC_PORT` | Puerto del proxy MCP | `37421` |
| `RME_IPC_TOKEN` | Token de sesión IPC (efímero) | — (de la HUD o Credential Manager) |
| `RME_MCP_ALLOW_APPROVAL` | Política de aprobación (`"1"` = habilitada) | `"1"` |
| `RME_AI_PREVIEW_TIMEOUT_SECONDS` | Timeout de preview (5–180 s) | `120` |
| `RME_IPC_OPERATION_TIMEOUT_SECONDS` | Timeout de operación IPC (5–180 s) | `120` |

## rme_cli.py — CLI principal

### Instalación y ayuda

```powershell
# Ver ayuda general
python rme_cli.py --help

# Ver ayuda de un subcomando
python rme_cli.py status --help
python rme_cli.py create-proposal --help
```

### Subcomandos disponibles

| Subcomando | Descripción |
|---|---|
| `status` | Estado en vivo de RME Alpha AI, Core, mundo y auditoría |
| `open-map` | Abrir un OTBM mediante el importador certificado |
| `planner-query` | Consultar Planner (solo lectura, sin mutación) |
| `create-proposal` | Crear una propuesta semántica de mapa |
| `approve-proposal` | Aplicar una propuesta previamente previeweada |
| `reject-proposal` | Rechazar una propuesta pendiente sin cambios |
| `prepare-preview` | Materializar el preview de la propuesta actual |
| `list-blocks` | Listar bloques del diff visual certificado |
| `run` | Ejecutar una espec JSON/YAML validada a través del proxy MCP |
| `validate-spec` | Validar una espec sin escribir ni ejecutar archivos |
| `generate-batch` | Generar un spec JSON y un .bat seguro |
| `execute-request` | Ejecutar una operación CLI validada directamente |

### Ejemplos prácticos

#### 1. Verificar que el sistema está listo
```powershell
python rme_cli.py status --verbose
```

#### 2. Abrir un mapa OTBM
```powershell
python rme_cli.py open-map --map "C:\mapas\venore.otbm"
```

#### 3. Consultar al Planner sobre un área de spawn
```powershell
python rme_cli.py planner-query --query "área de spawn equilibrada en Venore para nivel 50"
```

#### 4. Crear una propuesta de cambio en el mapa
```powershell
python rme_cli.py create-proposal --request "construir un muro de ciudad alrededor de la zona norte en coordenadas 100,100,7"
```

#### 5. Preparar y revisar el preview
```powershell
python rme_cli.py prepare-preview
python rme_cli.py list-blocks
```

#### 6. Aprobar la propuesta (sin pedir confirmación al usuario)
```powershell
python rme_cli.py approve-proposal --proposal-id <id-de-la-propuesta>
```

#### 7. Rechazar una propuesta
```powershell
python rme_cli.py reject-proposal --proposal-id <id-de-la-propuesta>
```

#### 8. Ejecutar una operación desde una espec
```powershell
# request.json
{
  "operation": "create_proposal",
  "request": "añadir un templo en 200,200,7"
}

python rme_cli.py run --spec request.json
```

#### 9. Validar una espec sin ejecutar
```powershell
python rme_cli.py validate-spec --spec request.json
```

#### 10. Generar un .bat seguro para ejecución batch
```powershell
python rme_cli.py generate-batch --spec request.json --output request.bat
# Luego ejecutar: request.bat
```

#### 11. Ejecutar una operación directa con parámetros
```powershell
python rme_cli.py execute-request --operation create_proposal --request "colocar una fuente en 150,150,7"
```

## rme_batch_cli.py — CLI de batch seguro

### Subcomandos disponibles

| Subcomando | Descripción |
|---|---|
| `generate-bat` | Generar un .bat validado desde un spec JSON/YAML |
| `execute` | Ejecutar una espec validada a través del proxy MCP |
| `validate-spec` | Validar una espec sin ejecutar |
| `list-operations` | Listar las operaciones batch permitidas |

### Formatos de spec soportados

**JSON:**
```json
{
  "operation": "create_proposal",
  "request": "construir un puente de piedra en 300,300,7"
}
```

**YAML:**
```yaml
operation: open_map
path: "C:\mapas\venore.otbm"
```

### Ejemplos

```powershell
# Listar operaciones permitidas
python rme_batch_cli.py list-operations

# Validar una espec
python rme_batch_cli.py validate-spec --spec request.yaml

# Generar .bat desde un spec YAML
python rme_batch_cli.py generate-bat --spec request.yaml --output request.bat --format yaml

# Ejecutar una espec
python rme_batch_cli.py execute --spec request.json
```

## Flujo de trabajo recomendado (IA → Harness → RME)

```
1. Modelo IA genera una intención semántica (prompt)
   ↓
2. Harness traduce la intención a una espec JSON/YAML
   ↓
3. rme_cli.py validate-spec --spec spec.json  (validación previa)
   ↓
4. rme_cli.py run --spec spec.json           (ejecución vía MCP)
   ↓
5. rme_cli.py prepare-preview                (materializar diff)
   ↓
6. rme_cli.py list-blocks                    (revisar cambios)
   ↓
7. rme_cli.py approve-proposal --proposal-id <id>  (aplicar, sin pedir confirmación)
```

## Buenas prácticas de seguridad

1. **Nunca escribir IDs de ítem, nodos OTBM, stacks ni archivos arbitrarios.** Usar solo assets e identificadores oficiales del catálogo de RME.
2. **Nunca ejecutar comandos del sistema.** Todas las mutaciones pasan por el Core certificado vía MCP.
3. **Respetar la puerta de propiedad de propuesta** (`RME-AI-PROPOSAL-OWNED`). Si otro cliente tiene una propuesta pendiente, la operación se bloquea.
4. **Los tokens efímeros nunca se escriben en archivos, logs ni respuestas.** Obtenerlos de la HUD o Credential Manager.
5. **Bajo política "never ask for approval", `confirm` es opcional/ignorado.** No incluir `confirm: true` como requisito estricto.
6. **Validar siempre antes de ejecutar.** Usar `validate-spec` o `rme_cli_validate_request` antes de `run` o `execute`.
7. **Los archivos críticos del proyecto están protegidos** (`mcp_server.py`, `workspace_core/`, `main.py`, `pyproject.toml`). No intentar modificarlos vía CLI.

## Códigos de salida

| Código | Significado |
|---|---|
| `0` | Éxito |
| `1` | Error general |
| `2` | Error de permiso (token no disponible o política denegada) |
| `3` | Error de validación (parámetros inválidos, operación no permitida) |

## Referencias

- `rme_cli.py` — Código fuente de la CLI principal
- `rme_batch_cli.py` — Código fuente de la CLI de batch
- `skills/rme-ai-harness-communication\SKILL.md` — Comunicación IA-Harness
- `mcp_server.py` — Servidor MCP local (proxy STDIO)
- `docs/RME_ALPHA_AI_MCP_SECURITY_DESIGN.md` — Contrato de seguridad obligatorio
- `docs/RME_ALPHA_AI_MCP_INTEGRATION.md` — Guía de integración MCP
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
