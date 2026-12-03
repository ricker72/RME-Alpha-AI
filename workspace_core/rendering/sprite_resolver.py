from __future__ import annotations

from PySide6.QtGui import QPixmap

from .appearance_provider import Appearance
from .sprite_decoder import SpriteDecoder
from .sprite_sheet_resolver import SpriteSheetResolver


class SpriteResolver:
    def __init__(self, sheet_resolver: SpriteSheetResolver, decoder: SpriteDecoder) -> None:
        self.sheet_resolver = sheet_resolver
        self.decoder = decoder
        self._sprite_cache: dict[int, QPixmap] = {}
        self._outfit_cache: dict[tuple[int, int, int, int, int, int], QPixmap] = {}
        self._diagnostics: list[str] = []
        self.hits = 0
        self.misses = 0

    def sprite_position(
        self,
        appearance: Appearance,
        frame: int = 0,
        pattern_x: int = 0,
        pattern_y: int = 0,
        pattern_z: int = 0,
        layer: int = 0,
    ) -> int:
        """Flat sprite-list position (RME GameSprite::getIndex parity)."""
        frames = max(1, appearance.animation_frames)
        depth = max(1, appearance.pattern_z)
        height = max(1, appearance.pattern_y)
        width = max(1, appearance.pattern_x)
        layers = max(1, appearance.layers)
        frame = frame % frames
        pattern_x %= width
        pattern_y %= height
        pattern_z %= depth
        layer %= layers
        return (((frame * depth + pattern_z) * height + pattern_y) * width + pattern_x) * layers + layer

    def sprite_ids_for_appearance(
        self,
        appearance: Appearance,
        frame: int = 0,
        pattern_x: int = 0,
        pattern_y: int = 0,
        pattern_z: int = 0,
        layer: int = 0,
        count_pattern: int | None = None,
    ) -> tuple[int, ...]:
        if not appearance.sprite_ids:
            self._diagnostics.append(f"missing sprite list for appearance {appearance.appearance_id}")
            return ()
        if count_pattern is not None and count_pattern >= 0:
            index = count_pattern % len(appearance.sprite_ids)
        else:
            index = self.sprite_position(appearance, frame, pattern_x, pattern_y, pattern_z, layer)
            index %= len(appearance.sprite_ids)
        if 0 <= index < len(appearance.sprite_ids):
            return (appearance.sprite_ids[index],)
        self._diagnostics.append(
            f"sprite index outside appearance {appearance.appearance_id}: index={index} count={len(appearance.sprite_ids)}"
        )
        return appearance.sprite_ids[:1]

    def all_layer_sprite_ids(
        self,
        appearance: Appearance,
        frame: int = 0,
        pattern_x: int = 0,
        pattern_y: int = 0,
        pattern_z: int = 0,
        count_pattern: int | None = None,
    ) -> tuple[int, ...]:
        """Resolve every visual layer for one RME appearance anchor.

        count_pattern carries the item subtype (stackable count bucket or
        liquid subtype, exactly like BlitItem's subtype argument); callers
        that already selected a pattern (hangable hooks) pass it explicitly.
        """
        resolved: list[int] = []
        for layer in range(max(1, appearance.layers)):
            resolved.extend(
                self.sprite_ids_for_appearance(
                    appearance, frame, pattern_x, pattern_y, pattern_z, layer,
                    count_pattern=count_pattern,
                )
            )
        return tuple(resolved)

    def prefetch_async(self, sprite_ids: tuple[int, ...] | list[int]) -> int:
        """Queue sheets for uncached sprites on the background decoder.

        The synchronous render path still decodes the current frame inline, so
        first paint never blocks on more than one sheet while the remaining
        frames stream in behind it.
        """
        refs = []
        for sprite_id in sprite_ids:
            if sprite_id in self._sprite_cache:
                continue
            sheet = self.sheet_resolver.resolve(sprite_id)
            if sheet is not None:
                refs.append(sheet)
        return self.decoder.prefetch(refs)

    def resolve_outfit_pixmap(
        self,
        base_id: int,
        template_id: int,
        head: int,
        body: int,
        legs: int,
        feet: int,
    ) -> QPixmap | None:
        """Recolored outfit sprite, cached per (base, mask, colors).

        Default looks (all zeros) multiply by white and are served straight
        from the sprite cache; only explicit colors pay the recolor pass.
        """
        from .outfit_template import colorize_outfit, needs_recolor

        if not needs_recolor(head, body, legs, feet):
            return self.resolve_pixmap(base_id)
        key = (base_id, template_id, head, body, legs, feet)
        cached = self._outfit_cache.get(key)
        if cached is not None and not cached.isNull():
            self.hits += 1
            return cached
        self.misses += 1
        base = self.resolve_pixmap(base_id)
        mask = self.resolve_pixmap(template_id)
        if base is None or mask is None:
            return base
        recolored = colorize_outfit(base, mask, head, body, legs, feet)
        if recolored is None:
            return base
        if len(self._outfit_cache) >= 512:
            self._outfit_cache.pop(next(iter(self._outfit_cache)))
        self._outfit_cache[key] = recolored
        return recolored

    def resolve_pixmap(self, sprite_id: int) -> QPixmap | None:
        # Paridad RME (graphics.cpp loadSpriteDump): sprite_id 0 es el
        # sprite vacío — size 0 / datos nulos, nunca se dibuja. Sin este
        # guarda, el id 0 caería al primer sheet del catálogo y pintaría
        # su primer sprite real (cuadro negro/opaco) sobre la criatura.
        try:
            if int(sprite_id) <= 0:
                return None
        except (TypeError, ValueError):
            return None
        if sprite_id in self._sprite_cache:
            self.hits += 1
            return self._sprite_cache[sprite_id]
        self.misses += 1
        sheet = self.sheet_resolver.resolve(sprite_id)
        if sheet is None:
            self._diagnostics.append(f"missing sprite {sprite_id}")
            return None
        pixmap = self.decoder.decode(sheet)
        if pixmap is None:
            self._diagnostics.append(f"decode failed for sprite {sprite_id}")
            return None
        self._sprite_cache[sprite_id] = pixmap
        return pixmap

    def diagnostics(self) -> tuple[str, ...]:
        return tuple(self._diagnostics) + self.sheet_resolver.diagnostics() + self.decoder.diagnostics()

    def stats(self) -> dict[str, object]:
        total = self.hits + self.misses
        return {
            "sprites_cached": len(self._sprite_cache),
            "sprite_hits": self.hits,
            "sprite_misses": self.misses,
            "sprite_hit_ratio": round(self.hits / total, 3) if total else 0.0,
            "sheet": self.sheet_resolver.stats(),
            "texture": self.decoder.stats(),
        }
