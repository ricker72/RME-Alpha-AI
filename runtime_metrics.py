"""Low-overhead process metrics for the RME Alpha AI control HUD."""

from __future__ import annotations

import os
from typing import Any

try:
    import psutil
except ImportError:  # pragma: no cover - the packaged runtime supplies psutil
    psutil = None


def snapshot() -> dict[str, Any]:
    """Return a non-invasive snapshot; never raises into the editor/Core."""
    if psutil is None:
        return {"available": False, "reason": "psutil unavailable"}
    try:
        process = psutil.Process(os.getpid())
        children = process.children(recursive=True)
        tracked = [process, *children]
        total_rss = sum(item.memory_info().rss for item in tracked if item.is_running())
        total_cpu = sum(item.cpu_percent(interval=None) for item in tracked if item.is_running())
        ollama = []
        for item in psutil.process_iter(["name", "memory_info", "cpu_percent"]):
            if "ollama" in str(item.info.get("name") or "").lower():
                ollama.append(item)
        ollama_rss = sum(item.info["memory_info"].rss for item in ollama if item.info.get("memory_info"))
        ollama_cpu = sum(float(item.info.get("cpu_percent") or 0.0) for item in ollama)
        return {
            "available": True,
            "process_rss_mb": round(total_rss / (1024 * 1024), 1),
            "process_cpu_percent": round(total_cpu, 1),
            "ollama_rss_mb": round(ollama_rss / (1024 * 1024), 1),
            "ollama_cpu_percent": round(ollama_cpu, 1),
            "tracked_processes": len(tracked),
            "limits": limits(),
        }
    except (OSError, psutil.Error):
        return {"available": False, "reason": "process metrics temporarily unavailable"}


def limits() -> dict[str, float]:
    """Read operator-configurable warning limits, without stopping anything."""
    def read(name: str, default: float) -> float:
        try:
            return max(1.0, min(100000.0, float(os.environ.get(name, default))))
        except ValueError:
            return default
    return {
        "ram_mb": read("RME_METRICS_RAM_WARNING_MB", 2048.0),
        "cpu_percent": read("RME_METRICS_CPU_WARNING_PERCENT", 85.0),
        "ollama_ram_mb": read("RME_METRICS_OLLAMA_RAM_WARNING_MB", 4096.0),
        "ollama_cpu_percent": read("RME_METRICS_OLLAMA_CPU_WARNING_PERCENT", 95.0),
    }


def warnings(metrics: dict[str, Any]) -> list[str]:
    if not metrics.get("available"):
        return []
    threshold = metrics.get("limits") or limits()
    checks = (
        ("RME RAM", metrics.get("process_rss_mb", 0), threshold["ram_mb"]),
        ("RME CPU", metrics.get("process_cpu_percent", 0), threshold["cpu_percent"]),
        ("Ollama RAM", metrics.get("ollama_rss_mb", 0), threshold["ollama_ram_mb"]),
        ("Ollama CPU", metrics.get("ollama_cpu_percent", 0), threshold["ollama_cpu_percent"]),
    )
    return [f"{name} {value:.1f} exceeds {limit:.1f}" for name, value, limit in checks if value >= limit]
