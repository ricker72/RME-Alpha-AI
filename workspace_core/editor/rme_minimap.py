from __future__ import annotations

from typing import Any

from PySide6.QtGui import QColor, QImage, QPainter, QPen

try:
    from rme_rendering.rme_mapcolors import rme_minimap_color_to_rgb
except ImportError:
    def rme_minimap_color_to_rgb(color: int) -> tuple[int, int, int]:
        color = max(0, min(255, int(color)))
        return ((color // 36) % 6 * 51, (color // 6) % 6 * 51, color % 6 * 51)

from workspace_core.interfaces import TileCoord


class RmeMinimapModel:
    """Canary/RME minimap: one map tile equals one minimap pixel."""

    def __init__(self, services: Any, max_side: int = 512) -> None:
        self.services = services
        self.max_side = max(64, int(max_side))
        self.bounds = (0, 0, 1, 1)
        self.floor = 7
        self.image_size = (1, 1)

    def render(
        self,
        floor: int,
        viewport_bounds: tuple[int, int, int, int] | None = None,
        output_size: tuple[int, int] = (205, 130),
    ) -> QImage:
        self.floor = max(0, min(15, int(floor)))
        image_width = max(1, min(self.max_side, int(output_size[0])))
        image_height = max(1, min(self.max_side, int(output_size[1])))
        if viewport_bounds is None:
            viewport_bounds = self.services.map.get_visible_bounds()
        vx1, vy1, vx2, vy2 = viewport_bounds
        center_x = (vx1 + vx2) // 2
        center_y = (vy1 + vy2) // 2
        min_x = max(0, center_x - image_width // 2)
        min_y = max(0, center_y - image_height // 2)
        max_x = min_x + image_width
        max_y = min_y + image_height
        self.bounds = (min_x, min_y, max_x, max_y)
        self.image_size = (image_width, image_height)

        image = QImage(image_width, image_height, QImage.Format_RGB32)
        image.fill(QColor(0, 0, 0))
        chunk = self.services.map.get_map_chunk(
            min_x, min_y, self.floor, image_width, image_height
        )
        for tile in chunk.tiles:
            color_index = self.tile_color(tile)
            if not color_index:
                continue
            red, green, blue = rme_minimap_color_to_rgb(color_index)
            image.setPixelColor(tile.coord.x - min_x, tile.coord.y - min_y, QColor(red, green, blue))
        self._draw_viewport(image, viewport_bounds)
        return image

    def tile_color(self, stack: Any) -> int:
        for item in reversed(tuple(getattr(stack, "items", ()) or ())):
            color = self.services.asset.get_minimap_color(self._item_id(item))
            if color:
                return color
        ground_id = getattr(stack, "ground_id", None)
        return self.services.asset.get_minimap_color(ground_id) if ground_id is not None else 0

    def map_position(self, pixel_x: int, pixel_y: int) -> TileCoord:
        min_x, min_y, max_x, max_y = self.bounds
        x = min(max_x - 1, min_x + max(0, int(pixel_x)))
        y = min(max_y - 1, min_y + max(0, int(pixel_y)))
        return TileCoord(x, y, self.floor)

    def _draw_viewport(self, image: QImage, bounds: tuple[int, int, int, int]) -> None:
        min_x, min_y, _max_x, _max_y = self.bounds
        x1, y1, x2, y2 = bounds
        painter = QPainter(image)
        painter.setPen(QPen(QColor(255, 255, 255), 1))
        painter.drawRect(x1 - min_x, y1 - min_y, max(1, x2 - x1), max(1, y2 - y1))
        painter.end()

    @staticmethod
    def _item_id(item: Any) -> int:
        if isinstance(item, int):
            return item
        if isinstance(item, dict):
            value = item.get("id", item.get("item_id", item.get("type_id", 0)))
        else:
            value = getattr(item, "id", getattr(item, "item_id", getattr(item, "type_id", 0)))
        try:
            return int(value or 0)
        except (TypeError, ValueError):
            return 0
