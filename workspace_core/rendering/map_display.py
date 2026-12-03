"""Graphics + LightDrawer + MapDisplay/Overlay — parity con graphics.h, light_drawer.h, map_display.h, map_overlay.h."""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from workspace_core.rendering.gl_compat import GLColor, GLRendererQt

GRAPHICS_UPSTREAM = "source/graphics.h"
LIGHT_UPSTREAM = "source/light_drawer.h"
DISPLAY_UPSTREAM = "source/map_display.h"
OVERLAY_UPSTREAM = "source/map_overlay.h"


@dataclass
class SpriteLight:
    color: int = 0
    intensity: int = 0


@dataclass
class LightEntry:
    map_x: int
    map_y: int
    color: int
    intensity: int


class LightDrawer:
    """Espejo de LightDrawer (light_drawer.h). Formula identica a calculateIntensity."""

    def __init__(self, max_intensity: float = 8.0) -> None:
        self._lights: list[LightEntry] = []
        self._global_color: int = 0
        self._max_intensity = float(max_intensity)

    def setGlobalLightColor(self, color: int) -> None:
        self._global_color = int(color)

    def addLight(self, map_x: int, map_y: int, map_z: int, light: SpriteLight) -> None:
        self._lights.append(LightEntry(map_x, map_y, light.color, light.intensity))

    def clear(self) -> None:
        self._lights.clear()

    def light_count(self) -> int:
        return len(self._lights)

    def calculate_intensity(self, map_x: int, map_y: int, light: LightEntry) -> float:
        dx = map_x - light.map_x
        dy = map_y - light.map_y
        distance = math.sqrt(dx * dx + dy * dy)
        if distance > self._max_intensity:
            return 0.0
        intensity = (-distance + light.intensity) * 0.2
        if intensity < 0.01:
            return 0.0
        return min(intensity, 1.0)

    def draw(self, map_x, map_y, end_x, end_y, scroll_x, scroll_y, renderer: GLRendererQt) -> int:
        drawn = 0
        for light in self._lights:
            if map_x <= light.map_x <= end_x and map_y <= light.map_y <= end_y:
                renderer.drawColoredQuad(light.map_x, light.map_y, 1, 1, GLColor(255, 255, 200, 80))
                drawn += 1
        return drawn


@dataclass
class MapDisplayState:
    scroll_x: int = 0
    scroll_y: int = 0
    zoom: float = 1.0
    floor: int = 7


class MapDisplay:
    """Estado de vista (source/map_display.h). Delega el dibujo a MapScene/Qt."""

    MIN_ZOOM = 0.25
    MAX_ZOOM = 4.0

    def __init__(self) -> None:
        self.state = MapDisplayState()

    def set_scroll(self, x: int, y: int) -> MapDisplayState:
        self.state.scroll_x = int(x)
        self.state.scroll_y = int(y)
        return self.state

    def set_zoom(self, zoom: float) -> float:
        self.state.zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(zoom)))
        return self.state.zoom

    def set_floor(self, floor: int) -> int:
        self.state.floor = max(0, min(15, int(floor)))
        return self.state.floor

    def visible_bounds(self, viewport_width: int, viewport_height: int,
                       tile_size: int = 32) -> tuple[int, int, int, int]:
        """Paridad map_display: mismos calculos que CameraController.visible_bounds.

        Ver render_engine.py:63 — centro en scroll, escala tile_size*zoom.
        """
        import math

        zoom = max(self.MIN_ZOOM, min(self.MAX_ZOOM, float(self.state.zoom)))
        tiles_w = max(1, int(viewport_width)) / (int(tile_size) * zoom)
        tiles_h = max(1, int(viewport_height)) / (int(tile_size) * zoom)
        min_x = math.floor(self.state.scroll_x - tiles_w / 2)
        min_y = math.floor(self.state.scroll_y - tiles_h / 2)
        max_x = math.ceil(self.state.scroll_x + tiles_w / 2)
        max_y = math.ceil(self.state.scroll_y + tiles_h / 2)
        return (min_x, min_y, max_x, max_y)


@dataclass
class MapOverlay:
    """Flags de overlay (source/map_overlay.h): grid, spawns, zones, luces."""

    show_grid: bool = False
    show_spawns: bool = True
    show_zones: bool = True
    show_lights: bool = True

    def describe(self) -> dict[str, bool]:
        return {
            "grid": self.show_grid,
            "spawns": self.show_spawns,
            "zones": self.show_zones,
            "lights": self.show_lights,
        }
