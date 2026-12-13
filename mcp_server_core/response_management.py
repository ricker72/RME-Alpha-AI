"""mcp_server_core/response_management.py

Response Management: construye respuestas MCP estructuradas y consistentes:
- {"ok", "message", "blocker", "payload", "operation_id"} para herramientas
- {"contents": [...]} para resources
"""

from __future__ import annotations

from typing import Any, Optional


def success(
    message: str,
    payload: Any = None,
    operation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Construye una respuesta de éxito."""
    return {
        "ok": True,
        "message": message,
        "blocker": None,
        "payload": payload,
        "operation_id": operation_id,
    }


def failure(
    message: str,
    blocker: Optional[str] = None,
    payload: Any = None,
    operation_id: Optional[str] = None,
) -> dict[str, Any]:
    """Construye una respuesta de error/bloqueo."""
    return {
        "ok": False,
        "message": message,
        "blocker": blocker,
        "payload": payload,
        "operation_id": operation_id,
    }


def mcp_tool_response(result: Any) -> dict[str, Any]:
    """Convierte un resultado (CommandResult, dict u otro) en una respuesta
    MCP para tools/call: {"content": [...], "structuredContent": {...}}."""
    # Normalizar a dict
    if hasattr(result, "ok") and hasattr(result, "message"):
        # CommandResult o similar
        data = {
            "ok": bool(result.ok),
            "message": str(getattr(result, "message", "")),
            "blocker": getattr(result, "blocker", None),
            "payload": getattr(result, "payload", None),
            "operation_id": getattr(result, "operation_id", None),
        }
    elif isinstance(result, dict):
        data = dict(result)
    else:
        data = {"ok": True, "message": str(result), "blocker": None, "payload": result, "operation_id": None}

    # Asegurar claves esperadas
    data.setdefault("ok", True)
    data.setdefault("message", "")
    data.setdefault("blocker", None)
    data.setdefault("payload", None)
    data.setdefault("operation_id", None)

    text = json_dumps(data)
    return {
        "content": [{"type": "text", "text": text}],
        "structuredContent": data,
    }


def mcp_resource_response(uri: str, mime_type: str, text: str) -> dict[str, Any]:
    """Construye una respuesta MCP para resources/read."""
    return {
        "contents": [
            {
                "uri": uri,
                "mimeType": mime_type,
                "text": text,
            }
        ]
    }


def json_dumps(value: Any) -> str:
    """Serializa a JSON de forma segura (sin fallar por objetos no serializables)."""
    import json

    def _default(obj: Any) -> str:
        return str(obj)

    return json.dumps(value, ensure_ascii=False, default=_default)


__all__ = ["success", "failure", "mcp_tool_response", "mcp_resource_response", "json_dumps"]
