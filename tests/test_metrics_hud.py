"""Regression tests for non-invasive MCP resource warnings."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

import runtime_metrics
from panels.mcp_control_dock import McpControlDock


def test_hud_warns_without_touching_map_state(monkeypatch):
    app = QApplication.instance() or QApplication([])
    samples = {
        "available": True,
        "process_rss_mb": 2500.0,
        "process_cpu_percent": 91.0,
        "ollama_rss_mb": 5000.0,
        "ollama_cpu_percent": 97.0,
        "tracked_processes": 1,
        "limits": runtime_metrics.limits(),
    }
    map_state = {"source_path": "controlled.otbm", "revision": 12}
    before = dict(map_state)
    monkeypatch.setattr(runtime_metrics, "snapshot", lambda: dict(samples))

    dock = McpControlDock()
    dock._refresh_metrics()

    assert "⚠" in dock.metrics_label.text()
    assert "RME RAM" in dock.metrics_label.text()
    assert "RME CPU" in dock.metrics_label.text()
    assert len(dock._metrics_history) == 1
    assert dock.metrics_label.styleSheet().find("#e06c75") >= 0
    assert map_state == before
    assert dock.start_button.isEnabled() is True
    dock.deleteLater()
    app.processEvents()


def test_hud_history_is_bounded_and_no_warning_under_limits(monkeypatch):
    app = QApplication.instance() or QApplication([])
    samples = {
        "available": True,
        "process_rss_mb": 20.0,
        "process_cpu_percent": 1.0,
        "ollama_rss_mb": 90.0,
        "ollama_cpu_percent": 0.0,
        "tracked_processes": 1,
        "limits": runtime_metrics.limits(),
    }
    monkeypatch.setattr(runtime_metrics, "snapshot", lambda: dict(samples))
    dock = McpControlDock()
    for _ in range(65):
        dock._refresh_metrics()

    assert len(dock._metrics_history) == 60
    assert "⚠" not in dock.metrics_label.text()
    assert "History 12s" in dock.metrics_history_label.text()
    dock.deleteLater()
    app.processEvents()


def test_proxy_health_indicator_exposes_recovery_states():
    app = QApplication.instance() or QApplication([])
    dock = McpControlDock()
    assert dock.restart_button.isEnabled() is True
    for state in ("Running", "Crashed", "Restarting", "Recovered"):
        dock._set_proxy_health(state)
        assert state in dock.proxy_health_label.text()
    assert dock._proxy_health_state == "Recovered"
    dock.deleteLater()
    app.processEvents()
