"""mcp_event_bus.py

Bus de eventos del proyecto que puentea hacia el servidor MCP (Flujo B:
Proyecto → Agente IA).

Permite que RME Alpha AI publique eventos (cambios de mapa, errores de
compilación, resultados de pruebas, etc.) y que el servidor MCP los reenvíe
como notificaciones a los clientes MCP conectados (Codex, Claude, Cursor,
OpenCode).

Diseño:
- El bus es un punto único de publicación de eventos desde el proyecto.
- Los eventos se encolan y se exponen para que el servidor MCP los entregue
  vía notificaciones MCP.
- Nunca almacena secretos ni credenciales.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass(frozen=True)
class ProjectEvent:
    """Evento generado por el proyecto RME Alpha AI."""

    event_id: str
    timestamp: float
    event_type: str  # ej: "map_changed", "proposal_created", "build_completed", "critic_run"
    source: str  # módulo o componente que generó el evento
    payload: dict[str, Any]
    severity: str = "info"  # info, warning, error


class ProjectEventBus:
    """Bus de eventos del proyecto con entrega a suscriptores internos."""

    def __init__(self, max_history: int = 1000) -> None:
        self._max_history = max(1, int(max_history))
        self._lock = threading.RLock()
        self._history: deque[ProjectEvent] = deque(maxlen=self._max_history)
        # Suscriptores internos: callback -> filtro de tipos de evento
        self._subscribers: list[tuple[Callable[[ProjectEvent], None], Optional[tuple[str, ...]]]] = []

    # ------------------------------------------------------------------
    # Publicación de eventos
    # ------------------------------------------------------------------

    def publish(
        self,
        event_type: str,
        source: str,
        payload: dict[str, Any],
        severity: str = "info",
    ) -> str:
        """Publica un evento del proyecto y lo entrega a suscriptores internos.

        Devuelve el event_id del evento publicado.
        """
        event = ProjectEvent(
            event_id=str(__import__("uuid").uuid4()),
            timestamp=time.time(),
            event_type=event_type,
            source=source,
            payload=payload,
            severity=severity,
        )

        with self._lock:
            self._history.append(event)

        # Entregar a suscriptores (fuera del lock para no bloquear callbacks)
        for callback, filter_types in list(self._subscribers):
            try:
                if filter_types is None or event.event_type in filter_types:
                    callback(event)
            except Exception:  # noqa: BLE001
                # Un suscriptor fallido no debe detener la entrega a otros.
                pass

        return event.event_id

    # ------------------------------------------------------------------
    # Suscripción interna (para el bridge MCP)
    # ------------------------------------------------------------------

    def subscribe(
        self,
        callback: Callable[[ProjectEvent], None],
        event_types: Optional[tuple[str, ...]] = None,
    ) -> None:
        """Registra un callback interno para recibir eventos del proyecto."""
        with self._lock:
            self._subscribers.append((callback, event_types))

    def unsubscribe(self, callback: Callable[[ProjectEvent], None]) -> bool:
        with self._lock:
            for i, (cb, _) in enumerate(self._subscribers):
                if cb is callback:
                    self._subscribers.pop(i)
                    return True
            return False

    # ------------------------------------------------------------------
    # Consulta de historial
    # ------------------------------------------------------------------

    def get_history(self, limit: int = 100) -> list[dict[str, Any]]:
        """Devuelve los eventos más recientes del historial."""
        with self._lock:
            events = list(self._history)
        result = []
        for event in reversed(events[-limit:]):
            result.append({
                "event_id": event.event_id,
                "timestamp": event.timestamp,
                "event_type": event.event_type,
                "source": event.source,
                "payload": event.payload,
                "severity": event.severity,
            })
        return result

    def get_events_by_type(self, event_type: str, limit: int = 100) -> list[dict[str, Any]]:
        """Devuelve eventos de un tipo concreto."""
        with self._lock:
            events = [e for e in self._history if e.event_type == event_type]
        result = []
        for event in reversed(events[-limit:]):
            result.append({
                "event_id": event.event_id,
                "timestamp": event.timestamp,
                "event_type": event.event_type,
                "source": event.source,
                "payload": event.payload,
                "severity": event.severity,
            })
        return result

    def count(self) -> int:
        with self._lock:
            return len(self._history)

    def clear(self) -> None:
        with self._lock:
            self._history.clear()
            self._subscribers.clear()


__all__ = ["ProjectEvent", "ProjectEventBus"]
