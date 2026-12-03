"""mcp_server_core/server.py

MCP Server Core: orquesta el ciclo de vida del servidor (inicialización,
negociación de capacidades, despacho de métodos y gestión de sesiones).

Este módulo NO contiene lógica de negocio del proyecto. Toda interacción con
RME Alpha AI se realiza a través del ICoreProjectAdapter (Project Adapter
Layer), inyectado en el constructor.
"""

from __future__ import annotations

import json
import threading
import time
import uuid
from dataclasses import asdict
from typing import Any, Callable, Optional

from mcp_server_core.interfaces import (
    CommandResult,
    ICoreProjectAdapter,
    IResponseManagement,
    PERMISSION_READ,
    PERMISSION_WRITE,
    PERMISSION_EXECUTE,
    PERMISSION_ADMIN,
)


PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "rme-alpha-ai"
SERVER_VERSION = "0.2.0"


class McpServerCore:
    """Core del servidor MCP.

    Responsabilidades:
    - Responder a initialize, ping, notifications/initialized
    - Exponer capacidades (tools, resources, prompts)
    - Despachar tools/call, resources/read, prompts/list
    - Gestionar sesiones de clientes (client_name por handshake)
    """

    def __init__(
        self,
        adapter: ICoreProjectAdapter,
        response_manager: IResponseManagement,
        *,
        tool_handlers: dict[str, Callable] | None = None,
    ) -> None:
        self.adapter = adapter
        self.response_manager = response_manager
        self.session_id = str(uuid.uuid4())
        self._lock = threading.RLock()
        self._started_at = time.time()
        # tool_handlers: nombre de herramienta -> callable(args, client_name) -> Any
        self._tool_handlers: dict[str, Callable] = dict(tool_handlers or {})
        # Registro de resources y prompts (pueden ser inyectados después)
        self._resources: dict[str, dict[str, Any]] = {}
        self._prompts: dict[str, dict[str, Any]] = {}
        # Eventos de auditoría del servidor (últimos 200)
        self._events: list[dict[str, Any]] = []
        # Propiedad de propuestas de IA (fail-closed entre clientes)
        self._proposal_owner: Optional[str] = None

    # ------------------------------------------------------------------
    # Registro de handlers y recursos (llamado por el ensamblador del servidor)
    # ------------------------------------------------------------------

    def register_tool_handler(self, name: str, handler: Callable) -> None:
        with self._lock:
            self._tool_handlers[name] = handler

    def register_resource(self, uri: str, definition: dict[str, Any]) -> None:
        with self._lock:
            self._resources[uri] = definition

    def register_prompt(self, name: str, definition: dict[str, Any]) -> None:
        with self._lock:
            self._prompts[name] = definition

    def _event(self, name: str, **details: Any) -> None:
        with self._lock:
            self._events.append({"event": name, "details": _jsonable(details)})
            del self._events[:-200]

    # ------------------------------------------------------------------
    # Métodos MCP
    # ------------------------------------------------------------------

    def initialize(self, params: dict[str, Any], client_name: Optional[str] = None) -> dict[str, Any]:
        """Negociación de capacidades MCP (initialize)."""
        client_info = params.get("clientInfo") or {}
        if isinstance(client_info, dict) and client_info.get("name"):
            # Se guarda para futuras atribuciones de propuestas
            pass
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {
                "tools": {},
                "resources": {},
                "prompts": {},
            },
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }

    def ping(self, params: dict[str, Any]) -> dict[str, Any]:
        return {}

    def notifications_initialized(self, params: dict[str, Any]) -> None:
        return None

    def tools_list(self) -> dict[str, Any]:
        """Devuelve la lista de herramientas registradas."""
        tools = []
        for name, handler in self._tool_handlers.items():
            # Intenta obtener el esquema del handler si lo expone
            schema = getattr(handler, "_mcp_input_schema", {"type": "object", "properties": {}})
            desc = getattr(handler, "_mcp_description", f"Tool {name}")
            tools.append({"name": name, "description": desc, "inputSchema": schema})
        return {"tools": tools}

    def resources_list(self) -> dict[str, Any]:
        return {"resources": list(self._resources.values())}

    def prompts_list(self) -> dict[str, Any]:
        return {"prompts": list(self._prompts.values())}

    def resources_read(self, params: dict[str, Any]) -> dict[str, Any]:
        uri = str(params.get("uri", ""))
        resource = self._resources.get(uri)
        if resource is None:
            raise KeyError(f"Unknown resource: {uri}")
        # Leer el contenido vía adapter si corresponde
        text = self._read_resource_content(uri)
        return self.response_manager.mcp_resource_response(
            uri=uri,
            mime_type=resource.get("mimeType", "application/json"),
            text=text,
        )

    def tools_call(self, params: dict[str, Any], client_name: Optional[str] = None) -> dict[str, Any]:
        """Despacha una llamada a una herramienta MCP."""
        name = str(params.get("name", ""))
        args = dict(params.get("arguments") or {})

        handler = self._tool_handlers.get(name)
        if handler is None:
            raise KeyError(f"Unknown tool: {name}")

        try:
            result = handler(args, client_name=client_name)
            return self.response_manager.mcp_tool_response(result)
        except Exception as exc:  # noqa: BLE001
            error_response = self.response_manager.failure(
                message=f"{type(exc).__name__}: {exc}",
                blocker="RME-MCP-OPERATION-ERROR",
            )
            return {"content": [{"type": "text", "text": json.dumps(error_response, ensure_ascii=False)}],
                    "structuredContent": error_response}

    def dispatch(self, method: str, params: dict[str, Any], client_name: Optional[str] = None) -> Any:
        """Punto de entrada único para cualquier método MCP/JSON-RPC."""
        if method == "initialize":
            return self.initialize(params, client_name=client_name)
        if method == "ping":
            return self.ping(params)
        if method == "notifications/initialized":
            return self.notifications_initialized(params)
        if method == "tools/list":
            return self.tools_list()
        if method == "tools/call":
            return self.tools_call(params, client_name=client_name)
        if method == "resources/list":
            return self.resources_list()
        if method == "resources/read":
            return self.resources_read(params)
        if method == "prompts/list":
            return self.prompts_list()
        raise KeyError(f"Unknown method: {method}")

    def get_status(self) -> dict[str, Any]:
        """Estado del servidor (para health check / HUD)."""
        adapter_status = self.adapter.get_status()
        return {
            "product": SERVER_NAME,
            "server": SERVER_NAME,
            "server_version": SERVER_VERSION,
            "protocol_version": PROTOCOL_VERSION,
            "session_id": self.session_id,
            "uptime_seconds": round(time.time() - self._started_at, 1),
            "core_ready": bool(adapter_status.core_ready),
            "map_loaded": bool(adapter_status.map_loaded),
            "tools_count": len(self._tool_handlers),
            "resources_count": len(self._resources),
            "prompts_count": len(self._prompts),
            "proposal_owner": self._proposal_owner,
            "project": {
                "world_metadata": adapter_status.world_metadata,
                "ai_state": adapter_status.ai_state,
                "validation_state": adapter_status.validation_state,
                "blocker": adapter_status.blocker,
            },
            "events": list(self._events[-50:]),
        }

    def set_proposal_owner(self, client_name: Optional[str]) -> None:
        with self._lock:
            self._proposal_owner = client_name

    def clear_proposal_owner(self) -> None:
        with self._lock:
            self._proposal_owner = None

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    def _read_resource_content(self, uri: str) -> str:
        """Lee el contenido de un resource. Por defecto delega en el adapter
        si expone un método genérico, o devuelve un placeholder."""
        reader = getattr(self.adapter, "read_resource", None)
        if callable(reader):
            try:
                content = reader(uri)
                if isinstance(content, str):
                    return content
                return json.dumps(content, ensure_ascii=False)
            except Exception:
                pass
        return json.dumps({"uri": uri, "status": "not implemented"}, ensure_ascii=False)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if hasattr(value, "to_dict") and callable(value.to_dict):
        return _jsonable(value.to_dict())
    if hasattr(value, "__dataclass_fields__"):
        return _jsonable(asdict(value))
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


__all__ = ["McpServerCore", "PROTOCOL_VERSION", "SERVER_NAME", "SERVER_VERSION"]
