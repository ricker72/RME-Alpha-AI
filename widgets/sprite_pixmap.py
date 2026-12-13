from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from PySide6.QtGui import QPixmap

from workspace_core.rendering.texture_cache import TextureCache


_TEXTURE_CACHE = TextureCache(max_sheets=32)


@lru_cache(maxsize=16)
def _load_sheet(path: str) -> QPixmap:
    data = _TEXTURE_CACHE.get_sheet_bytes(Path(path))
    pixmap = QPixmap()
    if data:
        pixmap.loadFromData(data)
    return pixmap


def pixmap_from_sprite_ref(sprite_ref: Any, tile_size: int = 32) -> QPixmap | None:
    if not isinstance(sprite_ref, dict):
        return None
    asset_root = sprite_ref.get("asset_root")
    file_name = sprite_ref.get("file")
    sprite_id = sprite_ref.get("sprite_id")
    first_sprite_id = sprite_ref.get("firstspriteid")
    sprite_type = int(sprite_ref.get("spritetype", 0) or 0)
    if asset_root is None or file_name is None or sprite_id is None or first_sprite_id is None:
        return None

    try:
        sheet = _load_sheet(str(Path(asset_root) / file_name))
    except (OSError, ValueError):
        return None
    if sheet.isNull():
        return None

    index = int(sprite_id) - int(first_sprite_id)
    sprite_width, sprite_height = {
        0: (32, 32), 1: (32, 64), 2: (64, 32), 3: (64, 64),
    }.get(sprite_type, (tile_size, tile_size))
    columns = max(1, sheet.width() // sprite_width)
    sx = (index % columns) * sprite_width
    sy = (index // columns) * sprite_height
    if sx + sprite_width > sheet.width() or sy + sprite_height > sheet.height():
        return None
    return sheet.copy(sx, sy, sprite_width, sprite_height)
