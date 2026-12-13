"""ArtProvider + Graphics blit — parity con source/artprovider.cpp/h y graphics.cpp/h.

Etapa 3: cache de iconos/nombres sin duplicar sprites; el pixel real
sigue en rendering/sprite_resolver + pixmap_cache.
"""
from __future__ import annotations

UPSTREAM = "source/artprovider.h, source/graphics.h"


class ArtProvider:
    def __init__(self) -> None:
        self._names: dict[int, str] = {}

    def register_name(self, item_id: int, name: str) -> None:
        self._names[int(item_id)] = str(name)

    def item_name(self, item_id: int) -> str:
        return self._names.get(int(item_id), f"item {int(item_id)}")

    def known_count(self) -> int:
        return len(self._names)
