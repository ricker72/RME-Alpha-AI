"""Local IPC bridge between the RME Alpha AI UI and its MCP adapter."""

from __future__ import annotations

import json
import os
import secrets
import socket
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable
from PySide6.QtCore import QObject, Signal, Slot


DEFAULT_IPC_HOST = "127.0.0.1"
DEFAULT_IPC_PORT = 37421
MAX_CLIENTS = 4
MAX_INFLIGHT = 8
MAX_LINE_BYTES = 256 * 1024


class _QtCommandDispatcher(QObject):
    """Moves IPC work onto the Qt owner thread before touching WorkspaceServices."""

    command_requested = Signal(object)

    def __init__(self, server: Any, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._server = server
        self.command_requested.connect(self._execute)

    @Slot(object)
    def _execute(self, envelope: dict[str, Any]) -> None:
        try:
            envelope["result"] = self._server.dispatch(
                envelope["method"], envelope["params"], client_name=envelope.get("client_name")
            )
        except Exception as exc:  # fail closed; caller receives typed error
            envelope["error"] = exc
        finally:
            envelope["done"].set()


class LocalIpcBridge:
    """Loopback JSON-lines bridge owned by the Qt process.

    The bridge delegates to one RmeMcpServer instance backed by the UI's
    WorkspaceServices. A single lock serializes calls against the Core.
    """

    def __init__(self, services: Any, host: str = DEFAULT_IPC_HOST, port: int = DEFAULT_IPC_PORT) -> None:
        from mcp_server import RmeMcpServer

        self.host = host
        self.port = int(port)
        self.token = secrets.token_urlsafe(32)
        from windows_secret_store import write_ephemeral
        self._secret_written = write_ephemeral(self.token)
        self._server = RmeMcpServer(services)
        self._dispatcher = _QtCommandDispatcher(self._server)
        self._socket: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._call_lock = threading.RLock()
        self._live_lock = threading.Lock()
        self._live_subscribers: list[tuple[Any, threading.Lock]] = []
        self._clients = threading.BoundedSemaphore(MAX_CLIENTS)
        self._inflight = threading.BoundedSemaphore(MAX_INFLIGHT)
        self._executor = ThreadPoolExecutor(max_workers=MAX_INFLIGHT, thread_name_prefix="RMEAlphaAI-IPC-op")

    def start(self) -> bool:
        if self._thread is not None and self._thread.is_alive():
            return True
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self.host, self.port))
            sock.listen(8)
            sock.settimeout(0.5)
        except OSError:
            return False
        self._socket = sock
        self._stop.clear()
        self._thread = threading.Thread(target=self._serve, name="RMEAlphaAI-IPC", daemon=True)
        self._thread.start()
        return True

    def _serve(self) -> None:
        assert self._socket is not None
        while not self._stop.is_set():
            try:
                client, _address = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            if not self._clients.acquire(blocking=False):
                client.close()
                continue
            threading.Thread(target=self._handle, args=(client,), name="RMEAlphaAI-IPC-client", daemon=True).start()

    def _handle(self, client: socket.socket) -> None:
        writer_lock = threading.Lock()
        pending: dict[str, threading.Event] = {}
        authenticated = False
        client_name = "unknown"
        try:
            with client:
                reader = client.makefile("rb")
                writer = client.makefile("w", encoding="utf-8", newline="\n")
                for raw_line in reader:
                    if self._stop.is_set():
                        break
                    if len(raw_line) > MAX_LINE_BYTES:
                        break
                    try:
                        request = json.loads(raw_line.decode("utf-8"))
                        method = str(request.get("method", ""))
                        params = dict(request.get("params") or {})
                        if not authenticated:
                            if method != "rme/auth" or not secrets.compare_digest(str(params.get("token", "")), self.token):
                                break
                            authenticated = True
                            self._send(writer, writer_lock, {"jsonrpc": "2.0", "id": request.get("id"), "result": {"authenticated": True}})
                            continue
                        if method == "notifications/cancelled":
                            request_id = str(params.get("requestId", ""))
                            event = pending.get(request_id)
                            if event is not None:
                                event.set()
                            continue
                        if method == "initialize":
                            # Identidad de cliente: la toma del handshake MCP
                            # estandar (clientInfo.name), que Claude Desktop/
                            # Code, Codex y OpenCode ya envian sin config
                            # adicional. Se usa solo para atribuir/arbitrar
                            # propuestas de IA entre clientes concurrentes.
                            client_info = params.get("clientInfo") or {}
                            name = client_info.get("name") if isinstance(client_info, dict) else None
                            if name:
                                client_name = str(name)
                        if method == "rme/live/subscribe":
                            self.subscribe_live(writer, writer_lock)
                            self._send(writer, writer_lock, {"jsonrpc": "2.0", "id": request.get("id"), "result": {"subscribed": True}})
                            continue
                        if method == "rme/live/unsubscribe":
                            self.unsubscribe_live(writer, writer_lock)
                            self._send(writer, writer_lock, {"jsonrpc": "2.0", "id": request.get("id"), "result": {"unsubscribed": True}})
                            continue
                        if not self._inflight.acquire(blocking=False):
                            self._send(writer, writer_lock, {"jsonrpc": "2.0", "id": request.get("id"), "error": {"code": -32002, "message": "RME IPC queue is full"}})
                            continue
                        request_id = str(request.get("id", ""))
                        cancel_event = threading.Event()
                        pending[request_id] = cancel_event
                        self._executor.submit(
                            self._run_request, request, params, cancel_event, pending, writer, writer_lock,
                            lambda name=client_name: name,
                        )
                    except (ValueError, UnicodeError, json.JSONDecodeError):
                        break
        except (ConnectionResetError, BrokenPipeError, OSError):
            pass
        finally:
            self._clients.release()

    def _run_request(self, request: dict[str, Any], params: dict[str, Any], cancel_event: threading.Event,
                     pending: dict[str, threading.Event], writer: Any, writer_lock: threading.Lock,
                     get_client_name: Any = lambda: None) -> None:
        request_id = str(request.get("id", ""))
        try:
            if cancel_event.is_set():
                return
            result = self._dispatch_on_qt(str(request.get("method", "")), params, cancel_event, get_client_name())
            response = {"jsonrpc": "2.0", "id": request.get("id"), "result": result}
        except Exception as exc:
            response = {"jsonrpc": "2.0", "id": request.get("id"), "error": {"code": -32000, "message": f"RME IPC operation failed: {type(exc).__name__}"}}
        finally:
            pending.pop(request_id, None)
            self._inflight.release()
        self._send(writer, writer_lock, response)

    @staticmethod
    def _send(writer: Any, lock: threading.Lock, response: dict[str, Any]) -> None:
        with lock:
            writer.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            writer.flush()

    # ------------------------------------------------------------------ Live IPC

    def subscribe_live(self, writer: Any, writer_lock: threading.Lock) -> None:
        """Registra un cliente para recibir deltas LiveDeltaBus (modo espectador)."""
        with self._live_lock:
            for w, _ in self._live_subscribers:
                if w is writer:
                    return
            self._live_subscribers.append((writer, writer_lock))

    def unsubscribe_live(self, writer: Any, writer_lock: threading.Lock) -> None:
        """Elimina a un cliente de la difusión de deltas live."""
        with self._live_lock:
            self._live_subscribers = [(w, l) for w, l in self._live_subscribers if w is not writer]

    def publish_delta(self, packet: dict[str, Any]) -> None:
        """Difunde un paquete LiveDeltaBus a todos los espectadores conectados."""
        envelope = {"jsonrpc": "2.0", "method": "rme/live/delta", "params": packet}
        with self._live_lock:
            subs = list(self._live_subscribers)
        dead = []
        for writer, lock in subs:
            try:
                self._send(writer, lock, envelope)
            except (ConnectionResetError, BrokenPipeError, OSError):
                dead.append((writer, lock))
        if dead:
            with self._live_lock:
                self._live_subscribers = [s for s in self._live_subscribers if s not in dead]

    def _dispatch_on_qt(self, method: str, params: dict[str, Any], cancel_event: threading.Event | None = None,
                        client_name: str | None = None) -> Any:
        if cancel_event is not None and cancel_event.is_set():
            raise InterruptedError("RME operation cancelled before execution")
        envelope: dict[str, Any] = {
            "method": method,
            "params": params,
            "client_name": client_name,
            "done": threading.Event(),
        }
        with self._call_lock:
            self._dispatcher.command_requested.emit(envelope)
            try:
                operation_timeout = float(os.environ.get("RME_IPC_OPERATION_TIMEOUT_SECONDS", "120"))
            except ValueError:
                operation_timeout = 120.0
            operation_timeout = max(5.0, min(180.0, operation_timeout))
            if not envelope["done"].wait(timeout=operation_timeout):
                raise TimeoutError("RME operation timed out; the UI remains under user control")
        if "error" in envelope:
            raise envelope["error"]
        return envelope.get("result")

    def stop(self) -> None:
        self._stop.set()
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
        self._socket = None
        self._thread = None
        self._executor.shutdown(wait=False, cancel_futures=True)
        from windows_secret_store import delete_ephemeral
        if self._secret_written:
            delete_ephemeral()


# ------------------------------------------------------------------ Espectador IPC

class SpectatorClient:
    """Cliente de modo lectura que se conecta a un host RME-Alpha-AI remoto.

    Se autentica con `rme/auth`, se suscribe a `rme/live/subscribe` e invoca
    `on_delta_callback(packet)` con cada paquete LiveDeltaBus recibido.
    """

    def __init__(self, host: str, port: int, token: str, on_delta_callback: Callable[[dict], None]) -> None:
        self.host = host
        self.port = int(port)
        self.token = token
        self.on_delta_callback = on_delta_callback
        self._sock: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()

    def start(self) -> None:
        self._sock = socket.create_connection((self.host, self.port), timeout=5)
        reader = self._sock.makefile("rb")
        writer = self._sock.makefile("w", encoding="utf-8", newline="\n")

        def send(obj: dict[str, Any]) -> None:
            writer.write(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")
            writer.flush()

        # Autenticación (mismo handshake que LocalIpcBridge).
        send({"jsonrpc": "2.0", "id": 1, "method": "rme/auth", "params": {"token": self.token}})
        line = reader.readline()
        if not line:
            raise OSError("host cerró la conexión tras el handshake de auth")
        try:
            resp = json.loads(line.decode("utf-8"))
        except (ValueError, UnicodeError):
            raise OSError("respuesta de auth inválida")
        if "error" in resp:
            raise OSError(f"auth rechazada: {resp['error'].get('message')}")

        # Suscripción a deltas live.
        send({"jsonrpc": "2.0", "id": 2, "method": "rme/live/subscribe", "params": {}})

        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, args=(reader,), name="RMEAlphaAI-Spectator", daemon=True)
        self._thread.start()

    def _loop(self, reader: Any) -> None:
        while not self._stop.is_set():
            try:
                raw = reader.readline()
            except OSError:
                break
            if not raw:
                break
            try:
                msg = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeError):
                continue
            if msg.get("method") == "rme/live/delta":
                params = msg.get("params") or {}
                try:
                    self.on_delta_callback(params)
                except Exception:
                    pass  # un callback fallido no derriba el espectador

    def stop(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None


def spectate_host(host: str, port: int, token: str, on_delta_callback: Callable[[dict], None]) -> SpectatorClient:
    """Conecta como espectador a un host remoto y devuelve el cliente (ya iniciado).

    El cliente ejecuta su bucle de recepción en un hilo daemon y llama a
    `on_delta_callback` con cada paquete `TILE_BATCH_UPDATED` /
    `CURSOR_MOVED` recibido del host.
    """
    client = SpectatorClient(host, port, token, on_delta_callback)
    client.start()
    return client

