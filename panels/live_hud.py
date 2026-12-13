"""Live HUD — floating session panel for RME Live collaboration.

Non-modal QDialog (Qt.Tool) styled like the other floating HUDs. It drives
the in-memory contract in workspace_core.live (packet types verbatim from
source/live_packets.h):

- Connect runs the local HELLO -> ACCEPTED handshake (LiveSession) and
  registers the local user as a tab peer. No socket is ever opened:
  the badge reads "LOCAL SESSION" and every packet stays queued locally.
- Share cursor queues CLIENT_UPDATE_CURSOR (0x31) on tile changes.
- Chat queues CLIENT_TALK (0x30) into the same local outbox.

Nothing here invents wire framing: payloads are UTF-8 text documented as
local-only in workspace_core.live.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from workspace_core.live import (
    MAX_CHAT_CHARS,
    MAX_HOST_CHARS,
    MAX_NICKNAME_CHARS,
    LiveClient,
    LivePeer,
    LiveSession,
    LiveSessionInfo,
)

_HUD_QSS = (
    "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
    "QLabel#lv_title { color:#edcc7a; font-size:16px; font-weight:700; }"
    "QLabel#lv_section { color:#edcc7a; font-size:12px; font-weight:700; }"
    "QLabel#lv_label { color:#c9c2b2; font-size:12px; }"
    "QLabel#lv_value { color:#edcc7a; font-size:12px; font-weight:600; }"
    "QLabel#lv_hint { color:#8a8474; font-size:11px; }"
    "QLabel#lv_badge_off { color:#8a8474; font-size:12px; font-weight:700; "
    "border:1px solid #5a564a; border-radius:6px; padding:3px 10px; }"
    "QLabel#lv_badge_on { color:#9fe6a0; font-size:12px; font-weight:700; "
    "border:1px solid #4c7a4e; border-radius:6px; padding:3px 10px; }"
    "QLineEdit, QSpinBox { background:#1a1916; color:#e8e2d4; border:1px solid #5a564a; "
    "border-radius:6px; padding:4px 6px; selection-background-color:#6b5a2e; }"
    "QTextEdit, QListWidget { background:#1a1916; color:#e8e2d4; border:1px solid #5a564a; "
    "border-radius:6px; }"
    "QCheckBox { color:#c9c2b2; }"
    "QPushButton#lv_primary { background:#6b5a2e; border:1px solid #d2ad58; color:#ffe9b0; "
    "padding:7px 18px; border-radius:6px; font-weight:700; }"
    "QPushButton#lv_primary:hover { background:#7d6a38; }"
    "QPushButton#lv_primary:disabled { background:#2a261e; color:#8a8474; border:1px solid #5a564a; }"
    "QPushButton#lv_secondary { background:#302a1d; border:1px solid #d2ad58; color:#edcc7a; "
    "padding:7px 18px; border-radius:6px; }"
    "QPushButton#lv_secondary:hover { background:#3d3524; }"
    "QPushButton#lv_secondary:disabled { background:#1a1916; color:#5a564a; border:1px solid #3a372e; }"
    "QPushButton#lv_send { background:#6b5a2e; border:1px solid #d2ad58; color:#ffe9b0; "
    "padding:5px 14px; border-radius:6px; font-weight:700; }"
    "QPushButton#lv_send:disabled { background:#2a261e; color:#8a8474; border:1px solid #5a564a; }"
)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 7170
# Chat-log memory bound for long sessions (oldest blocks drop automatically).
MAX_LOG_BLOCKS = 300


class LiveHud(QDialog):
    """Floating Live session panel (connect, peers, cursor share, chat)."""

    def __init__(self, parent: QWidget | None = None, view=None) -> None:
        super().__init__(parent)
        self._view = view
        self._client = LiveClient()
        self._session = LiveSession(self._client)
        self._share_cursor = False
        self._nickname = "mapper"
        self.setWindowTitle("Live")
        self.setWindowFlag(Qt.Tool, True)
        self.setStyleSheet(_HUD_QSS)
        self.setMinimumWidth(380)

        outer = QVBoxLayout(self)

        header = QHBoxLayout()
        title = QLabel("Live")
        title.setObjectName("lv_title")
        header.addWidget(title)
        header.addStretch(1)
        self._badge = QLabel("OFFLINE")
        self._badge.setObjectName("lv_badge_off")
        header.addWidget(self._badge)
        outer.addLayout(header)

        hint = QLabel(
            "Sesión local: sin red todavía (paridad de paquetes con\n"
            "source/live_packets.h; red pendiente de live_client.cpp)."
        )
        hint.setObjectName("lv_hint")
        hint.setWordWrap(True)
        outer.addWidget(hint)

        outer.addWidget(self._section("Conexión"))
        form = QVBoxLayout()
        self._nick_edit = self._row_edit(form, "Apodo", "mapper")
        self._host_edit = self._row_edit(form, "Host", DEFAULT_HOST)
        self._port_spin = QSpinBox()
        self._port_spin.setRange(1, 65535)
        self._port_spin.setValue(DEFAULT_PORT)
        port_row = QHBoxLayout()
        port_label = QLabel("Puerto")
        port_label.setObjectName("lv_label")
        port_label.setFixedWidth(70)
        port_row.addWidget(port_label)
        port_row.addWidget(self._port_spin, 1)
        form.addLayout(port_row)
        outer.addLayout(form)

        buttons = QHBoxLayout()
        self._connect_button = QPushButton("Conectar")
        self._connect_button.setObjectName("lv_primary")
        self._disconnect_button = QPushButton("Desconectar")
        self._disconnect_button.setObjectName("lv_secondary")
        buttons.addWidget(self._connect_button)
        buttons.addWidget(self._disconnect_button)
        outer.addLayout(buttons)

        outer.addWidget(self._section("Colaboradores"))
        self._peers_list = QListWidget()
        self._peers_list.setMaximumHeight(72)
        outer.addWidget(self._peers_list)

        cursor_row = QHBoxLayout()
        self._share_check = QCheckBox("Compartir mi cursor")
        cursor_row.addWidget(self._share_check)
        cursor_row.addStretch(1)
        self._cursor_label = QLabel("Cursor: —")
        self._cursor_label.setObjectName("lv_value")
        cursor_row.addWidget(self._cursor_label)
        outer.addLayout(cursor_row)

        outer.addWidget(self._section("Chat"))
        self._chat_log = QTextEdit()
        self._chat_log.setReadOnly(True)
        self._chat_log.setMaximumHeight(110)
        # Bound memory on long sessions: oldest blocks drop automatically.
        self._chat_log.document().setMaximumBlockCount(MAX_LOG_BLOCKS)
        outer.addWidget(self._chat_log)
        chat_row = QHBoxLayout()
        self._chat_edit = QLineEdit()
        self._chat_edit.setPlaceholderText("Escribe un mensaje…")
        self._chat_edit.setMaxLength(MAX_CHAT_CHARS)
        self._send_button = QPushButton("Enviar")
        self._send_button.setObjectName("lv_send")
        chat_row.addWidget(self._chat_edit, 1)
        chat_row.addWidget(self._send_button)
        outer.addLayout(chat_row)

        self._traffic_label = QLabel("Paquetes en cola local: 0")
        self._traffic_label.setObjectName("lv_hint")
        outer.addWidget(self._traffic_label)

        self._connect_button.clicked.connect(self.connect_session)
        self._disconnect_button.clicked.connect(self.disconnect_session)
        self._share_check.toggled.connect(self.set_share_cursor)
        self._send_button.clicked.connect(self.send_chat)
        self._chat_edit.returnPressed.connect(self.send_chat)
        if view is not None and hasattr(view, "mouse_moved_on_tile"):
            try:
                view.mouse_moved_on_tile.connect(self._on_cursor_moved)
            except (RuntimeError, TypeError):
                pass
        self._refresh()

    # -- widgets ------------------------------------------------------
    @staticmethod
    def _section(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("lv_section")
        return label

    def _row_edit(self, layout: QVBoxLayout, label_text: str, initial: str) -> QLineEdit:
        row = QHBoxLayout()
        label = QLabel(label_text)
        label.setObjectName("lv_label")
        label.setFixedWidth(70)
        edit = QLineEdit()
        edit.setText(initial)
        edit.setMaxLength(MAX_HOST_CHARS if label_text == "Host" else MAX_NICKNAME_CHARS)
        row.addWidget(label)
        row.addWidget(edit, 1)
        layout.addLayout(row)
        return edit

    # -- state --------------------------------------------------------
    def is_connected(self) -> bool:
        session = self._client.status()
        return bool(session is not None and session.connected)

    def is_sharing(self) -> bool:
        return self._share_cursor

    def focus_connect(self) -> None:
        self._connect_button.setFocus()

    def set_share_cursor(self, enabled: bool) -> None:
        self._share_cursor = bool(enabled)
        self._share_check.blockSignals(True)
        self._share_check.setChecked(self._share_cursor)
        self._share_check.blockSignals(False)

    # -- actions ------------------------------------------------------
    def connect_session(self) -> None:
        self._client = LiveClient()
        self._session = LiveSession(self._client)
        self._nickname = (self._nick_edit.text().strip() or "mapper")[:MAX_NICKNAME_CHARS]
        host = (self._host_edit.text().strip() or DEFAULT_HOST)[:MAX_HOST_CHARS]
        self._client._session = LiveSessionInfo(host=host, port=int(self._port_spin.value()), connected=False)
        result = self._session.handshake()
        if result.ok:
            self._client.tab.add_peer(LivePeer(name=self._nickname, host=host, port=int(self._port_spin.value())))
            self._chat_log.append(f"— {self._nickname} se unió a la sesión local.")
        else:
            self._chat_log.append(f"— No se pudo conectar: {result.message}")
        self._refresh()

    def disconnect_session(self) -> None:
        for peer in self._client.tab.peers():
            self._client.tab.remove_peer(peer)
        self._client.disconnect()
        self._refresh()

    def send_chat(self) -> None:
        if not self.is_connected():
            self._chat_log.append("— Conecta primero para chatear.")
            return
        message = self._chat_edit.text()
        result = self._client.send_chat(message)
        if result.ok:
            self._chat_log.append(f"{self._nickname}: {message.strip()}")
            self._chat_edit.clear()
        else:
            self._chat_log.append(f"— No se pudo enviar: {result.message}")
        self._refresh()

    def _on_cursor_moved(self, x: int, y: int, z: int) -> None:
        self._cursor_label.setText(f"Cursor: {x}, {y}, {z}")
        if self.is_connected() and self._share_cursor:
            self._client.update_cursor(x, y, z)
            self._refresh_traffic()

    # -- view ---------------------------------------------------------
    def _refresh(self) -> None:
        connected = self.is_connected()
        self._badge.setText("SESIÓN LOCAL" if connected else "OFFLINE")
        self._badge.setObjectName("lv_badge_on" if connected else "lv_badge_off")
        self._badge.setStyleSheet(self.styleSheet())
        self._connect_button.setDisabled(connected)
        self._disconnect_button.setDisabled(not connected)
        self._send_button.setDisabled(not connected)
        self._peers_list.clear()
        for peer in self._client.tab.peers():
            self._peers_list.addItem(f"{peer.name} @ {peer.host}:{peer.port}")
        if not connected:
            self._peers_list.addItem("(sin colaboradores: sesión local)")
        self.set_share_cursor(self._share_cursor)
        self._refresh_traffic()

    def _refresh_traffic(self) -> None:
        queued = self._client.socket.queued()
        transcript = len(self._session.transcript())
        self._traffic_label.setText(
            f"Paquetes en cola local: {queued} · handshake: {transcript}"
        )
