# skill.mcp_server

## Descripción

Plantilla y bootstrap de un servidor MCP (Model Context Protocol) que expone los skills del proyecto como herramientas MCP. Permite que cualquier cliente MCP (Claude, Cursor, etc.) invoque los skills mediante stdio o HTTP.

Herramientas MCP expuestas (al menos 3):
- `repo_audit` — inventario del árbol, binarios, .gitignore
- `secrets_scan` — escaneo de secretos y credenciales
- `static_analysis` — análisis estático de código

Transporte:
- `stdio` (default): para clientes locales como Claude Desktop/Cursor.
- `http`: servidor ligero en puerto configurable para acceso remoto.

Es de solo lectura al crear la plantilla: no modifica código fuente del proyecto.

## Formato de salida

- `.ai/reports/<timestamp>/mcp_server.json` — JSON estructurado.
- `.ai/reports/<timestamp>/mcp_server.md` — Markdown legible con herramientas expuestas.

## Invocación CLI

```bash
python -m tools.skills run skill.mcp_server --transport stdio
python -m tools.skills run skill.mcp_server --transport http --port 8765
```

## Ejemplo de uso real (proyecto RME Alpha AI)

```bash
python -m tools.skills run skill.mcp_server --transport stdio
```

Esto crea `tools/mcp_server/server.py` listo para ejecutar.

## Precondiciones

Al menos 3 skills deben existir en `.ai/skills/`.

## Postcondiciones

Existe `tools/mcp_server/server.py` y los reportes bajo `.ai/reports/<timestamp>/`.

## Nivel de seguridad

`read_only`.
