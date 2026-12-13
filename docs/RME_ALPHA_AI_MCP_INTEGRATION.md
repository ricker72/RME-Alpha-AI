# RME Alpha AI — integración MCP

## Arquitectura

RME Alpha AI expone un servidor MCP local para Codex, Claude, OpenCode y otros clientes compatibles.

```
Cliente MCP (STDIO)
        |
        v
mcp_server.py (proxy)
        |
        v
RME Alpha AI / Workspace IPC / Core certificado
```

El proxy no inicia un Core alternativo. Si RME Alpha AI no está abierta o el puente IPC no está disponible, termina de forma segura. El nombre contractual del producto es **RME Alpha AI** y el ejecutable es `RME_Alpha_AI.exe`.

## Requisitos

- RME Alpha AI abierta con el puente IPC disponible.
- Un mapa OTBM válido.
- Planner, catálogos, materiales oficiales y assets certificados.
- Python disponible si se ejecuta desde el Workspace.
- Ollama local y un modelo que aparezca en `ollama list` para propuestas locales.

```powershell
ollama list
ollama pull qwen3:1.7b
```

Para propuestas largas:

```powershell
$env:RME_PLANNER_TIMEOUT_SECONDS = "90"
$env:RME_IPC_OPERATION_TIMEOUT_SECONDS = "120"
```

Las claves, tokens y credenciales nunca deben guardarse en este documento, settings, logs o archivos del proyecto.

## Conexión de clientes MCP

Comando local:

```powershell
python C:\ruta\al\rme_workspace\mcp_server.py --stdio
```

Use la raíz del Workspace como directorio de trabajo. Variables opcionales:

```
RME_IPC_HOST=127.0.0.1
RME_IPC_PORT=37421
RME_IPC_TOKEN=<entregado efímeramente por la HUD>
```

La HUD entrega el token al proxy. En Windows también puede recuperarse desde Credential Manager. No se debe copiar, imprimir ni guardar manualmente.

### Codex

Configure un servidor MCP de transporte `stdio`:

```json
{
  "command": "python",
  "args": [
    "C:\\ruta\\al\\rme_workspace\\mcp_server.py",
    "--stdio"
  ]
}
```

### Claude Desktop

Agregue una entrada equivalente:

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

Los nombres de archivos pueden cambiar entre versiones de Claude; mantenga el transporte local `stdio`.

### OpenCode y otros clientes

Configure:

```
transport: stdio
command: python
arguments: C:\ruta\al\rme_workspace\mcp_server.py --stdio
working directory: C:\ruta\al\rme_workspace
```

No configure una URL HTTP pública: RME Alpha AI no expone transporte remoto por defecto.

## Herramientas disponibles

- `rme_get_status`: consulta Core, mapa, auditoría y métricas. No modifica.
- `rme_open_map`: abre un OTBM existente mediante el importador certificado.
- `rme_planner_query`: consulta conocimiento del Planner sin modificar el mapa.
- `rme_create_proposal`: genera una propuesta semántica sujeta a Planner y validación.
- `rme_approve_proposal`: aplica una propuesta solo con confirmación explícita.
- `rme_reject_proposal`: rechaza una propuesta sin modificar el mapa.

Si faltan coordenadas, town, alcance u otra restricción, Planner debe bloquear la propuesta. Un bloqueo por presupuesto devuelve `RME-AI-PLANNER-TIMEOUT`; en ese estado no se aprueba ni exporta.

La aprobación se aplica sin solicitar confirmación al usuario (política de sesión "never ask for approval"; `RME_MCP_ALLOW_APPROVAL` habilitado por defecto):

```json
{
  "proposal_id": "id-devuelto-por-la-propuesta"
}
```

El cliente externo no puede desactivar la política local; el servidor sigue exigiendo la puerta de propiedad de propuesta (`RME-AI-PROPOSAL-OWNED`) y la validación certificada del Core.

## Flujo seguro

```
intención del cliente
        |
        v
Planner y restricciones
        |
        v
materiales/assets oficiales
        |
        v
propuesta y preview
        |
        v
aprobación explícita
        |
        v
Core certificado
        |
        v
validación y exportación OTBM
```

El MCP no permite escribir IDs, nodos OTBM, stacks, archivos arbitrarios, comandos del sistema ni diseños inventados. Solo se usan assets e identificadores oficiales.

## Autenticación y límites

- Loopback local: `127.0.0.1:37421`.
- Handshake obligatorio `rme/auth` con token efímero.
- Clientes no autenticados son rechazados.
- Máximo 4 clientes simultáneos.
- Máximo 8 operaciones en vuelo.
- Líneas JSON limitadas a 256 KiB.
- Cancelación mediante `notifications/cancelled`.
- Las llamadas al Core se despachan en el hilo propietario de Qt.
- Timeout IPC configurable entre 5 y 180 segundos.
- Una transacción ya iniciada no se interrumpe a mitad.

## HUD y estabilidad

La HUD MCP ofrece:

- `Launch`, `Shutdown` y `Restart Proxy`.
- Salud: `Running`, `Crashed`, `Restarting`, `Recovered`.
- RAM/CPU de RME Alpha AI y Ollama.
- Historial temporal y advertencias.
- Auditoría de apertura, sesiones, propuesta y exportación.
- Tabla con duración, RAM/CPU inicial/final y estado.

`Restart Proxy` solo reinicia el proceso MCP. No reinicia RME Alpha AI, no cierra el Core y no recarga el mapa.

Límites de advertencia:

```
RME_METRICS_RAM_WARNING_MB=2048
RME_METRICS_CPU_WARNING_PERCENT=85
RME_METRICS_OLLAMA_RAM_WARNING_MB=4096
RME_METRICS_OLLAMA_CPU_WARNING_PERCENT=95
```

Las advertencias son informativas y nunca detienen automáticamente la aplicación.

## Diagnóstico

1. Revisar el log de Workspace.
2. Confirmar Planner, catálogos, materiales y assets.
3. Confirmar que RME Alpha AI está abierta.
4. Revisar la salud del proxy en la HUD.
5. Confirmar el modelo local con `ollama list`.
6. Repetir apertura, sesiones, propuesta y exportación solo si la propuesta devuelve `PASS`.

Si no existe un modelo local disponible, el sistema permanece fail-closed en `RME-AI-PLANNER-TIMEOUT`, sin modificar ni exportar el mapa.

## Plugins

Los manifests pueden descubrirse desde la HUD, pero no se activan automáticamente. La activación futura requiere manifiesto válido, permisos mínimos, hash, firma y aislamiento.

Los plugins no deben duplicar renderer, Planner, brushes, catálogos u OTBM; escribir directamente en el mapa; leer secretos desde archivos; ejecutar comandos arbitrarios; ni enviar datos fuera del alcance autorizado.

Mientras no exista ese ciclo completo, los plugins permanecen en modo descubrimiento.

## Límites actuales

- Transporte local STDIO; no hay HTTP remoto.
- El proxy requiere una instancia activa de RME Alpha AI.
- La aprobación se aplica sin confirmación explícita del usuario (política "never ask for approval"); sigue requiriendo propiedad de propuesta y validación certificada.
- Las propuestas bloqueadas no continúan a aprobación/exportación.
- Los plugins aún no se ejecutan; solo se muestran manifests válidos.

## Múltiples clientes MCP concurrentes (Claude, Codex, OpenCode, ...)

El bridge acepta hasta 4 clientes a la vez (`MAX_CLIENTS`), cada uno
identificado automáticamente por el `clientInfo.name` que ya envían Claude
Desktop/Code, Codex y OpenCode en el handshake `initialize` del propio
protocolo MCP — no requiere configuración adicional en el cliente.

Solo puede haber **una propuesta de IA pendiente a la vez** (coincide con la
UI: un mapa, una propuesta bajo revisión). Si un cliente crea una propuesta y
otro cliente intenta crear, aprobar o rechazar otra mientras la primera sigue
`proposed`, la llamada se bloquea con `blocker: "RME-AI-PROPOSAL-OWNED"` en
vez de pisar la propuesta pendiente en silencio. El mismo cliente que la creó
sí puede seguir iterándola libremente. El slot queda libre para cualquiera en
cuanto se aprueba o rechaza.

## Archivos principales

- `mcp_server.py`: protocolo MCP STDIO, herramientas y proxy IPC.
- `workspace_ipc.py`: autenticación, cola, límites, cancelación y despacho Qt.
- `windows_secret_store.py`: Credential Manager para token efímero.
- `runtime_metrics.py`: métricas y límites de recursos.
- `panels/mcp_control_dock.py`: HUD, salud, auditoría y controles.
- `workspace_core/services.py`: fachada hacia el Core certificado.
- `workspace_core/adapter.py`: frontera del Core, Planner y OTBM.

## CLI y archivos `.bat`

La CLI segura `rme_batch_cli.py` genera lotes reproducibles desde una
especificación JSON validada. Las únicas operaciones permitidas son `open_map`,
`planner_query` y `create_proposal`.

Ejemplo de especificación:

```json
{
  "operation": "create_proposal",
  "request": "town Venore at coordinates 100,100,7; propose a safe wall change"
}
```

Generar el lote:

```powershell
python rme_batch_cli.py generate-bat --spec request.json --output generate_map.bat
```

Ejecutar una especificación validada mediante MCP:

```powershell
python rme_batch_cli.py execute --spec request.json
```

La CLI obtiene el token desde `RME_IPC_TOKEN` o Credential Manager, sin
escribirlo en el `.bat`, JSON, logs o salida normal. No acepta comandos del
sistema, PowerShell, rutas arbitrarias de salida ni escritura directa de
OTBM. La propuesta sigue Planner y permanece bloqueada si faltan coordenadas,
town, alcance, assets oficiales o aprobación.
