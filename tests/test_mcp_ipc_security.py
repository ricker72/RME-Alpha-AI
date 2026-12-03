from __future__ import annotations

import json
import socket
import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication, Qt

import mcp_server
from workspace_ipc import LocalIpcBridge


class _ProbeServer:
    """Transport probe only; never represents the certified map Core."""

    def __init__(self, _services):
        self.calls: list[str] = []
        self.lock = threading.Lock()

    def dispatch(self, method: str, _params: dict, client_name: str | None = None):
        with self.lock:
            self.calls.append(method)
        if method == "ping":
            return {}
        if method == "probe/serial":
            time.sleep(0.01)
            return {"ok": True}
        raise KeyError(method)


@pytest.fixture()
def bridge(monkeypatch):
    monkeypatch.setattr(mcp_server, "RmeMcpServer", _ProbeServer)
    app = QCoreApplication.instance() or QCoreApplication([])
    value = LocalIpcBridge(object(), port=0)
    # Use an ephemeral OS-selected port without changing production defaults.
    value.port = 0
    assert value.start()
    assert value._socket is not None
    value.port = int(value._socket.getsockname()[1])
    # Transport-only tests use a probe dispatcher. The production dispatcher
    # remains queued to the Qt owner thread; full affinity coverage belongs to
    # the RME GUI integration suite.
    value._dispatcher.command_requested.disconnect()
    value._dispatcher.command_requested.connect(value._dispatcher._execute, Qt.DirectConnection)
    pump_stop = threading.Event()

    def pump():
        while not pump_stop.is_set():
            app.processEvents()
            time.sleep(0.001)

    pump_thread = threading.Thread(target=pump, daemon=True)
    pump_thread.start()
    yield value
    pump_stop.set()
    value.stop()
    pump_thread.join(timeout=1)


def _connect(bridge):
    return socket.create_connection((bridge.host, bridge.port), timeout=2)


def _send(sock, payload):
    sock.sendall((json.dumps(payload) + "\n").encode("utf-8"))


def _read(sock):
    data = b""
    while not data.endswith(b"\n"):
        chunk = sock.recv(4096)
        if not chunk:
            return None
        data += chunk
    return json.loads(data.decode("utf-8"))


def test_unauthenticated_client_is_rejected(bridge):
    with _connect(bridge) as sock:
        _send(sock, {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {}})
        assert _read(sock) is None


def test_wrong_token_is_rejected(bridge):
    with _connect(bridge) as sock:
        _send(sock, {"jsonrpc": "2.0", "id": "auth", "method": "rme/auth", "params": {"token": "wrong"}})
        assert _read(sock) is None


def test_authenticated_clients_can_query_without_cross_session_state(bridge):
    clients = [_connect(bridge) for _ in range(3)]
    try:
        for index, sock in enumerate(clients):
            _send(sock, {"jsonrpc": "2.0", "id": f"auth-{index}", "method": "rme/auth", "params": {"token": bridge.token}})
        responses = [_read(sock) for sock in clients]
        assert all(response["result"]["authenticated"] for response in responses)

        for index, sock in enumerate(clients):
            _send(sock, {"jsonrpc": "2.0", "id": index, "method": "ping", "params": {}})
        assert all(_read(sock)["result"] == {} for sock in clients)
        assert bridge._server.calls.count("ping") == 3
    finally:
        for sock in clients:
            sock.close()


def test_authenticated_operations_are_bounded_and_serialized(bridge):
    clients = [_connect(bridge) for _ in range(4)]
    try:
        for index, sock in enumerate(clients):
            _send(sock, {"jsonrpc": "2.0", "id": f"auth-{index}", "method": "rme/auth", "params": {"token": bridge.token}})
        for sock in clients:
            assert _read(sock)["result"]["authenticated"] is True

        for index, sock in enumerate(clients):
            _send(sock, {"jsonrpc": "2.0", "id": index, "method": "probe/serial", "params": {}})
        assert all(_read(sock)["result"]["ok"] for sock in clients)
        assert bridge._server.calls.count("probe/serial") == 4
    finally:
        for sock in clients:
            sock.close()
