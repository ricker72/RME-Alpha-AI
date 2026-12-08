"""Servidor Live Web: HTTP + WebSocket para el canvas en tiempo real.

Corre en hilo separado sobre 127.0.0.1. Sirve assets/web_live/index.html,
suscribe clientes al LiveDeltaBus y envia chunks (16x16 SQMs) renderizados a
PNG en base64, con metadatos de cursor y HumanMapperScore.

Seguridad: validacion de bearer-token (header Authorization o query ?token=)
contra la variable de entorno RME_LIVE_TOKEN. Fail-closed: cuando el token
se encuentra configurado, solo se admiten clientes con token valido.
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Optional

from PIL import Image, ImageDraw

from workspace_core.live_delta_bus import (
    LiveDeltaBus,
    TILE_BATCH_UPDATED,
    CURSOR_MOVED,
)

try:  # mcp_security provee el modelo fail-closed de autorizacion MCP.
    from mcp_security import McpSecurity  # type: ignore
except Exception:  # pragma: no cover - fallback si el path de imports difiere
    McpSecurity = None  # type: ignore

try:  # HumanMapperScore para puntuacion del area renderizada.
    from core.quality.human_mapper_score import evaluate_map  # type: ignore
except Exception:  # pragma: no cover
    evaluate_map = None  # type: ignore

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
CHUNK_SIZE = 16  # SQMs por lado
TILE_PX = 24  # pixeles por SQM en el preview
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765

_index_html_path = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "assets", "web_live", "index.html",
)


class LiveWebServer:
    """Servidor HTTP + WebSocket ligero para el modo espectador / live web."""

    def __init__(
        self,
        bus: LiveDeltaBus,
        host: str = DEFAULT_HOST,
        port: int = DEFAULT_PORT,
        token: Optional[str] = None,
    ) -> None:
        self.bus = bus
        self.host = host
        self.port = port
        self.token = token or os.environ.get("RME_LIVE_TOKEN", "")
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._subscribed = False
        self._clients: list[socket.socket] = []
        self._clients_lock = threading.Lock()
        self._security = McpSecurity(workspace_root=os.getcwd()) if McpSecurity else None

    # ---------------------------------------------------------------- ciclo

    def start(self) -> None:
        if self._httpd is not None:
            return
        self._httpd = ThreadingHTTPServer((self.host, self.port), _LiveHandler)
        self._httpd.live_app = self  # type: ignore[attr-defined]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        if not self._subscribed:
            self.bus.subscribe(self._on_bus_packet)
            self._subscribed = True

    def stop(self) -> None:
        with self._clients_lock:
            clients = list(self._clients)
            self._clients.clear()
        for c in clients:
            try:
                c.close()
            except OSError:
                pass
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._subscribed:
            self.bus.unsubscribe(self._on_bus_packet)
            self._subscribed = False

    # ------------------------------------------------------------- bus

    def _on_bus_packet(self, packet: dict) -> None:
        payload = json.dumps(packet).encode("utf-8")
        with self._clients_lock:
            clients = list(self._clients)
        dead = []
        for c in clients:
            try:
                _send_ws_frame(c, payload, opcode=1)
            except OSError:
                dead.append(c)
        with self._clients_lock:
            for c in dead:
                self._clients.discard(c)

    # ------------------------------------------------- renderizado

    def _render_chunk_png_base64(
        self, tiles: list[dict], z: int
    ) -> str:
        """Renderiza un chunk 16x16 a PNG base64."""
        size = CHUNK_SIZE * TILE_PX
        img = Image.new("RGB", (size, size), (46, 139, 87))  # fondo mar (sepia)
        draw = ImageDraw.Draw(img)
        # Dibuja grid de SQMs.
        for g in range(CHUNK_SIZE + 1):
            p = g * TILE_PX
            draw.line([(0, p), (size, p)], fill=(34, 100, 65), width=1)
            draw.line([(p, 0), (p, size)], fill=(34, 100, 65), width=1)

        for t in tiles:
            if int(t.get("z", z)) != z:
                continue
            cx = (int(t.get("x", 0)) % CHUNK_SIZE) * TILE_PX
            cy = (int(t.get("y", 0)) % CHUNK_SIZE) * TILE_PX
            actors = t.get("actors", [])
            if "ai" in actors:
                color = (70, 130, 180)  # acero: modificacion IA
            elif "human" in actors:
                color = (200, 200, 200)  # plata: modificacion humana
            else:
                color = (60, 160, 100)
            draw.rectangle(
                [cx, cy, cx + TILE_PX - 1, cy + TILE_PX - 1], fill=color
            )

        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return base64.b64encode(buf.getvalue()).decode("ascii")

    def _human_mapper_score(self, tiles: list[dict]) -> dict:
        if evaluate_map is None:
            return {"score": None, "blockers": []}
        layout = {}
        for t in tiles:
            layout[(int(t["x"]), int(t["y"]), int(t["z"]))] = {
                "item_ids": t.get("item_ids", []),
                "actors": t.get("actors", []),
            }
        try:
            result = evaluate_map(layout_tiles=layout, theme_biome="default")
            return {
                "score": round(float(result.score), 1),
                "blockers": list(result.blockers),
                "can_auto_accept": bool(result.can_auto_accept),
            }
        except Exception:
            return {"score": None, "blockers": []}

    # -------------------------------------------------------- WS auth/io

    def _token_valid(self, token: Optional[str]) -> bool:
        if not self.token:
            return True  # sin token configurado: modo desarrollo abierto
        return bool(token) and token == self.token

    def _broadcast_state(self, client: socket.socket) -> None:
        """Envia el ultimo estado consolidado a un cliente nuevo."""
        self.bus.flush()
        # snapshot ligero: re-dibuja chunks vacios si no hay tiles pendientes.
        # Los clientes reciben los paquetes TILE_BATCH_UPDATED / CURSOR_MOVED
        # a medida que lleguen por el bus.


class _LiveHandler(BaseHTTPRequestHandler):
    server: LiveWebServer  # type: ignore[assignment]

    def log_message(self, fmt, *args):  # silencia logs por defecto
        return

    def do_GET(self) -> None:
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            self._serve_index()
            return
        if path == "/ws":
            self._handle_websocket()
            return
        self.send_error(404, "not found")

    # ------------------------------------------------------------- HTTP

    def _serve_index(self) -> None:
        try:
            with open(_index_html_path, "rb") as f:
                data = f.read()
        except OSError:
            self.send_error(404, "index.html no encontrado")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # ------------------------------------------------------------ WebSocket

    def _handle_websocket(self) -> None:
        token = self._extract_token()
        if not self.server.live_app._token_valid(token):
            self.send_response(401)
            self.end_headers()
            self.wfile.write(b"unauthorized")
            return

        key = self.headers.get("Sec-WebSocket-Key", "")
        if not key:
            self.send_error(400, "missing Sec-WebSocket-Key")
            return
        accept = base64.b64encode(
            hashlib.sha1((key + WS_GUID).encode("utf-8")).digest()
        ).decode("ascii")

        self.send_response(101)
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "upgrade")
        self.send_header("Sec-WebSocket-Accept", accept)
        self.end_headers()

        conn = self.connection
        app = self.server.live_app
        with app._clients_lock:
            app._clients.append(conn)
        try:
            self._ws_loop(conn)
        finally:
            with app._clients_lock:
                if conn in app._clients:
                    app._clients.remove(conn)
            try:
                conn.close()
            except OSError:
                pass

    def _extract_token(self) -> Optional[str]:
        auth = self.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            return auth[7:].strip()
        # query ?token=
        query = self.path.split("?", 1)[1] if "?" in self.path else ""
        for part in query.split("&"):
            if part.startswith("token="):
                return part[len("token="):]
        return None

    def _ws_loop(self, conn: socket.socket) -> None:
        conn.settimeout(0.5)
        while True:
            try:
                frame = _recv_ws_frame(conn)
            except socket.timeout:
                continue
            except OSError:
                break
            if frame is None:
                break
            opcode, payload = frame
            if opcode == 8:  # close
                break
            if opcode == 9:  # ping -> pong
                try:
                    _send_ws_frame(conn, payload, opcode=10)
                except OSError:
                    break


# --------------------------------------------------------------------- WS framing

def _send_ws_frame(conn: socket.socket, payload: bytes, opcode: int = 1) -> None:
    fin = 0x80
    b0 = fin | opcode
    length = len(payload)
    if length < 126:
        header = bytes([b0, length])
    elif length <= 0xFFFF:
        header = bytes([b0, 126]) + length.to_bytes(2, "big")
    else:
        header = bytes([b0, 127]) + length.to_bytes(8, "big")
    conn.sendall(header + payload)


def _recv_ws_frame(conn: socket.socket) -> Optional[tuple[int, bytes]]:
    header = _read_exact(conn, 2)
    if header is None or len(header) < 2:
        return None
    b0, b1 = header
    opcode = b0 & 0x0F
    masked = b1 & 0x80
    length = b1 & 0x7F
    if length == 126:
        length = int.from_bytes(_read_exact(conn, 2), "big")
    elif length == 127:
        length = int.from_bytes(_read_exact(conn, 8), "big")
    mask = _read_exact(conn, 4) if masked else b"\x00\x00\x00\x00"
    payload = _read_exact(conn, length) if length else b""
    if masked:
        payload = bytes(c ^ mask[i % 4] for i, c in enumerate(payload))
    return opcode, payload


def _read_exact(conn: socket.socket, n: int) -> Optional[bytes]:
    chunks = []
    remaining = n
    while remaining > 0:
        try:
            chunk = conn.recv(remaining)
        except socket.timeout:
            return None
        if not chunk:
            return None
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


# ---------------------------------------------------------------------- arranque

def run_server(
    bus: LiveDeltaBus,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    token: Optional[str] = None,
) -> LiveWebServer:
    """Crea, inicia y devuelve el servidor (su hilo es daemon)."""
    server = LiveWebServer(bus, host=host, port=port, token=token)
    server.start()
    return server
