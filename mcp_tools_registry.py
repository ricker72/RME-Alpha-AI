"""Registro de herramientas MCP con esquemas de entrada y salida claramente definidos.

Cada herramienta registrada expone:

- `name`: nombre único de la herramienta MCP.
- `description`: descripción legible para clientes.
- `input_schema`: esqueleto JSON Schema que describe los parámetros de entrada.
- `output_schema`: esqueleto JSON Schema que describe la forma de la respuesta.
- `category`: categoría del master prompt (A..G).
- `permission_level`: nivel de permiso requerido (READ/WRITE/EXECUTE/ADMIN).
- `handler`: función invocable que ejecuta la operación sobre el proyecto.

El registro es el único punto donde se declaran las herramientas disponibles.
El dispatcher (`mcp_server.py`) consulta este registro para `tools/list` y
para validar los argumentos antes de invocar el handler.

No se inventan capacidades: cada handler delega en métodos reales de
`WorkspaceServices` / `ICoreEngine` ya existentes en el proyecto.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class McpToolDefinition:
    """Definición inmutable de una herramienta MCP."""

    name: str
    description: str
    input_schema: dict[str, Any]
    output_schema: dict[str, Any]
    category: str
    permission_level: str
    handler: Callable[..., Any]
    destuctive: bool = False  # True si la operación modifica el mapa o archivos
    requires_open_map: bool = False  # True si necesita un mapa OTBM cargado

    def to_mcp_entry(self) -> dict[str, Any]:
        """Devuelve la entrada tal como se espera en `tools/list` del MCP."""
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
        }


class ToolRegistry:
    """Registro central de herramientas MCP."""

    def __init__(self) -> None:
        self._tools: dict[str, McpToolDefinition] = {}
        self._lock = __import__("threading").RLock()

    def register(self, tool: McpToolDefinition) -> None:
        """Registra una herramienta (reemplaza si ya existe el mismo nombre)."""
        with self._lock:
            self._tools[tool.name] = tool

    def unregister(self, name: str) -> bool:
        with self._lock:
            return self._tools.pop(name, None) is not None

    def get(self, name: str) -> Optional[McpToolDefinition]:
        with self._lock:
            return self._tools.get(name)

    def list_tools(self) -> list[McpToolDefinition]:
        with self._lock:
            return list(self._tools.values())

    def to_mcp_list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [tool.to_mcp_entry() for tool in self._tools.values()]

    def contains(self, name: str) -> bool:
        with self._lock:
            return name in self._tools


__all__ = ["McpToolDefinition", "ToolRegistry"]
