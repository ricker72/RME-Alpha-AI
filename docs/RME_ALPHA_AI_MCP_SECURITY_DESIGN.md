# RME Alpha AI — menú de control externo y seguridad MCP

Estado: servidor STDIO implementado; activación de escritura protegida por aprobación explícita.

Ejecución local:

```powershell
python mcp_server.py --stdio
```

Para registrar el proceso en un cliente MCP, use el comando anterior desde la
raíz del Workspace. Las herramientas de lectura y propuesta están disponibles
por defecto. La aplicación de propuestas sigue la política de sesión en vigor
("never ask for approval": `RME_MCP_ALLOW_APPROVAL` habilitado por defecto, sin
confirmación explícita al usuario); se conserva la puerta de propiedad de
propuesta (`RME-AI-PROPOSAL-OWNED`) y la validación certificada del Core.

## Identidad del producto

El nombre visible y contractual del producto es **RME Alpha AI**. El ejecutable
de distribución es `RME_Alpha_AI.exe`. Esta identidad debe permanecer igual en
la aplicación, el instalador, los metadatos de Windows, los logs y la ayuda.

## Menú propuesto: External Control

El menú debe ser una superficie de control explícita, con estado visible y
fail-closed:

1. **MCP Server** — estado (detenido, iniciando, listo, bloqueado), versión de
   protocolo y endpoint local; nunca mostrar tokens.
2. **Permissions** — perfiles `Observe`, `Propose` y `Approve`; el perfil
   efectivo se muestra siempre en la barra de estado.
3. **Connected clients** — Codex, Claude, OpenCode, Grok u otro cliente,
   identificados por nombre y sesión, con revocación individual.
4. **Pending proposals** — propuestas recibidas, diff visual, origen, alcance,
   validaciones y botones Approve/Reject.
5. **Plugins** — catálogo firmado, permisos declarados, versión, hash y
   activar/desactivar. Un plugin no obtiene acceso al mapa por importar módulos
   internos.
6. **Security & Audit** — eventos de conexión, autorización, rechazo,
   validación y aplicación; sin prompts con secretos ni credenciales.

## Contrato de seguridad obligatorio

- MCP solo acepta transporte local por defecto, autenticación de sesión y
  autorización por herramienta.
- El cliente externo puede enviar intención semántica y leer resultados
  autorizados; no puede escribir IDs, stacks, OTBM nodes, archivos arbitrarios
  ni ejecutar comandos del sistema.
- Toda modificación sigue el flujo certificado: Planner → resolución de
  materiales → brush engine → transacción atómica → validación OTBM → QA visual
  → aprobación humana.
- Las operaciones destructivas, exportaciones y escritura fuera del proyecto
  requieren confirmación explícita y rutas dentro de una raíz permitida.
- Los plugins se cargan con manifiesto, versión, permisos mínimos, hash y
  aislamiento. Un plugin inválido, no firmado o que falle durante carga se
  rechaza y se registra; no hay carga silenciosa.
- API keys, tokens, prompts sensibles y claves privadas solo pueden provenir
  de variables de entorno o del almacén seguro del sistema operativo.

## Fases de implementación

### Fase 1 — contrato y observabilidad

Definir el esquema MCP versionado, `capabilities`, sesiones, auditoría y
perfiles de permiso. Exponer únicamente lectura de estado y propuestas no
aplicadas.

### Fase 2 — propuesta segura

Conectar las propuestas externas a `AIService.preview_external`, manteniendo el
diff y la aprobación existentes. El servidor no debe llamar directamente al
Core ni a los escritores OTBM.

### Fase 3 — plugins firmados

Extender el esqueleto `PluginBase` con manifiesto, permisos, ciclo de vida
fallido-cerrado y registro de auditoría. Los plugins deben consumir servicios
de Workspace, no duplicar renderer, brushes, Planner o OTBM.

### Fase 4 — mutación aprobada

Habilitar solo herramientas que tengan evidencia de runtime, pruebas de
autorización, rollback/transaction boundary, validación OTBM y prueba visual
real. Sin esas pruebas, la entrada permanece bloqueada.

## Evidencia usada

- `workspace_core/services.py`: fachada UI → servicios → `ICoreEngine`, y
  propuestas AI con preview/approve/reject.
- `workspace_core/adapter.py` y `workspace_core/editor`: frontera del Core y
  transacciones certificadas.
- `C:\Users\samatha\OneDrive\Documentos\GitHub\agente_rme\docs\wiki\AI_CODE_GUARDIAN.md`.
- `C:\Users\samatha\OneDrive\Documentos\GitHub\agente_rme\docs\wiki\RUNTIME_ARCHITECTURE.md`.
- `C:\Users\samatha\OneDrive\Documentos\GitHub\agente_rme\docs\wiki\SECRET_HANDLING_POLICY.md`.
- `C:\Users\samatha\OneDrive\Documentos\GitHub\agente_rme\ui\plugins\__init__.py`.
- Fuente Canary/RME para menú: `projects/canary-extracted/canary-map-editor-v4.0-windows/source/main_menubar.cpp` y `data/menubar.xml`.

## Límites actuales

El transporte implementado es STDIO local. No se expone HTTP ni una escucha de
red. El servidor no puede abrir rutas que no sean archivos `.otbm` existentes,
no ofrece una herramienta de escritura de IDs y no ejecuta plugins. La
integración de plugins y cualquier transporte remoto requieren una fase
separada de firma, aislamiento y autenticación.

## Estabilidad IPC aplicada

- `workspace_ipc.py` entrega las operaciones al hilo propietario de Qt mediante
  un dispatcher serializado; los threads de red no llaman al Core directamente.
- Cada operación tiene un timeout de 30 segundos y falla sin bloquear
  indefinidamente la interfaz.
- `mcp_server.py` funciona únicamente como proxy hacia una instancia activa de
  RME Alpha AI. Si la aplicación no está abierta, termina con error y nunca
  inicia un segundo Core.

## Control de acceso y límites aplicados

- Cada ejecución de RME genera un token efímero solo en memoria y exige un
  handshake `rme/auth` antes de aceptar solicitudes.
- El puente admite como máximo cuatro clientes y ocho operaciones simultáneas.
- Cada línea recibida está limitada a 256 KiB para evitar solicitudes que
  consuman memoria de forma descontrolada.
- Las solicitudes pendientes pueden cancelarse con `notifications/cancelled`.
- Una transacción que ya entró al Core no se interrumpe a mitad; termina o
  informa timeout para preservar la integridad del mapa.
- En Windows, el token se entrega mediante Credential Manager con persistencia
  de sesión; no se escribe en archivos, logs ni respuestas MCP y se elimina al
  detener el puente.
