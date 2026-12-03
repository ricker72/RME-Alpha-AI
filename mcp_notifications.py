"""mcp_notifications.py

Sistema de notificaciones y eventos en tiempo real para el MCP Server de
RME Alpha AI.

Implementa el Flujo B (Proyecto → Agente IA):

- Registro de clientes MCP conectados y sus suscripciones a eventos.
- Envío de notificaciones MCP (`notifications/message`) a clientes suscritos.
- Publicación de eventos desde el proyecto (RME Alpha AI) hacia el servidor.
- Cola acotada de notificaciones pendientes por cliente.
- Nunca expone secretos, tokens ni credenciales en las notificaciones.

Este módulo es independiente del protocolo de transporte (STDIO o Streamable
HTTP) y solo gestiona la lógica de suscripción y entrega de notificaciones.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class McpNotification:
    """Notificación MCP que se envía a un cliente suscrito."""

    notification_id: str
    timestamp: float
    method: str  # ej: "notifications/message", "proposal/created", "map/changed"
    params: dict[str, Any]
    client_names: tuple[str, ...] = ()  # vacío = broadcast a todos suscritos


@dataclass(frozen=True)
class ClientSubscription:
    """Suscripción de un cliente MCP a tipos de evento."""

    client_name: str
    subscribed_events: tuple[str, ...]  # vacía = todas las notificaciones
    connected_at: float
    last_ping: float = 0.0


class NotificationManager:
    """Gestiona suscripciones de clientes y entrega de notificaciones MCP."""

    def __init__(self, max_pending_per_client: int = 500) -> None:
        self._max_pending_per_client = max(1, int(max_pending_per_client))
        self._lock = threading.RLock()
        # client_name -> ClientSubscription
        self._clients: dict[str, ClientSubscription] = {}
        # client_name -> cola de notificaciones pendientes (más reciente al final)
        self._pending: dict[str, list[McpNotification]] = {}
        # Contador global de notificaciones enviadas
        self._total_sent = 0

    # ------------------------------------------------------------------
    # Registro de clientes
    # ------------------------------------------------------------------

    def register_client(self, client_name: str) -> None:
        """Registra un cliente MCP conectado."""
        with self._lock:
            now = time.time()
            self._clients[client_name] = ClientSubscription(
                client_name=client_name,
                subscribed_events=(),
                connected_at=now,
                last_ping=now,
            )
            self._pending[client_name] = []

    def unregister_client(self, client_name: str) -> None:
        """Elimina un cliente y sus notificaciones pendientes."""
        with self._lock:
            self._clients.pop(client_name, None)
            self._pending.pop(client_name, None)

    def subscribe_events(self, client_name: str, events: tuple[str, ...]) -> None:
        """Actualiza los tipos de evento a los que un cliente está suscrito."""
        with self._lock:
            sub = self._clients.get(client_name)
            if sub is None:
                return
            self._clients[client_name] = ClientSubscription(
                client_name=client_name,
                subscribed_events=tuple(events),
                connected_at=sub.connected_at,
                last_ping=sub.last_ping,
            )

    def update_ping(self, client_name: str) -> None:
        """Actualiza el timestamp de último ping del cliente."""
        with self._lock:
            sub = self._clients.get(client_name)
            if sub is None:
                return
            self._clients[client_name] = ClientSubscription(
                client_name=client_name,
                subscribed_events=sub.subscribed_events,
                connected_at=sub.connected_at,
                last_ping=time.time(),
            )

    def is_connected(self, client_name: str) -> bool:
        with self._lock:
            return client_name in self._clients

    def get_connected_clients(self) -> list[str]:
        with self._lock:
            return list(self._clients.keys())

    # ------------------------------------------------------------------
    # Publicación y entrega de notificaciones
    # ------------------------------------------------------------------

    def publish(
        self,
        method: str,
        params: dict[str, Any],
        *,
        client_names: Optional[tuple[str, ...]] = None,
        event_type: Optional[str] = None,
    ) -> int:
        """Publica una notificación a clientes suscritos.

        Devuelve el número de clientes a los que se encoló la notificación.
        """
        notification = McpNotification(
            notification_id=str(uuid.uuid4()),
            timestamp=time.time(),
            method=method,
            params=params,
            client_names=client_names or (),
        )

        target_clients: list[str] = []
        with self._lock:
            # Determinar destinatarios
            if client_names:
                target_clients = [c for c in client_names if c in self._clients]
            else:
                # Broadcast: enviar a clientes que no tengan filtro o que
                # estén suscritos al event_type si se especificó.
                for client_name, sub in self._clients.items():
                    if not sub.subscribed_events:
                        target_clients.append(client_name)
                    elif event_type and event_type in sub.subscribed_events:
                        target_clients.append(client_name)

            # Encolar notificación para cada destinatario
            for client_name in target_clients:
                queue = self._pending.get(client_name)
                if queue is None:
                    continue
                queue.append(notification)
                if len(queue) > self._max_pending_per_client:
                    # Eliminar las más antiguas (mantener las recientes)
                    del queue[: len(queue) - self._max_pending_per_client]

            self._total_sent += len(target_clients)

        return len(target_clients)

    def pop_pending(self, client_name: str, limit: int = 100) -> list[McpNotification]:
        """Devuelve y elimina las notificaciones pendientes para un cliente."""
        with self._lock:
            queue = self._pending.get(client_name)
            if not queue:
                return []
            to_send = queue[:limit]
            del queue[:limit]
            return list(to_send)

    def pending_count(self, client_name: str) -> int:
        with self._lock:
            return len(self._pending.get(client_name, []))

    def total_sent(self) -> int:
        with self._lock:
            return self._total_sent

    def clear(self) -> None:
        with self._lock:
            self._clients.clear()
            self._pending.clear()
            self._total_sent = 0


__all__ = ["McpNotification", "ClientSubscription", "NotificationManager"]
