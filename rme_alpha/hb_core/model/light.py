"""Sistema de iluminacion dinamica para los mapas.

Datos e algoritmo extraidos de Remere's Map Editor
(https://github.com/opentibiabr/remeres-map-editor):

* ``LightDrawer`` almacena las luces del mapa y las dibuja con un degradado
  cromatico cuyo brillo decae con la distancia (``calculateIntensity``).
* La intensidad maxima de una luz es 8 y la caida es
  ``(-distancia + intensidad) * 0.2``, con un umbral de 0.01.
"""
from __future__ import annotations

from dataclasses import dataclass

# Distancia maxima (en tiles) a la que una luz sigue teniendo efecto.
MAX_LIGHT_INTENSITY = 8

# Umbral minimo de intensidad perceptible.
MIN_LIGHT_INTENSITY = 0.01

# Factor de cautina: distancia + intensidad -> valor [0..1].
LIGHT_FALLOFF = 0.2


@dataclass(frozen=True)
class Light:
    """Una fuente de luz situada sobre una casilla del mapa.

    Los datos provienen de la cabecera de iluminacion de la apariencia
    (flag ``light`` en ``appearances-*.dat``): ``(brillo, color)``.
    """

    appearance_id: int
    x: int
    y: int
    z: int = 7
    color: int = 0
    intensity: int = 4

    def brightness_at(self, x: int, y: int) -> float:
        """Intensidad de iluminacion en la casilla ``(x, y)``: [0..1]."""
        return calculate_light_intensity(self, x, y)


def calculate_light_intensity(light: Light, x: int, y: int) -> float:
    """Calcula la intensidad de ``light`` en ``(x, y)`` (algoritmo de RME).

    Devuelve un valor entre 0.0 y 1.0, o 0.0 si la luz esta fuera del
    radio de accion.
    """
    dx = x - light.x
    dy = y - light.y
    distance = (dx * dx + dy * dy) ** 0.5
    if distance > MAX_LIGHT_INTENSITY:
        return 0.0
    value = (-distance + light.intensity) * LIGHT_FALLOFF
    if value < MIN_LIGHT_INTENSITY:
        return 0.0
    return min(value, 1.0)
