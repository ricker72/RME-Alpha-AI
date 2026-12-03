"""Campo de luz por-tile con paridad RME (source/light_drawer.cpp/h).

Modelo certificado de Remere's Map Editor:
- El viewport se cubre con UN buffer a 1px por tile (sin cuadrados: es un
  solo quad filtrado bilineal, no un glow recortado por tile).
- Cada tile parte del color ambiente global (50, 50, 50) y cada luz suma
  ``color_8bit * intensidad`` con mezcla MAX por componente.
- ``intensidad = min((-distancia + brillo) * 0.2, 1.0)``, nula más allá de
  MaxLightIntensity (8) o por debajo de 0.01.
- El buffer se multiplica sobre el mapa (blend DST_COLOR con alfa 1 =
  multiply): lo no iluminado se oscurece, lo iluminado conserva su color.
- RME no ocluye por muros: el falloff base es radial puro por distancia en
  tiles. El desplazamiento por piso (addLight: x/y -= 7 - z si z <= 7) lo
  aplica quien recolecta las luces.

Extensión "Light Control" (no-RME, opt-in, controlada desde la UI):
- ``light_percent`` (0-100, default 100 = paridad RME) escala la
  intensidad final de cada luz antes de mezclar. 0% = mapa totalmente sin
  luces dinámicas.
- ``shadow_percent`` (0-100, default 100 = paridad RME) interpola el
  ambiente entre blanco puro (identidad del multiply, sin sombra) en 0% y
  el ambiente RME (oscuro) en 100%.
- ``is_opaque(x, y)`` (callback opcional, None = paridad RME sin oclusión)
  permite que quien arma el campo declare qué tiles bloquean la línea de
  visión (paredes/objetos altos). Si la línea entre la luz y el tile
  destino cruza un tile opaco, ese tile queda a intensidad 0 para esa luz
  (no se acumula parcialmente: una pared realmente tapa la luz).
"""
from __future__ import annotations

import math
from typing import Callable, Optional

# source/const.h
MAX_LIGHT_INTENSITY = 8
MAP_GROUND_LAYER = 7
# LightDrawer::LightDrawer: color ambiente global.
AMBIENT_LIGHT: tuple[int, int, int] = (50, 50, 50)
# Identidad del blend multiply: "sin sombra en absoluto".
_NO_SHADOW_AMBIENT: tuple[int, int, int] = (255, 255, 255)


def eight_bit_to_rgb(color: int) -> tuple[int, int, int]:
    """Paleta 6x6x6 del cliente (mismo mapeo que el renderer de tiles)."""
    color = max(0, min(255, int(color)))
    return ((color // 36) % 6 * 51, (color // 6) % 6 * 51, color % 6 * 51)


def light_intensity(dx: int, dy: int, intensity: int) -> float:
    """Falloff RME (LightDrawer::calculateIntensity)."""
    distance = math.hypot(dx, dy)
    if distance > MAX_LIGHT_INTENSITY:
        return 0.0
    value = (-distance + min(int(intensity), MAX_LIGHT_INTENSITY)) * 0.2
    if value < 0.01:
        return 0.0
    return min(value, 1.0)


def _clamp_percent(value: float) -> float:
    try:
        value = float(value)
    except (TypeError, ValueError):
        return 100.0
    if value != value:  # NaN
        return 100.0
    return max(0.0, min(100.0, value))


def _lerp_color(
    start: tuple[int, int, int], end: tuple[int, int, int], t: float
) -> tuple[int, int, int]:
    return tuple(
        int(round(start[i] + (end[i] - start[i]) * t))
        for i in range(3)
    )  # type: ignore[return-value]


def _line_of_sight_clear(
    is_opaque: Callable[[int, int], bool], x0: int, y0: int, x1: int, y1: int
) -> bool:
    """True si nada opaco se interpone entre (x0,y0) y (x1,y1).

    Traza tipo Bresenham por los tiles *intermedios* solamente: la luz no
    se bloquea a sí misma, y el tile destino recibe luz aunque él mismo
    sea la pared (una antorcha en un muro ilumina el muro; lo que se
    apaga es lo que queda detrás de él).
    """
    dx, dy = x1 - x0, y1 - y0
    steps = max(abs(dx), abs(dy))
    if steps <= 1:
        return True
    for i in range(1, steps):
        t = i / steps
        x = x0 + round(dx * t)
        y = y0 + round(dy * t)
        if (x, y) == (x0, y0) or (x, y) == (x1, y1):
            continue
        if is_opaque(x, y):
            return False
    return True


def compute_light_field(
    width: int,
    height: int,
    lights: object,
    ambient: tuple[int, int, int] = AMBIENT_LIGHT,
    *,
    light_percent: float = 100.0,
    shadow_percent: float = 100.0,
    is_opaque: Optional[Callable[[int, int], bool]] = None,
) -> list[list[tuple[int, int, int]]]:
    """Buffer w*h de (r, g, b) con mezcla MAX sobre el ambiente.

    `lights` es un iterable de (x, y, color_8bit, brillo) en coords de tile
    relativas al origen del campo. Con los valores por defecto (100/100,
    sin is_opaque) el resultado es idéntico a la paridad RME original.
    """
    light_scale = _clamp_percent(light_percent) / 100.0
    shadow_scale = _clamp_percent(shadow_percent) / 100.0
    effective_ambient = _lerp_color(_NO_SHADOW_AMBIENT, ambient, shadow_scale)
    field = [[effective_ambient for _ in range(width)] for _ in range(height)]
    if light_scale <= 0.0:
        return field
    # Opacidad por (x, y) es cara de re-consultar (resuelve appearances):
    # se cachea una sola vez por rebuild del campo, no por línea trazada.
    opaque_cache: dict[tuple[int, int], bool] = {}

    def cached_is_opaque(x: int, y: int) -> bool:
        key = (x, y)
        cached = opaque_cache.get(key)
        if cached is None:
            cached = bool(is_opaque(x, y))
            opaque_cache[key] = cached
        return cached

    for light_x, light_y, color_8bit, brightness in lights:
        try:
            lx, ly = int(light_x), int(light_y)
            strength = min(int(brightness), MAX_LIGHT_INTENSITY)
        except (TypeError, ValueError):
            continue
        if strength <= 0:
            continue
        red_base, green_base, blue_base = eight_bit_to_rgb(color_8bit)
        reach = MAX_LIGHT_INTENSITY
        for y in range(max(0, ly - reach), min(height, ly + reach + 1)):
            for x in range(max(0, lx - reach), min(width, lx + reach + 1)):
                factor = light_intensity(x - lx, y - ly, strength)
                if factor <= 0.0:
                    continue
                if is_opaque is not None and (x, y) != (lx, ly):
                    if not _line_of_sight_clear(cached_is_opaque, lx, ly, x, y):
                        continue
                factor *= light_scale
                if factor <= 0.0:
                    continue
                old_red, old_green, old_blue = field[y][x]
                field[y][x] = (
                    max(old_red, int(red_base * factor)),
                    max(old_green, int(green_base * factor)),
                    max(old_blue, int(blue_base * factor)),
                )
    return field
