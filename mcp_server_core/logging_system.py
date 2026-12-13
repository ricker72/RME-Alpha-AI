"""mcp_server_core/logging_system.py

Logging System: registro estructurado de operaciones, eventos, errores y
métricas del servidor MCP. Nunca escribe secretos, tokens ni credenciales.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections import deque
from typing import Any, Optional

logger = logging.getLogger("rme_mcp_server")


class LoggingSystem:
    """Registro estructurado en memoria de operaciones y eventos MCP."""

    def __init__(self, max_entries: int = 1000) -> None:
        self._max_entries = max(1, int(max_entries))
        self._entries: deque = deque(maxlen=self._max_entries)
        self._lock = threading.RLock()

    # ------------------------------------------------------------------
    # Registro de eventos
    # ------------------------------------------------------------------

    def log_operation(
        self,
        operation_id: str,
        event: str,
        details: Optional[dict[str, Any]] = None,
    ) -> None:
        """Registra un evento de una operación."""
        entry = {
            "timestamp": time.time(),
            "operation_id": operation_id,
            "event": event,
            "details": self._sanitize(details or {}),
        }
        with self._lock:
            self._entries.append(entry)
        logger.info("MCP operation %s: %s", operation_id, event)

    def log_error(
        self,
        operation_id: str,
        error: str,
        blocker: Optional[str] = None,
    ) -> None:
        """Registra un error de operación."""
        self.log_operation(
            operation_id,
            "error",
            {"error": error, "blocker": blocker},
        )
        logger.error("MCP operation %s error: %s (blocker=%s)", operation_id, error, blocker)

    # ------------------------------------------------------------------
    # Consulta
    # ------------------------------------------------------------------

    def get_recent_logs(self, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve los logs más recientes (más nuevo primero)."""
        with self._lock:
            entries = list(self._entries)
        result = []
        for entry in reversed(entries[-limit:]):
            result.append(entry)
        return result

    def clear(self) -> None:
        """Vacía el registro (útil en tests o reinicio)."""
        with self._lock:
            self._entries.clear()

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    @staticmethod
    def _sanitize(details: dict[str, Any]) -> dict[str, Any]:
        """Elimina claves sensibles del detalle antes de registrar."""
        sensitive = {"token", "api_key", "apikey", "secret", "password", "passwd"}
        safe: dict[str, Any] = {}
        for key, value in details.items():
            if str(key).casefold() in sensitive:
                safe[key] = "***REDACTED***"
            elif isinstance(value, str):
                safe[key] = value[:500]
            elif isinstance(value, (int, float, bool)) or value is None:
                safe[key] = value
            else:
                safe[key] = type(value).__name__
        return safe


__all__ = ["LoggingSystem"]
