"""Modelo de mundo por capas: tiles indexados por ``(x, y, z)``.

Cada tile tiene un *ground* (la capa base) y una pila de objetos ordenada de
abajo hacia arriba, igual que en el cliente de Tibia.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterator

from ..config import FLOOR_MAX_Z, FLOOR_MIN_Z

from ..model.creature import Creature
from ..model.light import Light, MAX_LIGHT_INTENSITY


@dataclass
class Tile:
    """Un tile: capa base + pila de objetos (ids de apariencia)."""

    ground: int | None = None
    items: list[int] = field(default_factory=list)
    # FRONT: estado de RME (TILESTATE_OP_BORDER): "en este tile se quiere
    # puesta la pieza opcional (grava/grama de montana); el recoloreado de
    # bordes la coloca automaticamente".  La gestiona GroundDB.place_gravel.
    op_border: bool = False

    def is_empty(self) -> bool:
        return self.ground is None and not self.items

    def top(self) -> int | None:
        """Ultimo objeto de la pila (o el ground si no hay objetos)."""
        return self.items[-1] if self.items else self.ground

    def to_dict(self) -> dict:
        data: dict = {}
        if self.ground is not None:
            data["g"] = self.ground
        if self.items:
            data["i"] = list(self.items)
        if self.op_border:
            data["ob"] = True
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "Tile":
        return cls(ground=data.get("g"), items=list(data.get("i", [])),
                   op_border=bool(data.get("ob")))


class World:
    """Contenedor disperso de tiles organizados por (x, y, z)."""

    def __init__(self) -> None:
        self.tiles: dict[tuple[int, int, int], Tile] = {}
        self.lights: list[Light] = []
        self.creatures: list[Creature] = []

    # ------------------------------------------------------------- acceso
    def get(self, x: int, y: int, z: int) -> Tile | None:
        return self.tiles.get((x, y, z))

    def ensure(self, x: int, y: int, z: int) -> Tile:
        key = (x, y, z)
        tile = self.tiles.get(key)
        if tile is None:
            tile = Tile()
            self.tiles[key] = tile
        return tile

    def __len__(self) -> int:
        return len(self.tiles)

    def __iter__(self) -> Iterator[tuple[tuple[int, int, int], Tile]]:
        return iter(self.tiles.items())

    def floors(self) -> list[int]:
        return sorted({z for (_, _, z) in self.tiles})

    # ------------------------------------------------------------ edicion
    def set_ground(self, x: int, y: int, z: int, appearance_id: int) -> None:
        self.ensure(x, y, z).ground = appearance_id

    def add_item(self, x: int, y: int, z: int, appearance_id: int) -> None:
        self.ensure(x, y, z).items.append(appearance_id)

    def remove_top_item(self, x: int, y: int, z: int) -> int | None:
        tile = self.tiles.get((x, y, z))
        if tile and tile.items:
            return tile.items.pop()
        return None

    def remove_ground(self, x: int, y: int, z: int) -> int | None:
        tile = self.tiles.get((x, y, z))
        if tile and tile.ground is not None:
            ground, tile.ground = tile.ground, None
            return ground
        return None

    def clear_tile(self, x: int, y: int, z: int) -> None:
        self.tiles.pop((x, y, z), None)

    def prune_empty(self) -> None:
        """Elimina tiles vacios para mantener el modelo compacto."""
        for key in [k for k, tile in self.tiles.items() if tile.is_empty()]:
            del self.tiles[key]

    # ------------------------------------------------------------- entidades
    def add_light(self, light: Light) -> None:
        self.lights.append(light)

    def remove_light(self, index: int) -> Light | None:
        if 0 <= index < len(self.lights):
            return self.lights.pop(index)
        return None

    def add_creature(self, creature: Creature) -> None:
        self.creatures.append(creature)

    def remove_creature(self, index: int) -> Creature | None:
        if 0 <= index < len(self.creatures):
            return self.creatures.pop(index)
        return None

    def lights_at(self, x: int, y: int) -> list[Light]:
        """Luces proximas a ``(x, y)`` (dentro del radio de accion)."""
        r = MAX_LIGHT_INTENSITY
        return [
            l for l in self.lights
            if abs(l.x - x) <= r and abs(l.y - y) <= r
        ]

    def creatures_at(self, x: int, y: int) -> list[Creature]:
        """Criaturas situadas en la casilla ``(x, y)``."""
        return [c for c in self.creatures if c.x == x and c.y == y]

    # ------------------------------------------------------------ consultas

    def bounds(self) -> tuple[int, int, int, int] | None:
        """``(min_x, min_y, max_x, max_y)`` de todos los tiles, o ``None``."""
        if not self.tiles:
            return None
        xs = [x for (x, _, _) in self.tiles]
        ys = [y for (_, y, _) in self.tiles]
        return min(xs), min(ys), max(xs), max(ys)

    def item_count(self) -> int:
        return sum((1 if t.ground is not None else 0) + len(t.items) for t in self.tiles.values())

    # --------------------------------------------------------- serializacion
    def to_dict(self) -> dict:
        return {
            "tiles": [
                [x, y, z, tile.to_dict()]
                for (x, y, z), tile in sorted(self.tiles.items())
                if not tile.is_empty()
            ],
            "lights": [
                [l.appearance_id, l.x, l.y, l.z, l.color, l.intensity]
                for l in self.lights
            ],
            "creatures": [
                [c.appearance_id, c.x, c.y, c.z, c.direction, c.frame]
                for c in self.creatures
            ],
        }

    @classmethod
    def from_dict(cls, data: dict) -> "World":
        world = cls()
        for entry in data.get("tiles", []):
            x, y, z, tile_data = entry
            if FLOOR_MIN_Z <= z <= FLOOR_MAX_Z:
                world.tiles[(int(x), int(y), int(z))] = Tile.from_dict(tile_data)
        for entry in data.get("lights", []):
            world.lights.append(Light(*entry))
        for entry in data.get("creatures", []):
            world.creatures.append(Creature(*entry))
        return world

    def copy(self) -> "World":
        clone = World()
        for key, tile in self.tiles.items():
            clone.tiles[key] = Tile(tile.ground, list(tile.items),
                                    tile.op_border)
        clone.lights = list(self.lights)
        clone.creatures = list(self.creatures)
        return clone

    # ------------------------------------------------------------------ undo
    def restore_from(self, snapshot: "World") -> None:
        """Restaura el estado de un snapshot sin cambiar la instancia.

        El undo del editor necesita que viewport, proyecto y demas
        referencias sigan apuntando AL MISMO :class:`World`: aqui se copian
        tiles/luces/criaturas en lugar de sustituir el objeto.
        """
        self.tiles = {key: Tile(tile.ground, list(tile.items),
                                tile.op_border)
                      for key, tile in snapshot.tiles.items()}
        self.lights = list(snapshot.lights)
        self.creatures = list(snapshot.creatures)
