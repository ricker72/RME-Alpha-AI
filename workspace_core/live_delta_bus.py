"""Live Delta Bus: difusor de deltas del canvas en tiempo real.

Acumula ediciones de tiles y movimientos de cursor con debouncing de 80 ms
y emite paquetes consolidados a suscriptores (WebSocket e IPC).

Diseno:
- Thread-safe: todas las operaciones publiques van bajo RLock.
- Debouncing: cada registro rearma un temporizador de 80 ms; al expirar se
  vuelca el lote acumulado y se notifica a los suscriptores.
- Los tiles se agrupan por (x, y, z) con victoria del ultimo valor; se
  conservan los actores que participaron en el lote.
- El cursor conserva la ultima posicion por actor.
- Paquetes emitidos: TILE_BATCH_UPDATED y CURSOR_MOVED.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable

DEBOUNCE_MS = 80

TILE_BATCH_UPDATED = "TILE_BATCH_UPDATED"
CURSOR_MOVED = "CURSOR_MOVED"

Subscriber = Callable[[dict], None]


@dataclass
class PendingTile:
    """Ultima edición pendiente de un tile en el lote actual."""

    x: int
    y: int
    z: int
    item_ids: tuple[int, ...]
    actors: set[str] = field(default_factory=set)


class LiveDeltaBus:
    """Bus de deltas en tiempo real con debouncing y suscriptores."""

    def __init__(self, debounce_ms: int = DEBOUNCE_MS) -> None:
        self._debounce_ms = max(1, int(debounce_ms))
        self._lock = threading.RLock()
        self._subscribers: set[Subscriber] = set()
        self._pending_tiles: dict[tuple[int, int, int], PendingTile] = {}
        self._pending_cursors: dict[str, tuple[int, int, int]] = {}
        self._timer: threading.Timer | None = None
        self._closed = False

    # ------------------------------------------------------------------ API

    def subscribe(self, callback: Subscriber) -> None:
        """Registra un suscriptor (funcion(callable[[dict], None]))."""
        with self._lock:
            self._subscribers.add(callback)

    def unsubscribe(self, callback: Subscriber) -> None:
        """Elimina un suscriptor previamente registrado."""
        with self._lock:
            self._subscribers.discard(callback)

    def record_tile_change(
        self,
        x: int,
        y: int,
        z: int,
        item_ids: Iterable[int],
        actor: str = "ai",
    ) -> None:
        """Acumula una edición de tile y rearma el debounce."""
        with self._lock:
            self._ensure_open_locked()
            key = (int(x), int(y), int(z))
            ids = tuple(int(i) for i in item_ids)
            existing = self._pending_tiles.get(key)
            if existing is None:
                existing = PendingTile(key[0], key[1], key[2], ids, {actor})
                self._pending_tiles[key] = existing
            else:
                existing.item_ids = ids
                existing.actors.add(actor)
            self._arm_timer_locked()

    def record_cursor(
        self, x: int, y: int, z: int, actor: str = "ai"
    ) -> None:
        """Acumula la última posición de cursor de un actor y rearma el debounce."""
        with self._lock:
            self._ensure_open_locked()
            self._pending_cursors[str(actor)] = (int(x), int(y), int(z))
            self._arm_timer_locked()

    def flush(self) -> list[dict]:
        """Vuelca inmediatamente cualquier lote pendiente y lo emite.

        Devuelve los paquetes emitidos (vacío si no había nada pendiente).
        """
        with self._lock:
            self._disarm_timer_locked()
            return self._emit_locked()

    def close(self) -> None:
        """Descarta pendientes, detiene el temporizador y limpia suscriptores."""
        with self._lock:
            self._closed = True
            self._disarm_timer_locked()
            self._pending_tiles.clear()
            self._pending_cursors.clear()
            self._subscribers.clear()

    # ----------------------------------------------------------------- internos

    def _ensure_open_locked(self) -> None:
        if self._closed:
            raise RuntimeError("LiveDeltaBus cerrado")

    def _arm_timer_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(self._debounce_ms / 1000.0, self._on_timer)
        self._timer.daemon = True
        self._timer.start()

    def _disarm_timer_locked(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_timer(self) -> None:
        with self._lock:
            self._timer = None
            self._emit_locked()

    def _emit_locked(self) -> list[dict]:
        packets: list[dict] = []
        now = time.time()

        tiles = list(self._pending_tiles.values())
        if tiles:
            packets.append(
                {
                    "type": TILE_BATCH_UPDATED,
                    "ts": now,
                    "tiles": [
                        {
                            "x": t.x,
                            "y": t.y,
                            "z": t.z,
                            "item_ids": list(t.item_ids),
                            "actors": sorted(t.actors),
                        }
                        for t in tiles
                    ],
                }
            )
            self._pending_tiles.clear()

        cursors = self._pending_cursors
        if cursors:
            packets.append(
                {
                    "type": CURSOR_MOVED,
                    "ts": now,
                    "cursors": {
                        actor: {"x": pos[0], "y": pos[1], "z": pos[2]}
                        for actor, pos in cursors.items()
                    },
                }
            )
            self._pending_cursors.clear()

        if packets:
            for callback in list(self._subscribers):
                try:
                    for packet in packets:
                        callback(packet)
                except Exception:
                    # Un suscriptor fallido no debe derribar el bus.
                    pass

        return packets
