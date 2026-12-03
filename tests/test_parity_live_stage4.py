"""Paridad Live etapa 4 — packets reales + peer/socket/action/tab sin red falsa."""
from __future__ import annotations

from workspace_core.live import (
    LiveAction, LiveClient, LivePacket, LivePacketType, LivePeer, LiveServer,
    LiveSocket, LiveTab, NetConnection, NetworkedActionQueue, ProcessCom, RmeNet,
)


def test_live_packet_types_match_upstream_header():
    # Verbatim de source/live_packets.h
    assert LivePacketType.HELLO_FROM_CLIENT == 0x10
    assert LivePacketType.REQUEST_NODES == 0x20
    assert LivePacketType.CLIENT_TALK == 0x30
    assert LivePacketType.HELLO_FROM_SERVER == 0x80
    assert LivePacketType.NODE == 0x90
    assert LivePacketType.CHAT_MESSAGE == 0x94


def test_live_packet_encode_decode_roundtrip():
    packet = LivePacket(LivePacketType.CLIENT_TALK, b"hello")
    raw = packet.encode()
    assert raw[0] == 0x30
    decoded = LivePacket.decode(raw)
    assert decoded.packet_type == LivePacketType.CLIENT_TALK
    assert decoded.payload == b"hello"


def test_live_socket_queues_without_network():
    socket = LiveSocket()
    result = socket.send(LivePacket(LivePacketType.READY_CLIENT))
    assert result.ok is True
    flushed = socket.flush()
    assert len(flushed) == 1
    assert flushed[0].packet_type == LivePacketType.READY_CLIENT
    socket.close()
    assert socket.send(LivePacket(LivePacketType.READY_CLIENT)).ok is False


def test_networked_action_queue_broadcast_local_only():
    queue = NetworkedActionQueue()
    action = queue.create_action(owner=7, identifier="paint", payload=b"\x01")
    assert isinstance(action, LiveAction)
    assert queue.pending() == 1
    result = queue.broadcast(action)
    assert result.ok is True
    assert queue.broadcast_count() == 1


def test_live_tab_peers_and_client_contract():
    tab = LiveTab()
    peer = LivePeer(name="mapper", host="127.0.0.1", port=7170)
    tab.add_peer(peer)
    tab.add_peer(peer)
    assert len(tab.peers()) == 1
    tab.remove_peer(peer)
    assert tab.peers() == []
    client = LiveClient()
    assert client.connect("127.0.0.1", 7170).ok is False
    assert client.disconnect().ok is True
    server = LiveServer()
    assert server.stop().ok is True
    net = NetConnection()
    assert net.is_connected() is False
    assert RmeNet().hello().packet_type == LivePacketType.HELLO_FROM_CLIENT
    assert ProcessCom().describe()["upstream"] == "source/process_com.h"
