"""Entidades del mapa que no son objetos: mazmorras y NPCs.

En Remere's Map Editor la clase ``Tile`` guarda listas separadas de
``Monster`` y ``Npc`` plus ``SpawnNpc``; aqui las condensamos en una lista
de ``Creature`` para que el modelo siga siendo sencillo pero soporte ambas.
"""
from __future__ import annotations

from dataclasses import dataclass

# Sentido de la cara: 0=Norte, 1=Este, 2=Sur, 3=Oeste.
DIRECTION_NAMES = {0: "N", 1: "E", 2: "S", 3: "W"}


@dataclass(frozen=True)
class Creature:
    """Una criatura situada sobre una casilla del mapa."""

    appearance_id: int
    x: int
    y: int
    z: int = 7
    direction: int = 0
    frame: int = 0

    def __post_init__(self) -> None:
        if self.direction not in DIRECTION_NAMES:
            raise ValueError(f"direction {self.direction} fuera de 0..3")
