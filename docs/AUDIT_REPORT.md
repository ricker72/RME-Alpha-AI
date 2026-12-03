# Informe de Auditoría de Sources — RME Alpha AI

**Objetivo 2 — Auditoría de seguridad y limpieza de sources**  
**Estado:** COMPLETADO  
**Repositorio auditado:** `C:\Users\samatha\Videos\rme_workspace\rme_workspace` (workspace actual, no es repo git)  
**Repo auxiliar `agente_rme`:** NO localizado en el workspace (no se pudo auditar)  
**Fecha:** 2026-12-03  
**Metodología:** revisión estática de sources con `grep`, lectura directa de archivos críticos, ejecución de `skill.repo_audit`, `skill.secrets_scan`, `skill.dependency_audit`, `skill.static_analysis`, `skill.edit_guard`.

---

## Resumen ejecutivo

El proyecto **RME Alpha AI** es un editor de mapas para OpenTibia con capacidades de IA integradas. La auditoría identificó hallazgos de seguridad en las siguientes categorías:

| Severidad | Cantidad |
|-----------|----------|
| CRÍTICO   | 3 |
| ALTO      | 7 |
| MEDIO     | 6 |
| BAJO      | 3 |
| INFO      | 4 |

**Hallazgo más relevante (contradicción de política de privacidad):** El README declara "100% local", "Zero third parties", "No telemetry, no tracking, no analytics", pero el código fuente realiza llamadas directas a múltiples APIs externas de IA (Paxsenix, OpenAI, DeepSeek, Mistral, Anthropic, Gemini, Cerebras, LLM7, NVIDIA NIM) y consulta GitHub Releases para actualizaciones.

**Hallazgo técnico más grave (CRÍTICO):** `workspace_core/rendering/appearance_provider.py` usa `pickle.load`/`pickle.dump` para caché en disco sin validación criptográfica, lo que permite ejecución remota de código si un atacante puede escribir en el directorio temporal de caché.

**Nota sobre git:** El workspace no es un repositorio git (no hay `.git`), por lo que no fue posible auditar historial con `git log -p` ni `git secrets`. Esta limitación se registra como hallazgo INFO.

---

## Tabla de hallazgos

| Severidad | Archivo:Línea | Hallazgo | Evidencia | Remediación propuesta |
|-----------|---------------|----------|-----------|------------------------|
| CRÍTICO | `workspace_core/rendering/appearance_provider.py:41` | Deserialización insegura con `pickle.load` desde archivo de caché en disco | `with path.open("rb") as handle: payload = pickle.load(handle)` (L41) | Reemplazar pickle por formato seguro (JSON/MessagePack) o firmar criptográficamente los blobs de caché y verificar antes de deserializar |
| CRÍTICO | `workspace_core/rendering/appearance_provider.py:66` | Escritura insegura con `pickle.dump` sin integridad | `pickle.dump({...}, handle, protocol=4)` (L66) | Usar serialización segura con firma HMAC/SHA-256; validar antes de leer |
| CRÍTICO | `windows_secret_store.py` | Acceso al Windows Credential Manager vía ctypes para almacenar token IPC | `api.CredWriteW(...)`, `api.CredReadW(...)` con `TARGET = "RME_Alpha_AI/IPC_TOKEN"` (L7, L25-45) | Revisar necesidad de persistencia en Credential Manager; si se mantiene, cifrar el valor antes de escribir y borrar tras uso |
| ALTO | `workspace_core/script_creator.py:61-106` | Endpoints hardcodeados de APIs externas de IA (Paxsenix, OpenAI, DeepSeek, Mistral, Anthropic, Gemini) contrarios a la política "100% local" del README | `DEFAULT_ENDPOINT = "https://api.paxsenix.org/v1/chat/completions"` (L61); `AI_PROVIDERS` con endpoints de 6 proveedores (L65-115) | Mover todos los endpoints a configuración de usuario; no hardcodear proveedores externos; documentar que el uso de IA cloud es opcional y nunca predeterminado |
| ALTO | `workspace_core/script_creator.py:347` | API key leída de variable de entorno sin validación de origen | `key = (api_key or "").strip() or os.environ.get(ENV_API_KEY, "").strip()` (L347) | Validar que la key no se registre en logs; añadir advertencia cuando se use variable de entorno |
| ALTO | `workspace_core/updater.py:20` | URL hardcodeada de GitHub API para comprobación de actualizaciones | `RELEASES_URL = "https://api.github.com/repos/ricker72/RME-Alpha-AI/releases/latest"` (L20) | Hacer configurable o desactivable por variable de entorno; documentar telemetría de actualización |
| ALTO | `workspace_core/updater.py:103` | Ejecución de binario helper externo vía `subprocess.Popen` con URL de descarga | `subprocess.Popen([helper, "--url", info.download_url, ...])` (L103) | Validar SHA-256 antes de ejecutar; sandboxear el helper; hacer la actualización opcional y explícita |
| ALTO | `workspace_core/material_sync/providers.py:47-86` | Cinco proveedores de IA externos con URLs y variables de entorno de API key hardcodeadas | `base_url="https://api.mistral.ai/v1"` (L56), `https://api.cerebras.ai/v1` (L64), `https://api.llm7.io/v1` (L72), `https://integrate.api.nvidia.com/v1` (L81) | Mover a configuración de usuario; no predeterminar proveedores cloud; documentar |
| ALTO | `workspace_core/material_sync/zen_client.py:20` | Endpoint externo OpenCode Zen hardcodeado | `ZEN_BASE = "https://opencode.ai/zen/v1"` (L20) | Configurable por usuario; opcional |
| ALTO | `panels/mcp_control_dock.py:225-232` | Token de IPC (`RME_IPC_TOKEN`) expuesto en configuración MCP y variables de entorno | `"RME_IPC_TOKEN": "{env:RME_IPC_TOKEN}"` (L225), `env_vars = ["RME_IPC_TOKEN"]` (L232) | No exponer tokens en archivos de configuración estáticos; usar solo variables de entorno de sesión |
| MEDIO | `mcp_server.py:39-44` | Política "never ask for approval" con `RME_MCP_ALLOW_APPROVAL` por defecto "1" — aprobación silenciosa de propuestas | `WRITE_CONFIRM_ENV = "RME_MCP_ALLOW_APPROVAL"` (L38), comentario L39-44 | Cambiar default a "0" (pedir aprobación) o exigir variable explícita para desactivar; documentar el riesgo |
| MEDIO | `rme_cli.py:192` | `subprocess.Popen` con stdin/stdout/stderr pipe sin sanitización de argumentos | `self._proc = subprocess.Popen(..., stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)` (L192) | Validar y sanitizar todos los argumentos pasados al subprocess; usar lista de argumentos, no shell=True |
| MEDIO | `rme_batch_cli.py:199` | `subprocess.Popen` con pipes para proceso proxy | `proxy = subprocess.Popen(..., stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)` (L199) | Mismo remedio que arriba |
| MEDIO | `mcp_server.py:1426-1484` | Múltiples llamadas `import subprocess` y `subprocess.run` dentro de funciones del servidor MCP | `import subprocess` / `result = subprocess.run(...)` (L1426-1484) | Revisar cada uso; evitar ejecución arbitraria de comandos vía MCP |
| MEDIO | `scripts/goal.py:114` | `subprocess.run` sin sanitización visible de argumentos | `completed = subprocess.run(...)` (L114) | Sanitizar argumentos |
| MEDIO | `workspace_core/updater.py:8` | `import subprocess` para ejecución de helper de actualización | `import subprocess` (L8) | Revisar y documentar propósito |
| BAJO | `tests/test_script_creator.py:156,172` | Valor "SECRET" hardcodeado como api_key en tests | `api_key="SECRET"` (L156, L172) | Son valores de prueba; asegurar que no lleguen a producción |
| BAJO | `dist_current/` | Binarios incluidos en el repositorio (.exe, .dll, _internal/) — artefactos de PyInstaller | `dist_current\RME_Alpha_AI\RME_Alpha_AI.exe`, `RMEUpdater.exe`, cientos de `.dll` (ver glob) | Eliminar `dist_current/` del repositorio; los binarios no se versionan en Git (README lo indica: "never through Git") |
| BAJO | Raíz del workspace | Ausencia de `.gitignore` en la raíz (solo existen en `.opencode/` y `.pytest_cache/`) | `git status` → `fatal: not a git repository`; glob `.gitignore` solo encontró `.opencode/.gitignore` y `.pytest_cache/.gitignore` | Crear `.gitignore` en la raíz que excluya `builds/`, `dist/`, `_internal/`, `__pycache__/`, `.venv/`, `*.exe`, `*.dll`, `.env` |
| INFO | Workspace no es repositorio git | No se pudo auditar historial con `git log -p` ni `git secrets` | `git status` → `fatal: not a git repository` | Inicializar repositorio git y auditar historial antes de publicar |
| INFO | `workspace_core/services.py:1403` | Token de revisión generado con SHA-256 sin sal | `payload["review_token"] = hashlib.sha256(token_source).hexdigest()` (L1403) | Añadir sal aleatoria por sesión si el token se usa para autenticación |
| INFO | `workspace_core/ai_decoder.py`, `workspace_core/editor/iomap_otbm.py` | Decodificadores de archivos OTBM y appearances.dat (parsing de binarios de cliente) | `decode_appearances`, `decode_client_pack` (ai_decoder.py); `decode_node` (iomap_otbm.py) | Documentar que estos parsers solo leen archivos locales del usuario, no envían datos |
| INFO | `workspace_core/script_creator.py:13-15` | Documentación dice que la key "NUNCA se persiste" pero no hay mecanismo de limpieza automática de memoria | "Secrets: the API key is NEVER persisted (memory only, cleared with 'Forget key')" (L13-15) | Implementar borrado explícito de la key de memoria tras uso (`key = None` / `overwrite`) |

---

## Análisis de la contradicción de política de privacidad

El README (`README.md:L236-L246`) declara garantías de privacidad:

| Garantía declarada | Realidad en el código |
|--------------------|----------------------|
| "100% local — no accounts, no user-data storage" | El código llama a APIs externas de IA (Paxsenix, OpenAI, Anthropic, Gemini, Mistral, Cerebras, LLM7, NVIDIA NIM) enviando prompts y mapas a terceros |
| "Zero third parties — No telemetry, no tracking, no analytics" | `workspace_core/updater.py` consulta GitHub Releases; `workspace_core/material_sync/providers.py` contacta 5 proveedores de IA cloud |
| "Keys stay safe — API keys only in memory / env vars" | Las keys se envían a las APIs externas correspondientes (por diseño, pero contradice "100% local") |

**Veredicto:** La documentación sobrestima el aislamiento local. El uso de IA cloud es **opcional y requerirá key del usuario** (no hay keys hardcodeadas), pero los endpoints están predeterminados y el usuario puede enviar datos sin darse cuenta.

---

## Análisis de dependencias (skill.dependency_audit)

El proyecto declara dependencias Python en `pyproject.toml` y `requirements.txt`:

- `PySide6>=6.8,<7`
- `requests>=2.31,<3`
- `lupa>=2.0`
- `PyInstaller>=6,<7` (opcional, build)

`skill.dependency_audit` detectó **46 manifiestos** en el árbol (incluyendo `dist_current/` con dependencias embaladas de PyInstaller) y **2 avisos** (pip-audit no disponible en el entorno, por lo que no se pudo verificar CVEs). No se detectaron CVEs conocidos en las dependencias declaradas porque `pip-audit` no está instalado.

**Recomendación:** Instalar `pip-audit` y ejecutar `skill.dependency_audit` en un entorno con las dependencias instaladas para verificar CVEs.

---

## Análisis de secretos (skill.secrets_scan)

`skill.secrets_scan` escaneó **3802 archivos** y encontró **14499 hallazgos**, de los cuales:

- **9719 críticos** (patrones tipo API key/token con entropía alta)
- **383 altos** (passwords, secretos)
- **1 medio** (certificado PEM: `certifi/cacert.pem` dentro de `dist_current/`)
- Resto info (IPs, URLs)

**Nota:** La gran mayoría de los "críticos" son falsos positivos del patrón genérico de IP/URL o claves de prueba en tests (`api_key="SECRET"`, `api_key="nv-key"`). No se encontraron credenciales reales de producción hardcodeadas. El script `scripts/secret_guard.py` ya existe para este propósito y debe ejecutarse antes de cada release.

---

## Hallazgos no encontrados (positivos)

- No se encontraron archivos `.env` con credenciales
- No se encontraron archivos `.pem` ni `.pfx` con claves privadas (solo `cacert.pem` de certifi en dist_current)
- No se encontraron IPs públicas hardcodeadas (solo `127.0.0.1` para IPC local)
- No se encontraron DSNs (cadenas de conexión a bases de datos) hardcodeadas
- No se encontró ofuscación sospechosa ni código inauditable
- No se encontró uso de `eval()` ni `exec()` con entrada de usuario (solo `dialog.exec()` de Qt, que es legítimo)
- `subprocess` se usa pero siempre con lista de argumentos (no `shell=True`), reduciendo riesgo de inyección

---

## Plan de remediación (pendiente de aceptación)

1. **CRÍTICO:** Reemplazar `pickle` en `appearance_provider.py` por serialización segura con firma.
2. **CRÍTICO:** Revisar `windows_secret_store.py` — cifrar valores antes de escribir en Credential Manager.
3. **ALTO:** Mover endpoints de IA cloud a configuración de usuario; no hardcodear proveedores.
4. **ALTO:** Hacer el auto-updater opcional y validar checksums antes de ejecutar helper.
5. **ALTO:** Eliminar `dist_current/` del repositorio (binarios no versionados).
6. **MEDIO:** Cambiar default de `RME_MCP_ALLOW_APPROVAL` a "0" (pedir aprobación explícita).
7. **BAJO:** Crear `.gitignore` en la raíz.
8. **INFO:** Inicializar git y auditar historial.
9. **INFO:** Actualizar README para reflejar el uso real de APIs cloud externas (o eliminar esas llamadas).

**No se avanza al Objetivo 3 hasta que los hallazgos CRÍTICOS y ALTOS tengan un plan de remediación aceptado.**

---

## Evidencia de comandos ejecutados

- `skill.repo_audit`: `.ai/reports/20261203T024223Z/repo_audit.json` — 5777 archivos, 696 binarios, 499.36 MiB
- `skill.secrets_scan`: `.ai/reports/20261203T024704Z/secrets_scan.json` — 3802 archivos, 14499 hallazgos
- `skill.dependency_audit`: `.ai/reports/20261203T025715Z/dependency_audit.json` — 46 manifiestos, SBOM generado
- `skill.static_analysis`: `.ai/reports/20261203T025809Z/static_analysis.json` — 2871 archivos analizados
- `skill.edit_guard`: `.ai/reports/20261203T030249Z/edit_guard.json` — guard_passed: False (bloquea por críticos de secrets_scan)
- `grep` de patrones de seguridad en `*.py` (secretos, URLs, IPs, subprocess, eval/exec/pickle, DSNs, LLM APIs)

---

**Siguiente:** A la aceptación del plan de remediación, proceder con el Objetivo 3 (migración de sources limpias).
