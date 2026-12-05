"""Registro y trazabilidad de operaciones ejecutadas a través del MCP Server.

Cada operación ejecutada por un cliente MCP (Codex, Claude Desktop, Cursor,
OpenCode, ...) queda registrada con:

- Identificador de operación (UUID).
- Agente solicitante (client_name del handshake MCP, cuando está disponible).
- Herramienta MCP utilizada.
- Archivos afectados (rutas absolutas normalizadas).
- Cambios realizados (resumen estructurado, sin secretos).
- Estado de ejecución (ok / error / blocked).
- Errores encontrados (mensajes y blockeres, sin credenciales).
- Resultado final (payload serializable).
- Marca de tiempo de inicio y fin.

Diseño:
- No depende del protocolo MCP ni de WorkspaceServices: es un registro puro.
- Está acotado en memoria (últimas N operaciones) para no crecer sin límite.
- Nunca escribe secretos, tokens ni claves en el registro.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class McpOperationRecord:
    """Registro inmutable de una sola operación MCP."""

    operation_id: str
    timestamp: float
    client_name: str | None
    tool: str
    method: str
    args_summary: dict[str, Any]
    files_affected: tuple[str, ...]
    status: str  # "ok" | "error" | "blocked"
    message: str
    blocker: str | None
    duration_ms: float | None
    payload_summary: dict[str, Any] | None
    errors: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["files_affected"] = list(self.files_affected)
        data["errors"] = list(self.errors)
        return data


class OperationTracker:
    """Registro acotado en memoria de todas las operaciones MCP ejecutadas.

    Útil para auditoría, depuración y para exponer `get_execution_logs` /
    `get_operation_status` a los clientes sin tocar el Core certificado.
    """

    def __init__(self, max_records: int = 1000) -> None:
        self._max_records = max(1, int(max_records))
        self._records: dict[str, McpOperationRecord] = {}
        self._order: list[str] = []  # IDs en orden de inserción (más reciente al final)
        self._lock = threading.RLock()

    def start_operation(
        self,
        *,
        client_name: str | None,
        tool: str,
        method: str,
        args: dict[str, Any],
    ) -> str:
        """Registra el inicio de una operación y devuelve su operation_id."""
        operation_id = str(uuid.uuid4())
        now = time.time()
        record = McpOperationRecord(
            operation_id=operation_id,
            timestamp=now,
            client_name=client_name,
            tool=tool,
            method=method,
            args_summary=self._sanitize_args(args),
            files_affected=(),
            status="running",
            message="",
            blocker=None,
            duration_ms=None,
            payload_summary=None,
            errors=(),
        )
        with self._lock:
            self._records[operation_id] = record
            self._order.append(operation_id)
            self._evict_locked()
        return operation_id

    def finish_operation(
        self,
        *,
        operation_id: str,
        status: str,
        message: str = "",
        blocker: str | None = None,
        files_affected: Iterable[str] = (),
        payload: Any = None,
        errors: Iterable[str] = (),
        duration_ms: float | None = None,
    ) -> None:
        """Marca una operación como finalizada (ok / error / blocked)."""
        files = tuple(dict.fromkeys(str(f) for f in files_affected if f))
        errs = tuple(str(e) for e in errors if e)
        payload_summary = self._summarize_payload(payload)
        now = time.time()

        with self._lock:
            existing = self._records.get(operation_id)
            if existing is None:
                return
            # Recalcular duration si no se proporcionó.
            if duration_ms is None:
                duration_ms = round((now - existing.timestamp) * 1000.0, 1)
            updated = McpOperationRecord(
                operation_id=existing.operation_id,
                timestamp=existing.timestamp,
                client_name=existing.client_name,
                tool=existing.tool,
                method=existing.method,
                args_summary=existing.args_summary,
                files_affected=files,
                status=status,
                message=message,
                blocker=blocker,
                duration_ms=duration_ms,
                payload_summary=payload_summary,
                errors=errs,
            )
            self._records[operation_id] = updated

    def get_operation(self, operation_id: str) -> dict[str, Any] | None:
        """Devuelve el registro de una operación, o None si no existe."""
        with self._lock:
            record = self._records.get(operation_id)
        return record.to_dict() if record is not None else None

    def get_recent(self, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve las operaciones más recientes (más nueva primero)."""
        with self._lock:
            ids = list(self._order)
        result: list[dict[str, Any]] = []
        for operation_id in reversed(ids[-limit:]):
            record = self.get_operation(operation_id)
            if record is not None:
                result.append(record)
        return result

    def get_operations_by_tool(self, tool: str, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve operaciones recientes de una herramienta concreta."""
        with self._lock:
            ids = [oid for oid in self._order if self._records[oid].tool == tool]
        result: list[dict[str, Any]] = []
        for operation_id in reversed(ids[-limit:]):
            record = self.get_operation(operation_id)
            if record is not None:
                result.append(record)
        return result

    def get_operations_by_client(self, client_name: str, limit: int = 50) -> list[dict[str, Any]]:
        """Devuelve operaciones recientes de un cliente concreto."""
        with self._lock:
            ids = [
                oid
                for oid in self._order
                if self._records[oid].client_name == client_name
            ]
        result: list[dict[str, Any]] = []
        for operation_id in reversed(ids[-limit:]):
            record = self.get_operation(operation_id)
            if record is not None:
                result.append(record)
        return result

    def clear(self) -> None:
        """Vacía el registro (útil en tests o reinicio del servidor)."""
        with self._lock:
            self._records.clear()
            self._order.clear()

    def count(self) -> int:
        with self._lock:
            return len(self._records)

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------

    def _evict_locked(self) -> None:
        while len(self._order) > self._max_records:
            old_id = self._order.pop(0)
            self._records.pop(old_id, None)

    @staticmethod
    def _sanitize_args(args: dict[str, Any]) -> dict[str, Any]:
        """Devuelve una versión resumida y segura de los argumentos.

        Se eliminan claves que puedan contener secretos o rutas sensibles.
        Los valores se truncan para evitar registros desmesurados.
        """
        sensitive = {"token", "api_key", "apikey", "secret", "password", "passwd"}
        safe: dict[str, Any] = {}
        for key, value in args.items():
            if str(key).casefold() in sensitive:
                safe[key] = "***REDACTED***"
                continue
            if isinstance(value, str):
                safe[key] = value[:200]
            elif isinstance(value, (int, float, bool)) or value is None:
                safe[key] = value
            elif isinstance(value, (list, tuple)):
                safe[key] = f"<{len(value)} items>"
            elif isinstance(value, dict):
                safe[key] = f"<{len(value)} keys>"
            else:
                safe[key] = type(value).__name__
        return safe

    @staticmethod
    def _summarize_payload(payload: Any) -> dict[str, Any] | None:
        if payload is None:
            return None
        if isinstance(payload, dict):
            return {k: v for k, v in payload.items() if not str(k).casefold() in {"token", "secret", "password", "apikey", "api_key"}}
        if isinstance(payload, (list, tuple)):
            return {"type": "list", "count": len(payload)}
        if isinstance(payload, (int, float, bool, str)):
            return {"value": str(payload)[:200]}
        return {"type": type(payload).__name__}


__all__ = ["McpOperationRecord", "OperationTracker"]


# ------------------------------------------------------------------
# Integración DSL RME-DSL-1.0 para mcp_operations.py
# Registra operaciones de ejecución DSL en el rastreador de operaciones MCP
# ------------------------------------------------------------------

import sys as _sys
import os as _os
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))

from rme_alpha.dsl_executor import DSLExecutor, execute_dsl


def record_dsl_operation(tracker: 'OperationTracker',
                         dsl_obj: dict,
                         report: dict,
                         client_name: str | None = None) -> str:
    """Registra una operación de ejecución DSL en el OperationTracker.

    Crea un registro de operación MCP con los detalles de la ejecución DSL:
    bioma, capas ejecutadas, errores y operaciones realizadas.
    Devuelve el ID de la operación registrada.
    """
    op_id = tracker.start_operation(
        tool='rme_dsl_execute',
        client_name=client_name,
        affected_files=[],
    )

    meta = dsl_obj.get('meta', {})
    layers = dsl_obj.get('layers', {})

    summary = {
        'dsl_version': dsl_obj.get('dsl'),
        'biome': meta.get('biome'),
        'executed_layers': report.get('executed_layers', []),
        'success': report.get('success', False),
        'errors': report.get('errors', []),
        'operations_count': len(report.get('operations', [])),
    }

    # Sanitizar para no incluir secretos
    safe_summary = tracker._sanitize_args(summary) if hasattr(tracker, '_sanitize_args') else summary

    tracker.finish_operation(
        operation_id=op_id,
        status='ok' if report.get('success') else 'error',
        errors=report.get('errors', []),
        result_payload=safe_summary,
    )

    return op_id


def dsl_execute_and_track(dsl_obj: dict,
                          tracker: 'OperationTracker',
                          catalog=None,
                          mcp_operations: dict | None = None,
                          client_name: str | None = None) -> dict:
    """Ejecuta un documento DSL y registra la operación en el tracker.

    Combina execute_dsl con record_dsl_operation para trazabilidad completa.
    """
    from rme_alpha.dsl_executor import execute_dsl as _execute_dsl

    report = _execute_dsl(dsl_obj, catalog=catalog,
                          mcp_client=None)  # MCPClient sin operaciones reales para registro

    op_id = record_dsl_operation(tracker, dsl_obj, report, client_name=client_name)
    report['operation_id'] = op_id
    return report

