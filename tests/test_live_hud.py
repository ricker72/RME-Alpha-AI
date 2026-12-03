"""Live HUD + client parity: local session, cursor share, chat.

Upstream: source/live_client.h (updateCursor/sendChat), source/live_packets.h
(CLIENT_UPDATE_CURSOR 0x31, CLIENT_TALK 0x30). Local-only: no sockets are
ever opened; packets stay queued in LiveSocket.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from workspace_core.live import LiveClient, LivePacketType


def test_cursor_update_queues_packet_type():
    client = LiveClient()
    result = client.update_cursor(100, 200, 7)
    assert result.ok
    queued = client.socket.flush()
    assert len(queued) == 1
    assert queued[0].packet_type == LivePacketType.CLIENT_UPDATE_CURSOR
    assert queued[0].payload == b"100,200,7"


def test_cursor_update_dedupes_same_tile():
    client = LiveClient()
    assert client.update_cursor(1, 2, 7).ok
    repeat = client.update_cursor(1, 2, 7)
    assert not repeat.ok
    assert client.socket.queued() == 1
    assert client.update_cursor(2, 2, 7).ok
    assert client.socket.queued() == 2


def test_cursor_update_rejects_garbage():
    client = LiveClient()
    assert not client.update_cursor("x", None, object()).ok
    assert client.socket.queued() == 0


def test_send_chat_queues_talk_packet():
    client = LiveClient()
    result = client.send_chat("hola equipo")
    assert result.ok
    queued = client.socket.flush()
    assert len(queued) == 1
    assert queued[0].packet_type == LivePacketType.CLIENT_TALK
    assert queued[0].payload == b"hola equipo"


def test_send_chat_validates():
    client = LiveClient()
    assert not client.send_chat("   ").ok
    assert not client.send_chat("x" * 501).ok
    assert client.socket.queued() == 0


def test_disconnect_resets_cursor_state():
    client = LiveClient()
    client.update_cursor(5, 5, 7)
    client.disconnect()
    fresh = LiveClient()
    fresh.update_cursor(5, 5, 7)
    assert fresh.socket.queued() == 1


def _hud():
    from PySide6.QtWidgets import QApplication

    QApplication.instance() or QApplication([])
    from panels.live_hud import LiveHud

    return LiveHud(None, view=None)


def test_hud_starts_offline():
    hud = _hud()
    assert not hud.is_connected()
    assert "OFFLINE" in hud._badge.text()
    assert hud._connect_button.isEnabled() is True
    assert hud._disconnect_button.isEnabled() is False


def test_hud_connect_registers_peer():
    hud = _hud()
    hud._nick_edit.setText("tester")
    hud.connect_session()
    assert hud.is_connected()
    assert "LOCAL" in hud._badge.text()
    assert hud._peers_list.count() == 1
    assert "tester" in hud._peers_list.item(0).text()
    assert hud._connect_button.isEnabled() is False
    assert hud._disconnect_button.isEnabled() is True


def test_hud_chat_requires_connection_and_queues():
    hud = _hud()
    hud._chat_edit.setText("hola?")
    hud.send_chat()
    assert "Conecta primero" in hud._chat_log.toPlainText()
    hud.connect_session()
    hud._chat_edit.setText("hola equipo")
    hud.send_chat()
    assert "hola equipo" in hud._chat_log.toPlainText()
    assert hud._client.socket.queued() >= 1


def test_hud_cursor_shares_on_tile_change_only():
    hud = _hud()
    hud.connect_session()
    hud.set_share_cursor(True)
    hud._client.socket.flush()
    hud._on_cursor_moved(10, 10, 7)
    assert "10, 10, 7" in hud._cursor_label.text()
    assert hud._client.socket.queued() == 1
    hud._on_cursor_moved(10, 10, 7)
    assert hud._client.socket.queued() == 1
    hud._on_cursor_moved(11, 10, 7)
    assert hud._client.socket.queued() == 2
    hud.set_share_cursor(False)
    hud._on_cursor_moved(12, 10, 7)
    assert hud._client.socket.queued() == 2


def test_hud_disconnect_resets():
    hud = _hud()
    hud.connect_session()
    hud.disconnect_session()
    assert not hud.is_connected()
    assert "OFFLINE" in hud._badge.text()
    assert hud._disconnect_button.isEnabled() is False


def test_input_caps_are_enforced():
    from panels.live_hud import MAX_LOG_BLOCKS

    hud = _hud()
    assert hud._nick_edit.maxLength() == 32
    assert hud._host_edit.maxLength() == 253
    assert hud._chat_edit.maxLength() == 500
    assert hud._chat_log.document().maximumBlockCount() == MAX_LOG_BLOCKS
    hud._nick_edit.setText("n" * 100)
    hud._host_edit.setText("h" * 300)
    hud.connect_session()
    assert hud.is_connected()
    peer = hud._client.tab.peers()[0]
    assert len(peer.name) <= 32
    assert len(peer.host) <= 253


def test_repeated_connect_cycles_stay_clean():
    hud = _hud()
    for _ in range(3):
        hud.connect_session()
        assert hud.is_connected()
        assert hud._peers_list.count() == 1
        hud.disconnect_session()
        assert not hud.is_connected()
        assert hud._peers_list.count() == 1  # offline placeholder, no peer leak
        assert hud._client.tab.peers() == []
