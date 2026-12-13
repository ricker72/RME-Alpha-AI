"""Pruebas del Live System: debouncing de LiveDeltaBus y servidor WebSocket temporal."""

from __future__ import annotations

import base64
import json
import os
import socket
import sys
import threading
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from workspace_core.live_delta_bus import (  # noqa: E402
    LiveDeltaBus,
    TILE_BATCH_UPDATED,
    CURSOR_MOVED,
    DEBOUNCE_MS,
)
from workspace_core.live_web_server import run_server  # noqa: E402

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def _free_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class _WsClient:
    """Cliente WebSocket mínimo (handshake + lectura de un frame de texto)."""

    def __init__(self, port: int, token: str = "") -> None:
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET /ws?token={token} HTTP/1.1\r\n"
            f"Host: 127.0.0.1:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode("ascii"))
        resp = self.sock.recv(4096).decode("latin-1")
        assert resp.split("\r\n")[0].split()[1] == "101", resp
        self.sock.settimeout(5.0)
        self._buf = b""

    def recv_frame(self, timeout: float = 5.0):
        self.sock.settimeout(timeout)
        header = self._read(2)
        if not header or len(header) < 2:
            return None
        b0, b1 = header
        opcode = b0 & 0x0F
        masked = b1 & 0x80
        length = b1 & 0x7F
        if length == 126:
            length = int.from_bytes(self._read(2), "big")
        elif length == 127:
            length = int.from_bytes(self._read(8), "big")
        mask = self._read(4) if masked else b"\x00\x00\x00\x00"
        payload = self._read(length) if length else b""
        if masked:
            payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
        return opcode, payload

    def _read(self, n: int) -> bytes:
        data = b""
        while len(data) < n:
            chunk = self.sock.recv(n - len(data))
            if not chunk:
                break
            data += chunk
        return data

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


# ------------------------------------------------------------------ Debounce

def _wait_for_packets(packets: list[dict], count: int = 1, timeout: float = 3.0) -> None:
    """Wait until the debounce timer delivers at least ``count`` packets.

    A fixed sleep races the timer under coverage/loaded CI runners, which made
    this suite flaky.  Poll with a generous bound instead.
    """
    deadline = time.time() + timeout
    while len(packets) < count and time.time() < deadline:
        time.sleep(0.01)


def test_live_delta_bus_debounce_consolidates_tiles():
    bus = LiveDeltaBus(debounce_ms=300)
    packets: list[dict] = []
    bus.subscribe(lambda p: packets.append(p))
    try:
        for i in range(5):
            bus.record_tile_change(i, 0, 0, [i], actor="ai")
        # Ningún paquete antes de que venza el debounce.
        assert packets == []
        _wait_for_packets(packets)
        assert len(packets) == 1
        pkt = packets[0]
        assert pkt["type"] == TILE_BATCH_UPDATED
        assert len(pkt["tiles"]) == 5
        assert all(t["actors"] == ["ai"] for t in pkt["tiles"])
    finally:
        bus.close()


def test_live_delta_bus_flush_emits_immediately():
    bus = LiveDeltaBus(debounce_ms=200)
    packets: list[dict] = []
    bus.subscribe(lambda p: packets.append(p))
    try:
        bus.record_cursor(3, 4, 5, actor="human")
        emitted = bus.flush()
        assert len(emitted) == 1
        assert emitted[0]["type"] == CURSOR_MOVED
        assert emitted[0]["cursors"]["human"] == {"x": 3, "y": 4, "z": 5}
        # El suscriptor también recibe el paquete emitido por flush.
        assert len(packets) == 1
        assert packets[0]["type"] == CURSOR_MOVED
    finally:
        bus.close()


def test_live_delta_bus_mixed_actors_in_batch():
    bus = LiveDeltaBus(debounce_ms=300)
    packets: list[dict] = []
    bus.subscribe(lambda p: packets.append(p))
    try:
        bus.record_tile_change(1, 1, 0, [7], actor="ai")
        bus.record_tile_change(1, 1, 0, [8], actor="human")
        _wait_for_packets(packets)
        assert len(packets) == 1
        t = packets[0]["tiles"][0]
        assert set(t["actors"]) == {"ai", "human"}
        assert t["item_ids"] == [8]  # victoria del último valor
    finally:
        bus.close()


# ------------------------------------------------------ Servidor WebSocket

def _wait_for_ws_text(client: _WsClient, deadline: float) -> dict | None:
    while time.time() < deadline:
        try:
            frame = client.recv_frame(timeout=0.5)
        except socket.timeout:
            continue
        if frame is None:
            return None
        opcode, payload = frame
        if opcode == 1:
            return json.loads(payload.decode("utf-8"))
    return None


def test_live_web_server_broadcasts_tile_batch_over_websocket():
    bus = LiveDeltaBus()
    port = _free_port()
    server = run_server(bus, host="127.0.0.1", port=port, token="")
    try:
        client = _WsClient(port, token="")
        try:
            bus.record_tile_change(10, 20, 7, [1, 2, 3], actor="human")
            bus.flush()
            pkt = _wait_for_ws_text(client, time.time() + 5.0)
            assert pkt is not None, "no se recibió frame de texto WebSocket"
            assert pkt["type"] == TILE_BATCH_UPDATED
            tile = pkt["tiles"][0]
            assert tile["x"] == 10 and tile["y"] == 20 and tile["z"] == 7
            assert tile["item_ids"] == [1, 2, 3]
            assert tile["actors"] == ["human"]
        finally:
            client.close()
    finally:
        server.stop()
