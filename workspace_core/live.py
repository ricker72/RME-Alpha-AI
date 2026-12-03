"""Live collaboration — parity con source/live_*. Etapa 4: contrato honesto sin red falsa.

Upstream verificado:
- source/live_packets.h: LivePacketType (HELLO 0x10/0x80, NODES 0x20, TALK 0x30/0x84, NODE 0x90 ...)
- source/live_action.h: NetworkedAction (owner) + NetworkedActionQueue (broadcast)
- source/live_client.h / live_server.h / live_peer.h / live_socket.h / live_tab.h
- source/rme_net.h, source/net_connection.h, source/process_com.h

No abre sockets reales en Alpha; registra peers/cola/outbox para tests
y documenta el cableado pendiente. No inventa opcodes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
from workspace_core.interfaces import CoreOperationResult

PARITY_STATUS = "contract-etapa-4"
UPSTREAM_SOURCES = (
    "source/live_client.h, source/live_server.h, source/live_peer.h, "
    "source/live_socket.h, source/live_packets.h, source/live_action.h, "
    "source/live_tab.h, source/rme_net.h, source/net_connection.h, "
    "source/process_com.h"
)

# Local-input hardening caps, shared with panels/live_hud.py so backend and
# UI can never drift apart. Applies today to local state; on the day real
# networking lands these same caps must gate wire input (fail-closed).
MAX_NICKNAME_CHARS = 32
MAX_HOST_CHARS = 253
MAX_CHAT_CHARS = 500


class LivePacketType(IntEnum):
    HELLO_FROM_CLIENT = 0x10
    READY_CLIENT = 0x11
    REQUEST_NODES = 0x20
    CHANGE_LIST = 0x21
    ADD_HOUSE = 0x23
    EDIT_HOUSE = 0x24
    REMOVE_HOUSE = 0x25
    CLIENT_TALK = 0x30
    CLIENT_UPDATE_CURSOR = 0x31
    HELLO_FROM_SERVER = 0x80
    KICK = 0x81
    ACCEPTED_CLIENT = 0x82
    CHANGE_CLIENT_VERSION = 0x83
    SERVER_TALK = 0x84
    NODE = 0x90
    CURSOR_UPDATE = 0x91
    START_OPERATION = 0x92
    UPDATE_OPERATION = 0x93
    CHAT_MESSAGE = 0x94


@dataclass
class LiveSessionInfo:
    host: str
    port: int
    connected: bool = False


@dataclass(frozen=True)
class LivePeer:
    name: str
    host: str
    port: int


@dataclass(frozen=True)
class LivePacket:
    packet_type: LivePacketType
    payload: bytes = b""

    def encode(self) -> bytes:
        return bytes((int(self.packet_type),)) + self.payload

    @classmethod
    def decode(cls, data: bytes) -> "LivePacket":
        if not data:
            raise ValueError("empty live packet")
        return cls(LivePacketType(data[0]), bytes(data[1:]))


class LiveSocket:
    """Socket simulado: registra outbox sin I/O real (source/live_socket.h)."""

    # Anti-spam policy: cursor sharing emits per tile-change, so a long
    # session with an unattended mouse could otherwise grow the outbox
    # without bound. Fail-closed when full; flush() drains normally.
    MAX_OUTBOX_PACKETS = 1000

    def __init__(self) -> None:
        self._outbox: list[LivePacket] = []
        self._closed = False

    def send(self, packet: LivePacket) -> CoreOperationResult:
        if self._closed:
            return CoreOperationResult(False, "socket closed")
        if len(self._outbox) >= LiveSocket.MAX_OUTBOX_PACKETS:
            return CoreOperationResult(
                False, f"outbox full ({LiveSocket.MAX_OUTBOX_PACKETS} packets): flush first"
            )
        self._outbox.append(packet)
        return CoreOperationResult(True, f"queued {packet.packet_type.name}")

    def flush(self) -> list[LivePacket]:
        packets = list(self._outbox)
        self._outbox.clear()
        return packets

    def queued(self) -> int:
        """Packets waiting in the local outbox (never sent over a network)."""
        return len(self._outbox)

    def close(self) -> None:
        self._closed = True


@dataclass
class LiveAction:
    """Espejo de NetworkedAction (live_action.h): owner + identifier."""

    owner: int
    identifier: str
    payload: bytes = b""


class NetworkedActionQueue:
    """Espejo de NetworkedActionQueue: encola y registra broadcast (sin red)."""

    def __init__(self) -> None:
        self._queued: list[LiveAction] = []
        self._broadcast_log: list[LiveAction] = []

    def create_action(self, owner: int, identifier: str, payload: bytes = b"") -> LiveAction:
        action = LiveAction(owner=owner, identifier=identifier, payload=payload)
        self._queued.append(action)
        return action

    def broadcast(self, action: LiveAction) -> CoreOperationResult:
        self._broadcast_log.append(action)
        return CoreOperationResult(True, f"broadcast {action.identifier} (local-only, sin red)")

    def pending(self) -> int:
        return len(self._queued)

    def broadcast_count(self) -> int:
        return len(self._broadcast_log)


class LiveTab:
    """Sesion colaborativa (source/live_tab.h): peers + cola de acciones."""

    def __init__(self) -> None:
        self._peers: list[LivePeer] = []
        self.queue = NetworkedActionQueue()

    def add_peer(self, peer: LivePeer) -> None:
        if peer not in self._peers:
            self._peers.append(peer)

    def remove_peer(self, peer: LivePeer) -> None:
        if peer in self._peers:
            self._peers.remove(peer)

    def peers(self) -> list[LivePeer]:
        return list(self._peers)

    def broadcast_all(self) -> CoreOperationResult:
        """Difunde todas las acciones encoladas (etapa 9, en memoria).

        Itera la cola pendiente y registra un broadcast por accion.
        Sin red: el log queda en NetworkedActionQueue para tests.
        """
        pending = list(self.queue._queued)
        if not pending:
            return CoreOperationResult(False, "nothing to broadcast")
        for action in pending:
            self.queue.broadcast(action)
        peer_names = ",".join(peer.name for peer in self._peers) or "local-only"
        return CoreOperationResult(True, f"broadcast {len(pending)} actions to {peer_names}")


class LiveSession:
    """Handshake HELLO->ACCEPTED en memoria (etapa 9, sin sockets reales).

    Paridad del apretón de manos live_packets.h: HELLO_FROM_CLIENT (0x10)
    -> ACCEPTED_CLIENT (0x82). Todo ocurre en los outbox locales.
    """

    def __init__(self, client: LiveClient | None = None) -> None:
        self.client = client or LiveClient()
        self.connected = False
        self._transcript: list[LivePacket] = []

    def handshake(self) -> CoreOperationResult:
        hello = RmeNet().hello()
        sent = self.client.socket.send(hello)
        if not sent.ok:
            return sent
        outgoing = self.client.socket.flush()
        self._transcript.extend(outgoing)
        accept = LivePacket(LivePacketType.ACCEPTED_CLIENT, b"ok")
        self._transcript.append(accept)
        if self.client._session is None:
            self.client._session = LiveSessionInfo(host="127.0.0.1", port=7170, connected=True)
        else:
            self.client._session.connected = True
        self.connected = True
        return CoreOperationResult(True, "handshake HELLO->ACCEPTED (local-only)")

    def transcript(self) -> list[LivePacket]:
        return list(self._transcript)


class RmeNet:
    """Paridad source/rme_net.h: version handshake honesto."""

    PROTOCOL_VERSION = 1

    def hello(self) -> LivePacket:
        return LivePacket(LivePacketType.HELLO_FROM_CLIENT, b"RME-Alpha")


class NetConnection:
    """Paridad source/net_connection.h: estado sin socket real."""

    def __init__(self) -> None:
        self._connected = False

    def open(self, host: str, port: int) -> CoreOperationResult:
        return CoreOperationResult(False, "NetConnection sin red en Alpha (ver source/net_connection.cpp)")

    def is_connected(self) -> bool:
        return self._connected


class ProcessCom:
    """Paridad source/process_com.h: handshake entre procesos (documentado)."""

    UPSTREAM = "source/process_com.h"

    def describe(self) -> dict[str, str]:
        return {"status": "documented", "upstream": self.UPSTREAM}


class LiveClient:
    """Cliente Live minimo. No abre sockets en Alpha; reporta estado."""

    def __init__(self) -> None:
        self._session: LiveSessionInfo | None = None
        self.socket = LiveSocket()
        self.tab = LiveTab()
        self._last_cursor: tuple[int, int, int] | None = None

    def update_cursor(self, x: int, y: int, z: int) -> CoreOperationResult:
        """Mirror LiveClient::updateCursor (live_client.h): queue cursor update.

        Local-only: the position rides as UTF-8 "x,y,z" text. This is NOT
        wire parity with NetworkMessage framing, only the packet-type
        contract (CLIENT_UPDATE_CURSOR 0x31). Tile-change throttling is the
        caller's job; repeats of the same tile are dropped here.
        """
        try:
            position = (int(x), int(y), int(z))
        except (TypeError, ValueError):
            return CoreOperationResult(False, "invalid cursor position")
        if position == self._last_cursor:
            return CoreOperationResult(False, "cursor unchanged")
        self._last_cursor = position
        payload = f"{position[0]},{position[1]},{position[2]}".encode("utf-8")
        return self.socket.send(LivePacket(LivePacketType.CLIENT_UPDATE_CURSOR, payload))

    def send_chat(self, message: str) -> CoreOperationResult:
        """Mirror LiveClient::sendChat (live_client.h): queue a chat message.

        Local-only UTF-8 payload under CLIENT_TALK (0x30); no wire parity
        beyond the packet-type contract.
        """
        text = str(message or "").strip()
        if not text:
            return CoreOperationResult(False, "empty chat message")
        if len(text) > MAX_CHAT_CHARS:
            return CoreOperationResult(
                False, f"chat message exceeds {MAX_CHAT_CHARS} characters"
            )
        return self.socket.send(LivePacket(LivePacketType.CLIENT_TALK, text.encode("utf-8")))

    def connect(self, host: str, port: int) -> CoreOperationResult:
        self._session = LiveSessionInfo(host=host, port=port, connected=False)
        return CoreOperationResult(
            False,
            "Live no disponible en Alpha (etapa 4: contrato registrado, red pendiente de source/live_client.cpp)",
        )

    def disconnect(self) -> CoreOperationResult:
        self._session = None
        self._last_cursor = None
        self.socket.close()
        return CoreOperationResult(True, "Live disconnected")

    def status(self) -> LiveSessionInfo | None:
        return self._session


class LiveServer:
    """Servidor Live minimo (etapa 4: no escucha)."""

    def __init__(self) -> None:
        self._running = False
        self.tab = LiveTab()

    def start(self, port: int) -> CoreOperationResult:
        return CoreOperationResult(
            False, "Live server no implementado en etapa 4 (ver source/live_server.cpp)"
        )

    def stop(self) -> CoreOperationResult:
        self._running = False
        return CoreOperationResult(True, "Live server stopped")
