"""mcp_server_core/error_handling.py

Error Handling: gestión centralizada de errores. Convierte excepciones en
respuestas MCP estructuradas sin exponer tracebacks internos, secretos ni
rutas del sistema.

Códigos de error estandarizados:
- RME-MCP-TOOL-NOT-ALLOWED
- RME-MCP-INSUFFICIENT-PERMISSION
- RME-MCP-INVALID-PARAMETER
- RME-MCP-PATH-TRAVERSAL
- RME-MCP-PATH-OUTSIDE-ALLOWED
- RME-MCP-CRITICAL-FILE
- RME-MCP-OPERATION-ERROR
- RME-MCP-OPERATION-NOT-FOUND
- RME-MCP-READ-ERROR, RME-MCP-WRITE-ERROR, RME-MCP-DELETE-ERROR, RME-MCP-RENAME-ERROR
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional


# Códigos de error estandarizados del MCP Server
ERR_TOOL_NOT_ALLOWED = "RME-MCP-TOOL-NOT-ALLOWED"
ERR_INSUFFICIENT_PERMISSION = "RME-MCP-INSUFFICIENT-PERMISSION"
ERR_INVALID_PARAMETER = "RME-MCP-INVALID-PARAMETER"
ERR_PATH_TRAVERSAL = "RME-MCP-PATH-TRAVERSAL"
ERR_PATH_OUTSIDE_ALLOWED = "RME-MCP-PATH-OUTSIDE-ALLOWED"
ERR_CRITICAL_FILE = "RME-MCP-CRITICAL-FILE"
ERR_OPERATION_ERROR = "RME-MCP-OPERATION-ERROR"
ERR_OPERATION_NOT_FOUND = "RME-MCP-OPERATION-NOT-FOUND"
ERR_READ_ERROR = "RME-MCP-READ-ERROR"
ERR_WRITE_ERROR = "RME-MCP-WRITE-ERROR"
ERR_DELETE_ERROR = "RME-MCP-DELETE-ERROR"
ERR_RENAME_ERROR = "RME-MCP-RENAME-ERROR"
ERR_BUILD_ERROR = "RME-MCP-BUILD-ERROR"
ERR_TESTS_ERROR = "RME-MCP-TESTS-ERROR"
ERR_DIAGNOSTICS_ERROR = "RME-MCP-DIAGNOSTICS-ERROR"
ERR_REPORT_ERROR = "RME-MCP-REPORT-ERROR"


@dataclass(frozen=True)
class ErrorResponse:
    """Respuesta de error estructurada para el cliente MCP."""
    ok: bool = False
    message: str = ""
    blocker: Optional[str] = None
    payload: Any = None
    operation_id: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "message": self.message,
            "blocker": self.blocker,
            "payload": self.payload,
            "operation_id": self.operation_id,
        }


def handle_error(
    exc: BaseException,
    *,
    context: Optional[str] = None,
    operation_id: Optional[str] = None,
    default_blocker: str = ERR_OPERATION_ERROR,
) -> ErrorResponse:
    """Convierte una excepción en una ErrorResponse estructurada.

    Nunca expone el traceback completo ni secretos.
    """
    message = f"{type(exc).__name__}: {exc}"
    if context:
        message = f"{context}: {message}"
    return ErrorResponse(
        ok=False,
        message=message,
        blocker=default_blocker,
        operation_id=operation_id,
    )


def format_blocker(blocker: str, message: str, operation_id: Optional[str] = None) -> ErrorResponse:
    """Crea una ErrorResponse con un blocker específico."""
    return ErrorResponse(
        ok=False,
        message=message,
        blocker=blocker,
        operation_id=operation_id,
    )


__all__ = [
    "ErrorResponse",
    "handle_error",
    "format_blocker",
    "ERR_TOOL_NOT_ALLOWED",
    "ERR_INSUFFICIENT_PERMISSION",
    "ERR_INVALID_PARAMETER",
    "ERR_PATH_TRAVERSAL",
    "ERR_PATH_OUTSIDE_ALLOWED",
    "ERR_CRITICAL_FILE",
    "ERR_OPERATION_ERROR",
    "ERR_OPERATION_NOT_FOUND",
    "ERR_READ_ERROR",
    "ERR_WRITE_ERROR",
    "ERR_DELETE_ERROR",
    "ERR_RENAME_ERROR",
    "ERR_BUILD_ERROR",
    "ERR_TESTS_ERROR",
    "ERR_DIAGNOSTICS_ERROR",
    "ERR_REPORT_ERROR",
]
