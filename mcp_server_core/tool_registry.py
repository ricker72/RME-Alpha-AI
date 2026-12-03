"""mcp_server_core/tool_registry.py

Registro declarativo de herramientas MCP. Cada herramienta declara nombre,
descripción, esquemas de entrada/salida, categoría, nivel de permiso y handler.

Este módulo es la implementación del Tool Registry dentro del paquete modular.
No duplica mcp_tools_registry.py de la raíz; usa las interfaces propias del
paquete (ToolDefinition de interfaces.py).
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Optional

from mcp_server_core.interfaces import (
    ToolDefinition,
    PERMISSION_READ,
    PERMISSION_WRITE,
    PERMISSION_EXECUTE,
    PERMISSION_ADMIN,
)


class ToolRegistry:
    """Registro central de herramientas MCP."""

    def __init__(self) -> None:
        self._tools: dict[str, ToolDefinition] = {}
        self._lock = threading.RLock()

    def register(self, tool: ToolDefinition) -> None:
        """Registra una herramienta (reemplaza si ya existe el mismo nombre)."""
        with self._lock:
            self._tools[tool.name] = tool

    def unregister(self, name: str) -> bool:
        with self._lock:
            return self._tools.pop(name, None) is not None

    def get(self, name: str) -> Optional[ToolDefinition]:
        with self._lock:
            return self._tools.get(name)

    def list_tools(self) -> list[ToolDefinition]:
        with self._lock:
            return list(self._tools.values())

    def to_mcp_list(self) -> list[dict[str, Any]]:
        """Devuelve la lista tal como espera tools/list del protocolo MCP."""
        with self._lock:
            return [
                {
                    "name": t.name,
                    "description": t.description,
                    "inputSchema": t.input_schema,
                }
                for t in self._tools.values()
            ]

    def contains(self, name: str) -> bool:
        with self._lock:
            return name in self._tools

    def count(self) -> int:
        with self._lock:
            return len(self._tools)

    def clear(self) -> None:
        with self._lock:
            self._tools.clear()


__all__ = ["ToolRegistry"]
