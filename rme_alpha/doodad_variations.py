# rme_alpha/doodad_variations.py
# Sistema de variaciones de ítems para doodads basado en Canary.
#
# Permite definir brushes de doodad con múltiples variaciones de ítems,
# cada una con su probabilidad (chance) y posibilidad de ser composites
# (múltiples ítems en una posición).
#
# Inspirado en el sistema de Canary (doodad_brush.h/.cpp).

from __future__ import annotations

from typing import Optional, Dict, Any, List, Tuple
from dataclasses import dataclass, field
import hashlib
import random



@dataclass(frozen=True)
class DoodadVariation:
    """Una variación de ítem para un doodad.

    Cada variación tiene una lista de ítems con sus probabilidades
    de aparición, y opcionalmente un composite (múltiples ítems en
    posiciones relativas).
    """

    single_chance: int = 0
    composite_chance: int = 0
    single_item_ids: tuple[int, ...] = ()
    thickness: int = 0



class DoodadBrush:
    """Brush de doodad con variaciones.

    Basado en DoodadBrush de Canary.

    Permite definir múltiples variaciones de un doodad, cada una con
    sus propios ítems y probabilidades.
    """

    def __init__(
        self,
        brush_name: str,
        variations: Optional[List[DoodadVariation]] = None,
        draggable: bool = True,
        on_blocking: bool = False,
        one_size: bool = False,
        do_new_borders: bool = False,
    ):
        self.brush_name = brush_name
        self._variations: List[DoodadVariation] = variations or []
        self._draggable = draggable
        self._on_blocking = on_blocking
        self._one_size = one_size
        self._do_new_borders = do_new_borders

    @property
    def name(self) -> str:
        return self.brush_name

    @property
    def type(self) -> str:
        return "doodad"

    def get_max_variation(self) -> int:
        """Devuelve el número de variaciones disponibles."""
        return len(self._variations)

    def has_single_objects(self, variation: int) -> bool:
        """Devuelve True si la variación tiene ítems individuales."""
        try:
            return bool(self._variations[variation].single_item_ids)
        except IndexError:
            return False

    def has_composite_objects(self, variation: int) -> bool:
        """Devuelve True si la variación tiene objetos compuestos."""
        try:
            return self._variations[variation].composite_chance > 0
        except IndexError:
            return False

    def get_thickness(self, variation: int = 0) -> int:
        """Devuelve el grosor de la variación."""
        try:
            return self._variations[variation].thickness
        except IndexError:
            return 0

    def place_on_blocking(self) -> bool:
        """Devuelve True si se puede colocar en tiles bloqueantes."""
        return self._on_blocking

    def can_smear(self) -> bool:
        """Devuelve True si se puede arrastrar (pintar múltiples tiles)."""
        return self._draggable

    def one_size_fits_all(self) -> bool:
        """Devuelve True si usa un solo tamaño para todo."""
        return self._one_size

    def do_new_borders(self) -> bool:
        """Devuelve True si usa bordes nuevos."""
        return self._do_new_borders

    def roll_variation(self, seed: int, coord: Tuple[int, int, int]) -> int:
        """Selecciona determinísticamente una variación.

        Usa hash basado en seed+coordenadas para que el mismo
        seed+tile siempre devuelva la misma variación.
        """
        if not self._variations:
            return 0
        key = f"{int(seed)}:{coord[0]}:{coord[1]}:{coord[2]}".encode("ascii")
        digest = hashlib.sha256(key).digest()
        return int.from_bytes(digest[:4], "little") % len(self._variations)

    def add_variation(self, variation: DoodadVariation) -> None:
        """Añade una variación al brush."""
        self._variations.append(variation)

    def get_variation(self, index: int) -> Optional[DoodadVariation]:
        """Devuelve la variación en el índice dado."""
        try:
            return self._variations[index]
        except IndexError:
            return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            'brush_name': self.brush_name,
            'type': 'doodad',
            'variations': [
                {
                    'single_chance': v.single_chance,
                    'composite_chance': v.composite_chance,
                    'single_item_ids': list(v.single_item_ids),
                    'thickness': v.thickness,
                }
                for v in self._variations
            ],
            'draggable': self._draggable,
            'on_blocking': self._on_blocking,
            'one_size': self._one_size,
            'do_new_borders': self._do_new_borders,
        }



class DoodadBrushBuilder:
    """Constructor fluido para crear DoodadBrush fácilmente."""

    def __init__(self, brush_name: str):
        self._brush_name = brush_name
        self._variations: List[DoodadVariation] = []
        self._draggable = True
        self._on_blocking = False
        self._one_size = False
        self._do_new_borders = False

    def with_variation(
        self,
        single_chance: int = 0,
        composite_chance: int = 0,
        single_item_ids: Optional[List[int]] = None,
        thickness: int = 0,
    ) -> "DoodadBrushBuilder":
        """Añade una variación al brush."""
        self._variations.append(
            DoodadVariation(
                single_chance=single_chance,
                composite_chance=composite_chance,
                single_item_ids=tuple(single_item_ids or []),
                thickness=thickness,
            )
        )
        return self

    def with_draggable(self, value: bool = True) -> "DoodadBrushBuilder":
        self._draggable = value
        return self

    def with_on_blocking(self, value: bool = True) -> "DoodadBrushBuilder":
        self._on_blocking = value
        return self

    def with_one_size(self, value: bool = True) -> "DoodadBrushBuilder":
        self._one_size = value
        return self

    def with_do_new_borders(self, value: bool = True) -> "DoodadBrushBuilder":
        self._do_new_borders = value
        return self

    def build(self) -> DoodadBrush:
        return DoodadBrush(
            brush_name=self._brush_name,
            variations=self._variations,
            draggable=self._draggable,
            on_blocking=self._on_blocking,
            one_size=self._one_size,
            do_new_borders=self._do_new_borders,
        )



if __name__ == "__main__":
    # Test rápido
    brush = (
        DoodadBrushBuilder("dead_trees")
        .with_variation(single_chance=50, single_item_ids=[100, 101], thickness=0)
        .with_variation(single_chance=30, single_item_ids=[102, 103], thickness=0)
        .with_variation(composite_chance=20, single_item_ids=[], thickness=0)
        .with_draggable(True)
        .build()
    )

    print("Brush: " + brush.name)
    print("Tipo: " + brush.type)
    print("Variaciones: " + str(brush.get_max_variation()))
    print("Draggable: " + str(brush.can_smear()))
    print("On blocking: " + str(brush.place_on_blocking()))

    # Test roll_variation
    for i in range(5):
        var = brush.roll_variation(42, (10, 20, 7))
        print("  Variación para semilla 42, tile (10,20,7): " + str(var))

    # Test to_dict
    d = brush.to_dict()
    print("\nDiccionario: " + str(d))

    print("\nDoodadBrush funcionando correctamente")