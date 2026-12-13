from __future__ import annotations

import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap, QRegion

from workspace_core.asset_constants import PMX07_ASSET_BLOCKER
from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
from workspace_core.interfaces import TileCoord, TileState, TileStack

from .animation_resolver import AnimationResolver
from .appearance_provider import AppearanceProvider
from .appearance_resolver import AppearanceResolver
from .creature_look import CreatureLook, CreatureLookResolver
from .light_field import eight_bit_to_rgb
from .pixmap_cache import CachedPixmap, PixmapCache
from .render_context import RenderContext
from .sprite_decoder import SpriteDecoder
from .sprite_resolver import SpriteResolver
from .sprite_sheet_resolver import SpriteSheetResolver
from .texture_cache import TextureCache


DRAW_ORDER = (
    "Ground",
    "Border",
    "Bottom Item",
    "Stack Item",
    "Decoration",
    "Top Item",
    "SpawnIndicator",
    "Creature",
    "Effects",
    "Selection",
    "Overlay",
)

# OTBM liquid ids to sprite subtypes, verbatim from
# Item::liquidSubTypeToSpriteSubType (remeres-map-editor/source/item.cpp).
_LIQUID_SPRITE_SUBTYPE = {
    0: 0,
    1: 1,
    5: 2,
    11: 2,
    3: 3,
    4: 3,
    7: 3,
    13: 3,
    16: 3,
    17: 3,
    6: 4,
    8: 5,
    12: 5,
    14: 5,
    9: 6,
    15: 6,
    10: 7,
    2: 7,
    18: 8,
    20: 9,
    19: 10,
}

def _default_asset_root() -> Path:
    return resolve_asset_root() or Path("assets")


DEFAULT_ASSET_ROOT = _default_asset_root()


@dataclass(frozen=True)
class DrawCommand:
    layer: str
    appearance_id: int
    sprite_ids: tuple[int, ...]
    draw_offset_x: int = 0
    draw_offset_y: int = 0
    elevation: int = 0
    animated: bool = False
    frame: int = 0


@dataclass(frozen=True)
class TileRenderResult:
    pixmap: QPixmap | None
    offset_x: int = 0
    offset_y: int = 0
    stack_height: int = 0
    tile_rect: QRectF | None = None
    debug_info: dict[str, Any] | None = None
    render_time_ms: float = 0.0
    diagnostics: tuple[str, ...] = ()
    # Bounds de la criatura en coords de canvas (ancla del nombre sobre su
    # cabeza). Se propaga también en hits de caché.
    creature_rect: QRectF | None = None


class TileRenderer:
    def __init__(self, asset_root: str | Path, tile_size: int = 32) -> None:
        self.asset_root = Path(asset_root)
        self.tile_size = tile_size
        # Preferences-owned location (client_assets): persisted StartupConfig,
        # else process override, else the single appearances-*.dat discovery.
        official_path = resolve_appearances_file(self.asset_root)
        if official_path is None or not official_path.exists():
            raise RuntimeError(PMX07_ASSET_BLOCKER)
        self.appearance_provider = AppearanceProvider(official_path)
        self.appearance_resolver = AppearanceResolver(self.appearance_provider)
        self.sheet_resolver = SpriteSheetResolver(self.asset_root)
        self.texture_cache = TextureCache()
        self.sprite_decoder = SpriteDecoder(self.texture_cache, tile_size)
        self.sprite_resolver = SpriteResolver(self.sheet_resolver, self.sprite_decoder)
        # Capacidad = 2x un viewport lleno (64x64 = 4096): con 4096
        # cualquier overlay/fase animada extra expulsaba tiles visibles
        # (churn FIFO) y cada pan/toggle re-componía en frío (~0.76ms
        # por tile). 8192 da margen sin disparar memoria (~32MB peor caso).
        self.pixmap_cache = PixmapCache(max_entries=8192)
        # Time-free tile composites keyed by content + frames + baked visual
        # flags (see _frame_key). The per-50ms time bucket in _cache_key never
        # hits for animated tiles, so every animation tick paid a full
        # QPainter composite (~0.6ms/tile). Frame entries turn refreshes and
        # repeated patterns (open water) into cache-hit blits (~0.03ms).
        # Coord-free on purpose: identical content shares one entry map-wide.
        # Self-validating by construction (every composite input rides the
        # key), so tile mutations need no invalidation — new content is a new
        # key, and restoring old content correctly reuses its pixmap.
        # 16384: en floor 7 real (4906 tiles animados diversos, reporte
        # Matrix) 8192 quedaba lleno con hit 0.729 — cada fase nueva
        # expulsaba composites y el tick pagaba frío (~0.7ms) en vez de
        # blit (~0.07ms). Coord-free: contenidos idénticos comparten entrada.
        self._frame_cache: PixmapCache = PixmapCache(max_entries=16384)
        self.animation_resolver = AnimationResolver()
        self.creature_looks = CreatureLookResolver()
        # Recolored outfit pixmaps for the in-flight render() call, keyed by
        # base sprite id. Rebuilt by every draw_commands(); never cached across
        # renders because look colors ride the tile being drawn.
        self._outfit_overrides: dict[int, QPixmap] = {}
        self._diagnostics: list[str] = []
        self._missing_render_cache: set[int] = set()
        self._missing_sprite_cache: set[tuple[int, int]] = set()
        self._missing_creature_cache: set[tuple[int, int, int]] = set()
        # Spawn-center icons (resources/modern_brushes/brushes/Spawn_Npc.png
        # + Spawn_Monster.png): se cargan bajo demanda y se cachean aquí.
        self._spawn_icons: dict[str, QPixmap | None] = {}
        # Zone-tinted ground/border copies, keyed (id(sprite), r, g, b).
        # Sprites come from the bounded sprite cache, so keys churn with
        # it; hard cap keeps the worst case at 512 small pixmaps.
        self._tint_cache: OrderedDict[tuple[int, int, int, int], QPixmap] = OrderedDict()
        self.render_count = 0
        self.render_time_ms = 0.0

    @staticmethod
    def _workspace_resources_root() -> Path:
        """Carpeta resources/ tanto en fuente como en app congelada.

        En frozen, PyInstaller empaqueta modern_brushes en
        sys._MEIPASS/resources (rme_workspace.spec); en fuente cuelga del
        repo (mismo patrón que asset_versions.py:77).
        """
        import sys as _sys

        if getattr(_sys, "frozen", False) and hasattr(_sys, "_MEIPASS"):
            return Path(_sys._MEIPASS) / "resources"
        return Path(__file__).resolve().parents[2] / "resources"

    def _spawn_icon(self, kind: str) -> QPixmap | None:
        """Icono del centro de spawn (npc/monster) o None si no existe.

        Los PNG de 16px se escalan a la celda del tile con transformación
        rápida para conservar el pixel-art nítido.
        """
        key = "npc" if str(kind).casefold() == "npc" else "monster"
        if key not in self._spawn_icons:
            filename = "Spawn_Npc.png" if key == "npc" else "Spawn_Monster.png"
            pixmap: QPixmap | None = None
            try:
                candidate = (
                    self._workspace_resources_root()
                    / "modern_brushes"
                    / "brushes"
                    / filename
                )
                if candidate.is_file():
                    loaded = QPixmap(str(candidate))
                    if not loaded.isNull():
                        pixmap = loaded
            except Exception:
                pixmap = None
            if pixmap is None:
                self._diagnostics.append(f"spawn icon missing: {filename}")
            self._spawn_icons[key] = pixmap
        return self._spawn_icons[key]

    def _spawn_icon_for_tile(self, tile: TileState | TileStack) -> QPixmap | None:
        """Icon pixmap for one tile's spawn (PNG, else code-drawn fallback).

        The fallback is composited here so the resolution loop stays free
        of painter work; results ride the existing _spawn_icons cache.
        """
        spawn = getattr(tile, "spawn", None)
        kind = spawn.get("kind", "monster") if isinstance(spawn, dict) else "monster"
        key = "npc" if str(kind).casefold() == "npc" else "monster"
        icon = self._spawn_icon(kind)
        if icon is not None and not icon.isNull():
            return icon
        cached = self._spawn_icons.get(key)
        if cached is not None and not cached.isNull():
            return cached
        fallback = QPixmap(16, 16)
        fallback.fill(Qt.transparent)
        painter = QPainter(fallback)
        try:
            self._paint_spawn_face(painter, QRectF(0, 0, 16, 16), kind)
        finally:
            painter.end()
        if fallback.isNull():
            return None
        self._spawn_icons[key] = fallback
        return fallback

    def _paint_spawn_face(self, painter: QPainter, cell: QRectF, kind: str) -> None:
        """Fallback code-drawn cuando faltan los PNG de spawn.

        Misma lectura que los editor-sprites de RME (icons/monsters.xpm =
        cara morada con ojos blancos, icons/npcs.xpm = cara blanca con ojos
        oscuros, anillo gris): cara elíptica + ojos + contorno DimGray.
        """
        is_npc_spawn = str(kind).casefold() == "npc"
        painter.save()
        try:
            painter.setPen(QPen(QColor(105, 105, 105, 245), 2.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(cell.adjusted(1.0, 1.0, -1.0, -1.0))
            face = cell.adjusted(4.0, 4.0, -4.0, -4.0)
            painter.setPen(Qt.NoPen)
            painter.setBrush(
                QBrush(QColor(237, 237, 237, 245))
                if is_npc_spawn
                else QBrush(QColor(122, 0, 195, 245))
            )
            painter.drawEllipse(face)
            eye_w = max(2.0, cell.width() * 0.11)
            eye_h = max(3.0, cell.height() * 0.16)
            eye_y = cell.y() + cell.height() * 0.34
            left_x = cell.x() + cell.width() * 0.30 - eye_w / 2
            right_x = cell.x() + cell.width() * 0.70 - eye_w / 2
            if is_npc_spawn:
                painter.setBrush(QBrush(QColor(30, 30, 30, 245)))
                painter.drawRect(QRectF(left_x, eye_y, eye_w, eye_h))
                painter.drawRect(QRectF(right_x, eye_y, eye_w, eye_h))
            else:
                painter.setBrush(QBrush(QColor(255, 255, 255, 245)))
                painter.drawRect(QRectF(left_x, eye_y, eye_w, eye_h))
                painter.drawRect(QRectF(right_x, eye_y, eye_w, eye_h))
                painter.setBrush(QBrush(QColor(20, 20, 20, 245)))
                pupil_w = max(1.5, eye_w * 0.45)
                pupil_h = max(1.5, eye_h * 0.45)
                painter.drawRect(
                    QRectF(
                        left_x + (eye_w - pupil_w) / 2,
                        eye_y + (eye_h - pupil_h) / 2,
                        pupil_w,
                        pupil_h,
                    )
                )
                painter.drawRect(
                    QRectF(
                        right_x + (eye_w - pupil_w) / 2,
                        eye_y + (eye_h - pupil_h) / 2,
                        pupil_w,
                        pupil_h,
                    )
                )
        finally:
            painter.restore()

    @staticmethod
    def _creature_visible(creature: Any, context: RenderContext) -> bool:
        """Whether a placed creature draws under the per-kind toggles.

        Upstream RME gates monsters/npcs independently (``show_monsters`` /
        ``show_npcs`` in map_drawer.cpp). Records without a kind predate the
        field and behave as monsters (same default as
        ``controller._creature_kind``).
        """
        kind = creature.get("kind", "monster") if isinstance(creature, dict) else "monster"
        if str(kind).casefold() == "npc":
            return bool(context.show_npcs)
        return bool(context.show_monsters)

    @staticmethod
    def _spawn_visible(spawn: Any, context: RenderContext) -> bool:
        """Whether a spawn-center ring draws under the per-kind toggles.

        Upstream RME gates monster/npc spawn indicators independently
        (``show_spawns_monster`` / ``show_spawns_npc`` in map_drawer.cpp).
        Non-dict spawns predate the kind field and behave as monster spawns.
        """
        kind = spawn.get("kind", "monster") if isinstance(spawn, dict) else "monster"
        if str(kind).casefold() == "npc":
            return bool(context.show_npc_spawns)
        return bool(context.show_monster_spawns)

    def render(self, tile: TileState | TileStack | dict[str, Any], context: RenderContext | None = None) -> TileRenderResult:
        context = context or RenderContext()
        if isinstance(tile, dict):
            tile = TileStack(
                coord=TileCoord(int(tile.get("x", 0)), int(tile.get("y", 0)), int(tile.get("z", 0))),
                ground_id=int(tile.get("item_id", 0) or 0),
                items=tuple(tile.get("items", ()) or ()),
                creature=tile.get("creature"),
                spawn=tile.get("spawn"),
                flags=int(tile.get("flags", 0) or 0),
            )
        coord = tile.coord
        if context is not None and context.show_only_modified and not bool(getattr(tile, "modified", False)):
            return TileRenderResult(pixmap=None, debug_info={"filtered": "unmodified", "coord": (coord.x, coord.y, coord.z)})
        cache_key = self._cache_key(tile, context)
        cached = self.pixmap_cache.get(cache_key)
        if cached is not None:
            return TileRenderResult(
                pixmap=cached.pixmap,
                offset_x=cached.offset_x,
                offset_y=cached.offset_y,
                stack_height=len(getattr(tile, "items", ()) or ()),
                tile_rect=cached.tile_rect,
                debug_info={"cache_hit": True, "coord": (coord.x, coord.y, coord.z)},
                creature_rect=cached.creature_rect,
            )

        started = time.perf_counter()
        commands = self.draw_commands(tile, context)
        if not commands:
            # Un tile solo-spawn sí posee comando (SpawnIndicator) y nunca
            # cae aquí con spawns visibles; este early-return solo cubre
            # tiles sin nada pintable. Lo mismo vale para criaturas sin
            # look/sprite (outfit ausente en el pack activo): el post-pass
            # pinta el marcador naranja/azul explícito. Salir aquí con
            # pixmap=None dejaba el fondo negro del canvas como un cuadro
            # negro opaco de 32x32.
            spawn_only = getattr(tile, "spawn", None)
            creature_only = getattr(tile, "creature", None)
            spawn_falls_through = spawn_only is not None and self._spawn_visible(spawn_only, context)
            creature_falls_through = creature_only is not None and self._creature_visible(creature_only, context)
            if not spawn_falls_through and not creature_falls_through:
                message = f"missing render commands for tile {coord}"
                marker = getattr(tile, "ground_id", None)
                if marker not in self._missing_render_cache:
                    self._missing_render_cache.add(marker)
                    self._diagnostics.append(message)
                return TileRenderResult(
                    pixmap=None,
                    stack_height=len(getattr(tile, "items", ()) or ()),
                    tile_rect=QRectF(0, 0, self.tile_size, self.tile_size),
                    debug_info={"cache_hit": False, "coord": (coord.x, coord.y, coord.z), "draw_commands": 0},
                    diagnostics=(message,),
                )

        # Frame-cache blit: identical content + frames + baked flags always
        # composite to identical pixels (see _frame_key), so this turns
        # animation refreshes and repeated patterns into dict lookups.
        frame_key = self._frame_key(tile, tuple(commands), context)
        frame_cached = self._frame_cache.get(frame_key)
        if frame_cached is not None:
            return TileRenderResult(
                pixmap=frame_cached.pixmap,
                offset_x=frame_cached.offset_x,
                offset_y=frame_cached.offset_y,
                stack_height=len(getattr(tile, "items", ()) or ()),
                tile_rect=frame_cached.tile_rect,
                debug_info={"cache_hit": True, "frame_hit": True, "coord": (coord.x, coord.y, coord.z)},
                creature_rect=frame_cached.creature_rect,
            )

        diagnostics: list[str] = []
        resolved: list[tuple[DrawCommand, QPixmap, int, int]] = []
        cursor_x = 0
        cursor_y = 0
        min_x = 0
        min_y = 0
        max_x = self.tile_size
        max_y = self.tile_size
        for command in commands:
            if command.layer == "SpawnIndicator":
                # Editor marker: icon PNG (or code-drawn fallback) centered
                # at native 16px. Not a sprite appearance, so it never goes
                # through the sprite resolver.
                icon = self._spawn_icon_for_tile(tile)
                if icon is not None and not icon.isNull():
                    ix = cursor_x + (self.tile_size - icon.width()) // 2
                    iy = cursor_y + (self.tile_size - icon.height()) // 2
                    resolved.append((command, icon, ix, iy))
                    min_x = min(min_x, ix)
                    min_y = min(min_y, iy)
                    max_x = max(max_x, ix + icon.width())
                    max_y = max(max_y, iy + icon.height())
                continue
            command_sprites: list[QPixmap] = []
            for sprite_id in command.sprite_ids:
                sprite = None
                if command.layer == "Creature" and self._outfit_overrides:
                    sprite = self._outfit_overrides.get(sprite_id)
                if sprite is None:
                    sprite = self.sprite_resolver.resolve_pixmap(sprite_id)
                if sprite is None:
                    message = f"missing sprite {sprite_id} for appearance {command.appearance_id}"
                    marker = (command.appearance_id, sprite_id)
                    if marker not in self._missing_sprite_cache:
                        self._missing_sprite_cache.add(marker)
                        self._diagnostics.append(message)
                    diagnostics.append(message)
                    continue
                command_sprites.append(sprite)

            # RME parity (map_drawer.cpp DrawTile): the zone color modulates
            # the ground/border TEXTURE per pixel (r/=2, g/=2 & friends), so
            # detail survives and nothing can spill past sprite pixels. The
            # tint is baked into a cached copy here instead of washing the
            # composed tile with a rect afterwards.
            if command.layer in {"Ground", "Border"}:
                zone_rgb = TileRenderer._rme_zone_rgb(tile, context)
                if zone_rgb is not None:
                    command_sprites = [
                        self._tinted_sprite(sprite, zone_rgb)
                        for sprite in command_sprites
                    ]

            # RME computes screenx/screeny before applying draw height. Every
            # layer of one appearance shares that anchor; elevation only moves
            # the following item in the tile stack. A command whose sprites
            # all failed to resolve contributes nothing visible, so it must
            # not displace the items above it either.
            for sprite in command_sprites:
                draw_x = cursor_x - max(0, sprite.width() - self.tile_size) - command.draw_offset_x
                draw_y = cursor_y - max(0, sprite.height() - self.tile_size) - command.draw_offset_y
                resolved.append((command, sprite, draw_x, draw_y))
                min_x = min(min_x, draw_x)
                min_y = min(min_y, draw_y)
                max_x = max(max_x, draw_x + sprite.width())
                max_y = max(max_y, draw_y + sprite.height())
            if command_sprites:
                # The sprite's own draw offset is already applied above.  The
                # stack cursor must only advance by the tile elevation here;
                # applying the sprite height a second time makes tall objects
                # float above their OTBM tile (notably in Naxedmap).
                cursor_x -= command.elevation
                cursor_y -= command.elevation

        canvas_width = max(1, max_x - min_x)
        canvas_height = max(1, max_y - min_y)

        # Ancla del nombre: bounds OPACOS reales del sprite de criatura en
        # coords de canvas (centro = centro de la cabeza, top = coronilla
        # visible). El rect del pixmap incluye padding transparente que dejaba
        # la etiqueta flotando muy arriba; QRegion(mask) lo recorta en C++.
        creature_rect: QRectF | None = None
        for command, sprite, draw_x, draw_y in resolved:
            if command.layer != "Creature":
                continue
            try:
                tight = QRegion(sprite.mask()).boundingRect()
            except Exception:
                tight = None
            if tight is None or tight.isEmpty():
                bounds = QRectF(draw_x - min_x, draw_y - min_y, sprite.width(), sprite.height())
            else:
                bounds = QRectF(
                    draw_x - min_x + tight.x(), draw_y - min_y + tight.y(),
                    tight.width(), tight.height(),
                )
            creature_rect = bounds if creature_rect is None else creature_rect.united(bounds)

        static_entries = [entry for entry in resolved if not entry[0].animated]
        animated_entries = [entry for entry in resolved if entry[0].animated]
        # The static-base + animated-overlay fast path is only valid when
        # every animated layer sits above every static layer in stack order
        # (e.g. an animated top item over static ground). When an animated
        # layer sits BELOW a static one (animated water under a boat), the
        # overlay would cover the static layers, so fall back to the
        # order-preserving full composite (RME stack-order parity).
        animated_positions = [index for index, entry in enumerate(resolved) if entry[0].animated]
        static_positions = [index for index, entry in enumerate(resolved) if not entry[0].animated]
        overlay_preserves_order = (
            bool(animated_entries)
            and bool(static_entries)
            and min(animated_positions) > max(static_positions)
        )
        pixmap = QPixmap(canvas_width, canvas_height)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        try:
            if overlay_preserves_order:
                # RME keeps the static scene in a cached FBO and only re-blits
                # animated layers per frame (map_drawer.cpp isSceneDirty/blitFBO).
                # The static base is composited once under a time-free key; each
                # tick then draws base + animated sprites only. Positions come
                # from the single full-order walk above, so pixels are identical.
                base_key = cache_key[:-1] + (-1,)
                base = self.pixmap_cache.get(base_key)
                if base is None:
                    base = self._paint_entries(static_entries, context, tile)
                    self.pixmap_cache.set(base_key, base)
                painter.drawPixmap(base.offset_x - min_x, base.offset_y - min_y, base.pixmap)
                for command, sprite, draw_x, draw_y in animated_entries:
                    painter.save()
                    if command.layer == "SpawnIndicator":
                        painter.setOpacity(0.75)
                    elif context.transparent_items and command.layer != "Ground":
                        painter.setOpacity(0.45)
                    painter.drawPixmap(draw_x - min_x, draw_y - min_y, sprite)
                    painter.restore()
            else:
                for command, sprite, draw_x, draw_y in resolved:
                    painter.save()
                    if command.layer == "SpawnIndicator":
                        painter.setOpacity(0.75)
                    elif context.transparent_items and command.layer != "Ground":
                        painter.setOpacity(0.45)
                    painter.drawPixmap(draw_x - min_x, draw_y - min_y, sprite)
                    painter.restore()
            # Nombres de NPC: NO se hornean en el pixmap del tile (la burbuja
            # previa quedaba recortada al canvas del tile y truncaba el texto).
            # Paridad RME: DrawTile solo escribe tooltips screen-space. Los
            # nombres van como overlay de escena (MapScene._update_npc_name),
            # sobre la cabeza y con toggle propio show_npc_names.
            if context.highlight_items and len(getattr(tile, "items", ()) or ()) > 0:
                painter.setPen(QPen(QColor(255, 210, 60, 220), 2))
                painter.drawRect(-min_x + 1, -min_y + 1, self.tile_size - 3, self.tile_size - 3)
            if context.show_light_strength:
                self._paint_light_strength(painter, resolved, min_x, min_y)
            if context.show_grid:
                painter.setPen(QPen(QColor(60, 65, 55), 1))
                painter.drawRect(-min_x, -min_y, self.tile_size - 1, self.tile_size - 1)
            if context.show_selection:
                painter.setPen(QPen(QColor(255, 204, 0), 2))
                painter.drawRect(-min_x + 1, -min_y + 1, self.tile_size - 3, self.tile_size - 3)
            if context.show_validation_overlay:
                painter.setPen(QPen(QColor(255, 60, 60), 2))
                painter.drawLine(0, 0, self.tile_size, self.tile_size)
            if context.show_walkability_overlay and not getattr(tile, "walkable", True):
                painter.fillRect(0, 0, self.tile_size, self.tile_size, QColor(255, 0, 0, 80))
            # Never let an unresolved creature disappear behind an opaque
            # placeholder.  RME keeps the creature tile visible while its
            # look is unavailable; use a small, explicit marker until an
            # alternate catalog supplies the outfit sprite.
            if (
                getattr(tile, "creature", None) is not None
                and not any(command.layer == "Creature" for command, _sprite, _x, _y in resolved)
            ):
                creature = getattr(tile, "creature", None)
                kind = creature.get("kind", "monster") if isinstance(creature, dict) else "monster"
                color = QColor(102, 204, 255, 245) if str(kind).casefold() == "npc" else QColor(255, 170, 80, 245)
                marker = QRectF(
                    -min_x + (self.tile_size - 14) / 2,
                    -min_y + (self.tile_size - 14) / 2,
                    14, 14,
                )
                painter.setBrush(Qt.NoBrush)
                painter.setPen(QPen(color, 2.0))
                painter.drawEllipse(marker)
        finally:
            painter.end()

        tile_rect = QRectF(min_x, min_y, canvas_width, canvas_height)
        finished = CachedPixmap(pixmap, min_x, min_y, tile_rect, creature_rect)
        self._frame_cache.set(frame_key, finished)
        # Time keys for animated tiles are 50ms garbage that churns the FIFO
        # and evicts useful entries (static tiles keep theirs: their key has
        # no time bucket and hits across redraws/pans).
        if not any(command.animated for command in commands):
            self.pixmap_cache.set(cache_key, finished)
        self.render_count += 1
        elapsed_ms = (time.perf_counter() - started) * 1000
        self.render_time_ms += elapsed_ms
        return TileRenderResult(
            pixmap=pixmap,
            offset_x=min_x,
            offset_y=min_y,
            stack_height=len(getattr(tile, "items", ()) or ()),
            tile_rect=tile_rect,
            debug_info={
                "cache_hit": False,
                "coord": (coord.x, coord.y, coord.z),
                "draw_commands": len(commands),
                "layers": tuple(command.layer for command in commands),
                "frames": tuple((command.appearance_id, command.frame) for command in commands),
            },
            render_time_ms=round(elapsed_ms, 3),
            diagnostics=tuple(diagnostics),
            creature_rect=creature_rect,
        )

    @staticmethod
    def _rme_zone_rgb(tile: TileState | TileStack, context: RenderContext) -> tuple[int, int, int] | None:
        """Computa r,g,b de zona paridad Remere (source/map_drawer.cpp DrawTile).

        Orden upstream: house, sino PZ, luego PVPZONE/NOLOGOUT/NOPVP/zones
        encima. Retorna None cuando no hay tinte que aplicar.
        """
        r, g, b = 255, 255, 255
        tinted = False
        if context.show_houses and getattr(tile, "house_id", None) is not None:
            # Upstream distingue current_house_id (r/=2) del resto (r/=2,g/=2);
            # aquí no hay brush activo, se usa la variante no-activa.
            r //= 2
            g //= 2
            tinted = True
        elif context.show_special and (
            bool(getattr(tile, "protection_zone", False)) or (int(getattr(tile, "flags", 0) or 0) & 0x0001)
        ):
            r //= 2
            b //= 2
            tinted = True
        if context.show_special:
            flags = int(getattr(tile, "flags", 0) or 0)
            if flags & 0x0010:  # TILESTATE_PVPZONE
                g = int(r / 4)
                b = int(b / 3 * 2)
                tinted = True
            zone_name = getattr(tile, "zone", None)
            if zone_name:
                b = int(b / 1.3)
                r = int(r / 1.5)
                g = int(g / 2)
                tinted = True
            if flags & 0x0008:  # TILESTATE_NOLOGOUT ("logout")
                b //= 2
                tinted = True
            if flags & 0x0004:  # TILESTATE_NOPVP ("no-pvp")
                g //= 2
                tinted = True
        if not tinted:
            return None
        return (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))

    def _tinted_sprite(self, sprite: QPixmap, rgb: tuple[int, int, int]) -> QPixmap:
        """Ground/border sprite modulated by the zone color (RME parity).

        Remere passes the zone r,g,b straight into BlitItem, i.e. a
        per-pixel multiply of the TEXTURE — detail survives and the tint
        cannot exist where the sprite has no pixels (no rect math, no
        spill past walls by construction). The alpha channel is preserved.
        Results are cached: sprite objects come from the bounded sprite
        cache, so (id(sprite), rgb) keys stay bounded too.
        """
        key = (id(sprite), int(rgb[0]), int(rgb[1]), int(rgb[2]))
        cached = self._tint_cache.get(key)
        if cached is not None and not cached.isNull():
            self._tint_cache.move_to_end(key)
            return cached
        tinted = QPixmap(sprite.size())
        tinted.fill(Qt.transparent)
        painter = QPainter(tinted)
        try:
            painter.drawPixmap(0, 0, sprite)
            painter.setCompositionMode(QPainter.CompositionMode_Multiply)
            painter.fillRect(tinted.rect(), QColor(int(rgb[0]), int(rgb[1]), int(rgb[2])))
        finally:
            painter.end()
        if tinted.isNull():
            return sprite
        while len(self._tint_cache) >= 512:
            self._tint_cache.popitem(last=False)
        self._tint_cache[key] = tinted
        return tinted

    def _paint_entries(
        self,
        entries: list[tuple[DrawCommand, QPixmap, int, int]],
        context: RenderContext,
        tile: TileState | TileStack | None = None,
    ) -> CachedPixmap:
        """Composite one layer group into a tight cached pixmap.

        Uses the same per-entry placement and transparent_items opacity as the
        full-tile path, so a cached static base combines pixel-identically
        with the per-tick animated overlay. Zone tints ride baked into the
        ground/border sprites (see the resolution loop), so both paths
        agree without extra passes here.
        """
        min_x = min(entry[2] for entry in entries)
        min_y = min(entry[3] for entry in entries)
        max_x = max(entry[2] + entry[1].width() for entry in entries)
        max_y = max(entry[3] + entry[1].height() for entry in entries)
        pixmap = QPixmap(max(1, max_x - min_x), max(1, max_y - min_y))
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        try:
            for command, sprite, draw_x, draw_y in entries:
                painter.save()
                if command.layer == "SpawnIndicator":
                    painter.setOpacity(0.75)
                elif context.transparent_items and command.layer != "Ground":
                    painter.setOpacity(0.45)
                painter.drawPixmap(draw_x - min_x, draw_y - min_y, sprite)
                painter.restore()
        finally:
            painter.end()
        return CachedPixmap(pixmap, min_x, min_y, QRectF(min_x, min_y, pixmap.width(), pixmap.height()))

    def _paint_light_strength(
        self,
        painter: QPainter,
        entries: list[tuple[DrawCommand, QPixmap, int, int]],
        min_x: int,
        min_y: int,
    ) -> None:
        """Light-strength squares (MapDrawer::DrawLightStrength parity).

        One black-bordered square in the light's own color per luminous
        layer, sized by intensity. This is what the "Show light strength"
        toggle shows; the scene glow itself belongs to "Show lights".
        """
        for command, _sprite, draw_x, draw_y in entries:
            # Light-strength markers belong to map items/effects. Outfit
            # appearances can carry unrelated flags in newer appearance
            # packs; painting their marker produces a black square over NPCs.
            # SpawnIndicator is an editor icon, not an appearance at all.
            if command.layer in {"Creature", "SpawnIndicator"}:
                continue
            appearance = self.appearance_resolver.resolve(command.appearance_id)
            if appearance is None:
                continue
            try:
                brightness = int(appearance.flags.get("light_brightness", 0) or 0)
            except (TypeError, ValueError):
                continue
            if brightness <= 0:
                continue
            try:
                color = int(appearance.flags.get("light_color", 0) or 0)
            except (TypeError, ValueError):
                color = 0
            red, green, blue = eight_bit_to_rgb(color)
            start = max(16, self.tile_size - brightness)
            size = self.tile_size - start
            origin_x, origin_y = draw_x - min_x, draw_y - min_y
            painter.fillRect(origin_x + start - 2, origin_y + start - 2, size + 2, size + 2, QColor(0, 0, 0))
            painter.fillRect(origin_x + start - 1, origin_y + start - 1, size, size, QColor(red, green, blue))

    def render_tile(self, tile: TileState | TileStack | dict[str, Any], context: RenderContext | None = None) -> QPixmap | None:
        return self.render(tile, context).pixmap

    def draw_commands(self, tile: TileState | TileStack, context: RenderContext) -> tuple[DrawCommand, ...]:
        commands: list[DrawCommand] = []
        self._outfit_overrides = {}
        coord = tile.coord
        ground_id = getattr(tile, "ground_id", None)
        if ground_id is None:
            sprite = getattr(tile, "ground_sprite", None)
            if hasattr(sprite, "id") and str(sprite.id).isdigit():
                ground_id = int(sprite.id)
        hook_south, hook_east = self._tile_hooks(tile)
        if context.show_ground:
            self._append_command(commands, "Ground", ground_id, None, context, coord)

        if context.show_items:
            for item in getattr(tile, "items", ()) or ():
                item_id = self._item_id(item)
                self._append_command(
                    commands, self._item_draw_layer(item_id), item_id, item,
                    context, coord, hook_south, hook_east,
                )

        spawn = getattr(tile, "spawn", None)
        if spawn is not None and self._spawn_visible(spawn, context):
            # Editor-only marker UNDER the creature (never an OTBM payload):
            # RME draws EDITOR_SPRITE_MONSTERS/NPCS per DrawTileIndicators;
            # aquí el icono propio Spawn_Npc/Spawn_Monster.png. Va antes que
            # la criatura en la lista para que el composite la pinte encima.
            commands.append(DrawCommand("SpawnIndicator", 0, (), 0, 0, 0, False, 0))
        creature = getattr(tile, "creature", None)
        if creature is not None and self._creature_visible(creature, context):
            self._append_creature_commands(commands, creature, context, coord)

        # Canary draws the ground and then walks tile->items in the exact OTBM
        # stack order. Type flags decide insertion order while editing; sorting
        # the loaded stack again changes overlaps for walls, borders and tall
        # decorations.
        return tuple(commands)

    def _item_draw_layer(self, item_id: int | None) -> str:
        appearance = self.appearance_resolver.resolve(item_id)
        if appearance is None:
            return "Stack Item"
        if appearance.flags.get("bottom"):
            return "Bottom Item"
        if appearance.flags.get("top") or appearance.flags.get("top_effect"):
            return "Top Item"
        return "Stack Item"

    def _tile_lights(self, tile: TileState | TileStack) -> tuple[tuple[int, int], ...]:
        values = []
        appearance_ids = []
        ground_id = getattr(tile, "ground_id", None)
        if ground_id is not None:
            appearance_ids.append(ground_id)
        appearance_ids.extend(
            item_id for item_id in (self._item_id(item) for item in (getattr(tile, "items", ()) or ()))
            if item_id is not None
        )
        for appearance_id in appearance_ids:
            appearance = self.appearance_resolver.resolve(appearance_id)
            if appearance is None:
                continue
            flags = appearance.flags
            brightness = int(flags.get("light_brightness", 0) or 0)
            color = int(flags.get("light_color", 0) or 0)
            if brightness > 0:
                values.append((brightness, color))
        return tuple(values)

    def _tile_blocks_sight(self, tile: TileState | TileStack) -> bool:
        """True si el ground o algún item del tile trae el flag 'unsight'
        del cliente (appearances.proto campo 15: bloquea línea de visión).

        Es el mismo flag que el cliente real usa para hechizos/visión de
        criaturas, así que reutilizarlo para "Light Control > Respetar
        colisiones" hace que muros y objetos altos tapen la luz igual que
        en el juego, sin inventar una categoría nueva de "pared".
        """
        ground_id = getattr(tile, "ground_id", None)
        appearance_ids = [ground_id] if ground_id is not None else []
        appearance_ids.extend(
            item_id for item_id in (self._item_id(item) for item in (getattr(tile, "items", ()) or ()))
            if item_id is not None
        )
        for appearance_id in appearance_ids:
            appearance = self.appearance_resolver.resolve(appearance_id)
            if appearance is not None and appearance.flags.get("unsight"):
                return True
        return False

    @staticmethod
    def _rme_color_to_rgb(color: int) -> tuple[int, int, int]:
        color = max(0, min(255, int(color)))
        return ((color // 36) % 6 * 51, (color // 6) % 6 * 51, color % 6 * 51)

    def invalidate_tile(self, x: int, y: int, z: int) -> None:
        self.pixmap_cache.invalidate((x, y, z))

    def _tile_is_animated(self, tile: TileState | TileStack) -> bool:
        """True only if some layer on this tile actually has >1 animation
        frame. Used to keep the pixmap cache key stable for static tiles."""
        ground_id = getattr(tile, "ground_id", None)
        ids = [ground_id] if ground_id is not None else []
        for item in (getattr(tile, "items", ()) or ()):
            ids.append(self._item_id(item))
        for item_id in ids:
            if item_id is None:
                continue
            appearance = self.appearance_resolver.resolve(item_id)
            if appearance is not None and int(getattr(appearance, "animation_frames", 1)) > 1:
                return True
        return self.creature_is_animated(getattr(tile, "creature", None))

    def animated_frames(
        self, tile: TileState | TileStack, elapsed_ms: int = 0
    ) -> tuple[tuple[Any, int], ...] | None:
        """(appearance_id, frame) for the animated layers of one tile.

        Hot-path check for the animation loop: the same frames
        draw_commands() would produce, without sprite-id resolution or
        QPainter work (~0.015ms vs ~0.12ms per tile). Returns None when
        nothing on the tile animates. Creature outfits ride a 100ms sentinel
        bucket (their frames also advance on the wall clock).
        """
        coord = tile.coord
        frames: list[tuple[Any, int]] = []
        ids = [getattr(tile, "ground_id", None)]
        for item in (getattr(tile, "items", ()) or ()):
            ids.append(self._item_id(item))
        for item_id in ids:
            if item_id is None:
                continue
            appearance = self.appearance_resolver.resolve(item_id)
            if appearance is None:
                continue
            if int(getattr(appearance, "animation_frames", 1) or 1) <= 1:
                continue
            # Same per-tile seed as _append_command: identical frames.
            seed = coord.x * 31 + coord.y * 57 + coord.z * 131 + appearance.appearance_id * 17
            frames.append(
                (
                    appearance.appearance_id,
                    int(self.animation_resolver.frame_at(appearance, elapsed_ms, seed=seed)),
                )
            )
        creature = getattr(tile, "creature", None)
        if creature is not None and self.creature_is_animated(creature):
            frames.append(("creature", int(elapsed_ms or 0) // 100))
        return tuple(frames) or None

    def _frame_key(
        self, tile: TileState | TileStack, commands: tuple[DrawCommand, ...], context: RenderContext
    ) -> tuple[Any, ...]:
        """Time-free composite key (see _frame_cache).

        Only flags baked into the composite ride the key; scene-level
        opacity/indicators (transparent_floors, floor_fade, show_shade,
        show_ingame_box, hooks/moveables/pickupables/avoidables/tooltips)
        never change tile pixels and are excluded so toggling them shares
        entries. Creature look colors ride the key because recolored outfits
        change pixels for equal ids.
        """
        frame_sig = tuple(
            (
                command.layer,
                command.appearance_id,
                command.frame,
                command.sprite_ids,
                command.draw_offset_x,
                command.draw_offset_y,
                command.elevation,
            )
            for command in commands
        )
        look_sig: tuple[Any, ...] = ()
        creature = getattr(tile, "creature", None)
        if creature is not None:
            look = self._resolve_creature_look(creature)
            if look is not None:
                look_sig = (
                    int(getattr(look, "look_type", 0) or 0),
                    int(getattr(look, "look_item", 0) or 0),
                    int(getattr(look, "head", 0) or 0),
                    int(getattr(look, "body", 0) or 0),
                    int(getattr(look, "legs", 0) or 0),
                    int(getattr(look, "feet", 0) or 0),
                    int(getattr(look, "addon", 0) or 0),
                    int(getattr(look, "direction", 0) or 0),
                )
        items = tuple(self._cache_item_signature(item) for item in (getattr(tile, "items", ()) or ()))
        return (
            "tileframe-v2",
            getattr(tile, "ground_id", None),
            items,
            int(getattr(tile, "flags", 0) or 0),
            getattr(tile, "house_id", None),
            getattr(tile, "zone", None),
            bool(getattr(tile, "walkable", True)),
            self._cache_item_signature(creature),
            self._cache_item_signature(getattr(tile, "spawn", None)),
            look_sig,
            frame_sig,
            bool(context.show_grid),
            bool(context.show_selection),
            bool(context.show_validation_overlay),
            bool(context.show_walkability_overlay),
            bool(context.transparent_items),
            bool(context.show_lights),
            bool(context.show_light_strength),
            bool(context.show_items),
            bool(context.show_ground),
            bool(context.show_monsters),
            bool(context.show_npcs),
            bool(context.show_monster_spawns),
            bool(context.show_npc_spawns),
            bool(context.show_houses),
            bool(context.show_special),
            bool(context.highlight_items),
            bool(context.show_only_colors),
        )

    def _cache_key(self, tile: TileState | TileStack, context: RenderContext) -> tuple[Any, ...]:
        coord = tile.coord
        items = tuple(self._cache_item_signature(item) for item in (getattr(tile, "items", ()) or ()))
        # Only bucket the key by time when the tile is actually animated.
        # Before this guard, every tile (animated or not) got a brand new
        # cache key every 50ms, so the pixmap cache never hit for ordinary
        # static ground/wall tiles and every redraw pass (panning, floor
        # overlays, resize, chunk reload) forced a full re-composite of the
        # entire visible map instead of reusing what was already drawn.
        animated = self._tile_is_animated(tile)
        return (
            coord.x,
            coord.y,
            coord.z,
            getattr(tile, "ground_id", None),
            items,
            int(getattr(tile, "flags", 0) or 0),
            getattr(tile, "house_id", None),
            getattr(tile, "zone", None),
            bool(getattr(tile, "walkable", True)),
            bool(getattr(tile, "creature", None)),
            context.show_grid,
            context.show_selection,
            context.show_validation_overlay,
            context.show_walkability_overlay,
            context.transparent_items,
            context.show_lights,
            context.show_light_strength,
            context.show_items,
            context.show_ground,
            context.show_monsters,
            context.show_npcs,
            context.show_monster_spawns,
            context.show_npc_spawns,
            context.show_houses,
            context.show_special,
            context.highlight_items,
            context.show_only_colors,
            context.show_only_modified,
            context.show_tooltips,
            context.show_hooks,
            context.show_pickupables,
            context.show_moveables,
            context.show_avoidables,
            self._cache_item_signature(getattr(tile, "creature", None)),
            self._cache_item_signature(getattr(tile, "spawn", None)),
            (int(context.elapsed_ms) // 50) if animated else -1,
        )

    @staticmethod
    def _cache_item_signature(item: Any) -> tuple[Any, ...]:
        if isinstance(item, dict):
            return tuple(sorted((str(key), repr(value)) for key, value in item.items()))
        values = []
        for name in ("id", "subtype", "count", "action_id", "unique_id", "text"):
            if hasattr(item, name):
                values.append((name, repr(getattr(item, name))))
        return tuple(values) if values else (("value", repr(item)),)

    def icon_frames_for_item(self, item_id: int | None, cap: int = 16) -> tuple:
        """Frame pixmaps (primer sprite de cada frame) para previews de paleta.

        Paridad RME: los iconos de la paleta animan como en el mapa. Vacío
        cuando el id no resuelve o no hay pixmaps; el llamador conserva el
        icono estático. Capado porque las animaciones reales no pasan de 16.
        """
        try:
            item_int = int(item_id) if item_id is not None else None
        except (TypeError, ValueError):
            return ()
        if item_int is None:
            return ()
        try:
            appearance = self.appearance_resolver.resolve(item_int)
        except Exception:
            return ()
        if appearance is None:
            return ()
        try:
            total = max(1, min(int(getattr(appearance, "animation_frames", 1) or 1), max(1, int(cap))))
        except (TypeError, ValueError):
            return ()
        frames: list = []
        for frame in range(total):
            try:
                sprite_ids = self.sprite_resolver.sprite_ids_for_appearance(
                    appearance, frame, 0, 0, 0, 0
                )
            except Exception:
                continue
            if not sprite_ids:
                continue
            try:
                pixmap = self.sprite_resolver.resolve_pixmap(sprite_ids[0])
            except Exception:
                continue
            if pixmap is not None and not pixmap.isNull():
                frames.append(pixmap)
        return tuple(frames)

    def diagnostics(self) -> tuple[str, ...]:
        return (
            tuple(self._diagnostics)
            + self.appearance_resolver.diagnostics()
            + self.sprite_resolver.diagnostics()
            + self.creature_looks.diagnostics()
        )

    def stats(self) -> dict[str, Any]:
        return {
            "appearance": self.appearance_provider.stats(load=False),
            "sprite": self.sprite_resolver.stats(),
            "pixmap": self.pixmap_cache.stats(),
            "render_count": self.render_count,
            "render_time_ms": round(self.render_time_ms, 3),
            "draw_order": DRAW_ORDER,
            "missing_render_cache": len(self._missing_render_cache),
            "missing_sprite_cache": len(self._missing_sprite_cache),
        }

    def refresh_creature_roots(self) -> None:
        """Pick up new monster/npc directories after a Preferences Apply
        without rebuilding the renderer (RME Apply parity)."""
        self.creature_looks.refresh_from_environment()
        self._missing_creature_cache.clear()

    def clear_caches(self) -> None:
        self.pixmap_cache.clear()
        self._frame_cache.clear()
        self.texture_cache.clear()
        self.sprite_decoder.clear()
        self._tint_cache.clear()
        self._diagnostics.clear()
        self._missing_render_cache.clear()
        self._missing_sprite_cache.clear()
        self._missing_creature_cache.clear()

    @staticmethod
    def _item_count(item: Any) -> int:
        """OTBM subtype/count for one tile item (RME Item::getSubtype).

        The local model may carry it as subtype, count or charges; the first
        present wins. Non-numeric or missing values behave as count 1.
        """
        raw = None
        if isinstance(item, dict):
            for key in ("subtype", "count", "charges"):
                if item.get(key) is not None:
                    raw = item.get(key)
                    break
        else:
            for name in ("subtype", "count", "charges"):
                value = getattr(item, name, None)
                if value is not None:
                    raw = value
                    break
        try:
            return max(0, int(raw)) if raw is not None else 1
        except (TypeError, ValueError):
            return 1

    def _tile_hooks(self, tile: TileState | TileStack) -> tuple[bool, bool]:
        """Hook rows available on one tile (RME Tile::hasProperty).

        Scans ground plus items for hookSouth/hookEast appearances; south wins,
        exactly like BlitItem's HOOK_SOUTH-first check.
        """
        south = False
        east = False
        ids = [getattr(tile, "ground_id", None)]
        for item in getattr(tile, "items", ()) or ():
            ids.append(self._item_id(item))
        for item_id in ids:
            if item_id is None:
                continue
            appearance = self.appearance_resolver.resolve(item_id)
            if appearance is None:
                continue
            flags = appearance.flags
            south = south or bool(flags.get("hook_south"))
            east = east or bool(flags.get("hook_east"))
            if south and east:
                break
        return south, east

    def _append_command(
        self,
        commands: list[DrawCommand],
        layer: str,
        appearance_id: int | None,
        item: Any,
        context: RenderContext,
        coord: TileCoord,
        hook_south: bool = False,
        hook_east: bool = False,
    ) -> None:
        appearance = self.appearance_resolver.resolve(appearance_id)
        if appearance is None:
            return
        # Deterministic per-tile seed for random_start_phase / async
        # appearances (RME picks a uniform_random start frame; the editor
        # uses the coord so identical items don't pulse in lockstep while
        # synchronized ones share the global clock). Ignored otherwise.
        seed = coord.x * 31 + coord.y * 57 + coord.z * 131 + appearance.appearance_id * 17
        frame = self.animation_resolver.frame_at(appearance, context.elapsed_ms, seed=seed)
        # Subtype visuals mirror RME BlitItem exactly: splash/fluid resolves a
        # liquid subtype, else hangable selects the hook pattern row, else a
        # stackable count selects the 0-7 count bucket. Otherwise -1 keeps the
        # plain pattern math.
        flags = appearance.flags
        pattern_x = 0
        count_pattern: int | None = None
        if flags.get("splash") or flags.get("fluid_container"):
            count_pattern = _LIQUID_SPRITE_SUBTYPE.get(self._item_count(item), 0)
        elif flags.get("hangable"):
            if hook_south:
                pattern_x = 1
            elif hook_east:
                pattern_x = 2
            else:
                pattern_x = 0
        elif flags.get("stackable"):
            count = self._item_count(item)
            if count <= 1:
                count_pattern = 0
            elif count <= 2:
                count_pattern = 1
            elif count <= 3:
                count_pattern = 2
            elif count <= 4:
                count_pattern = 3
            elif count < 10:
                count_pattern = 4
            elif count < 25:
                count_pattern = 5
            elif count < 50:
                count_pattern = 6
            else:
                count_pattern = 7
        sprite_ids = self.sprite_resolver.all_layer_sprite_ids(
            appearance,
            frame,
            pattern_x,
            0,
            0,
            count_pattern=count_pattern,
        )
        flags = appearance.flags
        commands.append(
            DrawCommand(
                layer,
                appearance.appearance_id,
                sprite_ids,
                int(flags.get("draw_offset_x", 0) or 0),
                int(flags.get("draw_offset_y", 0) or 0),
                int(flags.get("elevation", 0) or 0),
                int(getattr(appearance, "animation_frames", 1) or 1) > 1,
                int(frame),
            )
        )

    def _resolve_creature_look(self, creature: Any) -> CreatureLook | None:
        """Look for one placed creature, with the upstream missing-look fallback.

        Upstream ``MapDrawer::BlitCreature`` (map_drawer.cpp) never leaves an
        unknown creature invisible: ``lookType == 0`` renders lookType 197
        (the Carl-bot tribute outfit). Mirror that here: when the catalog has
        no declaration, fall back to 197; when even 197 has no outfit
        appearance in the active pack, return None (diagnostic path).
        """
        look = self.creature_looks.resolve(creature)
        if look is not None:
            return look
        # Do not synthesize lookType 197 unless the active appearances pack
        # actually contains it.  An unresolved fallback used to create a
        # command with invalid outfit sprites, which appeared as a black
        # 32x32 square over the NPC tile.
        fallback = self.appearance_resolver.resolve_category(197, 2)
        if fallback is not None and fallback.sprite_ids:
            return CreatureLook(look_type=197, direction=2)
        return None

    def creature_is_animated(self, creature: Any) -> bool:
        """True when the creature's outfit actually has >1 animation frame."""
        look = self._resolve_creature_look(creature)
        if look is None:
            return False
        appearance = None
        if look.look_item:
            appearance = self.appearance_resolver.resolve_category(look.look_item, 1)
        elif look.look_type > 0:
            appearance = self.appearance_resolver.resolve_category(look.look_type, 2)
        return appearance is not None and int(getattr(appearance, "animation_frames", 1) or 1) > 1

    def _append_creature_commands(
        self,
        commands: list[DrawCommand],
        creature: Any,
        context: RenderContext,
        coord: TileCoord,
    ) -> None:
        """Draw one placed creature like RME's BlitCreature (map_drawer.cpp).

        lookItem renders as an object sprite; otherwise the outfit appearance
        (category 2) is drawn facing the look direction with addon rows gated
        by the lookAddon bits. pattern_z is the mount variant (0 standing;
        RME passes min(1, depth-1) only when mounted), never the map floor:
        CreatureLook carries no mount, so unmounted creatures always use 0.
        Template combine follows OutfitImage::getRGBAData exactly (pairing,
        nonzero-channel mask tests, table multiply); the mask layer is never
        drawn standalone, not even with default (white) colors.
        """
        look = self._resolve_creature_look(creature)
        if look is None:
            marker = (coord.x, coord.y, coord.z)
            if marker not in self._missing_creature_cache:
                self._missing_creature_cache.add(marker)
                self._diagnostics.append(f"creature look unavailable at {coord}")
            return
        seed = coord.x * 31 + coord.y * 57 + coord.z * 131
        if look.look_item:
            appearance = self.appearance_resolver.resolve_category(look.look_item, 1)
            if appearance is None:
                self._report_creature_render_issue(
                    creature, coord, f"missing item appearance {look.look_item}"
                )
                return
            frame = self.animation_resolver.frame_at(appearance, context.elapsed_ms, seed=seed)
            sprite_ids = self.sprite_resolver.all_layer_sprite_ids(
                appearance, frame, direction, 0, 0
            )
            flags = appearance.flags
            commands.append(
                DrawCommand(
                    "Creature",
                    appearance.appearance_id,
                    sprite_ids,
                    int(flags.get("draw_offset_x", 0) or 0),
                    int(flags.get("draw_offset_y", 0) or 0),
                    int(flags.get("elevation", 0) or 0),
                    int(getattr(appearance, "animation_frames", 1) or 1) > 1,
                    int(frame),
                )
            )
            return
        if look.look_type <= 0:
            self._report_creature_render_issue(creature, coord, "empty lookType/lookItem")
            return
        appearance = self.appearance_resolver.resolve_category(look.look_type, 2)
        if appearance is None:
            self._report_creature_render_issue(
                creature, coord, f"missing outfit appearance {look.look_type}"
            )
            return
        if not appearance.sprite_ids:
            self._report_creature_render_issue(
                creature, coord, f"outfit appearance {look.look_type} has no sprites"
            )
            return
        direction = look.direction % max(1, int(appearance.pattern_x or 1))
        frame = self.animation_resolver.frame_at(
            appearance, context.elapsed_ms, seed=seed + appearance.appearance_id * 17
        )
        sprite_ids: list[int] = []
        positions: list[int] = []
        layers = max(1, int(appearance.layers or 1))
        pattern_rows = [(0, range(layers))]
        pattern_y = max(1, int(appearance.pattern_y or 1))
        for row in range(1, pattern_y):
            # RME addon rows: lookAddon bit (row-1) selects pattern_y row.
            if look.addon & (1 << (row - 1)):
                pattern_rows.append((row, range(layers)))
        for row, row_layers in pattern_rows:
            for layer in row_layers:
                sprite_ids.extend(
                    self.sprite_resolver.sprite_ids_for_appearance(
                        appearance, frame, direction, row, 0, layer
                    )
                )
                positions.append(
                    self.sprite_resolver.sprite_position(
                        appearance, frame, direction, row, 0, layer
                    )
                )
        sprite_ids = list(self._outfit_command_sprites(appearance, sprite_ids, positions, look))
        # A missing atlas entry must not produce an opaque placeholder tile.
        # The normal item path already drops unresolved sprites; apply the
        # same rule to creature outfits.
        sprite_ids = [
            sprite_id for sprite_id in sprite_ids
            if self.sprite_resolver.resolve_pixmap(sprite_id) is not None
        ]
        if not sprite_ids:
            self._report_creature_render_issue(
                creature, coord, f"outfit appearance {look.look_type} sprites did not decode"
            )
            return
        flags = appearance.flags
        commands.append(
            DrawCommand(
                "Creature",
                appearance.appearance_id,
                tuple(sprite_ids),
                int(flags.get("draw_offset_x", 0) or 0),
                int(flags.get("draw_offset_y", 0) or 0),
                int(flags.get("elevation", 0) or 0),
                int(getattr(appearance, "animation_frames", 1) or 1) > 1,
                int(frame),
            )
        )

    def _report_creature_render_issue(self, creature: Any, coord: TileCoord, issue: str) -> None:
        """Record the first concrete post-name creature render failure.

        Name resolution alone is not enough to diagnose an invisible actor:
        the active appearances pack, catalog sheet and sprite decoder are
        separate stages.  Keep this diagnostic bounded by coordinate and
        issue so animation/tile refreshes cannot flood the console.
        """
        marker = (coord.x, coord.y, coord.z, issue)
        if marker in self._missing_creature_cache:
            return
        self._missing_creature_cache.add(marker)
        name = ""
        if isinstance(creature, dict):
            name = str(creature.get("name") or "")
        else:
            name = str(getattr(creature, "name", "") or "")
        label = f" '{name}'" if name else ""
        self._diagnostics.append(
            f"creature render failed{label} at {coord}: {issue}"
        )

    def _outfit_command_sprites(
        self,
        appearance: Any,
        sprite_ids: list[int],
        positions: list[int],
        look: Any,
    ) -> tuple[int, ...]:
        """Final sprite list for one outfit cell row (RME OutfitImage parity).

        Multi-layer outfits pair base+mask per cell (template = next sprite
        in the list, RME pairing rule); the mask is consumed by the combine
        and never drawn standalone — drawing it raw leaks template colors
        (green/blue fringes) over the sprite. Combining always (even with
        default white colors, an identity multiply) keeps single-sprite
        commands and drops the mask. Single-layer outfits (mounts l1) keep
        the recolor-only path.
        """
        from .outfit_template import template_pair_index

        layers = max(1, int(appearance.layers or 1))
        sprite_list = appearance.sprite_ids
        count = len(sprite_list)
        if layers < 2 or count < 2:
            self._recolor_outfit(appearance, sprite_ids, positions, look)
            return tuple(sprite_ids)
        combined: list[int] = []
        for index in range(0, len(sprite_ids), layers):
            base_id = sprite_ids[index]
            base_pos = positions[index] if index < len(positions) else 0
            if base_pos >= count:
                base_pos = 0 if count == 1 else base_pos % count
            mask_id = sprite_list[template_pair_index(base_pos, count)]
            pixmap = self.sprite_resolver.resolve_outfit_pixmap(
                base_id, mask_id, look.head, look.body, look.legs, look.feet
            )
            if pixmap is not None:
                self._outfit_overrides[base_id] = pixmap
            combined.append(base_id)
        return tuple(combined)

    def _recolor_outfit(
        self,
        appearance: Any,
        sprite_ids: list[int],
        positions: list[int],
        look: Any,
    ) -> None:
        """Stage recolored outfit pixmaps for the in-flight render.

        Pairing and math mirror OutfitImage::getRGBAData exactly; default
        looks skip the pass (white multiplies to identity). Results land in
        _outfit_overrides keyed by base sprite id for the placement walk.
        """
        from .outfit_template import needs_recolor, template_pair_index

        if not needs_recolor(look.head, look.body, look.legs, look.feet):
            return
        sprite_list = appearance.sprite_ids
        count = len(sprite_list)
        for sprite_id, position in zip(sprite_ids, positions):
            if position >= count:
                position = 0 if count == 1 else position % count if count else 0
            template_id = sprite_list[template_pair_index(position, count)]
            pixmap = self.sprite_resolver.resolve_outfit_pixmap(
                sprite_id, template_id, look.head, look.body, look.legs, look.feet
            )
            if pixmap is not None:
                self._outfit_overrides[sprite_id] = pixmap

    @staticmethod
    def _item_id(item: Any) -> int | None:
        if isinstance(item, bool):
            value = None
        elif isinstance(item, dict):
            value = item.get("id") or item.get("item_id")
        elif isinstance(item, int):
            value = item
        else:
            value = getattr(item, "id", None) or getattr(item, "item_id", None)
        try:
            return int(value)
        except (TypeError, ValueError):
            return None


def create_tile_renderer(asset_root: str | Path | None = None, tile_size: int = 32) -> TileRenderer:
    # The setup dialog configures assets after workspace_core.rendering may
    # already have been imported. Resolve preferences at construction time so
    # appearances and sprite sheets always come from one client.
    return TileRenderer(asset_root or _default_asset_root(), tile_size)
