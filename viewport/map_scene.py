"""
viewport/map_scene.py
=======================
QGraphicsScene que modela el mapa. Equivalente conceptual al Map + rendering
de tiles de MapCanvas en RME original, pero desacoplado: la escena solo
sabe dibujar tiles y delegar mutaciones al Core (wgl) / validaciones (ph).
Nunca contiene lógica de negocio del editor de mapas; eso vive en el Core.
"""

from __future__ import annotations
import logging
import os
import time
import heapq
from collections import deque
from dataclasses import replace
from typing import Any

from PySide6.QtWidgets import QGraphicsPixmapItem, QGraphicsScene, QGraphicsRectItem, QGraphicsEllipseItem, QGraphicsSimpleTextItem
from PySide6.QtGui import QColor, QBrush, QFont, QImage, QPainter, QPen, QPixmap
from PySide6.QtCore import Qt, QRectF, Signal, QObject, QTimer

from workspace_core.commands import ChangeFloorCommand
from workspace_core.editor.brush_pattern_engine import BrushPatternEngine
from workspace_core.human_feedback_tracker import get_human_feedback_tracker
from workspace_core.interfaces import (
    CoreOperationResult,
    ICoreEngine,
    MapChunk,
    MapEditSnapshot,
    SpriteEntry,
    TileCoord,
    TileState,
)
from workspace_core.rendering.light_field import (
    AMBIENT_LIGHT,
    MAP_GROUND_LAYER,
    MAX_LIGHT_INTENSITY,
    compute_light_field,
)
from workspace_core.rendering.render_context import RenderContext
from workspace_core.rendering.render_engine import RenderEngine
from workspace_core.rendering.tile_renderer import TileRenderResult, create_tile_renderer
from widgets.brush_state import BrushState

TILE_SIZE = 32
CHUNK_SIZE = 64
logger = logging.getLogger("rme_workspace.viewport.map_scene")


def tile_has_paintable_content(state: Any) -> bool:
    """True when a tile can produce any pixels (ground/items/creature/spawn).

    The viewport must not skip creature-only or spawn-only tiles: the
    renderer emits a ``Creature`` command (or a spawn-center ring) for
    them even with no ground. Gating on ground/items alone made
    monsters/NPCs on void tiles silently vanish.
    """
    if state is None:
        return False
    if getattr(state, "ground_id", None) is not None:
        return True
    if getattr(state, "items", ()):
        return True
    if getattr(state, "creature", None) is not None:
        return True
    return getattr(state, "spawn", None) is not None


def _merge_stroke_snapshot(base: MapEditSnapshot, extra: MapEditSnapshot) -> MapEditSnapshot:
    """Une cobertura before-state quedándose con el estado MÁS antiguo por tile.

    El snapshot base es del inicio del gesto; `extra` trae el pre-pintado de
    tiles recién tocados. Conservar el primero garantiza que el undo atómico
    revierte al estado anterior al stroke completo, no a mitad del arrastre.
    undo/redo/validation se heredan del base (inicio del gesto).
    """
    seen: set = set()
    stacks: list = []
    for key, stack in (*base.tile_stacks, *extra.tile_stacks):
        if key not in seen:
            seen.add(key)
            stacks.append((key, stack))
    seen.clear()
    sprites: list = []
    for key, sprite in (*base.sprites, *extra.sprites):
        if key not in seen:
            seen.add(key)
            sprites.append((key, sprite))
    return replace(
        base,
        tile_stacks=tuple(stacks),
        sprites=tuple(sprites),
        changed_chunks=frozenset(base.changed_chunks) | frozenset(extra.changed_chunks),
    )


def _feather_light_field(
    field: list[list[tuple[int, int, int]]], feather: int = 8
) -> list[list[tuple[int, int, int]]]:
    """Funde los bordes del campo a blanco (identidad del multiply).

    Sin esto el rectángulo del overlay deja una franja visible donde el
    ambiente oscuro termina de golpe.
    """
    height = len(field)
    for y, row in enumerate(field):
        width = len(row)
        edge_y = min(y, height - 1 - y, feather)
        for x, (red, green, blue) in enumerate(row):
            edge = min(x, width - 1 - x, edge_y, feather)
            if edge < feather:
                blend = edge / feather
                row[x] = (
                    int(255 + (red - 255) * blend),
                    int(255 + (green - 255) * blend),
                    int(255 + (blue - 255) * blend),
                )
    return field


def _solid_rect_bounds(coords: tuple) -> tuple[int, int, int, int] | None:
    """Bounds (x1, y1, x2, y2) if coords fill a solid rectangle, else None.

    RME draws the selection as one rectangle covering the whole area rather
    than one box per tile; irregular sets keep the per-tile look.
    """
    if not coords:
        return None
    try:
        points = {(int(c.x), int(c.y)) for c in coords}
    except (TypeError, ValueError, AttributeError):
        return None
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    x1, x2, y1, y2 = min(xs), max(xs), min(ys), max(ys)
    if len(points) != (x2 - x1 + 1) * (y2 - y1 + 1):
        return None
    return (x1, y1, x2, y2)


class _LightOverlayItem(QGraphicsPixmapItem):
    """Un solo quad de luz multiplicado (paridad RME light_drawer.draw).

    RME sube UN buffer a 1px por tile y lo dibuja filtrado bilineal sobre el
    viewport con blend DST_COLOR: imposible que salgan cuadrados o franjas
    porque no hay un canvas por tile que recortar. Aquí lo mismo con
    CompositionMode_Multiply sobre el QPixmapItem escalado con suavizado.
    """

    def paint(self, painter, option, widget=None) -> None:
        if self.pixmap().isNull():
            return
        painter.save()
        painter.setCompositionMode(QPainter.CompositionMode_Multiply)
        super().paint(painter, option, widget)
        painter.restore()


class MapScene(QGraphicsScene):
    """Escena del mapa. Emite tile_painted cuando el Core confirma una
    colocación válida, para que la StatusBar y otros widgets reaccionen."""

    tile_painted = Signal(object)  # TileCoord
    selection_changed = Signal(object)
    move_changed = Signal(object)
    clipboard_changed = Signal(object)
    transform_changed = Signal(object)
    delete_changed = Signal(object)
    document_mutated = Signal(object)
    raw_item_selected = Signal(object)
    ground_brush_selected = Signal(object)
    material_brush_selected = Signal(object)
    properties_requested = Signal()

    def __init__(
        self,
        engine: ICoreEngine,
        brush_state: BrushState,
        parent: QObject | None = None,
        services: Any | None = None,
        viewport_controller: Any | None = None,
    ) -> None:
        super().__init__(parent)
        # Paridad RME: el canvas del mapa es negro puro.
        self.setBackgroundBrush(QBrush(QColor("#000000")))
        self._engine = engine
        self._services = services
        self._viewport_controller = viewport_controller
        self._brush_state = brush_state
        self._tile_items: dict[tuple[int, int], QGraphicsRectItem] = {}
        self._pixmap_items: dict[tuple[int, int, int], QGraphicsPixmapItem] = {}
        self._animated_tile_states: dict[tuple[int, int, int], TileState] = {}
        # Last painted (appearance_id, frame) per animated tile. RME's FBO only
        # re-blits on change; here ticks whose frames did not advance (counted
        # loops spent, slow phases, static creatures) skip the composite and
        # the scene update entirely.
        self._animated_tile_frames: dict[tuple[int, int, int], tuple] = {}
        # Fastest phase (ms) per animated tile, for deadline-ordered refresh:
        # 100ms items (burning wall) go before 500ms ones (water/eternal
        # flames) each tick, so short phases never starve behind a dense
        # scene. Plus last clock reading per tile to know what is due.
        self._animated_tile_min_duration: dict[tuple[int, int, int], float] = {}
        self._animated_tile_last_refresh: dict[tuple[int, int, int], int] = {}
        self._animation_deadline_heap: list[tuple[float, tuple[int, int, int]]] = []
        # Appearances animadas con pixmaps ya pre-resueltos. RME sube el atlas
        # a GPU una vez (getHardwareID/getAtlasUVs) y luego solo hace blit por
        # frame; aquí el primer tick decodificaba sheets completas
        # (QPixmap.loadFromData + copy) dentro del timeout y parecía "carga
        # lenta". El set evita repetir el warmup por cada tile visible.
        self._warmed_animation_appearances: set[int] = set()
        self._selection_visual_mode = "normal"
        self._shift_selection_export = False
        self._chunk_cache: dict[tuple[int, int, int], MapChunk] = {}
        self._current_floor = engine.get_current_floor()
        self._layers = {layer.name: layer.visible for layer in engine.get_layers()}
        self._tile_renderer = create_tile_renderer(tile_size=TILE_SIZE)
        self._render_engine = RenderEngine(
            self._request_chunk,
            chunk_size=CHUNK_SIZE,
            max_cached_chunks=96,
            safety_margin_chunks=1,
        )
        self._show_grid = False
        self._show_all_floors = True
        self._render_options: dict[str, bool] = {
            "ghost_higher_floors": False,
            "ghost_items": False,
            "show_shade": True,
            "show_ingame_box": False,
            "show_lights": False,
            "show_light_strength": True,
            "show_items": True,
            "highlight_items": False,
            "show_only_colors": False,
            "only_modified": False,
            "show_tooltips": True,
            "show_npc_names": True,
            "show_hooks": False,
            "show_pickupables": False,
            "show_moveables": False,
            "show_avoidables": False,
        }
        self._overlay_chunk_cache: dict[tuple[int, int, int], MapChunk] = {}
        self._prefetch_target_keys: set[tuple[int, int, int]] = set()
        self._pending_prefetch_keys: list[tuple[int, int, int]] = []
        self._prefetch_timer = QTimer(self)
        self._prefetch_timer.setInterval(1)
        self._prefetch_timer.timeout.connect(self._prefetch_next_chunk)
        # Background chunk extraction (pan fluidity): chunk keys whose
        # data is being parsed off the GUI thread. Painted cells never
        # wait for them; delivery adopts + renders on arrival.
        self._chunk_extractor = None
        self._chunk_in_flight: set[tuple[int, int, int]] = set()
        self._chunk_async_fails: dict[tuple[int, int, int], int] = {}
        self._overlay_target_keys: set[tuple[int, int, int]] = set()
        self._pending_overlay_keys: list[tuple[int, int, int]] = []
        self._overlay_visible_bounds: tuple[int, int, int, int] | None = None
        self._overlay_timer = QTimer(self)
        self._overlay_timer.setInterval(2)
        self._overlay_timer.timeout.connect(self._prefetch_next_overlay_chunk)
        self._progressive_render_timer = QTimer(self)
        # A zero timer can starve the 33ms animation timer while a dense floor
        # is being populated. Give input/animation timers a small scheduling
        # window between batches.
        self._progressive_render_timer.setInterval(4)
        self._progressive_render_timer.timeout.connect(self._render_progressive_batch)
        self._progressive_render_queue: deque[tuple[int, int, TileState | None]] = deque()
        self._progressive_render_context: tuple[tuple[int, int, int, int], set[tuple[int, int, int]], dict] | None = None
        self._animation_timer = QTimer(self)
        # Keep animation work below one GUI frame. Re-rendering every animated
        # stack in one timeout caused visible stutter while panning/scrolling.
        # Animation must not consume half of the GUI frame budget while a map
        # is opening or being panned. Qt's timer is still frequent enough for
        # smooth sprite playback, while the bounded compositor work below
        # yields substantially more often to input and viewport repainting.
        self._animation_timer.setInterval(33)
        # Paridad Remere: pacing estable de frames. El CoarseTimer por
        # defecto se engancha al tick del sistema (~15.6ms en Windows) y
        # dispara a 31/47ms de forma errática (judder visible en agua del
        # floor 7); PreciseTimer mantiene el slot de 33ms reales.
        self._animation_timer.setTimerType(Qt.PreciseTimer)
        self._animation_timer.timeout.connect(self._refresh_animated_tiles)
        # The timer is armed only while the visible scene contains animated
        # tiles. A loaded/static map must have zero animation wakeups.
        self._animation_timer.stop()
        self._animation_cursor = 0
        # Paridad RME (View > Show Preview, tecla L): activa o congela la
        # reproducción de animaciones del mapa. Apagado equivale al idle de
        # RME: la escena cacheada se reutiliza y el timer no avanza frames.
        self._animation_preview_enabled = True
        # Multiplicador del reloj de animación (View > Animation Speed).
        # Escala el elapsed que alimenta frame_at: 2x recorre las fases del
        # cliente al doble de velocidad sin tocar sus duraciones reales.
        self._animation_speed = 1.0
        env_speed = (os.environ.get("RME_ANIMATION_SPEED") or "").strip()
        if env_speed:
            try:
                self._animation_speed = min(8.0, max(0.25, float(env_speed)))
            except ValueError:
                pass
        # Contadores del loop de animación (RME blitea FBO por frame sin
        # fallos parciales; aquí un tile que falle no debe congelar al resto
        # ni perder el cursor round-robin). Visibles en diagnostics.
        self._animation_stats: dict[str, int] = {"ticks": 0, "refreshed": 0, "errors": 0}
        self._paint_stroke_active = False
        self._paint_stroke_brush = None
        self._paint_stroke_center_sensitive = False
        self._paint_stroke_draggable = True
        self._paint_stroke_centers: list[TileCoord] = []
        self._paint_stroke_coords: dict[TileCoord, None] = {}
        # Live-paint (paridad RME): ground-like no estructurales pintan el
        # tile al pasar el cursor, no al soltar; el commit colapsa el undo.
        self._paint_stroke_live = False
        self._paint_stroke_snapshot: MapEditSnapshot | None = None
        # Pasada de luz RME: un solo quad filtrado sobre lo visible (nunca un
        # glow recortado por tile: eso producía cuadrados y franjas).
        self._light_overlay_item = None
        self._light_last_bounds: tuple[int, int, int, int] | None = None
        self._light_last_key: tuple | None = None
        # Light Control (no-RME, opt-in): porcentaje de luz/sombra y si la
        # luz respeta colisiones (paredes/objetos con flag 'unsight').
        # 100/100/False = paridad RME exacta (valores de fábrica).
        self._light_percent: float = 100.0
        self._shadow_percent: float = 100.0
        # Por defecto ON: es la mejora que se pidió (luces que no atraviesan
        # muros); el usuario puede apagarla desde Light Control para volver
        # a la paridad RME pura (radial, sin oclusión).
        self._light_respect_collisions: bool = True
        # RME reconstruye el buffer de luz una vez por frame de GL
        # (source/light_drawer.cpp:36-93), no por cada tile mutado.
        self._light_refresh_timer = QTimer(self)
        self._light_refresh_timer.setSingleShot(True)
        self._light_refresh_timer.setInterval(100)
        self._light_refresh_timer.timeout.connect(self._flush_pending_light_refresh)
        self.document_mutated.connect(self._on_document_mutated_for_lights)
        self._brush_preview_items: list[QGraphicsRectItem] = []
        self._brush_preview_enabled = True
        # Ghost del item/brush activo bajo el cursor (paridad RME: se ve qué
        # se va a pintar antes del click). Un solo pixmap en el tile central;
        # el área del Brush Size la sigue dando el relleno translúcido.
        self._brush_ghost_items: list = []
        self._last_cursor: TileCoord | None = None
        self._last_ghost_tile_id: int | None = None
        # Al seleccionar otro brush/item el preview debe cambiar aunque el
        # mouse no se mueva: re-evaluar sobre el último cursor conocido.
        try:
            brush_state.sprite_changed.connect(lambda _s: self.refresh_brush_preview())
            brush_state.brush_size_changed.connect(lambda _s: self.refresh_brush_preview())
            brush_type_signal = getattr(brush_state, "brush_type_changed", None)
            if brush_type_signal is not None:
                brush_type_signal.connect(lambda _t: self.refresh_brush_preview())
        except Exception:
            pass
        self._selection_overlay_items: list[QGraphicsRectItem] = []
        self._semantic_selection_overlay_items: list[QGraphicsRectItem] = []
        self._spawn_preview_items: list[QGraphicsEllipseItem] = []
        self._move_preview_items: list[QGraphicsRectItem] = []
        self._paste_preview_items: list[QGraphicsRectItem] = []
        self._transform_preview_items: list[QGraphicsRectItem] = []
        self._delete_preview_items: list[QGraphicsRectItem] = []
        self._render_indicator_items: dict[tuple[int, int, int], QGraphicsRectItem] = {}
        self._shade_overlay_items: dict[tuple[int, int, int], QGraphicsRectItem] = {}
        self._npc_name_items: dict[tuple[int, int, int], list] = {}
        self._client_box_item: QGraphicsRectItem | None = None
        self._ai_diff_items: list[QGraphicsRectItem] = []
        self._ai_review_block_items: list[QGraphicsRectItem] = []
        self._critic_items: list[QGraphicsRectItem] = []
        self._ai_visual_diff = None
        self._last_preview_valid = False
        self._render_diagnostics: list[str] = []
        # Last view-driven region, used as the repaint fallback when callers
        # (render-option toggles, floor/layer switches) request a full
        # re-render without explicit bounds. The engine anchor moves on every
        # 1x1 tile lookup (tooltip hovers, brush previews), so it must not
        # decide what the viewport repaints or the viewed region goes black.
        self._last_visible_bounds: tuple[int, int, int, int] | None = None
        self._render_stats: dict[str, Any] = {
            "chunks_requested": 0,
            "chunks_loaded": 0,
            "tiles_rendered": 0,
            "empty_chunks": 0,
            "render_time_ms": 0.0,
            "cache_hits": 0,
            "cache_misses": 0,
            "current_floor": self._current_floor,
            "visible_bounds": engine.get_visible_bounds(),
            "asset_failures": 0,
            "cache_evictions": 0,
            "dirty_regions": 0,
            "fps": 0.0,
            "memory_budget_chunks": 64,
            "anim_tick_ema_ms": 0.0,
            "anim_tick_max_ms": 0.0,
            "anim_over_budget_ticks": 0,
            "anim_probe_skipped": 0,
            "anim_reblit_ok": 0,
            "anim_cell_fallback": 0,
        }

        # Do not block QMainWindow construction on the first 4K-tile render.
        # Qt can show the editor shell first, then populate the viewport on
        # the next event-loop turn while the progressive Core warms up.
        QTimer.singleShot(0, self.render_visible_chunks)

    # -- construcción de la grilla base ---------------------------------
    def _build_grid(self) -> None:
        self.render_visible_chunks()

    def render_visible_chunks(self, bounds: tuple[int, int, int, int] | None = None) -> None:
        if self._progressive_render_timer.isActive():
            self._progressive_render_timer.stop()
            self._progressive_render_queue.clear()
            self._progressive_render_context = None
        started = time.perf_counter()
        if bounds is None:
            bounds = self._last_visible_bounds or self._engine.get_visible_bounds()
        min_x, min_y, max_x, max_y = bounds
        map_min_x, map_min_y, map_max_x, map_max_y = self._engine.get_map_bounds()
        min_x = max(min_x, map_min_x)
        min_y = max(min_y, map_min_y)
        max_x = min(max_x, map_max_x)
        max_y = min(max_y, map_max_y)
        if max_x <= min_x or max_y <= min_y:
            max_x = min(map_max_x, min_x + CHUNK_SIZE)
            max_y = min(map_max_y, min_y + CHUNK_SIZE)

        tiles_before = self._render_stats["tiles_rendered"]
        visible_bounds = (min_x, min_y, max_x, max_y)
        self._last_visible_bounds = visible_bounds
        previous_chunks = dict(self._chunk_cache)
        primary_keys = set(
            self._render_engine.visible_chunks.chunk_keys_for_bounds(
                visible_bounds, self._current_floor, margin_chunks=0
            )
        )
        target_keys = set(
            self._render_engine.visible_chunks.chunk_keys_for_bounds(
                visible_bounds, self._current_floor
            )
        )
        self._request_missing_chunks_async(primary_keys)
        chunks = self._render_engine.load_visible(
            visible_bounds,
            self._current_floor,
            margin_chunks=0,
            retain_only=False,
        )
        primary_chunks = {
            (chunk.x // CHUNK_SIZE, chunk.y // CHUNK_SIZE, chunk.z): chunk
            for chunk in chunks
        }
        current_chunks = {
            key: chunk for key, chunk in previous_chunks.items() if key in target_keys
        }
        current_chunks.update(primary_chunks)
        new_chunk_keys = primary_keys - set(previous_chunks)
        pending_queue: list[tuple[int, int, TileState | None]] = []
        for key in primary_keys:
            chunk = primary_chunks[key]
            only_missing = key not in new_chunk_keys
            states = {(state.coord.x, state.coord.y): state for state in chunk.tiles}
            x1, y1, x2, y2 = visible_bounds
            for gy in range(max(chunk.y, y1), min(chunk.y + chunk.height, y2)):
                for gx in range(max(chunk.x, x1), min(chunk.x + chunk.width, x2)):
                    state = states.get((gx, gy))
                    if only_missing and state is not None and (gx, gy, state.coord.z) in self._pixmap_items:
                        continue
                    if self._show_grid or state is not None:
                        pending_queue.append((gx, gy, state))
        if len(pending_queue) > 300:
            self._chunk_cache = current_chunks
            self._progressive_render_queue = deque(pending_queue)
            self._progressive_render_context = (visible_bounds, target_keys, previous_chunks)
            self._render_stats["progressive_render_pending"] = len(pending_queue)
            self.setSceneRect(
                map_min_x * TILE_SIZE,
                map_min_y * TILE_SIZE,
                (map_max_x - map_min_x) * TILE_SIZE,
                (map_max_y - map_min_y) * TILE_SIZE,
            )
            self._progressive_render_timer.start()
            return
        for key in primary_keys:
            chunk = primary_chunks[key]
            if key in new_chunk_keys and not chunk.tiles and key not in self._chunk_in_flight:
                self._render_diagnostics.append(
                    f"empty chunk rendered: x={chunk.x} y={chunk.y} z={chunk.z} w={chunk.width} h={chunk.height}"
                )
            # Render only the part currently visible. A 64x64 chunk can
            # contain 4096 tiles while the viewport normally exposes only a
            # few hundred; rendering the hidden remainder made panning and
            # floor changes block the GUI thread unnecessarily.
            self._render_chunk(
                chunk,
                visible_bounds=visible_bounds,
                only_missing=key not in new_chunk_keys,
            )
        self._remove_outdated_chunks(target_keys, previous_chunks)
        self._chunk_cache = current_chunks
        self._schedule_prefetch(target_keys - set(current_chunks))
        self._schedule_visible_floor_overlays(visible_bounds)

        self.setSceneRect(
            map_min_x * TILE_SIZE,
            map_min_y * TILE_SIZE,
            (map_max_x - map_min_x) * TILE_SIZE,
            (map_max_y - map_min_y) * TILE_SIZE,
        )
        engine_stats = self._render_engine.stats()
        self._render_stats.update(engine_stats)
        self._render_stats["render_time_ms"] = round((time.perf_counter() - started) * 1000, 3)
        self._render_stats["current_floor"] = self._current_floor
        self._render_stats["visible_bounds"] = visible_bounds
        self._render_stats["loaded_chunk_keys"] = tuple(self._render_engine.cache.keys())
        self._render_stats["asset_failures"] = len(self._tile_renderer.diagnostics())
        if self._viewport_controller is not None:
            self._viewport_controller.set_visible_bounds(visible_bounds)
            self._viewport_controller.update_render_stats(self.render_stats())
        if new_chunk_keys and self._render_stats["tiles_rendered"] == tiles_before:
            self._render_diagnostics.append(
                f"no tile pixmaps rendered for bounds {visible_bounds} z={self._current_floor}"
            )
        # Poda siempre tras renderizar (no solo al panear): la carga
        # inicial registra el chunk completo y sin esto el registry queda
        # en ~5000 tiles contra ~800 visibles (tick imposible, fases lentas).
        self._prune_animated_tiles(visible_bounds)

    def _render_progressive_batch(self) -> None:
        """Paint a bounded tile batch so map opening never monopolizes Qt."""
        queue = self._progressive_render_queue
        for _ in range(96):
            if not queue:
                break
            x, y, state = queue.popleft()
            self._render_cell(x, y, state)
        if queue:
            return
        self._progressive_render_timer.stop()
        context = self._progressive_render_context
        self._progressive_render_context = None
        if context is None:
            return
        visible_bounds, target_keys, previous_chunks = context
        self._remove_outdated_chunks(target_keys, previous_chunks)
        self._chunk_cache = {
            key: chunk for key, chunk in self._chunk_cache.items() if key in target_keys
        }
        self._schedule_prefetch(target_keys - set(self._chunk_cache))
        self._schedule_visible_floor_overlays(visible_bounds)
        self._prune_animated_tiles(visible_bounds)
        self._render_stats["progressive_render_pending"] = 0


    def _schedule_prefetch(self, keys: set[tuple[int, int, int]]) -> None:
        self._prefetch_target_keys = set(keys) | set(self._chunk_cache)
        self._pending_prefetch_keys = sorted(keys)
        if self._pending_prefetch_keys:
            self._prefetch_timer.start()
        else:
            self._prefetch_timer.stop()

    def _ensure_chunk_extractor(self):
        """Lazily own the background extractor (wired once)."""
        extractor = self._chunk_extractor
        if extractor is not None:
            return extractor
        from viewport.chunk_extractor import ChunkExtractor

        extractor = ChunkExtractor()
        extractor.chunk_ready.connect(self._on_async_chunk)
        extractor.chunk_failed.connect(self._on_async_chunk_failed)
        try:
            from PySide6.QtWidgets import QApplication

            app = QApplication.instance()
            if app is not None:
                app.aboutToQuit.connect(extractor.shutdown)
        except Exception:
            pass
        self._chunk_extractor = extractor
        return extractor

    def _async_job_for_key(self, key: tuple[int, int, int]) -> dict | None:
        """Extraction job spec, or None when the sync path must serve it."""
        try:
            adapter = self._services.adapter
        except Exception:
            return None
        plan = getattr(adapter, "async_extract_spec", None)
        if not callable(plan):
            return None
        try:
            x, y, z, width, height = self._render_engine.visible_chunks.chunk_rect(key)
            spec = plan(x, y, z, width, height)
        except Exception:
            return None
        if not isinstance(spec, dict) or not spec.get("path"):
            return None
        return {
            "path": str(spec["path"]),
            "areas": list(spec.get("areas", ()) or ()),
            "x": x, "y": y, "z": z, "width": width, "height": height,
            "max_tiles": int(spec.get("max_tiles", max(width * height, 1))),
        }

    def _request_missing_chunks_async(self, keys: set[tuple[int, int, int]]) -> None:
        """Submit uncached chunks to the worker with empty placeholders.

        Placeholders hit the render-engine cache instantly, so the pan
        tick paints everything already available and returns; the worker
        delivery adopts the real tiles and paints the missing cells.
        """
        if not keys:
            return
        try:
            extractor = self._ensure_chunk_extractor()
        except Exception:
            return
        for key in sorted(keys):
            if self._render_engine.cache.get(key) is not None:
                continue
            if key in self._chunk_in_flight:
                continue
            if self._chunk_async_fails.get(key, 0) >= 2:
                continue
            try:
                x, y, z, width, height = self._render_engine.visible_chunks.chunk_rect(key)
                job = self._async_job_for_key(key)
            except Exception:
                continue
            if job is None:
                continue
            try:
                submitted = extractor.submit(key, job, priority=True)
            except Exception:
                continue
            if not submitted:
                continue
            self._chunk_in_flight.add(key)
            try:
                self._render_engine.cache.set(key, MapChunk(x, y, z, width, height, ()), keys)
            except Exception:
                pass

    def _adopt_async_tiles(self, key: tuple[int, int, int], raw_tiles: list) -> None:
        """Wrap worker tiles on the GUI thread (sync-path identical)."""
        try:
            x, y, z, width, height = self._render_engine.visible_chunks.chunk_rect(key)
        except Exception:
            return
        try:
            adapter = self._services.adapter
            adopt = getattr(adapter, "adopt_raw_tiles", None)
            if callable(adopt):
                chunk = adopt(x, y, z, width, height, raw_tiles)
            else:
                chunk = self._services.map.get_map_chunk(x, y, z, width, height)
        except Exception as exc:
            self._render_diagnostics.append(f"async adopt failed for {key}: {exc}")
            return
        try:
            self._render_engine.cache.set(key, chunk, {key})
        except Exception:
            pass
        self._chunk_cache[key] = chunk

    def _on_async_chunk(self, key: tuple, raw_tiles: list) -> None:
        key = tuple(key)
        self._chunk_in_flight.discard(key)
        self._adopt_async_tiles(key, raw_tiles or [])
        bounds = self._last_visible_bounds
        if bounds is None:
            return
        chunk = self._chunk_cache.get(key)
        if chunk is None:
            return
        try:
            self._render_chunk(chunk, visible_bounds=bounds, only_missing=True)
        except Exception as exc:
            self._render_diagnostics.append(f"async paint failed for {key}: {exc}")

    def _on_async_chunk_failed(self, key: tuple, message: str) -> None:
        key = tuple(key)
        self._chunk_in_flight.discard(key)
        fails = self._chunk_async_fails.get(key, 0) + 1
        self._chunk_async_fails[key] = fails
        if fails == 1:
            # Next pass falls back to the synchronous path (which raises
            # through the usual diagnostics when the data is truly broken).
            self._render_diagnostics.append(f"async chunk failed for {key}: {message}")

    def _prefetch_next_chunk(self) -> None:
        if not self._pending_prefetch_keys:
            self._prefetch_timer.stop()
            return
        key = self._pending_prefetch_keys.pop(0)
        if key not in self._prefetch_target_keys or key[2] != self._current_floor:
            return
        if self._render_engine.cache.get(key) is not None:
            chunk = self._render_engine.cache.get(key)
            self._chunk_cache[key] = chunk
            self._render_chunk(chunk)
            return
        # Extraction (the seconds-long part) goes to the worker; delivery
        # caches the chunk and paints whatever intersects the view then.
        if key in self._chunk_in_flight:
            return
        try:
            extractor = self._ensure_chunk_extractor()
            job = self._async_job_for_key(key)
        except Exception:
            return
        if job is None:
            return
        try:
            submitted = extractor.submit(key, job, priority=False)
        except Exception:
            return
        if submitted:
            self._chunk_in_flight.add(key)

    def _request_chunk(self, x: int, y: int, z: int, width: int, height: int) -> MapChunk:
        if self._services is not None:
            return self._services.map.get_map_chunk(x, y, z, width, height)
        return self._engine.get_map_chunk(x, y, z, width, height)

    def tile_stack_at(self, x: int, y: int):
        return self._services.map.get_tile_stack(x, y, self._current_floor)

    @staticmethod
    def top_item_id(stack) -> int | None:
        items = tuple(getattr(stack, "items", ()) or ())
        value = items[-1] if items else getattr(stack, "ground_id", None)
        if isinstance(value, dict):
            # Los tres esquemas vistos en el repo (metadata_editor.py:64,
            # controller.py:914): "id", "item_id" (editor) y "itemid"
            # (importador OTBM certificado). Sin "itemid", muros/puertas
            # importados devolvian None y el menu perdia Select RAW.
            value = value.get("id") or value.get("item_id") or value.get("itemid")
        else:
            value = (getattr(value, "id", None) or getattr(value, "item_id", None)
                     or getattr(value, "itemid", None) or value)
        try:
            return int(value)
        except (TypeError, ValueError):
            return None

    def item_name(self, item_id: int | None) -> str:
        resolver = getattr(self._engine, "item_name_for_id", None)
        return str(resolver(item_id) if callable(resolver) else f"Item {item_id}")

    def select_raw_item(self, item_id: int | None) -> bool:
        if item_id is None or self._services is None:
            return False
        # The id belongs to a real tile item, so Select RAW stays available even
        # when the active appearance pack does not list it (RME parity).
        entry = self._services.editor.brush_database.raw_entry_for_item_id(
            item_id, allow_unknown=True
        )
        if entry is None:
            return False
        if any(
            "outside active appearance pack" in str(value)
            for value in getattr(entry, "diagnostics", ()) or ()
        ):
            self._render_diagnostics.append(
                f"select_raw: {getattr(entry, 'name', item_id)} outside active appearance pack"
            )
        self._services.editor.palette_manager.select_brush(entry.id, entry)
        self._brush_state.set_palette_entry(entry)
        self.set_active_tool("brush")
        self.raw_item_selected.emit(entry)
        return True

    def can_select_raw_item(self, item_id: int | None) -> bool:
        return bool(
            self._services is not None
            and item_id is not None
            and self._services.editor.brush_database.raw_entry_for_item_id(
                item_id, allow_unknown=True
            ) is not None
        )

    def select_ground_brush(self, item_id: int | None) -> bool:
        """Resolve the owning GroundBrush, mirroring RME's context action."""
        if item_id is None or self._services is None:
            return False
        database = self._services.editor.brush_database
        definition = database.ground_brush_for_item_id(item_id)
        if definition is None:
            return False
        entry = database.entry_from_brush(definition)
        self._services.editor.palette_manager.select_brush(entry.id, entry)
        self._brush_state.set_palette_entry(entry)
        self.set_active_tool("brush")
        self.ground_brush_selected.emit(entry)
        return True

    def can_select_ground_brush(self, item_id: int | None) -> bool:
        return bool(
            self._services is not None
            and self._services.editor.brush_database.ground_brush_for_item_id(item_id) is not None
        )

    def select_material_brush(self, item_id: int | None, brush_types: tuple[str, ...]) -> bool:
        if item_id is None or self._services is None:
            return False
        database = self._services.editor.brush_database
        definition = database.material_brush_for_item_id(item_id, brush_types)
        if definition is None:
            return False
        entry = database.entry_from_brush(definition)
        self._services.editor.palette_manager.select_brush(entry.id, entry)
        self._brush_state.set_palette_entry(entry)
        self.set_active_tool("brush")
        self.material_brush_selected.emit(entry)
        return True

    def can_select_material_brush(self, item_id: int | None, brush_types: tuple[str, ...]) -> bool:
        return bool(
            self._services is not None
            and self._services.editor.brush_database.material_brush_for_item_id(item_id, brush_types) is not None
        )

    @staticmethod
    def creature_of(stack) -> dict | None:
        """Creature record of one tile (dict shape from OTBM/sidecars)."""
        creature = getattr(stack, "creature", None)
        return creature if isinstance(creature, dict) else None

    def can_select_creature_brush(self, creature) -> bool:
        if not isinstance(creature, dict):
            return False
        name = str(creature.get("name") or "").strip()
        kind = str(creature.get("kind", "monster")).strip().casefold()
        return bool(name) and kind in {"monster", "npc"} and self._services is not None

    def select_creature_brush(self, creature) -> bool:
        """RME parity: right-click Select Npc/Monster arms the entity brush."""
        if not self.can_select_creature_brush(creature):
            return False
        kind = str(creature.get("kind", "monster")).strip().casefold()
        kind = "npc" if kind == "npc" else "monster"
        self._brush_state.set_entity_brush(kind, str(creature.get("name") or "").strip(), False)
        self.set_active_tool("brush")
        return True

    def update_creature_properties(self, x: int, y: int, *, spawntime=None, direction=None):
        """Apply Npc/Monster Properties edits (RME Npc Properties parity).

        Mirrors controller.update_monster_spawn_time: snapshot, replace the
        creature/spawn dicts on the tile stack, commit as one transaction,
        then repaint the tile. Spawntime rides both records (brush engine
        writes it on each); direction rides the creature record (Tibia
        NORTH=0 EAST=1 SOUTH=2 WEST=3, see creature_look.CreatureLook).
        """
        from dataclasses import replace as _replace

        from workspace_core.interfaces import CoreOperationResult, TileCoord

        if self._services is None:
            return CoreOperationResult(False, "No map services available")
        try:
            coord = TileCoord(int(x), int(y), int(self._current_floor))
        except (TypeError, ValueError):
            return CoreOperationResult(False, "Invalid tile coordinates")
        try:
            stack = self._services.map.get_tile_stack(coord.x, coord.y, coord.z)
        except Exception as exc:
            return CoreOperationResult(False, f"Cannot read tile: {exc}")
        creature = self.creature_of(stack)
        spawn = getattr(stack, "spawn", None)
        if creature is None and not isinstance(spawn, dict):
            return CoreOperationResult(False, "No creature or spawn on this tile")
        try:
            new_spawntime = None
            if spawntime is not None:
                new_spawntime = min(3600, max(1, int(spawntime)))
            new_direction = None
            if direction is not None:
                new_direction = int(direction) % 4
        except (TypeError, ValueError):
            return CoreOperationResult(False, "Invalid creature properties")
        checkpoint = self._services.map.capture_edit_snapshot((coord,))
        if not checkpoint.ok:
            return checkpoint
        new_creature = dict(creature) if creature is not None else None
        new_spawn = dict(spawn) if isinstance(spawn, dict) else None
        if new_spawntime is not None:
            if new_creature is not None:
                new_creature["spawntime"] = new_spawntime
            if new_spawn is not None:
                new_spawn["spawntime"] = new_spawntime
        if new_direction is not None and new_creature is not None:
            new_creature["direction"] = new_direction
        result = self._services.map.replace_tile_stack(
            _replace(stack, creature=new_creature, spawn=new_spawn)
        )
        if not result.ok:
            return result
        committed = self._services.map.commit_edit_transaction(
            checkpoint.payload, "Creature properties"
        )
        if not committed.ok:
            return committed
        try:
            self.invalidate_changed_chunks((coord,))
        except Exception:
            pass
        return CoreOperationResult(True, "Creature properties updated", (coord,))

    def _replace_stack_item_id(self, x: int, y: int, old_id: int, new_id: int, label: str):
        """Swap one item id on the cursor tile (door toggle / rotate).

        Same atomic pattern as update_creature_properties: snapshot, swap
        the top matching entry preserving its record shape, replace, commit,
        repaint. Returns the CoreOperationResult.
        """
        from dataclasses import replace as _replace

        from workspace_core.interfaces import CoreOperationResult, TileCoord

        if self._services is None:
            return CoreOperationResult(False, "No map services available")
        try:
            coord = TileCoord(int(x), int(y), int(self._current_floor))
        except (TypeError, ValueError):
            return CoreOperationResult(False, "Invalid tile coordinates")
        try:
            stack = self._services.map.get_tile_stack(coord.x, coord.y, coord.z)
        except Exception as exc:
            return CoreOperationResult(False, f"Cannot read tile: {exc}")
        items = list(getattr(stack, "items", ()) or ())
        swapped = False
        rebuilt: list = []
        for value in reversed(items):
            item_id = self.top_item_id(
                type("S", (), {"ground_id": None, "items": (value,)})()
            )
            if not swapped and item_id == int(old_id):
                if isinstance(value, dict):
                    key = next(
                        (k for k in ("id", "item_id", "itemid") if k in value),
                        "id",
                    )
                    entry = dict(value)
                    entry[key] = int(new_id)
                    rebuilt.append(entry)
                elif isinstance(value, int):
                    rebuilt.append(int(new_id))
                else:
                    rebuilt.append(value)
                swapped = True
            else:
                rebuilt.append(value)
        if not swapped:
            return CoreOperationResult(False, "Item no longer on this tile")
        rebuilt.reverse()
        checkpoint = self._services.map.capture_edit_snapshot((coord,))
        if not checkpoint.ok:
            return checkpoint
        result = self._services.map.replace_tile_stack(
            _replace(stack, items=tuple(rebuilt))
        )
        if not result.ok:
            return result
        committed = self._services.map.commit_edit_transaction(
            checkpoint.payload, label
        )
        if not committed.ok:
            return committed
        try:
            self.invalidate_changed_chunks((coord,))
        except Exception:
            pass
        return CoreOperationResult(True, f"{label}: {old_id} -> {new_id}", (coord,))

    def is_door_item(self, item_id: int | None) -> bool:
        if item_id is None or self._services is None:
            return False
        try:
            return bool(self._services.editor.brush_database.is_door_item(item_id))
        except (TypeError, ValueError, AttributeError):
            return False

    def door_is_open(self, item_id: int | None) -> bool | None:
        if item_id is None or self._services is None:
            return None
        try:
            return self._services.editor.brush_database.door_open_state(item_id)
        except (TypeError, ValueError, AttributeError):
            return None

    def switch_door_at(self, x: int, y: int):
        """RME MapCanvas::OnSwitchDoor parity: toggle open/closed variant."""
        if self._services is None:
            from workspace_core.interfaces import CoreOperationResult

            return CoreOperationResult(False, "No map services available")
        stack = None
        try:
            stack = self.tile_stack_at(x, y)
        except Exception:
            stack = None
        item_id = self.top_item_id(stack)
        if not self.is_door_item(item_id):
            from workspace_core.interfaces import CoreOperationResult

            return CoreOperationResult(False, "No door on this tile")
        try:
            target = self._services.editor.brush_database.resolve_door_toggle(item_id)
        except (TypeError, ValueError, AttributeError):
            target = None
        if target is None:
            from workspace_core.interfaces import CoreOperationResult

            return CoreOperationResult(False, "This door has no open/closed counterpart")
        return self._replace_stack_item_id(x, y, int(item_id), int(target), "Switch door")

    def can_rotate_item(self, item_id: int | None) -> bool:
        """RME isRoteable parity: appearances "rotate" flag + rotateto target."""
        if item_id is None or self._services is None:
            return False
        try:
            target = self._services.editor.brush_database.rotate_target_for_item_id(item_id)
        except (TypeError, ValueError, AttributeError):
            return False
        return target is not None

    def rotate_item_at(self, x: int, y: int):
        """RME MapCanvas::OnRotateItem parity: swap id to its rotateTo."""
        if self._services is None:
            from workspace_core.interfaces import CoreOperationResult

            return CoreOperationResult(False, "No map services available")
        stack = None
        try:
            stack = self.tile_stack_at(x, y)
        except Exception:
            stack = None
        item_id = self.top_item_id(stack)
        try:
            target = self._services.editor.brush_database.rotate_target_for_item_id(item_id)
        except (TypeError, ValueError, AttributeError):
            target = None
        if target is None:
            from workspace_core.interfaces import CoreOperationResult

            return CoreOperationResult(False, "This item cannot rotate")
        return self._replace_stack_item_id(x, y, int(item_id), int(target), "Rotate item")

    def can_select_house(self, stack) -> bool:
        if stack is None or self._services is None:
            return False
        try:
            return int(getattr(stack, "house_id", None) or 0) > 0
        except (TypeError, ValueError):
            return False

    def select_house(self, stack) -> bool:
        """RME OnSelectHouseBrush parity: arm the house tool with this house."""
        if not self.can_select_house(stack):
            return False
        try:
            house_id = int(getattr(stack, "house_id", None) or 0)
            self._brush_state.set_semantic_context(f"house:{house_id}")
            self._brush_state.set_brush_type("house")
            self.set_active_tool("brush")
            return True
        except (TypeError, ValueError, AttributeError):
            return False

    def select_context_tile(self, x: int, y: int) -> None:
        state = self._selection_controller().set_selection(
            (TileCoord(x, y, self._current_floor),), self._current_floor
        )
        self.set_selection_overlay(state.selected_tiles)
        self.selection_changed.emit(state)

    def selection_state(self):
        return self._selection_controller().get_selection_state()

    def clipboard_has_data(self) -> bool:
        return bool(self._clipboard_engine().buffer.has_data)

    @staticmethod
    def stack_has_properties(stack) -> bool:
        if stack is None:
            return False
        return bool(
            getattr(stack, "ground_id", None) is not None
            or tuple(getattr(stack, "items", ()) or ())
            or getattr(stack, "creature", None) is not None
            or getattr(stack, "spawn", None) is not None
            or getattr(stack, "house_id", None) is not None
            or getattr(stack, "zone", None) is not None
        )

    def request_properties_at(self, x: int, y: int) -> None:
        self.select_context_tile(x, y)
        self.properties_requested.emit()

    def _render_chunk(
        self,
        chunk: MapChunk,
        visible_bounds: tuple[int, int, int, int] | None = None,
        only_missing: bool = False,
    ) -> None:
        states = {(state.coord.x, state.coord.y): state for state in chunk.tiles}
        if visible_bounds is not None:
            x1, y1, x2, y2 = visible_bounds
            states = {
                key: state
                for key, state in states.items()
                if x1 <= key[0] < x2 and y1 <= key[1] < y2
            }
        if not self._show_grid:
            for state in states.values():
                if only_missing and (state.coord.x, state.coord.y, state.coord.z) in self._pixmap_items:
                    continue
                self._render_cell(state.coord.x, state.coord.y, state)
            return
        start_x = chunk.x if visible_bounds is None else max(chunk.x, visible_bounds[0])
        start_y = chunk.y if visible_bounds is None else max(chunk.y, visible_bounds[1])
        end_x = chunk.x + chunk.width if visible_bounds is None else min(chunk.x + chunk.width, visible_bounds[2])
        end_y = chunk.y + chunk.height if visible_bounds is None else min(chunk.y + chunk.height, visible_bounds[3])
        for gy in range(start_y, end_y):
            for gx in range(start_x, end_x):
                state = states.get((gx, gy))
                if only_missing and state is not None and (gx, gy, state.coord.z) in self._pixmap_items:
                    continue
                self._render_cell(gx, gy, state)

    def _render_cell(
        self,
        grid_x: int,
        grid_y: int,
        state: TileState | None = None,
        *,
        track_animation: bool = True,
    ) -> None:
        tile_key = (grid_x, grid_y)
        pixmap_key = (grid_x, grid_y, self._current_floor)
        animated_key = (grid_x, grid_y, self._current_floor)
        if state is not None and track_animation:
            resolver = getattr(self._tile_renderer, "appearance_resolver", None)
            ids = [getattr(state, "ground_id", None)]
            for value in tuple(getattr(state, "items", ()) or ()):
                if isinstance(value, dict):
                    value = value.get("id") or value.get("item_id")
                else:
                    value = getattr(value, "id", value)
                ids.append(value)
            animated = resolver is not None and any(
                (appearance := resolver.resolve(item_id)) is not None
                and int(getattr(appearance, "animation_frames", 1)) > 1
                for item_id in ids if item_id is not None
            )
            if not animated and getattr(state, "creature", None) is not None:
                checker = getattr(self._tile_renderer, "creature_is_animated", None)
                animated = checker(getattr(state, "creature")) if callable(checker) else True
            if animated and self._animation_preview_enabled:
                self._animated_tile_states[animated_key] = state
                self._animated_tile_min_duration[animated_key] = (
                    self._fastest_phase_ms(ids, resolver, state)
                )
                deadline = self._animation_clock_ms() + self._animated_tile_min_duration[animated_key] * 0.75
                heapq.heappush(self._animation_deadline_heap, (deadline, animated_key))
                # Seed the frame record with what was just painted: the first
                # timer tick then skips unchanged tiles instead of
                # re-rendering the whole registry (first-tick storm that
                # froze panning on water maps).
                probe = getattr(self._tile_renderer, "animated_frames", None)
                if callable(probe):
                    try:
                        recorded = probe(state, self._animation_clock_ms())
                        if recorded is not None:
                            self._animated_tile_frames[animated_key] = recorded
                    except Exception:
                        pass
                self._warm_animated_sprites(state, ids)
                if not self._animation_timer.isActive():
                    self._animation_timer.start()
            else:
                self._animated_tile_states.pop(animated_key, None)
                self._animated_tile_frames.pop(animated_key, None)
                self._animated_tile_min_duration.pop(animated_key, None)
                self._animated_tile_last_refresh.pop(animated_key, None)
                self._animation_deadline_heap = [
                    entry for entry in self._animation_deadline_heap if entry[1] != animated_key
                ]
                heapq.heapify(self._animation_deadline_heap)
        elif state is None:
            # Limpieza real (el refresh del timer re-renderiza con
            # track_animation=False pero debe conservar el registro o la
            # animación se congelaría tras el primer tick).
            self._animated_tile_states.pop(animated_key, None)
            self._animated_tile_frames.pop(animated_key, None)
            self._animated_tile_min_duration.pop(animated_key, None)
            self._animated_tile_last_refresh.pop(animated_key, None)
        item = self._tile_items.get(tile_key)
        if self._show_grid:
            if item is None:
                rect = QRectF(grid_x * TILE_SIZE, grid_y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
                item = QGraphicsRectItem(rect)
                self.addItem(item)
                self._tile_items[tile_key] = item
            item.setPen(QPen(QColor("#33392f"), 0.5))
        elif item is not None:
            self.removeItem(item)
            self._tile_items.pop(tile_key, None)
            item = None
        if state and tile_has_paintable_content(state):
            result = self._render_tile_result(state)
            if item is not None:
                item.setBrush(QBrush())
            self._apply_render_result(state, result)
        else:
            stale = self._pixmap_items.pop(pixmap_key, None)
            if stale is not None:
                self.removeItem(stale)
            if item is not None:
                item.setBrush(QBrush(QColor("#000000")))

    def _animation_context(self) -> RenderContext:
        # The Layers dock owns Ground/Items/Monsters/NPCs visibility; the render
        # options own show_items as a master switch. Both must agree or the
        # dock appears to do nothing (items repaint identically).
        layers = self._layers
        return RenderContext(
            floor=self._current_floor,
            show_grid=False,
            show_validation_overlay=layers.get("Validation overlay", False),
            show_walkability_overlay=layers.get("Collision/Walkability overlay", False),
            transparent_floors=self._render_options["ghost_higher_floors"],
            floor_fade=0.45 if self._render_options["ghost_higher_floors"] else 1.0,
            transparent_items=self._render_options["ghost_items"],
            show_shade=self._render_options["show_shade"],
            show_ingame_box=self._render_options["show_ingame_box"],
            show_lights=self._render_options["show_lights"],
            show_light_strength=self._render_options["show_light_strength"],
            show_items=self._render_options["show_items"] and layers.get("Items", True),
            show_ground=layers.get("Ground", True),
            show_monsters=layers.get("Monsters", True),
            show_npcs=layers.get("NPCs", True),
            show_monster_spawns=layers.get("Monster Spawns", True),
            show_npc_spawns=layers.get("NPC Spawns", True),
            show_npc_names=self._render_options["show_npc_names"],
            show_houses=layers.get("Houses", True),
            # Paridad RME: show_special_tiles cubre PZ/PVP/NOLOGOUT/NOPVP/zones.
            # Waypoints es capa propia de marcadores; exigir Waypoints AND Zones
            # hacía que apagar Waypoints ocultara PZ por sorpresa. El tinte PZ
            # sigue solo a Zones (View > Show special apaga ambas a la vez).
            show_special=layers.get("Zones", True),
            highlight_items=self._render_options["highlight_items"],
            show_only_colors=self._render_options["show_only_colors"],
            show_only_modified=self._render_options["only_modified"],
            show_tooltips=self._render_options["show_tooltips"],
            show_hooks=self._render_options["show_hooks"],
            show_pickupables=self._render_options["show_pickupables"],
            show_moveables=self._render_options["show_moveables"],
            show_avoidables=self._render_options["show_avoidables"],
            elapsed_ms=self._animation_clock_ms(),
        )

    def _render_tile_result(self, state: TileState) -> TileRenderResult:
        render = getattr(self._tile_renderer, "render", None)
        if not callable(render):
            raise TypeError("MapScene requires a TileRenderer-compatible render() method")
        return render(state, self._animation_context())

    def _fastest_phase_ms(self, ids: list, resolver, state: TileState) -> float:
        """Shortest animation phase (ms) across the tile's layers.

        Drives deadline-ordered refresh: tiles whose frame changes every
        100ms sort before 500ms ones. Creatures advance on a 100ms
        sentinel (see TileRenderer.animated_frames); unknown defaults to
        500ms (legacy frame duration).
        """
        best: float | None = None
        anim_resolver = getattr(self._tile_renderer, "animation_resolver", None)
        if anim_resolver is not None and resolver is not None:
            for item_id in ids:
                if item_id is None:
                    continue
                try:
                    appearance = resolver.resolve(item_id)
                except Exception:
                    continue
                if appearance is None:
                    continue
                try:
                    frames = anim_resolver.frames_for(appearance, 0)
                except Exception:
                    continue
                if frames:
                    fastest = min(float(frame.duration_ms) for frame in frames)
                    best = fastest if best is None else min(best, fastest)
        if best is None:
            creature = getattr(state, "creature", None)
            if creature is not None:
                checker = getattr(self._tile_renderer, "creature_is_animated", None)
                try:
                    if callable(checker) and checker(creature):
                        return 100.0
                except Exception:
                    return 100.0
            return 500.0
        return max(1.0, best)

    def _current_tile_frames(self, state: TileState) -> tuple | None:
        """(appearance_id, frame) without sprite resolution or compositing.

        Uses the renderer's lightweight animated_frames() probe instead of a
        full draw_commands() walk: same frames, ~8x cheaper per tile. Kept as
        a method (same signature) because tests stub it.
        """
        probe = getattr(self._tile_renderer, "animated_frames", None)
        if not callable(probe):
            return None
        try:
            return probe(state, self._animation_clock_ms())
        except Exception:
            return None

    def refresh_creature_roots(self) -> None:
        refresher = getattr(self._tile_renderer, "refresh_creature_roots", None)
        if callable(refresher):
            refresher()

    def reload_render_catalog(self) -> bool:
        """Rebuild the tile renderer from preferences and repaint.

        RME's Apply reloads assets and rebuilds palettes live
        (PreferencesWindow::Apply). This recreates the TileRenderer (fresh
        AppearanceProvider/SpriteSheetResolver bound to the current
        preferences file), drops every cached pixmap/animation registration
        and repaints the cached chunks. Map data itself is untouched, so this
        is only valid when the appearances database did not change identity;
        switching to a different client version still needs an app restart
        (engine bindings and tile stacks are version-bound, same as RME).
        Returns False when no usable database is configured (old renderer kept).
        """
        try:
            renderer = create_tile_renderer(tile_size=TILE_SIZE)
        except RuntimeError:
            return False
        previous_renderer = self._tile_renderer
        try:
            previous_renderer.clear_caches()
        except Exception as exc:
            raise RuntimeError(
                "Could not stop the previous tile renderer; keeping it active."
            ) from exc
        self._tile_renderer = renderer
        for item in self._pixmap_items.values():
            self.removeItem(item)
        self._pixmap_items.clear()
        self._animated_tile_states.clear()
        self._animated_tile_frames.clear()
        self._animated_tile_min_duration.clear()
        self._animated_tile_last_refresh.clear()
        self._warmed_animation_appearances.clear()
        self._animation_cursor = 0
        self._animation_timer.stop()
        for chunk in tuple(self._chunk_cache.values()):
            self._render_chunk(chunk)
        return True

    def current_appearances_file(self) -> str:
        provider = getattr(self._tile_renderer, "appearance_provider", None)
        path = getattr(provider, "appearances_path", None)
        return str(path) if path is not None else ""

    def preview_icon_frames(self, item_id: int | None, cap: int = 16) -> tuple:
        """Frames para iconos animados de paleta (paridad RME). Nunca lanza."""
        try:
            return tuple(self._tile_renderer.icon_frames_for_item(item_id, cap))
        except Exception:
            return ()

    def _warm_animated_sprites(self, state: TileState, ids: list[Any]) -> None:
        """Pre-resuelve los pixmaps de todos los frames de las appearances
        animadas del tile para que los ticks solo compongan (cache hit).
        Equivale al upload único del atlas en RME; sin esto cada tick sufría
        misses de sprite_resolver -> decode de sheets completas en el hilo GUI.
        Deduplicado por appearance_id en _warmed_animation_appearances."""
        renderer = self._tile_renderer
        resolver = getattr(renderer, "appearance_resolver", None)
        sprite_resolver = getattr(renderer, "sprite_resolver", None)
        if resolver is None or sprite_resolver is None:
            return
        coord = getattr(state, "coord", None)
        px = int(getattr(coord, "x", 0) or 0)
        py = int(getattr(coord, "y", 0) or 0)
        pz = int(getattr(coord, "z", 0) or 0)
        for item_id in ids:
            if item_id is None or item_id in self._warmed_animation_appearances:
                continue
            try:
                appearance = resolver.resolve(item_id)
            except Exception:
                continue
            if appearance is None:
                continue
            if int(getattr(appearance, "animation_frames", 1)) <= 1:
                continue
            try:
                frames = max(1, min(int(appearance.animation_frames), 32))
                pending: list[int] = []
                for frame in range(frames):
                    try:
                        pending.extend(
                            sprite_resolver.all_layer_sprite_ids(
                                appearance, frame, px, py, pz
                            )
                        )
                    except Exception:
                        continue
                # Non-blocking: the inline tile render below decodes the
                # current frame synchronously while the rest streams in on the
                # background sheet thread; the animation timer picks new frames
                # up as they land in the caches.
                try:
                    prefetch = getattr(sprite_resolver, "prefetch_async", None)
                    if callable(prefetch):
                        prefetch(tuple(pending))
                    else:
                        for sprite_id in pending:
                            sprite_resolver.resolve_pixmap(sprite_id)
                except Exception:
                    continue
                self._warmed_animation_appearances.add(item_id)
            except Exception:
                continue

    def _refresh_animated_tiles(self) -> None:
        """Refresh only visible cached tiles that actually have animation frames."""
        states = tuple(self._animated_tile_states.values())
        if not states:
            self._animation_cursor = 0
            self._animated_tile_frames.clear()
            return
        # Bound the amount of synchronous composition per timeout. The cursor
        # makes the work fair, so a dense scene keeps moving instead of
        # starving input and scroll events behind one large redraw burst.
        # Budget scales with the timer interval (half of it, clamped to
        # 8-16ms): fast 100ms-phase items (burning wall 5064/5066) need
        # every tile visited well inside one phase, while the fixed 8ms
        # budget starved dense scenes and froze them for seconds. 16ms
        # stays below one 33ms timer slot and ~one 60fps GUI frame, so
        # input and viewport repainting still yield every tick (RME blitea
        # GPU por frame sin este tope round-robin).
        started = time.perf_counter()
        try:
            timer = getattr(self, "_animation_timer", None)
            interval_ms = float(timer.interval() or 33) if timer is not None else 33.0
        except Exception:
            interval_ms = 33.0
        budget_s = min(0.016, max(0.008, interval_ms / 1000.0 * 0.5))
        count = len(states)
        clock = getattr(self, "_animation_clock_ms", None)
        try:
            now_ms = int(clock()) if callable(clock) else int(time.perf_counter() * 1000)
        except Exception:
            now_ms = int(time.perf_counter() * 1000)
        min_durations = getattr(self, "_animated_tile_min_duration", None) or {}
        last_refresh = getattr(self, "_animated_tile_last_refresh", None) or {}
        # Deadlines avoid sorting the complete registry every tick. Heap
        # entries are lazy-invalidated when a tile leaves the visible scene.
        deadline_heap = getattr(self, "_animation_deadline_heap", None)
        if deadline_heap is None:
            deadline_heap = []
            self._animation_deadline_heap = deadline_heap
        if not deadline_heap:
            for state in states:
                key = (state.coord.x, state.coord.y, state.coord.z)
                heapq.heappush(
                    self._animation_deadline_heap,
                    (now_ms - 1.0, key),
                )
        visited = 0
        probe_skipped = 0
        reblit_ok = 0
        cell_fallback = 0
        self._animation_stats["ticks"] += 1
        # Telemetría del tick (Matrix audit la muestra en vivo): si el
        # floor 7 se ve lento, estos números dicen si el tick supera el
        # budget o si el registry es mayor que lo que cabe por slot.
        while deadline_heap and time.perf_counter() - started < budget_s:
            deadline, key = heapq.heappop(deadline_heap)
            state = self._animated_tile_states.get(key)
            if state is None:
                continue
            if deadline > now_ms:
                heapq.heappush(deadline_heap, (deadline, key))
                break
            try:
                frames = self._current_tile_frames(state)
                if frames is not None and self._animated_tile_frames.get(key) == frames:
                    # No layer advanced (spent counted loop, slow phase, static
                    # creature): skip the composite and the scene update, like an
                    # FBO hit. draw_commands is resolve-only arithmetic, far below
                    # one composite.
                    probe_skipped += 1
                    continue
                # The registry is populated by _render_cell only when any layer
                # has multiple animation frames. A pure frame advance needs no
                # structural work (grid rects, indicators, z/pos/opacity are
                # unchanged for the same tile), so reblit instead of a full
                # _render_cell; anything unexpected falls back to it.
                if self._reblit_tile_frame(state):
                    reblit_ok += 1
                else:
                    cell_fallback += 1
                    self._render_cell(
                        state.coord.x, state.coord.y, state, track_animation=False
                    )
                if frames is not None:
                    self._animated_tile_frames[key] = frames
                self._animation_stats["refreshed"] += 1
            except Exception as exc:
                # Un tile roto no congela al resto del tick ni pierde el
                # cursor: se cuenta el error y se sigue con el siguiente.
                self._animation_stats["errors"] += 1
                self._render_diagnostics.append(f"animation refresh failed at {key}: {exc}")
            finally:
                try:
                    last_refresh[key] = now_ms
                    duration = float(min_durations.get(key, 500.0))
                    heapq.heappush(deadline_heap, (now_ms + duration * 0.75, key))
                except Exception:
                    pass
                visited += 1
        tick_ms = (time.perf_counter() - started) * 1000
        try:
            previous_ema = float(self._render_stats.get("anim_tick_ema_ms", 0.0) or 0.0)
            self._render_stats["anim_tick_ema_ms"] = round(
                tick_ms if previous_ema <= 0 else previous_ema * 0.9 + tick_ms * 0.1, 3
            )
            self._render_stats["anim_tick_max_ms"] = round(
                max(float(self._render_stats.get("anim_tick_max_ms", 0.0) or 0.0), tick_ms), 3
            )
            over = int(self._render_stats.get("anim_over_budget_ticks", 0) or 0)
            if tick_ms > budget_s * 1000:
                over += 1
            self._render_stats["anim_over_budget_ticks"] = over
            self._render_stats["anim_registry_size"] = count
            self._render_stats["anim_visited"] = visited
            self._render_stats["anim_probe_skipped"] = int(
                self._render_stats.get("anim_probe_skipped", 0) or 0
            ) + probe_skipped
            self._render_stats["anim_reblit_ok"] = int(
                self._render_stats.get("anim_reblit_ok", 0) or 0
            ) + reblit_ok
            self._render_stats["anim_cell_fallback"] = int(
                self._render_stats.get("anim_cell_fallback", 0) or 0
            ) + cell_fallback
        except Exception:
            pass
        try:
            self._animation_cursor = (cursor + visited) % count
        except Exception:
            pass

    def _reblit_tile_frame(self, state: TileState) -> bool:
        """Swap the pixmap of one animated tile without structural work.

        Pure frame advances never change grid rects, z-order, position,
        opacity or flag-based indicators, so only the pixmap/offset move.
        Returns False when the full _render_cell path must run instead
        (missing scene item, null pixmap, diagnostics to surface).
        """
        try:
            result = self._render_tile_result(state)
        except Exception:
            return False
        if result.diagnostics:
            return False
        pixmap = result.pixmap
        if pixmap is None or pixmap.isNull():
            return False
        key = (state.coord.x, state.coord.y, state.coord.z)
        item = self._pixmap_items.get(key)
        if item is None:
            return False
        item.setPixmap(pixmap)
        item.setOffset(result.offset_x, result.offset_y)
        self._render_stats["tiles_rendered"] += 1
        return True

    def animation_stats(self) -> dict[str, int]:
        """Contadores del loop de animación para la consola de diagnóstico."""
        return dict(self._animation_stats)

    def _apply_render_result(self, state: TileState, result: TileRenderResult) -> None:
        key = (state.coord.x, state.coord.y, state.coord.z)
        if result.diagnostics:
            self._render_diagnostics.extend(result.diagnostics)
        pixmap = result.pixmap
        if pixmap is None or pixmap.isNull():
            self._render_diagnostics.append(f"missing pixmap for tile {key}")
            return
        item = self._pixmap_items.get(key)
        if item is None:
            item = QGraphicsPixmapItem()
            self.addItem(item)
            self._pixmap_items[key] = item
        start_z = self._visible_floor_start()
        floor_pass = max(0, start_z - state.coord.z)
        item.setZValue(
            10.0
            + floor_pass * 1000.0
            + state.coord.y * 0.001
            + state.coord.x * 0.000001
        )
        item.setPixmap(pixmap)
        item.setOffset(result.offset_x, result.offset_y)
        floor_delta = state.coord.z - self._current_floor
        item.setPos(
            (state.coord.x + floor_delta) * TILE_SIZE,
            (state.coord.y + floor_delta) * TILE_SIZE,
        )
        item.setOpacity(self._tile_opacity(state.coord.z))
        self._update_shade_overlay(state.coord, item)
        self._update_render_indicators(state)
        self._update_npc_name(state, item, result.creature_rect, result.offset_x, result.offset_y)
        self._render_stats["tiles_rendered"] += 1

    @staticmethod
    def _ghost_opacity_static() -> float:
        return 0.45

    def _tile_opacity(self, z: int) -> float:
        # Ghosting (transparent floors) is opacity-based, like RME. Shade is
        # NOT opacity: upstream DrawShade darkens upper floors with a black
        # overlay (see _update_shade_overlay), so toggling either never needs
        # a tile re-render, only scene-item updates.
        if self._render_options["ghost_higher_floors"] and z != self._current_floor:
            return 0.45
        return 1.0

    def _update_shade_overlay(self, coord: TileCoord, item) -> None:
        """Black overlay over above-floor tiles (RME DrawShade parity).

        Upstream draws one fullscreen (0,0,0,128) quad over everything
        painted before the viewed floor; per-tile quads at the same alpha
        compose identically and toggle instantly. Managed alongside the
        pixmap item so stale chunks/floor switches cannot leak them.
        """
        key = (coord.x, coord.y, coord.z)
        previous = self._shade_overlay_items.pop(key, None)
        if previous is not None:
            self.removeItem(previous)
        if self._render_options["show_shade"] and coord.z > self._current_floor:
            overlay = QGraphicsRectItem(
                QRectF(item.pos().x(), item.pos().y(), TILE_SIZE, TILE_SIZE)
            )
            overlay.setBrush(QBrush(QColor(0, 0, 0, 128)))
            overlay.setPen(Qt.NoPen)
            overlay.setZValue(item.zValue() + 500.0)
            self.addItem(overlay)
            self._shade_overlay_items[key] = overlay

    # Paridad OTClient (src/client/creature.cpp drawInformation): el nombre del
    # NPC va en azul 0x66CCFF y la barra de vida es fondo negro 31x4 con
    # relleno interior de 29px teñido por porcentaje de vida.
    _OTCLIENT_NPC_BLUE = QColor(0x66, 0xCC, 0xFF, 255)

    @staticmethod
    def _otclient_health_color(percent: float) -> QColor:
        """Color de barra/vida paridad OTClient (Creature::setHealthPercent)."""
        try:
            pct = float(percent)
        except (TypeError, ValueError):
            pct = 100.0
        if pct > 92:
            return QColor(0x00, 0xBC, 0x00)
        if pct > 60:
            return QColor(0x50, 0xA1, 0x50)
        if pct > 30:
            return QColor(0xA1, 0xA1, 0x00)
        if pct > 8:
            return QColor(0xBF, 0x0A, 0x0A)
        if pct > 3:
            return QColor(0x91, 0x0F, 0x0F)
        return QColor(0x85, 0x0C, 0x0C)

    def _update_npc_name(self, state: TileState, item, creature_rect=None, offset_x: int = 0, offset_y: int = 0) -> None:
        """Nombre + barra de vida del NPC sobre su cabeza (overlay de escena).

        Estilo OTClient: texto azul centrado con contorno negro grueso y barra
        negra 31x4 debajo con relleno por vida. Nada se hornea en el pixmap
        del tile (eso recortaba/truncaba el texto); el toggle show_npc_names
        no re-renderiza tiles.
        """
        key = (state.coord.x, state.coord.y, state.coord.z)
        previous = self._npc_name_items.pop(key, None)
        if previous is not None:
            for overlay in previous:
                self.removeItem(overlay)
        if not self._render_options["show_npc_names"]:
            return
        if not self._layers.get("NPCs", True):
            return
        creature = getattr(state, "creature", None)
        if not isinstance(creature, dict):
            return
        if str(creature.get("kind", "monster")).casefold() != "npc":
            return
        raw = creature.get("name") or creature.get("speech") or creature.get("message") or creature.get("text")
        if not raw:
            return
        label = " ".join(str(raw).split())[:64]
        if not label:
            return
        # Ancla sobre la cabeza REAL del sprite de criatura (bounds del layer
        # Creature en coords de canvas → escena). Centrar en el tile dejaba la
        # etiqueta movida en outfits altos con overhang. Sin rect (caché
        # antigua / sin criatura visible) se usa el centro del tile.
        if creature_rect is not None:
            head_cx = item.pos().x() + offset_x + creature_rect.center().x()
            head_top = item.pos().y() + offset_y + creature_rect.top()
        else:
            head_cx = item.pos().x() + TILE_SIZE / 2
            head_top = item.pos().y()
        center_x = head_cx
        text_item = QGraphicsSimpleTextItem(label)
        # En espacio del MUNDO (sin ItemIgnoresTransformations): la etiqueta
        # escala con el zoom como el mapa y nunca se pierde al ampliar; con
        # tamaño fijo de pantalla quedaba descolgada fuera de vista.
        # Legibilidad sobre grounds claros (p. ej. PZ verde): cuerpo mayor,
        # placa oscura leve detrás y contorno fino — un outline grueso se
        # come el relleno azul del glifo y el texto se ve negro.
        text_item.setFont(QFont("Arial", 13, QFont.Bold))
        text_item.setBrush(QBrush(MapScene._OTCLIENT_NPC_BLUE))
        text_item.setPen(QPen(QColor(0, 0, 0, 255), 1.0))
        text_w = max(1.0, text_item.boundingRect().width())
        text_h = max(1.0, text_item.boundingRect().height())
        try:
            max_hp = float(creature.get("maxHealth", creature.get("max_health", 100)) or 100)
            hp = float(creature.get("health", 100))
            percent = max(0.0, min(100.0, hp / max_hp * 100.0 if max_hp > 0 else 100.0))
        except (TypeError, ValueError):
            percent = 100.0
        bar_w, bar_h, gap = 31.0, 4.0, 2.0
        text_item.setPos(center_x - text_w / 2, head_top - gap - bar_h - gap - text_h)
        text_item.setZValue(item.zValue() + 950.0)
        pad = 3.0
        plate = QGraphicsRectItem(
            QRectF(
                center_x - text_w / 2 - pad,
                head_top - gap - bar_h - gap - text_h - pad,
                text_w + pad * 2,
                text_h + pad * 2,
            )
        )
        plate.setBrush(QBrush(QColor(0, 0, 0, 110)))
        plate.setPen(Qt.NoPen)
        plate.setZValue(item.zValue() + 949.6)
        self.addItem(plate)
        self.addItem(text_item)
        bar_bg = QGraphicsRectItem(QRectF(center_x - bar_w / 2, head_top - gap - bar_h, bar_w, bar_h))
        bar_bg.setBrush(QBrush(QColor(0, 0, 0, 255)))
        bar_bg.setPen(Qt.NoPen)
        bar_bg.setZValue(item.zValue() + 949.0)
        self.addItem(bar_bg)
        fill_w = 29.0 * percent / 100.0
        overlays: list = [plate, text_item, bar_bg]
        if fill_w > 0.5:
            bar_fill = QGraphicsRectItem(QRectF(center_x - bar_w / 2 + 1.0, head_top - gap - bar_h + 1.0, fill_w, bar_h - 2.0))
            bar_fill.setBrush(QBrush(MapScene._otclient_health_color(percent)))
            bar_fill.setPen(Qt.NoPen)
            bar_fill.setZValue(item.zValue() + 949.5)
            self.addItem(bar_fill)
            overlays.append(bar_fill)
        self._npc_name_items[key] = overlays

    def _update_render_indicators(self, state: TileState) -> None:
        key = (state.coord.x, state.coord.y, state.coord.z)
        previous = self._render_indicator_items.pop(key, None)
        if previous is not None:
            self.removeItem(previous)
        item_values = tuple(getattr(state, "items", ()) or ())
        item_flags = []
        resolver = getattr(self._tile_renderer, "appearance_resolver", None)
        item_id_resolver = getattr(self._tile_renderer, "_item_id", None)
        for value in item_values:
            item_id = item_id_resolver(value) if callable(item_id_resolver) else None
            appearance = resolver.resolve(item_id) if resolver is not None else None
            item_flags.append(dict(getattr(appearance, "flags", {}) or {}))
        has_pickupable = any(bool(flags.get("take")) for flags in item_flags)
        has_moveable = any(not bool(flags.get("unmove")) and not bool(flags.get("unpass")) for flags in item_flags)
        has_hook = any(bool(flags.get("hook")) for flags in item_flags)
        has_avoidable = any(bool(flags.get("unpass")) or bool(flags.get("unmove")) for flags in item_flags)
        enabled = (
            (self._render_options["highlight_items"] and bool(item_values))
            or (self._render_options["show_pickupables"] and has_pickupable)
            or (self._render_options["show_moveables"] and has_moveable)
            or (self._render_options["show_hooks"] and has_hook)
            or (self._render_options["show_avoidables"] and has_avoidable)
        )
        if not enabled:
            return
        if self._render_options["show_avoidables"] and has_avoidable:
            color = QColor(245, 80, 80, 225)
        elif self._render_options["highlight_items"]:
            color = QColor(255, 210, 60, 210)
        else:
            color = QColor(80, 220, 255, 220)
        indicator = QGraphicsRectItem(QRectF(state.coord.x * TILE_SIZE, state.coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE))
        indicator.setBrush(QBrush(Qt.NoBrush))
        indicator.setPen(QPen(color, 2.0))
        indicator.setZValue(900.0)
        self.addItem(indicator)
        self._render_indicator_items[key] = indicator

    def _update_client_box(self) -> None:
        if self._client_box_item is not None:
            self.removeItem(self._client_box_item)
            self._client_box_item = None
        if not self._render_options["show_ingame_box"]:
            return
        min_x, min_y, max_x, max_y = self._engine.get_visible_bounds()
        center_x = (min_x + max_x) / 2.0
        center_y = (min_y + max_y) / 2.0
        width, height = 18 * TILE_SIZE, 14 * TILE_SIZE
        box = QGraphicsRectItem(
            QRectF(center_x * TILE_SIZE - width / 2, center_y * TILE_SIZE - height / 2, width, height)
        )
        box.setBrush(QBrush(Qt.NoBrush))
        box.setPen(QPen(QColor(255, 255, 255, 150), 1.0, Qt.DashLine))
        box.setZValue(850.0)
        self.addItem(box)
        self._client_box_item = box

    # Opacity/overlay-only toggles: applied in place, never re-render.
    _INSTANT_OPTIONS = frozenset({"show_shade", "ghost_higher_floors"})

    def set_render_option(self, name: str, enabled: bool) -> None:
        if name not in self._render_options:
            raise ValueError(f"Unknown render option: {name}")
        enabled = bool(enabled)
        if self._render_options[name] == enabled:
            return
        self._render_options[name] = enabled
        if name == "show_npc_names" and not enabled:
            # Apagar nombres es instantáneo: solo se retiran los overlays, los
            # pixmaps no llevan texto horneado así que siguen válidos.
            # Encenderlos cae al re-render general para recrearlos.
            for text_item in self._npc_name_items.values():
                for overlay in text_item:
                    self.removeItem(overlay)
            self._npc_name_items.clear()
            return
        if name in self._INSTANT_OPTIONS:
            # Shade is a black overlay and ghosting is item opacity: both
            # update in place. A full chunk re-render here blocks the GUI
            # for minutes on large maps, which reads as "the toggle is
            # stuck". Pixmap caches stay valid (composites don't bake these).
            # Qt repaints changed items on its own; no manual update needed.
            for key, item in self._pixmap_items.items():
                item.setOpacity(self._tile_opacity(key[2]))
                self._update_shade_overlay(TileCoord(*key), item)
            return
        self._tile_renderer.pixmap_cache.clear()
        for item in self._pixmap_items.values():
            self.removeItem(item)
        self._pixmap_items.clear()
        for item in self._shade_overlay_items.values():
            self.removeItem(item)
        self._shade_overlay_items.clear()
        for text_item in self._npc_name_items.values():
            for overlay in text_item:
                self.removeItem(overlay)
        self._npc_name_items.clear()
        self._animated_tile_states.clear()
        self._animated_tile_frames.clear()
        self._animation_timer.stop()
        for item in self._render_indicator_items.values():
            self.removeItem(item)
        self._render_indicator_items.clear()
        self._chunk_cache.clear()
        self.render_visible_chunks()
        self._update_client_box()
        self.refresh_light_overlay(force=True)

    # --- Light Control -----------------------------------------------
    # Deliberadamente separado de set_render_option: ese método limpia
    # pixmap_cache + re-renderiza todos los chunks visibles (correcto para
    # un toggle de vez en cuando, demasiado caro para un slider que dispara
    # decenas de eventos por segundo mientras se arrastra). Aquí solo se
    # reconstruye el quad de luz, que ya es la ruta barata (bulk chunk +
    # bounds acotados) desde el fix de refresh_light_overlay.

    def light_percent(self) -> float:
        return self._light_percent

    def shadow_percent(self) -> float:
        return self._shadow_percent

    def light_respect_collisions(self) -> bool:
        return self._light_respect_collisions

    def set_light_percent(self, value: float) -> None:
        value = max(0.0, min(100.0, float(value)))
        if abs(value - self._light_percent) < 1e-6:
            return
        self._light_percent = value
        self.refresh_light_overlay(force=True)

    def set_shadow_percent(self, value: float) -> None:
        value = max(0.0, min(100.0, float(value)))
        if abs(value - self._shadow_percent) < 1e-6:
            return
        self._shadow_percent = value
        self.refresh_light_overlay(force=True)

    def set_light_respect_collisions(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._light_respect_collisions:
            return
        self._light_respect_collisions = enabled
        self.refresh_light_overlay(force=True)

    def render_option(self, name: str) -> bool:
        return bool(self._render_options.get(name, False))

    def _visible_floor_start(self) -> int:
        if not self._show_all_floors:
            return self._current_floor
        if self._current_floor <= 7:
            return 7
        return min(15, self._current_floor + 2)

    def _schedule_visible_floor_overlays(self, bounds: tuple[int, int, int, int]) -> None:
        if not self._show_all_floors:
            self._clear_overlay_chunks()
            return
        self._overlay_visible_bounds = bounds
        map_min_x, map_min_y, map_max_x, map_max_y = self._engine.get_map_bounds()
        requested_keys: set[tuple[int, int, int]] = set()
        for floor in range(self._visible_floor_start(), self._current_floor, -1):
            delta = floor - self._current_floor
            source_bounds = (
                max(map_min_x, bounds[0] - delta),
                max(map_min_y, bounds[1] - delta),
                min(map_max_x, bounds[2] - delta),
                min(map_max_y, bounds[3] - delta),
            )
            if source_bounds[2] <= source_bounds[0] or source_bounds[3] <= source_bounds[1]:
                continue
            for key in self._render_engine.visible_chunks.chunk_keys_for_bounds(
                source_bounds, floor, margin_chunks=0
            ):
                chunk_x, chunk_y, _, width, height = (
                    self._render_engine.visible_chunks.chunk_rect(key)
                )
                if (
                    chunk_x < map_max_x
                    and chunk_y < map_max_y
                    and chunk_x + width > map_min_x
                    and chunk_y + height > map_min_y
                ):
                    requested_keys.add(key)

        self._overlay_target_keys = requested_keys
        self._pending_overlay_keys = sorted(requested_keys - set(self._overlay_chunk_cache))
        if self._pending_overlay_keys:
            self._overlay_timer.start()
        else:
            self._finish_overlay_prefetch()

    def _prefetch_next_overlay_chunk(self) -> None:
        if not self._pending_overlay_keys:
            self._overlay_timer.stop()
            self._finish_overlay_prefetch()
            return
        key = self._pending_overlay_keys.pop(0)
        if key not in self._overlay_target_keys:
            return
        x, y, floor, width, height = self._render_engine.visible_chunks.chunk_rect(key)
        chunk = self._request_chunk(x, y, floor, width, height)
        self._overlay_chunk_cache[key] = chunk
        # Overlay chunks are requested in map coordinates shifted by the
        # floor delta. Compose only the source rectangle that maps into the
        # current viewport; the remainder of a 64x64 chunk is off-screen.
        current_bounds = self._overlay_visible_bounds
        delta = floor - self._current_floor
        source_bounds = None
        if current_bounds is not None:
            source_bounds = (
                current_bounds[0] - delta,
                current_bounds[1] - delta,
                current_bounds[2] - delta,
                current_bounds[3] - delta,
            )
        for state in chunk.tiles:
            if not tile_has_paintable_content(state):
                continue
            if source_bounds is not None and not (
                source_bounds[0] <= state.coord.x < source_bounds[2]
                and source_bounds[1] <= state.coord.y < source_bounds[3]
            ):
                continue
            self._apply_render_result(state, self._render_tile_result(state))

    def _finish_overlay_prefetch(self) -> None:
        stale = set(self._overlay_chunk_cache) - self._overlay_target_keys
        for key in stale:
            self._remove_overlay_chunk(self._overlay_chunk_cache.pop(key))

    def _remove_overlay_chunk(self, chunk: MapChunk) -> None:
        for state in chunk.tiles:
            key = (state.coord.x, state.coord.y, state.coord.z)
            self._animated_tile_states.pop(key, None)
            self._animated_tile_frames.pop(key, None)
            self._animated_tile_min_duration.pop(key, None)
            self._animated_tile_last_refresh.pop(key, None)
            name_items = self._npc_name_items.pop(key, None)
            if name_items is not None:
                for overlay in name_items:
                    try:
                        self.removeItem(overlay)
                    except RuntimeError:
                        pass
            item = self._pixmap_items.pop(key, None)
            if item is not None:
                try:
                    self.removeItem(item)
                except RuntimeError:
                    pass
        self._animation_deadline_heap = [
            entry for entry in self._animation_deadline_heap
            if entry[1] in self._animated_tile_states
        ]
        heapq.heapify(self._animation_deadline_heap)
        if not self._animated_tile_states:
            self._animation_timer.stop()

    def _clear_overlay_chunks(self) -> None:
        self._overlay_timer.stop()
        self._pending_overlay_keys.clear()
        self._overlay_target_keys.clear()
        for chunk in self._overlay_chunk_cache.values():
            self._remove_overlay_chunk(chunk)
        self._overlay_chunk_cache.clear()
        self._overlay_visible_bounds = None

    def _remove_outdated_chunks(
        self,
        requested_keys: set[tuple[int, int, int]],
        previous_chunks: dict[tuple[int, int, int], MapChunk] | None = None,
    ) -> None:
        source = previous_chunks if previous_chunks is not None else self._chunk_cache
        stale_chunks = set(source) - requested_keys
        for key in stale_chunks:
            chunk = source[key]
            for state in chunk.tiles:
                pixmap_key = (state.coord.x, state.coord.y, state.coord.z)
                self._animated_tile_states.pop(pixmap_key, None)
                self._animated_tile_frames.pop(pixmap_key, None)
                self._animated_tile_min_duration.pop(pixmap_key, None)
                self._animated_tile_last_refresh.pop(pixmap_key, None)
                overlay = self._shade_overlay_items.pop(pixmap_key, None)
                if overlay is not None:
                    self.removeItem(overlay)
                name_item = self._npc_name_items.pop(pixmap_key, None)
                if name_item is not None:
                    for overlay in name_item:
                        self.removeItem(overlay)
                item = self._pixmap_items.pop(pixmap_key, None)
                if item is not None:
                    try:
                        self.removeItem(item)
                    except RuntimeError:
                        pass
        self._animation_deadline_heap = [
            entry for entry in self._animation_deadline_heap
            if entry[1] in self._animated_tile_states
        ]
        heapq.heapify(self._animation_deadline_heap)
        if not self._animated_tile_states:
            self._animation_timer.stop()

    # -- API pública usada por MapView -----------------------------------
    def set_floor(self, floor: int) -> None:
        result = ChangeFloorCommand(self._engine, floor).execute()
        if result.ok:
            self._current_floor = int(result.payload if result.payload is not None else floor)
            self._prefetch_timer.stop()
            self._pending_prefetch_keys.clear()
            self._prefetch_target_keys.clear()
            self._render_engine.clear_for_floor(self._current_floor)
            self._chunk_cache.clear()
            self._animated_tile_states.clear()
            self._animated_tile_frames.clear()
            self._animated_tile_min_duration.clear()
            self._animated_tile_last_refresh.clear()
            self._animation_deadline_heap.clear()
            for item in self._tile_items.values():
                self.removeItem(item)
            self._tile_items.clear()
            for item in self._pixmap_items.values():
                self.removeItem(item)
            self._pixmap_items.clear()
            for item in self._shade_overlay_items.values():
                self.removeItem(item)
            self._shade_overlay_items.clear()
            for text_item in self._npc_name_items.values():
                for overlay in text_item:
                    self.removeItem(overlay)
            self._npc_name_items.clear()
            self._overlay_chunk_cache.clear()
            self.render_visible_chunks()
            self._render_ai_diff_overlay()
            self.refresh_light_overlay()

    @property
    def current_floor(self) -> int:
        return self._current_floor
    def _legacy_paint_at(self, grid_x: int, grid_y: int) -> bool:
        """Intenta pintar el tile con la brocha activa, delegando la
        validación y la mutación real al Core certificado (ph / wgl)."""
        return self.paint_at(grid_x, grid_y)

    def invalidate_changed_chunks(self, coords: tuple[TileCoord, ...]) -> None:
        coords = tuple(dict.fromkeys(coords))
        dirty_keys = self._render_engine.invalidate_tiles(coords)
        grouped: dict[tuple[int, int, int], list[TileCoord]] = {}
        for coord in coords:
            key = (coord.x // CHUNK_SIZE, coord.y // CHUNK_SIZE, coord.z)
            grouped.setdefault(key, []).append(coord)

        # One brush gesture commonly dirties the center plus eight neighbors.
        # RME applies the Action changes directly to the displayed tiles. Patch
        # the cached chunk from the mutated tile states too; re-reading even one
        # complete 64x64 OTBM chunk made a one-tile stroke visibly stall.
        for (chunk_x, chunk_y, floor), chunk_coords in grouped.items():
            chunk_key = (chunk_x, chunk_y, floor)
            chunk = self._chunk_cache.get(chunk_key)
            if chunk is None:
                cx = chunk_x * CHUNK_SIZE
                cy = chunk_y * CHUNK_SIZE
                chunk = self._request_chunk(cx, cy, floor, CHUNK_SIZE, CHUNK_SIZE)
            cached_states = {
                (state.coord.x, state.coord.y, state.coord.z): state
                for state in chunk.tiles
            }
            state_by_coord: dict[tuple[int, int, int], TileState | None] = {}
            for coord in chunk_coords:
                state = (
                    self._services.map.get_tile_state(coord)
                    if self._services is not None
                    else None
                )
                key = (coord.x, coord.y, coord.z)
                state_by_coord[key] = state
                if state is None:
                    cached_states.pop(key, None)
                else:
                    cached_states[key] = state
            chunk = MapChunk(
                chunk.x,
                chunk.y,
                chunk.z,
                chunk.width,
                chunk.height,
                tuple(cached_states.values()),
            )
            self._chunk_cache[chunk_key] = chunk
            self._render_engine.cache.set(chunk_key, chunk)
            for coord in chunk_coords:
                self._tile_renderer.invalidate_tile(coord.x, coord.y, coord.z)
                key = (coord.x, coord.y, coord.z)
                state = state_by_coord.get(key)
                self._render_cell(coord.x, coord.y, state)
        self._render_stats["dirty_regions"] = len(dirty_keys)
        self._render_stats["dirty_rects"] = self._render_engine.dirty_regions.stats().get("dirty_rects", 0)

    def set_layer_visible(self, layer: str, visible: bool) -> None:
        result = self._engine.set_layer_visible(layer, visible)
        if result.ok:
            self._layers[layer] = visible
            self._tile_renderer.pixmap_cache.clear()
            self.render_visible_chunks()

    def set_show_all_floors(self, visible: bool) -> None:
        visible = bool(visible)
        if visible == self._show_all_floors:
            return
        self._show_all_floors = visible
        self._clear_overlay_chunks()
        self.render_visible_chunks()

    @property
    def show_all_floors(self) -> bool:
        return self._show_all_floors

    def refresh_visible_bounds(self, bounds: tuple[int, int, int, int] | None = None) -> None:
        self.render_visible_chunks(bounds)
        self._prune_animated_tiles(bounds)
        self.refresh_light_overlay(bounds)

    def _prune_animated_tiles(
        self, bounds: tuple[int, int, int, int] | None, margin: int = 4
    ) -> None:
        """Suelta los animados fuera de lo visible (+margen mínimo).

        Sin esto el registro retenía el chunk 64x64 inicial (~4900 tiles
        animados en floor 7) mientras el viewport expone ~800: el tick de
        33ms solo visitaba ~30 y cada tile refrescaba cada ~5s (fases
        "lentas" vs Remere, que blitea todo por GPU cada frame). Margen 4
        cubre tiles parciales y micro-paneos; lo podado se re-registra
        solo al renderizar (_render_cell).
        """
        if bounds is None or not self._animated_tile_states:
            return
        try:
            min_x, min_y, max_x, max_y = (int(value) for value in bounds)
        except (TypeError, ValueError):
            return
        floor = self._current_floor
        for key in tuple(self._animated_tile_states):
            try:
                x, y, z = key
            except (TypeError, ValueError):
                self._animated_tile_states.pop(key, None)
                continue
            if (
                z != floor
                or x < min_x - margin
                or x > max_x + margin
                or y < min_y - margin
                or y > max_y + margin
            ):
                self._animated_tile_states.pop(key, None)
                self._animated_tile_frames.pop(key, None)
                self._animated_tile_min_duration.pop(key, None)
                self._animated_tile_last_refresh.pop(key, None)
        if not self._animated_tile_states:
            self._animation_timer.stop()

    def _on_document_mutated_for_lights(self, _coords) -> None:
        timer = getattr(self, "_light_refresh_timer", None)
        if timer is None:
            self.refresh_light_overlay(force=True)
            return
        timer.start()

    def _flush_pending_light_refresh(self) -> None:
        self.refresh_light_overlay(force=True)

    def _cached_light_states(
        self, min_x: int, min_y: int, max_x: int, max_y: int, floor: int,
    ) -> dict[tuple[int, int], TileState]:
        """Estados de luz desde el cache de chunks visibles (sin re-leer OTBM).

        ``invalidate_changed_chunks`` parchea ``_chunk_cache`` con los estados
        recién mutados: reutilizarlos evita una extracción indexada completa
        del OTBM en cada mutación del arrastre. Los chunks que falten se
        solicitan a ``_request_chunk`` y se guardan en el mismo cache.
        """
        cache = getattr(self, "_chunk_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self._chunk_cache = cache
        states: dict[tuple[int, int], TileState] = {}
        for cy in range(min_y // CHUNK_SIZE, (max_y // CHUNK_SIZE) + 1):
            for cx in range(min_x // CHUNK_SIZE, (max_x // CHUNK_SIZE) + 1):
                key = (cx, cy, floor)
                chunk = cache.get(key)
                if chunk is None:
                    try:
                        chunk = self._request_chunk(
                            cx * CHUNK_SIZE, cy * CHUNK_SIZE, floor,
                            CHUNK_SIZE, CHUNK_SIZE,
                        )
                    except Exception:
                        return {}
                    if chunk is None:
                        return {}
                    cache[key] = chunk
                for state in getattr(chunk, "tiles", ()) or ():
                    coord = getattr(state, "coord", None)
                    if coord is not None and (
                        min_x <= coord.x <= max_x and min_y <= coord.y <= max_y
                    ):
                        states[(coord.x, coord.y)] = state
        return states

    def _remove_light_overlay(self) -> None:
        if self._light_overlay_item is not None:
            try:
                self.removeItem(self._light_overlay_item)
            except Exception:
                pass
            self._light_overlay_item = None

    def refresh_light_overlay(
        self,
        bounds: tuple[int, int, int, int] | None = None,
        *,
        force: bool = False,
    ) -> None:
        """Reconstruye el quad de luz RME sobre la región visible.

        Solo cuando hay ≥1 luz a la vista (sin luces el mapa queda tal cual,
        brillante); el campo es invariante en el tiempo así que no corre en
        el loop de animación, solo en región/piso/mutación/toggle. Los bordes
        se funden a blanco (identidad del multiply) para que el rectángulo
        del overlay no deje franjas.
        """
        if bounds is None:
            bounds = self._light_last_bounds
        if bounds is None:
            return
        bounds = (int(bounds[0]), int(bounds[1]), int(bounds[2]), int(bounds[3]))
        # Quantize to an 8-tile grid: panning a few tiles reuses the same
        # overlay (built over the slightly larger snapped area) instead of
        # rebuilding the whole light field every 16ms tick.
        quantum = 8
        bounds = (
            (bounds[0] // quantum) * quantum,
            (bounds[1] // quantum) * quantum,
            ((bounds[2] + quantum - 1) // quantum) * quantum,
            ((bounds[3] + quantum - 1) // quantum) * quantum,
        )
        light_percent = getattr(self, "_light_percent", 100.0)
        shadow_percent = getattr(self, "_shadow_percent", 100.0)
        respect_collisions = getattr(self, "_light_respect_collisions", False)
        key = (
            bounds,
            self._current_floor,
            round(light_percent, 1),
            round(shadow_percent, 1),
            respect_collisions,
        )
        if not force and key == self._light_last_key and self._light_overlay_item is not None:
            return
        self._remove_light_overlay()
        if not self._render_options.get("show_lights", True):
            return
        services = self._services
        if services is None:
            return
        self._light_last_bounds = bounds
        self._light_last_key = key
        floor = self._current_floor
        margin = MAX_LIGHT_INTENSITY
        min_x = max(0, bounds[0] - margin)
        min_y = max(0, bounds[1] - margin)
        max_x = bounds[2] + margin
        max_y = bounds[3] + margin
        width, height = max_x - min_x + 1, max_y - min_y + 1
        if width <= 0 or height <= 0 or width * height > 40000:
            return
        if isinstance(getattr(self, "_chunk_cache", None), dict):
            # Reutiliza chunks ya en memoria (incluidos los parcheados por
            # invalidate_changed_chunks) en vez de re-extraer el OTBM.
            states_by_coord = self._cached_light_states(
                min_x, min_y, max_x, max_y, floor
            )
        else:
            get_chunk = getattr(getattr(services, "map", None), "get_map_chunk", None)
            if not callable(get_chunk):
                return
            # UN SOLO chunk bulk: get_tile_stack por tile haría miles de
            # extracciones 1x1 y cada una re-escanea áreas indexadas de 256x256
            # byte a byte -> cuelgue O(n²) del hilo GUI en mapas grandes.
            try:
                chunk = get_chunk(min_x, min_y, floor, width, height)
            except Exception:
                return
            states_by_coord = {}
            for state in getattr(chunk, "tiles", ()) or ():
                coord = getattr(state, "coord", None)
                if coord is not None:
                    states_by_coord[(coord.x, coord.y)] = state
        lights: list[tuple[int, int, int, int]] = []
        for y in range(min_y, max_y + 1):
            for x in range(min_x, max_x + 1):
                state = states_by_coord.get((x, y))
                if state is None:
                    continue
                try:
                    tile_lights = self._tile_renderer._tile_lights(state)
                except Exception:
                    continue
                for brightness, color in tile_lights:
                    light_x, light_y = x, y
                    # Regla RME addLight: pisos sobre el ground desplazan.
                    if floor <= MAP_GROUND_LAYER:
                        light_x -= MAP_GROUND_LAYER - floor
                        light_y -= MAP_GROUND_LAYER - floor
                    lights.append((light_x - min_x, light_y - min_y, color, brightness))
        if not lights:
            return
        is_opaque = None
        if respect_collisions:
            def is_opaque(fx: int, fy: int) -> bool:
                state = states_by_coord.get((fx + min_x, fy + min_y))
                if state is None:
                    return False
                try:
                    return self._tile_renderer._tile_blocks_sight(state)
                except Exception:
                    return False
        try:
            field = compute_light_field(
                width,
                height,
                lights,
                AMBIENT_LIGHT,
                light_percent=light_percent,
                shadow_percent=shadow_percent,
                is_opaque=is_opaque,
            )
            _feather_light_field(field)
            image = QImage(width, height, QImage.Format_RGB888)
            for y, row in enumerate(field):
                for x, (red, green, blue) in enumerate(row):
                    image.setPixel(x, y, (red << 16) | (green << 8) | blue)
            pixmap = QPixmap.fromImage(image)
        except Exception:
            return
        if pixmap.isNull():
            return
        item = _LightOverlayItem(pixmap)
        item.setTransformationMode(Qt.SmoothTransformation)
        item.setScale(float(TILE_SIZE))
        item.setPos(float(min_x * TILE_SIZE), float(min_y * TILE_SIZE))
        item.setZValue(500.0)
        self.addItem(item)
        self._light_overlay_item = item

    def set_grid_visible(self, visible: bool) -> None:
        self._show_grid = bool(visible)
        if not self._show_grid:
            for item in self._tile_items.values():
                self.removeItem(item)
            self._tile_items.clear()
        if self._show_grid:
            self.render_visible_chunks()

    @property
    def grid_visible(self) -> bool:
        return self._show_grid

    def set_brush_preview(self, coords: tuple[TileCoord, ...]) -> None:
        self.clear_brush_preview()
        for coord in coords:
            item = QGraphicsRectItem(
                QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            )
            item.setBrush(QBrush(QColor(255, 204, 0, 70)))
            # Sin grid interno: solo relleno translúcido, sin borde por celda.
            item.setPen(Qt.NoPen)
            item.setZValue(1000)
            self.addItem(item)
            self._brush_preview_items.append(item)

    def clear_brush_preview(self) -> None:
        for item in self._brush_preview_items:
            try:
                self.removeItem(item)
            except Exception:
                pass
        self._brush_preview_items.clear()
        self._clear_brush_ghost()

    def set_brush_preview_enabled(self, enabled: bool) -> None:
        self._brush_preview_enabled = bool(enabled)
        if not self._brush_preview_enabled:
            self.clear_brush_preview()

    def set_animation_preview_enabled(self, enabled: bool) -> None:
        """Activa o congela las animaciones del mapa (RME: View > Show Preview, L)."""
        self._animation_preview_enabled = bool(enabled)
        if not self._animation_preview_enabled:
            self._animation_timer.stop()
        else:
            # Re-registra los tiles animados visibles y reanuda el timer.
            self.render_visible_chunks()

    @property
    def animation_preview_enabled(self) -> bool:
        return self._animation_preview_enabled

    def _animation_clock_ms(self) -> int:
        """Reloj de animación con el multiplicador de velocidad aplicado."""
        return int(time.perf_counter() * 1000 * self._animation_speed)

    @property
    def animation_speed(self) -> float:
        return self._animation_speed

    def set_animation_speed(self, multiplier: float) -> float:
        """Fija el multiplicador de velocidad de animación (0.25x–8x).

        Los frames registrados bajo el reloj anterior quedan obsoletos, así
        que se invalidan para que el próximo tick los reevalúe con el reloj
        nuevo en vez de saltarlos por coincidencia.
        """
        try:
            speed = min(8.0, max(0.25, float(multiplier)))
        except (TypeError, ValueError):
            return self._animation_speed
        if speed != self._animation_speed:
            self._animation_speed = speed
            # Do not invalidate the scene pixmaps or the registered tiles.
            # Rebuild only the scheduler: changing speed must be an atomic
            # clock change, otherwise floor navigation leaves stale deadlines
            # and only a subset of animated tiles starts again.
            self._animated_tile_frames.clear()
            self._animated_tile_last_refresh.clear()
            self._animation_deadline_heap.clear()
            now = self._animation_clock_ms()
            for key in self._animated_tile_states:
                heapq.heappush(self._animation_deadline_heap, (now - 1, key))
            if self._animated_tile_states:
                self._animation_timer.start()
        return self._animation_speed

    @property
    def brush_preview_enabled(self) -> bool:
        return self._brush_preview_enabled

    @property
    def brush_preview_count(self) -> int:
        return len(self._brush_preview_items)

    def set_selection_overlay(self, coords: tuple[TileCoord, ...]) -> None:
        self.clear_selection_overlay()
        export_style = self._selection_visual_mode == "export"
        fill = QColor(182, 255, 0, 62) if export_style else QColor(70, 150, 255, 62)
        outline = QColor("#b6ff00") if export_style else QColor("#4696ff")
        bounds = _solid_rect_bounds(tuple(coords))
        if bounds is not None:
            x1, y1, x2, y2 = bounds
            item = QGraphicsRectItem(
                QRectF(x1 * TILE_SIZE, y1 * TILE_SIZE,
                       (x2 - x1 + 1) * TILE_SIZE, (y2 - y1 + 1) * TILE_SIZE)
            )
            item.setBrush(QBrush(fill))
            item.setPen(QPen(outline, 1.0))
            item.setZValue(1001)
            self.addItem(item)
            self._selection_overlay_items.append(item)
            return
        for coord in coords:
            item = QGraphicsRectItem(
                QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            )
            item.setBrush(QBrush(fill))
            item.setPen(QPen(outline, 1.0))
            item.setZValue(1001)
            self.addItem(item)
            self._selection_overlay_items.append(item)

    def clear_selection_overlay(self) -> None:
        for item in self._selection_overlay_items:
            self.removeItem(item)
        self._selection_overlay_items.clear()

    def set_semantic_selection_overlay(self, coords: tuple[TileCoord, ...]) -> None:
        self.clear_semantic_selection_overlay()
        bounds = _solid_rect_bounds(tuple(coords))
        if bounds is None:
            return
        x1, y1, x2, y2 = bounds
        item = QGraphicsRectItem(QRectF(x1 * TILE_SIZE, y1 * TILE_SIZE,
                                        (x2 - x1 + 1) * TILE_SIZE,
                                        (y2 - y1 + 1) * TILE_SIZE))
        item.setBrush(QBrush(QColor(210, 170, 255, 52)))
        item.setPen(QPen(QColor("#c58cff"), 2.0, Qt.DashLine))
        item.setZValue(1002)
        self.addItem(item)
        self._semantic_selection_overlay_items.append(item)

    def clear_semantic_selection_overlay(self) -> None:
        for item in self._semantic_selection_overlay_items:
            self.removeItem(item)
            item.deleteLater()
        self._semantic_selection_overlay_items.clear()

    def set_spawn_preview(self, preview: tuple[dict, ...]) -> None:
        self.clear_spawn_preview()
        for row in preview:
            x, y, _z = row["coord"]
            radius = max(1, int(row.get("radius", 1)))
            item = QGraphicsEllipseItem((x - radius) * TILE_SIZE, (y - radius) * TILE_SIZE,
                                        (radius * 2 + 1) * TILE_SIZE, (radius * 2 + 1) * TILE_SIZE)
            item.setBrush(QBrush(QColor(255, 90, 180, 38)))
            item.setPen(QPen(QColor("#ff5ab4"), 1.5, Qt.DashLine))
            item.setZValue(1003)
            self.addItem(item)
            self._spawn_preview_items.append(item)

    def clear_spawn_preview(self) -> None:
        for item in self._spawn_preview_items:
            self.removeItem(item)
            item.deleteLater()
        self._spawn_preview_items.clear()

    @property
    def selection_overlay_count(self) -> int:
        return len(self._selection_overlay_items)

    def set_move_preview_overlay(self, coords: tuple[TileCoord, ...], valid: bool = True) -> None:
        self.clear_move_preview_overlay()
        brush = QBrush(QColor(80, 220, 180, 55) if valid else QColor(255, 77, 77, 55))
        pen = QPen(QColor("#50dcb4") if valid else QColor("#ff4d4d"), 1.2, Qt.DashLine)
        for coord in coords:
            item = QGraphicsRectItem(
                QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            )
            item.setBrush(brush)
            item.setPen(pen)
            item.setZValue(1002)
            self.addItem(item)
            self._move_preview_items.append(item)

    def clear_move_preview_overlay(self) -> None:
        for item in self._move_preview_items:
            self.removeItem(item)
        self._move_preview_items.clear()

    @property
    def move_preview_count(self) -> int:
        return len(self._move_preview_items)

    def set_paste_preview_overlay(self, coords: tuple[TileCoord, ...], valid: bool = True) -> None:
        self.clear_paste_preview_overlay()
        brush = QBrush(QColor(170, 120, 255, 55) if valid else QColor(255, 77, 77, 55))
        pen = QPen(QColor("#aa78ff") if valid else QColor("#ff4d4d"), 1.2, Qt.DashLine)
        for coord in coords:
            item = QGraphicsRectItem(
                QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            )
            item.setBrush(brush)
            item.setPen(pen)
            item.setZValue(1003)
            self.addItem(item)
            self._paste_preview_items.append(item)

    def clear_paste_preview_overlay(self) -> None:
        for item in self._paste_preview_items:
            self.removeItem(item)
        self._paste_preview_items.clear()

    @property
    def paste_preview_count(self) -> int:
        return len(self._paste_preview_items)

    def set_transform_preview_overlay(self, coords: tuple[TileCoord, ...], valid: bool = True) -> None:
        self.clear_transform_preview_overlay()
        brush = QBrush(QColor(255, 150, 80, 55) if valid else QColor(255, 77, 77, 55))
        pen = QPen(QColor("#ff9650") if valid else QColor("#ff4d4d"), 1.2, Qt.DashLine)
        for coord in coords:
            item = QGraphicsRectItem(QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE))
            item.setBrush(brush)
            item.setPen(pen)
            item.setZValue(1004)
            self.addItem(item)
            self._transform_preview_items.append(item)

    def clear_transform_preview_overlay(self) -> None:
        for item in self._transform_preview_items:
            self.removeItem(item)
        self._transform_preview_items.clear()

    @property
    def transform_preview_count(self) -> int:
        return len(self._transform_preview_items)

    def set_delete_preview_overlay(self, coords: tuple[TileCoord, ...], valid: bool = True) -> None:
        self.clear_delete_preview_overlay()
        brush = QBrush(QColor(255, 80, 80, 55) if valid else QColor(255, 77, 77, 35))
        pen = QPen(QColor("#ff5050") if valid else QColor("#aa3333"), 1.2, Qt.DashLine)
        for coord in coords:
            item = QGraphicsRectItem(QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE))
            item.setBrush(brush)
            item.setPen(pen)
            item.setZValue(1005)
            self.addItem(item)
            self._delete_preview_items.append(item)

    def clear_delete_preview_overlay(self) -> None:
        for item in self._delete_preview_items:
            self.removeItem(item)
        self._delete_preview_items.clear()

    def set_ai_diff_overlay(self, diff) -> None:
        self._clear_ai_diff_items()
        self._ai_visual_diff = diff
        self._render_ai_diff_overlay()

    def _render_ai_diff_overlay(self) -> None:
        self._clear_ai_diff_items()
        diff = self._ai_visual_diff
        if diff is None:
            return
        colors = {
            "add": (QColor(70, 200, 120, 72), QColor("#46c878")),
            "modify": (QColor(230, 176, 65, 72), QColor("#e6b041")),
            "remove": (QColor(220, 70, 70, 72), QColor("#dc4646")),
        }
        visible = self._last_visible_bounds or self._engine.get_visible_bounds()
        min_x, min_y, max_x, max_y = visible
        for entry in getattr(diff, "entries", ()):
            if entry.coord.z != self._current_floor:
                continue
            # Keep the review overlay bounded to the visible viewport. The
            # complete diff remains staged in memory and is still applied.
            if not (min_x <= entry.coord.x < max_x and min_y <= entry.coord.y < max_y):
                continue
            fill, outline = colors.get(entry.change_type, colors["modify"])
            if not entry.valid:
                fill, outline = QColor(255, 55, 55, 90), QColor("#ff3737")
            item = QGraphicsRectItem(
                QRectF(entry.coord.x * TILE_SIZE, entry.coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            )
            item.setBrush(QBrush(fill))
            item.setPen(QPen(outline, 1.4, Qt.DashLine))
            item.setZValue(1010)
            self.addItem(item)
            self._ai_diff_items.append(item)

    def clear_ai_diff_overlay(self) -> None:
        self._ai_visual_diff = None
        self._clear_ai_diff_items()

    def set_ai_review_block(self, coords) -> None:
        """Highlight the user-selected certified review block only."""
        for item in self._ai_review_block_items:
            self.removeItem(item)
        self._ai_review_block_items.clear()
        for coord in tuple(coords or ()):
            if coord.z != self._current_floor:
                continue
            item = QGraphicsRectItem(QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE))
            item.setBrush(QBrush(QColor(255, 220, 80, 35)))
            item.setPen(QPen(QColor("#ffe066"), 2.2, Qt.SolidLine))
            item.setZValue(1020)
            self.addItem(item)
            self._ai_review_block_items.append(item)

    def set_viewport_observations(self, report) -> None:
        self.clear_viewport_observations()
        if not isinstance(report, dict):
            return
        colors = {
            "error": (QColor(255, 55, 55, 48), QColor("#ff3737")),
            "warning": (QColor(230, 176, 65, 42), QColor("#e6b041")),
            "info": (QColor(70, 150, 220, 36), QColor("#4696dc")),
        }
        for observation in report.get("observations", ()):
            if not isinstance(observation, dict) or int(observation.get("z", -1)) != self._current_floor:
                continue
            fill, outline = colors.get(str(observation.get("severity", "warning")), colors["warning"])
            item = QGraphicsRectItem(QRectF(
                int(observation["x"]) * TILE_SIZE, int(observation["y"]) * TILE_SIZE,
                TILE_SIZE, TILE_SIZE,
            ))
            item.setBrush(QBrush(fill))
            item.setPen(QPen(outline, 1.2, Qt.DotLine))
            item.setToolTip(str(observation.get("message", observation.get("code", "Viewport issue"))))
            item.setZValue(1008)
            self.addItem(item)
            self._critic_items.append(item)

    def clear_viewport_observations(self) -> None:
        for item in self._critic_items:
            self.removeItem(item)
        self._critic_items.clear()

    def _clear_ai_diff_items(self) -> None:
        for item in self._ai_diff_items:
            self.removeItem(item)
        self._ai_diff_items.clear()

    @property
    def ai_diff_overlay_count(self) -> int:
        return len(self._ai_diff_items)

    @property
    def delete_preview_count(self) -> int:
        return len(self._delete_preview_items)

    def active_tool(self) -> str:
        tool_manager = getattr(getattr(self._services, "editor", None), "tool_manager", None)
        return getattr(tool_manager, "active_tool", "brush")

    def set_selection_visual_mode(self, mode: str) -> None:
        if mode not in ("normal", "export"):
            raise ValueError(f"Unknown selection visual mode: {mode}")
        self._selection_visual_mode = mode
        state = self.selection_state()
        if state.selected_tiles:
            self.set_selection_overlay(state.selected_tiles)

    def set_shift_selection_export(self, enabled: bool) -> None:
        self._shift_selection_export = bool(enabled)
        if not self._shift_selection_export and self._selection_visual_mode == "export":
            self.set_selection_visual_mode("normal")

    def set_active_tool(self, tool: str) -> None:
        tool_manager = getattr(getattr(self._services, "editor", None), "tool_manager", None)
        if tool_manager is not None:
            tool_manager.set_active_tool(tool)

    def clear_active_brush(self) -> None:
        """Synchronously disarm palette and viewport brush state."""
        palette = getattr(getattr(self._services, "editor", None), "palette_manager", None)
        if palette is not None:
            palette.select_brush(None, None)
        self._brush_state.clear_active_brush()
        self.clear_brush_preview()

    def begin_selection_at(self, grid_x: int, grid_y: int, modifiers: dict[str, bool] | None = None):
        controller = self._selection_controller()
        self.set_selection_visual_mode(
            "export"
            if modifiers and modifiers.get("shift") and self._shift_selection_export
            else "normal"
        )
        coord = TileCoord(grid_x, grid_y, self._current_floor)
        state = controller.begin_selection(coord, self._current_floor, modifiers)
        self.set_selection_overlay(state.selected_tiles)
        self._render_diagnostics.extend(controller.diagnostics[-1:])
        self.selection_changed.emit(state)
        return state

    def update_selection_at(self, grid_x: int, grid_y: int):
        controller = self._selection_controller()
        coord = TileCoord(grid_x, grid_y, self._current_floor)
        state = controller.update_selection(coord)
        self.set_selection_overlay(state.selected_tiles)
        self._render_diagnostics.extend(controller.diagnostics[-1:])
        self.selection_changed.emit(state)
        return state

    def commit_selection(self):
        controller = self._selection_controller()
        state = controller.commit_selection()
        self.set_selection_overlay(state.selected_tiles)
        self._render_diagnostics.extend(controller.diagnostics[-1:])
        self.selection_changed.emit(state)
        return state

    def clear_selection(self):
        controller = self._selection_controller()
        state = controller.clear_selection()
        self.clear_selection_overlay()
        self._render_diagnostics.extend(controller.diagnostics[-1:])
        self.selection_changed.emit(state)
        return state

    def create_copy_buffer_from_selection(self):
        editor = getattr(self._services, "editor", None)
        if editor is None:
            controller = self._selection_controller()
            return controller.create_snapshot()
        snapshot = editor.create_copy_buffer_from_selection()
        self._render_diagnostics.extend(editor.selection_controller.diagnostics[-1:])
        return snapshot

    def begin_move_at(self, grid_x: int, grid_y: int):
        controller = self._move_controller()
        state = controller.begin_move(TileCoord(grid_x, grid_y, self._current_floor))
        self.set_move_preview_overlay(state.preview.target_tiles, state.preview.valid)
        self._render_diagnostics.extend(controller.diagnostics[-1:])
        self.move_changed.emit(state.preview)
        return state

    def update_move_preview_at(self, grid_x: int, grid_y: int):
        controller = self._move_controller()
        preview = controller.update_preview(TileCoord(grid_x, grid_y, self._current_floor))
        self.set_move_preview_overlay(preview.target_tiles, preview.valid)
        self._render_diagnostics.extend(controller.diagnostics[-1:])
        self.move_changed.emit(preview)
        return preview

    def commit_move(self):
        controller = self._move_controller()
        origin = controller.state.origin_tiles
        preview = controller.state.preview
        result = controller.commit_move()
        self._render_diagnostics.extend(controller.diagnostics[-3:])
        self.clear_move_preview_overlay()
        if result.ok:
            moved = tuple(result.payload or preview.target_tiles)
            dirty_coords = tuple(origin) + moved
            dirty_manager = getattr(getattr(self._services, "editor", None), "dirty_chunk_manager", None)
            if dirty_manager is not None:
                dirty_manager.mark_coords(dirty_coords)
            self.invalidate_changed_chunks(dirty_coords)
            self.set_selection_overlay(moved)
            self.selection_changed.emit(self._selection_controller().get_selection_state())
            self.document_mutated.emit(dirty_coords)
        self.move_changed.emit(result)
        return result

    def cancel_move(self):
        state = self._move_controller().cancel_move()
        self.clear_move_preview_overlay()
        self.move_changed.emit(state)
        return state

    def copy_selection_to_clipboard(self):
        result = self._clipboard_engine().copy()
        self._render_diagnostics.extend(self._clipboard_engine().diagnostics[-2:])
        self.clipboard_changed.emit(result)
        return result

    def begin_paste_preview_at(self, grid_x: int, grid_y: int):
        return self.update_paste_preview_at(grid_x, grid_y)

    def update_paste_preview_at(self, grid_x: int, grid_y: int):
        engine = self._clipboard_engine()
        preview = engine.paste_preview(TileCoord(grid_x, grid_y, self._current_floor))
        self.set_paste_preview_overlay(preview.coords, preview.valid)
        self._render_diagnostics.extend(engine.diagnostics[-2:])
        self.clipboard_changed.emit(preview)
        return preview

    def commit_paste(self):
        engine = self._clipboard_engine()
        preview = engine.preview
        result = engine.commit()
        self._render_diagnostics.extend(engine.diagnostics[-3:])
        self.clear_paste_preview_overlay()
        if result.ok:
            coords = tuple(result.payload or preview.coords)
            dirty_manager = getattr(getattr(self._services, "editor", None), "dirty_chunk_manager", None)
            if dirty_manager is not None:
                dirty_manager.mark_coords(coords)
            self.invalidate_changed_chunks(coords)
            self.set_selection_overlay(coords)
            self._selection_controller().add_to_selection(())
            self._selection_controller().state.selected_tiles = coords
            self._selection_controller().state.bounds = self._selection_controller()._bounds(coords)
            self._services.editor.session.set_selection(coords)
            self.selection_changed.emit(self._selection_controller().get_selection_state())
            self.document_mutated.emit(coords)
        self.clipboard_changed.emit(result)
        return result

    def cancel_paste(self):
        self._clipboard_engine().cancel_paste()
        self.clear_paste_preview_overlay()
        self.clipboard_changed.emit(self._clipboard_engine().preview)
        return self._clipboard_engine().preview

    def preview_transform(self, mode: str):
        controller = self._transform_controller()
        preview = controller.create_preview(mode)
        self.set_transform_preview_overlay(preview.target_coords, preview.valid)
        self._render_diagnostics.extend(controller.diagnostics.entries[-3:])
        self.transform_changed.emit(preview)
        return preview

    def commit_transform(self):
        controller = self._transform_controller()
        preview = controller.get_preview_state()
        result = controller.commit_transform()
        self._render_diagnostics.extend(controller.diagnostics.entries[-4:])
        self.clear_transform_preview_overlay()
        if result.ok:
            coords = tuple(result.payload or preview.target_coords)
            dirty_coords = preview.source_coords + coords
            dirty_manager = getattr(getattr(self._services, "editor", None), "dirty_chunk_manager", None)
            if dirty_manager is not None:
                dirty_manager.mark_coords(dirty_coords)
            self.invalidate_changed_chunks(dirty_coords)
            self.set_selection_overlay(coords)
            self.selection_changed.emit(self._selection_controller().get_selection_state())
            self.document_mutated.emit(dirty_coords)
        self.transform_changed.emit(result)
        return result

    def cancel_transform(self):
        controller = self._transform_controller()
        controller.cancel_transform()
        self.clear_transform_preview_overlay()
        self.transform_changed.emit(controller.get_preview_state())

    def preview_delete(self, mode: str | None = None):
        controller = self._delete_controller()
        preview = controller.create_preview(mode)
        self.set_delete_preview_overlay(preview.affected_coords + preview.skipped_coords, preview.valid)
        self._render_diagnostics.extend(controller.diagnostics.entries[-3:])
        self.delete_changed.emit(preview)
        return preview

    def commit_delete(self):
        controller = self._delete_controller()
        preview = controller.get_preview_state()
        result = controller.commit_delete()
        self._render_diagnostics.extend(controller.diagnostics.entries[-6:])
        self.clear_delete_preview_overlay()
        if result.ok:
            dirty_coords = preview.affected_coords + preview.skipped_coords
            dirty_manager = getattr(getattr(self._services, "editor", None), "dirty_chunk_manager", None)
            if dirty_manager is not None:
                dirty_manager.mark_coords(dirty_coords)
            self.invalidate_changed_chunks(dirty_coords)
            self.clear_selection_overlay()
            self.selection_changed.emit(self._selection_controller().get_selection_state())
            self.document_mutated.emit(dirty_coords)
        self.delete_changed.emit(result)
        return result

    def cancel_delete(self):
        controller = self._delete_controller()
        controller.cancel_delete()
        self.clear_delete_preview_overlay()
        self.delete_changed.emit(controller.get_preview_state())

    def set_momentary_modifiers(self, modifiers: dict[str, bool]) -> None:
        """Carry Alt into the next paint gesture as RME's forced-placement flag.

        Shift is deliberately excluded: Workspace reserves Shift+left for
        rectangular selection, while RME uses Shift OR Alt here
        (map_display.cpp:520,926).
        """
        self._brush_state.set_momentary_flags(("alt",) if modifiers.get("alt") else ())

    def begin_paint_stroke(self) -> bool:
        """Start one atomic RME paint gesture for brush families that compose."""
        if self._services is None or self.active_tool() in {"fill", "replace", "erase", "eraser"}:
            return False
        brush = self._brush_state.to_brush_data()
        definition = brush.brush_definition
        semantic_type = str(getattr(definition, "brush_type", brush.brush_type or "raw")).lower()
        structural_kind = None
        editor = getattr(self._services, "editor", None)
        if definition is not None and editor is not None:
            structural_kind = editor.brush_database._rule_engine.structural_kind_for(definition)
        center_sensitive = bool(structural_kind in {"wall", "mountain"} or semantic_type == "doodad")
        if not center_sensitive and semantic_type not in {"ground", "raw", "item", "table", "carpet", "paint"}:
            return False
        if brush.tile_id is None:
            return False
        self.cancel_paint_stroke()
        self.clear_brush_preview()
        # Paridad RME canSmear()/oneSizeFitsAll() (source/map_display.cpp:847-856,
        # source/doodad_brush.h:81-87): los flags vienen del brush XML cargado.
        self._paint_stroke_draggable = bool(getattr(definition, "draggable", True))
        if bool(getattr(definition, "one_size", False)) and brush.size != 1:
            brush = replace(brush, size=1)
        self._paint_stroke_active = True
        self._paint_stroke_brush = brush
        self._paint_stroke_center_sensitive = center_sensitive
        # Paridad RME: ground/raw/item/table/carpet/paint no estructurales se
        # pintan EN VIVO durante el arrastre; el resto conserva el staging
        # diferido porque su resultado depende del contexto final del gesto.
        self._paint_stroke_live = (
            not center_sensitive
            and semantic_type in {"ground", "raw", "item", "table", "carpet", "paint"}
        )
        self._paint_stroke_snapshot = None
        return True

    @property
    def paint_stroke_active(self) -> bool:
        return self._paint_stroke_active

    def _stroke_cover_coords(self, coords: tuple[TileCoord, ...]) -> bool:
        """Añade el pre-pintado de `coords` al before-state del gesto.

        Usa solo API pública (capture_edit_snapshot) y conserva el estado
        más antiguo por tile (ver _merge_stroke_snapshot).
        """
        map_service = getattr(self._services, "map", None)
        capture = getattr(map_service, "capture_edit_snapshot", None)
        if not callable(capture):
            return False
        try:
            result = capture(coords)
        except Exception:
            return False
        if not result.ok or result.payload is None:
            return False
        extra = result.payload
        if self._paint_stroke_snapshot is None:
            self._paint_stroke_snapshot = extra
        else:
            self._paint_stroke_snapshot = _merge_stroke_snapshot(
                self._paint_stroke_snapshot, extra
            )
        return True

    def _stage_paint_stroke_at(self, coord: TileCoord) -> bool:
        brush = self._paint_stroke_brush
        if brush is None:
            return False
        coords = BrushPatternEngine().footprint(
            coord, brush.size, brush.placement_mode
        ).ordered_coords
        new_coords: list[TileCoord] = [
            target for target in coords if target not in self._paint_stroke_coords
        ]
        # RME canSmear() == false: el click aplica una sola vez y el arrastre
        # no sigue añadiendo centros al gesto.
        if not new_coords or (
            not getattr(self, "_paint_stroke_draggable", True) and self._paint_stroke_centers
        ):
            return True
        # Validar solo las coords nuevas: en un arrastre el footprint se
        # solapa entre eventos y revalidar todas las coords era O(size²) por
        # mouse-move (RME valida al aplicar, no en cada movimiento del cursor).
        if not self._paint_stroke_center_sensitive:
            for target in new_coords:
                validation = self._services.validator.validate_tile_placement(
                    target.x, target.y, target.z, brush
                )
                if not validation.ok:
                    self._render_diagnostics.append(f"paint stroke rejected: {validation.message}")
                    return False
        self._paint_stroke_centers.append(coord)
        for target in new_coords:
            self._paint_stroke_coords[target] = None
        if self._paint_stroke_live:
            # El tile aparece al pintar, no al soltar. Si no se puede cubrir
            # el before-state, se degrada al staging diferido clásico.
            if not self._stroke_cover_coords(tuple(new_coords)):
                self._paint_stroke_live = False
                self._append_brush_preview(tuple(new_coords))
            else:
                return self._dispatch_paint_coords(tuple(new_coords), brush, coord)
        else:
            self._append_brush_preview(tuple(new_coords))
        return True

    def _append_brush_preview(self, coords: tuple[TileCoord, ...]) -> None:
        for coord in coords:
            item = QGraphicsRectItem(
                QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            )
            item.setBrush(QBrush(QColor(255, 204, 0, 70)))
            # Sin grid interno: solo relleno translúcido, sin borde por celda.
            item.setPen(Qt.NoPen)
            item.setZValue(1000)
            self.addItem(item)
            self._brush_preview_items.append(item)

    def commit_paint_stroke(self) -> bool:
        if not self._paint_stroke_active:
            return False
        brush = self._paint_stroke_brush
        coords = tuple(self._paint_stroke_coords)
        centers = tuple(self._paint_stroke_centers)
        center_sensitive = self._paint_stroke_center_sensitive
        live = self._paint_stroke_live
        snapshot = self._paint_stroke_snapshot
        self._reset_paint_stroke()
        if brush is None or not coords:
            return False
        if live and snapshot is not None:
            # Lo pintado en vivo colapsa a UNA entrada de undo (paridad RME:
            # gesto = un undo), igual que el dispatch único diferido.
            try:
                result = self._services.map.commit_edit_transaction(snapshot, "PAINT_STROKE")
            except Exception as exc:  # noqa: BLE001 - el pintado ya es visible
                self._render_diagnostics.append(f"stroke atomic collapse failed: {exc}")
                return True
            if not result.ok:
                self._render_diagnostics.append(
                    f"stroke atomic collapse rejected: {result.message}"
                )
            self.document_mutated.emit(coords)
            # Fase 10: registrar edición humana tras pincelado en zona IA
            try:
                tracker = get_human_feedback_tracker()
                for c in coords:
                    x, y, z = int(c.x), int(c.y), int(c.z)
                    try:
                        stack = self._services.map.get_tile_stack(x, y, z)
                    except Exception:
                        stack = None
                    tracker.record_edit_at_coord(
                        x, y, z, [((x, y, z), stack)],
                        action_kind='manual_edit',
                    )
            except Exception:
                pass  # no bloquear la UI por errores de feedback
            return True
        center = centers[-1] if centers else coords[len(coords) // 2]
        return self._dispatch_paint_coords(
            coords,
            brush,
            center,
            label="PAINT_STROKE",
            centers=centers if center_sensitive else (),
        )

    def cancel_paint_stroke(self) -> None:
        if self._paint_stroke_active or self._paint_stroke_coords:
            self._reset_paint_stroke()

    def _reset_paint_stroke(self) -> None:
        self._paint_stroke_active = False
        self._paint_stroke_brush = None
        self._paint_stroke_center_sensitive = False
        self._paint_stroke_draggable = True
        self._paint_stroke_live = False
        self._paint_stroke_snapshot = None
        self._paint_stroke_centers.clear()
        self._paint_stroke_coords.clear()
        self.clear_brush_preview()

    def paint_at(self, grid_x: int, grid_y: int) -> bool:
        """Commit paint through WorkspaceServices after validation."""
        if self._services is None:
            self._render_diagnostics.append("paint rejected: WorkspaceServices unavailable")
            return False

        coord = TileCoord(grid_x, grid_y, self._current_floor)
        if self._paint_stroke_active:
            return self._stage_paint_stroke_at(coord)
        editor = getattr(self._services, "editor", None)
        tool = self.active_tool()
        if tool in {"erase", "eraser"}:
            logger.info(
                "ERASE_GESTURE_BEGIN x=%s y=%s z=%s tool=%s source=active_tool",
                coord.x, coord.y, coord.z, tool,
            )
            result = self._services.map.erase_tiles((coord,))
            if not result.ok:
                self._render_diagnostics.append(f"erase rejected: {result.message}")
                logger.warning("ERASE_GESTURE_REJECTED x=%s y=%s z=%s message=%s", coord.x, coord.y, coord.z, result.message)
                return False
            dirty_coords = (coord,)
            self.invalidate_changed_chunks(dirty_coords)
            self.document_mutated.emit(dirty_coords)
            self.tile_painted.emit(coord)
            logger.info("ERASE_GESTURE_OK x=%s y=%s z=%s", coord.x, coord.y, coord.z)
            return True

        brush = self._brush_state.to_brush_data()
        semantic_without_sprite = {
            "optional-border", "pz", "no-pvp", "logout", "pvp", "house",
            "house-exit", "waypoint", "zone", "monster", "npc",
            "spawn-monster", "spawn-npc",
            "door-normal", "door-locked", "door-magic", "door-quest",
            "door-hatch", "window-normal",
        }
        if brush.tile_id is None and brush.brush_type not in semantic_without_sprite:
            self._render_diagnostics.append("paint rejected: no active brush")
            logger.warning(
                "PAINT_GESTURE_REJECTED x=%s y=%s z=%s reason=no_active_brush tool=%s brush_type=%s tileset=%s",
                coord.x, coord.y, coord.z, tool, brush.brush_type, brush.tileset_id,
            )
            return False
        if tool in {"fill", "replace"}:
            operation = editor.flood_fill if tool == "fill" else editor.replace_ground
            result = operation(coord, brush)
            if not result.ok:
                self._render_diagnostics.append(f"{tool} rejected: {result.message}")
                return False
            dirty_coords = tuple(result.payload or ())
            self.invalidate_changed_chunks(dirty_coords)
            self.document_mutated.emit(dirty_coords)
            self.tile_painted.emit(coord)
            return True

        coords = BrushPatternEngine().footprint(coord, brush.size, brush.placement_mode).ordered_coords
        if brush.tile_id is not None:
            for target in coords:
                validation = self._services.validator.validate_tile_placement(
                    target.x, target.y, target.z, brush
                )
                if not validation.ok:
                    self._render_diagnostics.append(f"paint rejected: {validation.message}")
                    return False

        self._render_diagnostics.append(
            f"paint requested: x={coord.x} y={coord.y} z={coord.z} tiles={len(coords)}"
        )
        logger.info(
            "PAINT_GESTURE_BEGIN x=%s y=%s z=%s tool=%s brush_type=%s tile_id=%s material_id=%s tileset=%s targets=%s",
            coord.x, coord.y, coord.z, tool, brush.brush_type, brush.tile_id,
            brush.material_id, brush.tileset_id, len(coords),
        )
        return self._dispatch_paint_coords(coords, brush, coord)

    def _dispatch_paint_coords(
        self,
        coords: tuple[TileCoord, ...],
        brush,
        center: TileCoord,
        *,
        label: str = "PAINT_GESTURE",
        centers: tuple[TileCoord, ...] = (),
    ) -> bool:
        editor = getattr(self._services, "editor", None)
        dispatch = (
            getattr(editor, "dispatch_paint_stroke", None)
            if centers
            else getattr(editor, "dispatch_paint_brush", None)
        )
        if not callable(dispatch):
            self._render_diagnostics.append("paint rejected: transactional editor unavailable")
            return False
        logger.info(
            "%s_COMMIT x=%s y=%s z=%s tile_id=%s targets=%s",
            label, center.x, center.y, center.z, brush.tile_id, len(coords),
        )
        result = (
            dispatch(centers, brush)
            if centers
            else dispatch(coords, brush, center=center)
        )
        if not result.ok:
            self._render_diagnostics.append(f"paint rejected: {result.message}")
            logger.warning(
                "PAINT_GESTURE_REJECTED x=%s y=%s z=%s tile_id=%s message=%s blocker=%s",
                center.x, center.y, center.z, brush.tile_id, result.message, result.blocker,
            )
            return False

        payload = result.payload
        dirty_coords = getattr(payload, "affected_coords", ())
        if not dirty_coords and isinstance(payload, dict):
            dirty_coords = payload.get("affected_coords", ())
        dirty_coords = tuple(dict.fromkeys(dirty_coords or coords))
        dirty_manager = getattr(editor, "dirty_chunk_manager", None)
        if dirty_manager is not None:
            dirty_manager.mark_coords(dirty_coords)
        self.invalidate_changed_chunks(dirty_coords)
        self._render_diagnostics.append(f"paint accepted: {result.message}")
        logger.info(
            "PAINT_GESTURE_OK x=%s y=%s z=%s tile_id=%s affected=%s message=%s",
            center.x, center.y, center.z, brush.tile_id, len(dirty_coords), result.message,
        )
        self.document_mutated.emit(dirty_coords)
        self.tile_painted.emit(center)
        return True

    def erase_at(self, grid_x: int, grid_y: int) -> bool:
        """Undraw the active RME brush without destroying unrelated stack data."""
        if self._services is None:
            self._render_diagnostics.append("erase rejected: WorkspaceServices unavailable")
            return False
        coord = TileCoord(grid_x, grid_y, self._current_floor)
        brush = self._brush_state.to_brush_data()
        editor = getattr(self._services, "editor", None)
        dispatch = getattr(editor, "dispatch_erase_brush", None)
        if not callable(dispatch):
            self._render_diagnostics.append("erase rejected: semantic editor unavailable")
            return False
        coords = BrushPatternEngine().footprint(
            coord, brush.size, brush.placement_mode
        ).ordered_coords
        logger.info(
            "ERASE_GESTURE_BEGIN x=%s y=%s z=%s brush_type=%s tile_id=%s targets=%s source=modifier",
            coord.x, coord.y, coord.z, brush.brush_type, brush.tile_id, len(coords),
        )
        result = dispatch(coords, brush)
        if not result.ok:
            self._render_diagnostics.append(f"erase rejected: {result.message}")
            logger.warning("ERASE_GESTURE_REJECTED x=%s y=%s z=%s message=%s", coord.x, coord.y, coord.z, result.message)
            return False
        dirty_coords = tuple(result.payload or coords)
        self.invalidate_changed_chunks(dirty_coords)
        self.document_mutated.emit(dirty_coords)
        self.tile_painted.emit(coord)
        logger.info("ERASE_GESTURE_OK x=%s y=%s z=%s affected=%s", coord.x, coord.y, coord.z, len(dirty_coords))
        return True

    def select_all_current_floor(self):
        state = self._services.editor.select_all_current_floor(self._current_floor)
        self.set_selection_overlay(state.selected_tiles)
        self.selection_changed.emit(state)
        return state

    def cut_selection(self):
        coords = self._selection_controller().get_selection_state().selected_tiles
        result = self._services.editor.cut_selection()
        self.clipboard_changed.emit(result)
        if result.ok:
            self.invalidate_changed_chunks(tuple(coords))
            self.clear_selection_overlay()
            self.selection_changed.emit(self._selection_controller().get_selection_state())
            self.document_mutated.emit(tuple(coords))
        return result

    def remove_item_from_tile(self, grid_x: int, grid_y: int, item_id: int) -> CoreOperationResult:
        """Remove one item id from a single tile (Browse Field parity).

        Transactional + undoable via the editor controller; chunks are
        invalidated and the document marked mutated on success.
        """
        editor = getattr(self._services, "editor", None)
        remove = getattr(editor, "remove_item_id", None)
        if editor is None or not callable(remove):
            self._render_diagnostics.append("remove rejected: editor unavailable")
            return CoreOperationResult(False, "Editor no disponible")
        coord = TileCoord(grid_x, grid_y, self._current_floor)
        try:
            result = remove(int(item_id), (coord,))
        except (TypeError, ValueError) as exc:
            return CoreOperationResult(False, f"Item id invalido: {exc}")
        if result.ok:
            coords = tuple(result.payload or (coord,))
            dirty_manager = getattr(editor, "dirty_chunk_manager", None)
            if dirty_manager is not None:
                dirty_manager.mark_coords(coords)
            self.invalidate_changed_chunks(coords)
            self.document_mutated.emit(coords)
        return result

    def update_brush_preview_at(self, grid_x: int, grid_y: int) -> tuple[TileCoord, ...]:
        coord = TileCoord(grid_x, grid_y, self._current_floor)
        self._last_cursor = coord
        brush = self._brush_state.to_brush_data()
        if bool(getattr(brush.brush_definition, "one_size", False)) and brush.size != 1:
            brush = replace(brush, size=1)
        controller = getattr(getattr(self._services, "editor", None), "brush_preview_controller", None)
        if controller is not None:
            state = controller.update_preview(coord, brush)
            coords = state.footprint
            self._last_preview_valid = state.valid
            self._render_diagnostics.extend(controller.diagnostics[-1:])
        else:
            coords = BrushPatternEngine().footprint(coord, brush.size, brush.placement_mode).ordered_coords
            self._last_preview_valid = brush.tile_id is not None
        self.set_brush_preview(coords)
        self._update_brush_ghost(coord, brush)
        return coords

    def refresh_brush_preview(self) -> None:
        """Re-evalúa el preview sobre el último cursor tras cambiar de brush/item.

        Sin esto el ghost quedaba congelado en el item anterior hasta mover
        el mouse un tile. No muta el mapa, solo refresca overlays.
        """
        if self._last_cursor is None or not self._brush_preview_enabled:
            return
        try:
            if self.active_tool() in ("selection", "move", "paste"):
                return
        except Exception:
            pass
        try:
            self.update_brush_preview_at(self._last_cursor.x, self._last_cursor.y)
        except Exception:
            pass

    def _clear_brush_ghost(self) -> None:
        for item in getattr(self, "_brush_ghost_items", []):
            try:
                self.removeItem(item)
            except Exception:
                pass
        self._brush_ghost_items = []
        self._last_ghost_tile_id = None

    def _update_brush_ghost(self, coord: TileCoord, brush) -> None:
        """Ghost semitransparente del item activo bajo el cursor (paridad RME)."""
        self._clear_brush_ghost()
        if not self._brush_preview_enabled:
            return
        tile_id = getattr(brush, "tile_id", None)
        if tile_id is None:
            return  # tools semánticos (pz/logout/...) solo usan el relleno
        try:
            renderer = getattr(self, "_tile_renderer", None)
            frames = renderer.icon_frames_for_item(int(tile_id), cap=1) if renderer is not None else ()
        except Exception:
            return
        if not frames:
            return
        pixmap = frames[0]
        if pixmap is None or pixmap.isNull():
            return
        try:
            from PySide6.QtWidgets import QGraphicsPixmapItem
            # El ghost cubre TODO el footprint del brush size (antes un solo
            # tile aunque el pincel fuera 3x3+). Solo pinceles puntuales
            # (semanticos/estructurales) conservan el ghost unico.
            targets = [(coord.x, coord.y)]
            try:
                brush = self._brush_state.to_brush_data()
                size = int(getattr(brush, "size", 1) or 1)
                if size > 1:
                    coords = BrushPatternEngine().footprint(
                        coord, size, getattr(brush, "placement_mode", None)).ordered_coords
                    if coords:
                        targets = [(c.x, c.y) for c in coords]
            except Exception:
                pass
            w, h = pixmap.width(), pixmap.height()
            for tx, ty in targets:
                ghost = QGraphicsPixmapItem(pixmap)
                ghost.setOpacity(0.65)
                ghost.setZValue(1001)
                # Centrado sobre el tile; si el sprite es más alto (muros,
                # árboles) se apoya abajo como en el mapa.
                ghost.setPos(
                    tx * TILE_SIZE + (TILE_SIZE - w) / 2,
                    ty * TILE_SIZE + (TILE_SIZE - h) / 2,
                )
                self.addItem(ghost)
                self._brush_ghost_items.append(ghost)
            self._last_ghost_tile_id = int(tile_id)
        except Exception:
            pass

    def _selection_controller(self):
        controller = getattr(getattr(self._services, "editor", None), "selection_controller", None)
        if controller is None:
            raise RuntimeError("MapScene selection requires WorkspaceServices.editor.selection_controller")
        return controller

    def _move_controller(self):
        controller = getattr(getattr(self._services, "editor", None), "move_controller", None)
        if controller is None:
            raise RuntimeError("MapScene move requires WorkspaceServices.editor.move_controller")
        return controller

    def _clipboard_engine(self):
        engine = getattr(getattr(self._services, "editor", None), "clipboard_engine", None)
        if engine is None:
            raise RuntimeError("MapScene clipboard requires WorkspaceServices.editor.clipboard_engine")
        return engine

    def _transform_controller(self):
        controller = getattr(getattr(self._services, "editor", None), "transform_controller", None)
        if controller is None:
            raise RuntimeError("MapScene transform requires WorkspaceServices.editor.transform_controller")
        return controller

    def _delete_controller(self):
        controller = getattr(getattr(self._services, "editor", None), "delete_controller", None)
        if controller is None:
            raise RuntimeError("MapScene delete requires WorkspaceServices.editor.delete_controller")
        return controller

    def set_brush_preview(self, coords: tuple[TileCoord, ...]) -> None:
        self.clear_brush_preview()
        if not self._brush_preview_enabled:
            return
        brush = QBrush(QColor(255, 204, 0, 70) if self._last_preview_valid else QColor(255, 77, 77, 70))
        # Sin grid interno: solo relleno translúcido, sin borde por celda.
        for coord in coords:
            item = QGraphicsRectItem(
                QRectF(coord.x * TILE_SIZE, coord.y * TILE_SIZE, TILE_SIZE, TILE_SIZE)
            )
            item.setBrush(brush)
            item.setPen(Qt.NoPen)
            item.setZValue(1000)
            self.addItem(item)
            self._brush_preview_items.append(item)

    def render_stats(self) -> dict[str, Any]:
        stats = dict(self._render_stats)
        stats["renderer"] = self._tile_renderer.stats()
        stats["scene_item_count"] = len(self.items())
        stats["dirty_scene_rects"] = tuple(
            (rect.x(), rect.y(), rect.width(), rect.height())
            for rect in self._render_engine.dirty_regions.scene_rects()
        )
        return stats

    def render_diagnostics(self) -> tuple[str, ...]:
        return tuple(self._render_diagnostics) + self._tile_renderer.diagnostics()

    def clear_render_caches(self) -> None:
        self._render_engine.clear_caches()
        self._tile_renderer.clear_caches()
        self._chunk_cache.clear()
        self._remove_light_overlay()
        for item in self._pixmap_items.values():
            self.removeItem(item)
        self._pixmap_items.clear()
        # Overlays atados a tiles: sin este clear quedaban flotando en el
        # viewport al cerrar/abrir mapa (nombres+barras NPC sobre el fondo
        # negro; los shade son negros sobre negro y no se notaban).
        for item in self._shade_overlay_items.values():
            self.removeItem(item)
        self._shade_overlay_items.clear()
        for item in self._render_indicator_items.values():
            self.removeItem(item)
        self._render_indicator_items.clear()
        for overlays in self._npc_name_items.values():
            for overlay in overlays:
                self.removeItem(overlay)
        self._npc_name_items.clear()
        self._animated_tile_states.clear()
        self._animated_tile_frames.clear()
        self._animated_tile_min_duration.clear()
        self._animated_tile_last_refresh.clear()
        self._animation_deadline_heap.clear()
        self._animation_timer.stop()
        for item in self._tile_items.values():
            self.removeItem(item)
        self._tile_items.clear()
        self._render_diagnostics.clear()

    def shutdown(self) -> None:
        """Stop scene activity before the owning window is destroyed."""
        for timer in (
            self._animation_timer,
            self._prefetch_timer,
            self._overlay_timer,
            self._progressive_render_timer,
        ):
            timer.stop()
        self._tile_renderer.clear_caches()
