# Code Modification Skill

> **RME Alpha AI — Skill: Modificación de Código**
>
> Nivel: Especializado  
> Dominio: Procedimientos seguros para modificar código existente del proyecto.  
> Basado en: `mcp_server.py` (herramientas de Project Modification), `mcp_security.py` (archivos críticos protegidos, path traversal), `mcp_operations.py` (tracking de operaciones).

---

## 1. Descripción

Esta Skill establece procedimientos seguros para modificar código fuente existente del proyecto RME Alpha AI. Todas las modificaciones de archivos pasan por validación de seguridad: protección contra path traversal, lista de directorios permitidos (por defecto solo la raíz del workspace), y protección de archivos críticos que nunca pueden ser modificados vía MCP.

---

## 2. Objetivo

Permitir que un agente autorizado cree, edite, elimine y renombre archivos de texto dentro del workspace de forma controlada y auditable, sin comprometer la integridad del proyecto ni exponer secretos.

---

## 3. Instrucciones de uso

1. **Verificar que el archivo no es crítico**: los archivos del proyecto (mcp_server.py, workspace_core/*, main.py, pyproject.toml, etc.) están protegidos contra escritura vía MCP.
2. **Usar rutas dentro del workspace**: cualquier ruta fuera de los directorios permitidos se rechaza.
3. **Evitar path traversal**: no usar `..` en las rutas.
4. **Para editar**: proporcionar `old_string` exacto que exista en el archivo y `new_string` con el reemplazo.
5. **Cada operación queda registrada** en el Operation Tracker con operation_id, agente, herramienta, archivos afectados, estado y resultado.

---

## 4. Contexto del proyecto

### Archivos críticos (protegidos contra escritura vía MCP)

Los siguientes archivos y directorios NUNCA pueden ser creados, editados, eliminados ni renombrados a través de herramientas MCP de escritura:

- `mcp_server.py`, `mcp_security.py`, `mcp_operations.py`, `mcp_tools_registry.py`, `mcp_build_system.py`
- `mcp_server_core/*` (todo el paquete modular del servidor)
- `workspace_core/interfaces.py`, `workspace_core/services.py`, `workspace_core/adapter.py`, `workspace_core/runtime.py`
- `workspace_ipc.py`, `windows_secret_store.py`
- `rme_batch_cli.py`, `main.py`, `mainwindow.py`
- `pyproject.toml`, `requirements.txt`, `rme_workspace.spec`, `build_release.py`
- `secret_guard.py`

### Herramientas de modificación disponibles

| Herramienta | Propósito | Permiso |
|---|---|---|
| `rme_create_file` | Crear un nuevo archivo de texto | WRITE |
| `rme_edit_file` | Editar un archivo existente (reemplazo de string) | WRITE |
| `rme_delete_file` | Eliminar un archivo | WRITE |
| `rme_rename_file` | Renombrar o mover un archivo | WRITE |

### Reglas de seguridad

- **Path traversal**: detectado y bloqueado (`RME-MCP-PATH-TRAVERSAL`).
- **Fuera de directorios permitidos**: bloqueado (`RME-MCP-PATH-OUTSIDE-ALLOWED`).
- **Archivo crítico**: bloqueado (`RME-MCP-CRITICAL-FILE`).
- **Archivo no encontrado**: `RME-MCP-NOT-A-FILE`.
- **String no encontrado en edición**: `RME-MCP-STRING-NOT-FOUND`.

---

## 5. Procedimientos

### 5.1 Crear un archivo nuevo

```json
{
  "name": "rme_create_file",
  "arguments": {
    "path": "nuevo_modulo.py",
    "content": "# Descripción del módulo\n\ndef hola():\n    return \"Hola\"\n"
  }
}
```

Validar que la ruta esté dentro del workspace y no sea un archivo crítico.

### 5.2 Editar un archivo existente

```json
{
  "name": "rme_edit_file",
  "arguments": {
    "path": "ejemplo.py",
    "old_string": "def funcion_vieja():\n    pass",
    "new_string": "def funcion_nueva():\n    return True"
  }
}
```

El `old_string` debe coincidir exactamente con el contenido actual del archivo.

### 5.3 Eliminar un archivo

```json
{
  "name": "rme_delete_file",
  "arguments": {
    "path": "archivo_obsoleto.py"
  }
}
```

### 5.4 Renombrar un archivo

```json
{
  "name": "rme_rename_file",
  "arguments": {
    "old_path": "viejo_nombre.py",
    "new_path": "nuevo_nombre.py"
  }
}
```

---

## 6. Restricciones

- No se pueden modificar archivos críticos del proyecto (lista completa en `mcp_security.py:CRITICAL_PROJECT_FILES`).
- No se permite path traversal (`..` en rutas).
- No se permiten rutas fuera de los directorios permitidos (por defecto solo la raíz del workspace).
- El contenido de archivos se limita a 500,000 caracteres en lecturas para evitar registros desmesurados.
- Las credenciales, tokens y secretos nunca se escriben en archivos ni aparecen en logs de operaciones.

---

## 7. Herramientas MCP relacionadas

| Herramienta | Propósito |
|---|---|
| `rme_create_file` | Crear archivo de texto en el workspace. |
| `rme_edit_file` | Editar archivo existente mediante reemplazo de string. |
| `rme_delete_file` | Eliminar archivo del workspace. |
| `rme_rename_file` | Renombrar o mover archivo dentro del workspace. |
| `rme_get_project_structure` | Verificar estructura antes de crear/modificar. |
| `rme_read_file` | Leer contenido antes de editar. |
| `rme_get_operation_logs` | Auditar operaciones de modificación realizadas. |

---

## 8. Ejemplos prácticos

### Ejemplo 1: Crear un archivo de configuración nuevo

```json
{
  "name": "rme_create_file",
  "arguments": {
    "path": "config_nuevo.json",
    "content": "{\n  \"clave\": \"valor\",\n  \"activo\": true\n}\n"
  }
}
```

### Ejemplo 2: Editar una función existente

```json
{
  "name": "rme_edit_file",
  "arguments": {
    "path": "mcp_server.py",
    "old_string": "SERVER_VERSION = \"0.1.0\"",
    "new_string": "SERVER_VERSION = \"0.2.0\""
  }
}
```

> **Nota**: Este ejemplo fallaría porque `mcp_server.py` es un archivo crítico protegido. Se muestra solo como ilustración de la sintaxis; en la práctica se rechazaría con `RME-MCP-CRITICAL-FILE`.

### Ejemplo 3: Leer antes de editar

```json
{
  "name": "rme_read_file",
  "arguments": {
    "path": "README.md"
  }
}
```

---

## 9. Criterios de validación

- El agente sabe que no puede modificar archivos críticos del proyecto.
- El agente sabe que debe usar `old_string` exacto para editar.
- El agente sabe que las rutas fuera del workspace o con `..` se rechazan.
- El agente sabe que cada operación queda registrada en el Operation Tracker.
- El agente sabe consultar `rme_get_operation_logs` para auditar modificaciones.

---

*Skill generada durante la Fase 7 del MCP Server universal para RME Alpha AI. Basada exclusivamente en código fuente real del repositorio.*
> Mandatory: apply `docs/TOKEN_CONTEXT_BUDGET_PROTOCOL.md` strictly.
