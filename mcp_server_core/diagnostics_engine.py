"""mcp_server_core/diagnostics_engine.py

Diagnostics Engine: agrega y expone diagnósticos del servidor y del proyecto
(métricas de proceso, estado del Core, advertencias, eventos de auditoría,
bloqueos activos).
"""

from __future__ import annotations

import threading
import time
from typing import Any, Optional

from mcp_server_core.interfaces import (
    ICoreProjectAdapter,
    CommandResult,
)


class DiagnosticsEngine:
    """Motor de diagnósticos del servidor MCP y del proyecto."""

    def __init__(self, adapter: ICoreProjectAdapter) -> None:
        self.adapter = adapter
        self._lock = threading.RLock()
        self._started_at = time.time()
        self._custom_metrics: dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Estado
    # ------------------------------------------------------------------

    def get_status(self) -> dict[str, Any]:
        """Estado combinado del servidor y el proyecto."""
        adapter_status = self.adapter.get_status()
        with self._lock:
            uptime = round(time.time() - self._started_at, 1)
            metrics = dict(self._custom_metrics)
        return {
            "product": "rme-alpha-ai",
            "server_version": "0.2.0",
            "uptime_seconds": uptime,
            "core_ready": bool(adapter_status.core_ready),
            "map_loaded": bool(adapter_status.map_loaded),
            "tools_count": 0,  # se actualiza desde el ensamblador
            "resources_count": 0,
            "prompts_count": 0,
            "proposal_owner": getattr(adapter_status, "blocker", None),
            "project": {
                "world_metadata": adapter_status.world_metadata,
                "ai_state": adapter_status.ai_state,
                "validation_state": adapter_status.validation_state,
                "blocker": adapter_status.blocker,
            },
            "metrics": metrics,
        }

    def get_metrics(self) -> dict[str, Any]:
        """Métricas de proceso del servidor (ligero, sin dependencias pesadas)."""
        import os

        try:
            import psutil

            process = psutil.Process(os.getpid())
            children = process.children(recursive=True)
            tracked = [process, *children]
            total_rss = sum(
                item.memory_info().rss for item in tracked if item.is_running()
            )
            total_cpu = sum(
                item.cpu_percent(interval=None) for item in tracked if item.is_running()
            )
            return {
                "available": True,
                "process_rss_mb": round(total_rss / (1024 * 1024), 1),
                "process_cpu_percent": round(total_cpu, 1),
                "tracked_processes": len(tracked),
            }
        except ImportError:
            return {"available": False, "reason": "psutil unavailable"}
        except Exception:  # noqa: BLE001
            return {"available": False, "reason": "metrics temporarily unavailable"}

    # ------------------------------------------------------------------
    # Diagnósticos del proyecto
    # ------------------------------------------------------------------

    def get_diagnostics(self) -> CommandResult:
        """Devuelve diagnósticos crudos del engine del proyecto."""
        try:
            diagnostics = self.adapter.get_diagnostics()
            return CommandResult(
                ok=True,
                message="Diagnostics read.",
                payload={"diagnostics": list(diagnostics)},
            )
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Diagnostics unavailable: {exc}", blocker="RME-MCP-DIAGNOSTICS-ERROR")

    def get_full_report(self) -> CommandResult:
        """Reporte completo del workspace y Core."""
        try:
            report = self.adapter.get_full_report()
            return CommandResult(ok=True, message="Full report read.", payload=report)
        except Exception as exc:  # noqa: BLE001
            return CommandResult(ok=False, message=f"Full report unavailable: {exc}", blocker="RME-MCP-REPORT-ERROR")

    # ------------------------------------------------------------------
    # Métricas personalizadas (para integración con el ensamblador)
    # ------------------------------------------------------------------

    def set_metric(self, key: str, value: Any) -> None:
        with self._lock:
            self._custom_metrics[key] = value

    def increment_counter(self, key: str, delta: float = 1.0) -> None:
        with self._lock:
            current = float(self._custom_metrics.get(key, 0.0))
            self._custom_metrics[key] = current + delta


__all__ = ["DiagnosticsEngine"]
