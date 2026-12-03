"""Paridad Live etapa 9 — handshake en memoria + broadcast_all."""
from __future__ import annotations

from workspace_core.live import (
    LiveClient, LivePacketType, LivePeer, LiveSession, LiveTab,
)


def test_handshake_hello_accepted_en_memoria():
    session = LiveSession()
    result = session.handshake()
    assert result.ok is True
    assert session.connected is True
    types = [packet.packet_type for packet in session.transcript()]
    assert LivePacketType.HELLO_FROM_CLIENT in types
    assert LivePacketType.ACCEPTED_CLIENT in types
    assert session.client.status() is not None
    assert session.client.status().connected is True


def test_broadcast_all_difunde_cola_a_peers():
    tab = LiveTab()
    tab.add_peer(LivePeer(name="mapper-a", host="127.0.0.1", port=7170))
    tab.add_peer(LivePeer(name="mapper-b", host="127.0.0.1", port=7171))
    tab.queue.create_action(owner=1, identifier="paint", payload=b"\x01")
    tab.queue.create_action(owner=2, identifier="erase", payload=b"\x02")
    result = tab.broadcast_all()
    assert result.ok is True
    assert tab.queue.broadcast_count() == 2
    assert "mapper-a" in result.message


def test_broadcast_all_sin_pendientes_falla_honesto():
    tab = LiveTab()
    result = tab.broadcast_all()
    assert result.ok is False
