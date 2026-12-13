"""mcp_server_core/resource_registry.py

Registro de resources MCP (URIs legibles por los clientes). Permite descubrir
y leer recursos expuestos por el servidor sin exponer lógica interna del
proyecto.
"""

from __future__ import annotations

import threading
from typing import Any, Optional

from mcp_server_core.interfaces import ResourceDefinition


class ResourceRegistry:
    """Registro central de resources MCP."""

    def __init__(self) -> None:
        self._resources: dict[str, ResourceDefinition] = {}
        self._lock = threading.RLock()

    def register(self, resource: ResourceDefinition) -> None:
        with self._lock:
            self._resources[resource.uri] = resource

    def unregister(self, uri: str) -> bool:
        with self._lock:
            return self._resources.pop(uri, None) is not None

    def get(self, uri: str) -> Optional[ResourceDefinition]:
        with self._lock:
            return self._resources.get(uri)

    def list_resources(self) -> list[ResourceDefinition]:
        with self._lock:
            return list(self._resources.values())

    def to_mcp_list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                {
                    "uri": r.uri,
                    "name": r.name,
                    "mimeType": r.mime_type,
                    "description": r.description,
                }
                for r in self._resources.values()
            ]

    def contains(self, uri: str) -> bool:
        with self._lock:
            return uri in self._resources

    def clear(self) -> None:
        with self._lock:
            self._resources.clear()


__all__ = ["ResourceRegistry"]
