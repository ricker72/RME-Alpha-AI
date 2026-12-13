#!/usr/bin/env python3
# workspace_core/human_feedback_tracker.py
#
# Observador de deltas humanos para el bucle de aprendizaje (Human-in-the-Loop).
#
# Detecta regiones del mapa generadas por IA y registra los cambios posteriores
# realizados manualmente por el usuario (pinceles, borrado de ítems, Ctrl+Z).
# Serializa los pares before_ai -> after_human en JSONL para que el estilo
# personal del mapper se priorice en RME_PLANNER_KNOWLEDGE.sqlite3.
#
# Diseñado para ser:
#   - No bloqueante: escrituras JSONL en hilo separado, sin latencia en el viewport.
#   - Seguro para hilos: uso de threading.Lock para estado compartido.
#   - Compatible headless: funciona sin PySide6 (rme_cli.py / mcp_server.py).

from __future__ import annotations

import json
import os
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from workspace_core.interfaces import TileCoord, TileStack, MapEditSnapshot


# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
DEFAULT_JSONL_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    'exports', 'planner_knowledge', 'human_feedback.jsonl'
)

DEBOUNCE_SECONDS = 2.0  # inactividad tras un trazo antes de serializar after_human

# Tipos de acción reconocidos
ACTION_MANUAL_EDIT = 'manual_edit'
ACTION_AI_UNDO_REJECTION = 'ai_undo_rejection'


@dataclass
class PendingHumanDelta:
    """Delta humano pendiente de serialización (espera debounce)."""

    delta_id: str
    source: str  # 'mcp_operations' | 'compile_macro_blueprint' | 'manual'
    tile_range: tuple[int, int, int, int, int]  # x1, y1, x2, y2, z
    action_kind: str  # ACTION_MANUAL_EDIT | ACTION_AI_UNDO_REJECTION
    before_ai_compact: str  # JSON compacto del estado antes de la IA
    after_human_compact: Optional[str] = None  # JSON compacto del estado tras edición humana
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    serialized: bool = False


class HumanFeedbackTracker:
    """Rastrea ediciones humanas sobre regiones generadas por IA y las
    serializa a JSONL para aprendizaje de estilo personal."""

    def __init__(
        self,
        jsonl_path: Optional[str] = None,
        debounce_seconds: float = DEBOUNCE_SECONDS,
    ):
        self.jsonl_path = jsonl_path or DEFAULT_JSONL_PATH
        self.debounce_seconds = debounce_seconds

        # Estado compartido protegido por lock
        self._lock = threading.RLock()
        self._ai_snapshots: dict[str, str] = {}  # region_key -> before_ai compact JSON
        self._pending_deltas: dict[str, PendingHumanDelta] = {}  # delta_id -> PendingHumanDelta
        self._region_delta_map: dict[str, str] = {}  # region_key -> delta_id

        # Timer de debounce (uno por región, se reinicia con cada edición)
        self._debounce_timers: dict[str, float] = {}  # region_key -> última hora de edición
        self._serializer_thread: Optional[threading.Thread] = None
        self._stop_serializer = threading.Event()
        self._serializer_queue: list[str] = []  # delta_ids listos para serializar
        self._queue_lock = threading.Lock()

        # Asegurar directorio de salida
        out_dir = os.path.dirname(os.path.abspath(self.jsonl_path))
        if out_dir and not os.path.exists(out_dir):
            try:
                os.makedirs(out_dir, exist_ok=True)
            except OSError:
                pass  # headless o sin permisos: seguir sin persistir

        # Iniciar hilo de serialización en background (daemon)
        self._start_serializer_thread()

    # ------------------------------------------------------------------
    # Ciclo de vida del hilo serializador (no bloqueante)
    # ------------------------------------------------------------------
    def _start_serializer_thread(self) -> None:
        """Inicia el hilo daemon que serializa deltas pendientes a JSONL."""
        if self._serializer_thread is not None and self._serializer_thread.is_alive():
            return
        self._stop_serializer.clear()
        self._serializer_thread = threading.Thread(
            target=self._serializer_loop, daemon=True, name='HumanFeedbackSerializer'
        )
        self._serializer_thread.start()

    def _serializer_loop(self) -> None:
        """Bucle del hilo serializador: espera delta_ids y escribe a JSONL."""
        while not self._stop_serializer.is_set():
            delta_id: Optional[str] = None
            with self._queue_lock:
                if self._serializer_queue:
                    delta_id = self._serializer_queue.pop(0)

            if delta_id is None:
                time.sleep(0.05)
                continue

            self._serialize_delta(delta_id)

    def _enqueue_for_serialization(self, delta_id: str) -> None:
        """Añade un delta a la cola de serialización (no bloqueante)."""
        with self._queue_lock:
            if delta_id not in self._serializer_queue:
                self._serializer_queue.append(delta_id)

    def _serialize_delta(self, delta_id: str) -> None:
        """Escribe un delta a JSONL (llamado desde el hilo serializador)."""
        with self._lock:
            delta = self._pending_deltas.get(delta_id)
            if delta is None or delta.serialized:
                return

            record = {
                'type': 'human_preference_delta',
                'delta_id': delta.delta_id,
                'source': delta.source,
                'exported_at': datetime.now(timezone.utc).isoformat(),
                'tile_range': {
                    'x1': delta.tile_range[0],
                    'y1': delta.tile_range[1],
                    'x2': delta.tile_range[2],
                    'y2': delta.tile_range[3],
                    'z': delta.tile_range[4],
                },
                'action_kind': delta.action_kind,
                'before_ai_compact': delta.before_ai_compact,
                'after_human_compact': delta.after_human_compact,
            }

        # Escribir fuera del lock para no bloquear lecturas
        try:
            out_dir = os.path.dirname(os.path.abspath(self.jsonl_path))
            if out_dir and not os.path.exists(out_dir):
                os.makedirs(out_dir, exist_ok=True)
            with open(self.jsonl_path, 'a', encoding='utf-8') as f:
                f.write(json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n')
        except OSError:
            pass  # no bloquear si no se puede escribir

        with self._lock:
            if delta_id in self._pending_deltas:
                self._pending_deltas[delta_id].serialized = True

    # ------------------------------------------------------------------
    # API pública: registro de regiones IA y edición humana
    # ------------------------------------------------------------------
    def mark_ai_region(
        self,
        region_key: str,
        tile_range: tuple[int, int, int, int, int],
        before_ai_stacks: list[tuple[tuple[int, int, int], Optional[TileStack]]],
        source: str = 'mcp_operations',
        before_ai_compact: Optional[str] = None,  # JSON compacto pre-computado
    ) -> None:
        """Marca una región como generada por IA y guarda el snapshot before_ai.

        Args:
            region_key: Identificador único de la región (ej. "100:200:0:110:210:0").
            tile_range: (x1, y1, x2, y2, z) del rectángulo afectado.
            before_ai_stacks: Lista de ((x,y,z), TileStack) del estado antes de la IA.
            source: Origen de la operación IA ('mcp_operations', 'compile_macro_blueprint', etc.).
            before_ai_compact: JSON compacto pre-computado (si se provee, se usa en
                               lugar de convertir desde before_ai_stacks).
        """
        compact = before_ai_compact if before_ai_compact is not None else self._stacks_to_compact_json(before_ai_stacks)
        delta_id = str(uuid.uuid4())

        with self._lock:
            self._ai_snapshots[region_key] = compact
            delta = PendingHumanDelta(
                delta_id=delta_id,
                source=source,
                tile_range=tile_range,
                action_kind=ACTION_MANUAL_EDIT,
                before_ai_compact=compact,
            )
            self._pending_deltas[delta_id] = delta
            self._region_delta_map[region_key] = delta_id

        # Programar serialización tras debounce (solo si hay after_human)
        # El after_human se establece en record_human_edit; aquí solo guardamos before_ai.

    def record_human_edit(
        self,
        region_key: str,
        after_human_stacks: list[tuple[tuple[int, int, int], Optional[TileStack]]],
        action_kind: str = ACTION_MANUAL_EDIT,
    ) -> Optional[str]:
        """Registra una edición humana en una región previamente marcada como IA.

        Args:
            region_key: Identificador de la región (debe coincidir con mark_ai_region).
            after_human_stacks: Lista de ((x,y,z), TileStack) del estado tras la edición.
            action_kind: 'manual_edit' o 'ai_undo_rejection'.

        Returns:
            delta_id del delta registrado, o None si no hay región IA previa.
        """
        compact = self._stacks_to_compact_json(after_human_stacks)

        with self._lock:
            delta_id = self._region_delta_map.get(region_key)
            if delta_id is None:
                # No hay región IA previa: crear delta standalone sin before_ai
                delta_id = str(uuid.uuid4())
                delta = PendingHumanDelta(
                    delta_id=delta_id,
                    source='manual',
                    tile_range=(0, 0, 0, 0, 0),
                    action_kind=action_kind,
                    before_ai_compact='{}',
                    after_human_compact=compact,
                )
                self._pending_deltas[delta_id] = delta
                self._enqueue_for_serialization(delta_id)
                return delta_id

            delta = self._pending_deltas.get(delta_id)
            if delta is None:
                return None

            delta.after_human_compact = compact
            delta.action_kind = action_kind
            delta.updated_at = time.time()

        # Reiniciar debounce para esta región
        with self._lock:
            self._debounce_timers[region_key] = time.time()

        # Programar serialización tras debounce
        threading.Timer(self.debounce_seconds, self._flush_debounced, args=[region_key]).start()
        return delta_id

    def _flush_debounced(self, region_key: str) -> None:
        """Serializa el delta de una región tras el período de debounce."""
        with self._lock:
            last_edit = self._debounce_timers.get(region_key, 0)
            elapsed = time.time() - last_edit
            if elapsed < self.debounce_seconds:
                # Aún dentro del debounce: reprogramar
                remaining = self.debounce_seconds - elapsed
                threading.Timer(remaining, self._flush_debounced, args=[region_key]).start()
                return

            delta_id = self._region_delta_map.get(region_key)
            if delta_id is None:
                return
            delta = self._pending_deltas.get(delta_id)
            if delta is None or delta.serialized:
                return
            if delta.after_human_compact is None:
                return  # no hay after_human para serializar

        self._enqueue_for_serialization(delta_id)

    def record_ai_undo_rejection(
        self,
        region_key: str,
        tile_range: tuple[int, int, int, int, int],
        before_ai_stacks: list[tuple[tuple[int, int, int], Optional[TileStack]]],
        after_human_stacks: list[tuple[tuple[int, int, int], Optional[TileStack]]],
    ) -> Optional[str]:
        """Registra que el usuario deshizo una operación IA y pintó manualmente.

        Marca action_kind = 'ai_undo_rejection' para penalizar el motivo original
        en el ranking RAG (Fase 11).
        """
        self.mark_ai_region(region_key, tile_range, before_ai_stacks, source='ai_undo_rejection')
        return self.record_human_edit(
            region_key, after_human_stacks, action_kind=ACTION_AI_UNDO_REJECTION
        )

    def find_region_containing(
        self, x: int, y: int, z: int
    ) -> Optional[tuple[str, str]]:
        """Busca qué región IA contiene la coordenada (x, y, z).

        Returns:
            (region_key, delta_id) si se encuentra, o None.
        """
        with self._lock:
            for region_key, delta_id in self._region_delta_map.items():
                delta = self._pending_deltas.get(delta_id)
                if delta is None:
                    continue
                x1, y1, x2, y2, z_range = delta.tile_range
                if x1 <= x <= x2 and y1 <= y <= y2 and z_range == z:
                    return (region_key, delta_id)
        return None

    def record_edit_at_coord(
        self,
        x: int,
        y: int,
        z: int,
        after_human_stacks: list[tuple[tuple[int, int, int], Optional[TileStack]]],
        action_kind: str = ACTION_MANUAL_EDIT,
    ) -> Optional[str]:
        """Registra una edición humana en las coordenadas dadas.

        Busca automáticamente la región IA que contiene (x, y, z) y registra
        el delta con el before_ai de esa región. Si no hay región IA previa,
        crea un delta standalone sin before_ai.

        Args:
            x, y, z: Coordenadas de la edición.
            after_human_stacks: Tile stacks tras la edición humana.
            action_kind: 'manual_edit' o 'ai_undo_rejection'.

        Returns:
            delta_id del delta registrado, o None si falló.
        """
        found = self.find_region_containing(x, y, z)
        if found is None:
            # No hay región IA previa: crear delta standalone
            compact = self._stacks_to_compact_json(after_human_stacks)
            delta_id = str(uuid.uuid4())
            with self._lock:
                delta = PendingHumanDelta(
                    delta_id=delta_id,
                    source='manual',
                    tile_range=(x, y, x, y, z),
                    action_kind=action_kind,
                    before_ai_compact='{}',
                    after_human_compact=compact,
                )
                self._pending_deltas[delta_id] = delta
            self._enqueue_for_serialization(delta_id)
            return delta_id

        region_key, delta_id = found
        return self.record_human_edit(region_key, after_human_stacks, action_kind=action_kind)

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    @staticmethod
    def _stacks_to_compact_json(
        stacks: list[tuple[tuple[int, int, int], Optional[TileStack]]]
    ) -> str:
        """Serializa una lista de tile_stacks a JSON compacto (sin espacios)."""
        cells: list[dict[str, Any]] = []
        for coord, stack in stacks:
            x, y, z = coord
            cell: dict[str, Any] = {'x': x, 'y': y, 'z': z}
            if stack is not None:
                cell['ground_id'] = stack.ground_id
                cell['walkable'] = stack.walkable
                cell['item_count'] = len(stack.items)
                cell['house_id'] = stack.house_id
                cell['flags'] = stack.flags
            else:
                cell['ground_id'] = None
                cell['walkable'] = True
                cell['item_count'] = 0
                cell['house_id'] = None
                cell['flags'] = 0
            cells.append(cell)
        cells.sort(key=lambda c: (c['z'], c['y'], c['x']))
        return json.dumps(cells, ensure_ascii=False, separators=(',', ':'))

    def get_pending_count(self) -> int:
        """Devuelve el número de deltas pendientes de serialización."""
        with self._lock:
            return sum(1 for d in self._pending_deltas.values() if not d.serialized)

    def get_serialized_count(self) -> int:
        """Devuelve el número de deltas ya serializados."""
        with self._lock:
            return sum(1 for d in self._pending_deltas.values() if d.serialized)

    def close(self) -> None:
        """Detiene el hilo serializador y.flush pendientes."""
        self._stop_serializer.set()
        if self._serializer_thread is not None:
            self._serializer_thread.join(timeout=2.0)
        # Serializar cualquier delta restante
        with self._lock:
            for delta_id, delta in list(self._pending_deltas.items()):
                if not delta.serialized and delta.after_human_compact is not None:
                    self._serialize_delta(delta_id)


# ---------------------------------------------------------------------------
# Instancia global (singleton perezoso)
# ---------------------------------------------------------------------------
_tracker: Optional[HumanFeedbackTracker] = None
_tracker_lock = threading.Lock()


def get_human_feedback_tracker(
    jsonl_path: Optional[str] = None,
) -> HumanFeedbackTracker:
    """Devuelve el tracker global (singleton perezoso, thread-safe)."""
    global _tracker
    with _tracker_lock:
        if _tracker is None:
            _tracker = HumanFeedbackTracker(jsonl_path=jsonl_path)
        return _tracker


def reset_tracker() -> None:
    """Reinicia el tracker global (útil en tests)."""
    global _tracker
    with _tracker_lock:
        if _tracker is not None:
            _tracker.close()
        _tracker = None


__all__ = [
    'HumanFeedbackTracker',
    'PendingHumanDelta',
    'get_human_feedback_tracker',
    'reset_tracker',
    'ACTION_MANUAL_EDIT',
    'ACTION_AI_UNDO_REJECTION',
    'DEFAULT_JSONL_PATH',
]
