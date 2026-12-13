"""mcp_server_core/command_execution_engine.py

Command Execution Engine: ejecuta operaciones autorizadas del proyecto de
forma controlada a través del ICoreProjectAdapter.

Características:
- Valida que la herramienta exista y tenga handler registrado
- Ejecuta vía el adapter (que delega en WorkspaceServices / ICoreEngine)
- Devuelve CommandResult estructurado
- Soporta cancelación y consulta de estado por operation_id
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Callable, Optional

from mcp_server_core.interfaces import (
    CommandResult,
    ICoreProjectAdapter,
    ICommandExecutionEngine,
    PERMISSION_READ,
    PERMISSION_WRITE,
    PERMISSION_EXECUTE,
    PERMISSION_ADMIN,
)

# Niveles de permiso requeridos por defecto por tipo de operación.
# Se usa fail-closed: si una herramienta no está registrada, se rechaza.


class CommandExecutionEngine(ICommandExecutionEngine):
    """Motor de ejecución de comandos MCP."""

    def __init__(self, adapter: ICoreProjectAdapter) -> None:
        self.adapter = adapter
        self._lock = threading.RLock()
        # tool_name -> callable(args, client_name) -> Any
        self._handlers: dict[str, Callable[..., Any]] = {}
        # operation_id -> registro de operación en vuelo
        self._operations: dict[str, dict[str, Any]] = {}
        self._operation_order: list[str] = []

    # ------------------------------------------------------------------
    # Registro de handlers
    # ------------------------------------------------------------------

    def register_handler(self, name: str, handler: Callable[..., Any]) -> None:
        with self._lock:
            self._handlers[name] = handler

    def unregister_handler(self, name: str) -> bool:
        with self._lock:
            return self._handlers.pop(name, None) is not None

    def has_handler(self, name: str) -> bool:
        with self._lock:
            return name in self._handlers

    # ------------------------------------------------------------------
    # Ejecución
    # ------------------------------------------------------------------

    def execute(
        self,
        tool_name: str,
        args: dict[str, Any],
        client_name: Optional[str] = None,
    ) -> CommandResult:
        """Ejecuta una herramienta registrada y devuelve CommandResult."""
        operation_id = str(uuid.uuid4())
        start = time.time()

        with self._lock:
            self._operations[operation_id] = {
                "operation_id": operation_id,
                "tool": tool_name,
                "client_name": client_name,
                "status": "running",
                "started_at": start,
                "args_summary": self._summarize_args(args),
            }
            self._operation_order.append(operation_id)

        handler = self._handlers.get(tool_name)
        if handler is None:
            result = CommandResult(
                ok=False,
                message=f"Unknown tool: {tool_name}",
                blocker="RME-MCP-TOOL-NOT-ALLOWED",
                operation_id=operation_id,
            )
            self._finalize(operation_id, result, time.time())
            return result

        try:
            raw = handler(args, client_name=client_name)
            result = self._normalize_result(raw, operation_id)
        except Exception as exc:  # noqa: BLE001
            result = CommandResult(
                ok=False,
                message=f"{type(exc).__name__}: {exc}",
                blocker="RME-MCP-OPERATION-ERROR",
                operation_id=operation_id,
            )
        self._finalize(operation_id, result, time.time())
        return result

    def cancel(self, operation_id: str) -> bool:
        """Solicita cancelación de una operación en vuelo. Best-effort."""
        with self._lock:
            op = self._operations.get(operation_id)
            if op is None or op["status"] != "running":
                return False
            op["status"] = "cancelled"
            op["cancelled_at"] = time.time()
            return True

    def get_status(self, operation_id: str) -> Optional[dict[str, Any]]:
        """Devuelve el estado de una operación por su ID."""
        with self._lock:
            op = self._operations.get(operation_id)
        if op is None:
            return None
        return dict(op)

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    def _finalize(self, operation_id: str, result: CommandResult, finished_at: float) -> None:
        with self._lock:
            op = self._operations.get(operation_id)
            if op is None:
                return
            op["status"] = "ok" if result.ok else ("error" if result.blocker else "blocked")
            op["finished_at"] = finished_at
            op["duration_ms"] = round((finished_at - op["started_at"]) * 1000.0, 1)
            op["result_ok"] = result.ok
            op["result_message"] = result.message
            op["result_blocker"] = result.blocker

    @staticmethod
    def _normalize_result(raw: Any, operation_id: str) -> CommandResult:
        if isinstance(raw, CommandResult):
            return raw
        if isinstance(raw, dict):
            return CommandResult(
                ok=bool(raw.get("ok", True)),
                message=str(raw.get("message", "")),
                blocker=raw.get("blocker"),
                payload=raw.get("payload"),
                operation_id=raw.get("operation_id") or operation_id,
            )
        return CommandResult(
            ok=True,
            message=str(raw),
            payload=raw,
            operation_id=operation_id,
        )

    @staticmethod
    def _summarize_args(args: dict[str, Any]) -> dict[str, Any]:
        safe: dict[str, Any] = {}
        sensitive = {"token", "api_key", "apikey", "secret", "password", "passwd"}
        for key, value in args.items():
            if str(key).casefold() in sensitive:
                safe[key] = "***REDACTED***"
            elif isinstance(value, str):
                safe[key] = value[:200]
            elif isinstance(value, (int, float, bool)) or value is None:
                safe[key] = value
            else:
                safe[key] = type(value).__name__
        return safe


__all__ = ["CommandExecutionEngine"]
