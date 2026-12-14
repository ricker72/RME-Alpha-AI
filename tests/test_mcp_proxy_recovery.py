"""Proxy crash-recovery test; the UI/Core bridge remains the owner of state."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, Qt

import mcp_server
from workspace_ipc import LocalIpcBridge


class _RecoveryProbeServer:
    def __init__(self, _services):
        self.source_path = "controlled.otbm"
        self.revision = 12

    def dispatch(self, method: str, _params: dict, client_name: str | None = None):
        if method == "initialize":
            return {"serverInfo": {"name": "rme-alpha-ai"}}
        if method == "rme_get_status":
            return {"world": {"source_path": self.source_path, "revision": self.revision}}
        if method == "tools/call":
            return {"structuredContent": self.dispatch("rme_get_status", {})}
        raise KeyError(method)


def _write_frame(stream, message):
    payload = json.dumps(message, separators=(",", ":")).encode()
    stream.write(f"Content-Length: {len(payload)}\r\n\r\n".encode() + payload)
    stream.flush()


def _read_frame(stream):
    headers = {}
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.decode("ascii").strip()
        if not line:
            break
        key, _, value = line.partition(":")
        headers[key.lower()] = value.strip()
    return json.loads(stream.read(int(headers["content-length"])).decode())


def _start_proxy(token: str, port: int):
    environment = os.environ.copy()
    environment.update({"RME_IPC_TOKEN": token, "RME_IPC_PORT": str(port)})
    return subprocess.Popen(
        [sys.executable, str(Path(__file__).parents[1] / "mcp_server.py"), "--stdio"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=environment,
    )


def _roundtrip(proc):
    assert proc.stdin is not None and proc.stdout is not None
    _write_frame(proc.stdin, {"jsonrpc": "2.0", "id": "init", "method": "initialize", "params": {}})
    initialized = _read_frame(proc.stdout)
    _write_frame(proc.stdin, {"jsonrpc": "2.0", "id": "status", "method": "tools/call",
                              "params": {"name": "rme_get_status", "arguments": {}}})
    status = _read_frame(proc.stdout)
    return initialized, status


def test_proxy_crash_does_not_close_bridge_or_change_map(monkeypatch):
    monkeypatch.setattr(mcp_server, "RmeMcpServer", _RecoveryProbeServer)
    app = QCoreApplication.instance() or QCoreApplication([])
    bridge = LocalIpcBridge(object(), port=0)
    assert bridge.start()
    assert bridge._socket is not None
    bridge.port = int(bridge._socket.getsockname()[1])
    bridge._dispatcher.command_requested.disconnect()
    bridge._dispatcher.command_requested.connect(bridge._dispatcher._execute, Qt.DirectConnection)
    stop_pump = threading.Event()
    pump = threading.Thread(target=lambda: _pump(app, stop_pump), daemon=True)
    pump.start()
    try:
        before = {"source_path": "controlled.otbm", "revision": 12}
        first = _start_proxy(bridge.token, bridge.port)
        try:
            _initialized, status = _roundtrip(first)
            assert status["result"]["structuredContent"]["world"] == before
        finally:
            first.kill()  # simulate abrupt proxy crash
            first.wait(timeout=5)

        assert bridge._thread is not None and bridge._thread.is_alive()
        second = _start_proxy(bridge.token, bridge.port)
        try:
            initialized, status = _roundtrip(second)
            assert initialized["result"]["serverInfo"]["name"] == "rme-alpha-ai"
            assert status["result"]["structuredContent"]["world"] == before
        finally:
            second.terminate()
            second.wait(timeout=5)
    finally:
        stop_pump.set()
        bridge.stop()
        pump.join(timeout=2)


def test_frozen_proxy_dispatches_before_gui_entrypoint():
    from pathlib import Path

    hook = (Path(__file__).parents[1] / "runtime_hooks" / "qt_dll_path.py").read_text(encoding="utf-8")
    hud = (Path(__file__).parents[1] / "panels" / "mcp_control_dock.py").read_text(encoding="utf-8")
    spec = (Path(__file__).parents[1] / "rme_workspace.spec").read_text(encoding="utf-8")

    assert 'mcp_executable = Path(sys.executable).resolve().with_name("RME_Alpha_AI_MCP.exe")' in hud
    assert 'self._process.setArguments(["--stdio"])' in hud
    assert 'if getattr(sys, "frozen", False)' in hud
    assert 'command_program = str(Path(root) / "RME_Alpha_AI_MCP.exe")' in hud
    assert 'command_args = ["--stdio"]' in hud
    assert '"RME_Alpha_AI_MCP"' in spec
    assert 'console=True' in spec


def _pump(app, stop):
    while not stop.is_set():
        app.processEvents()
        time.sleep(0.001)
