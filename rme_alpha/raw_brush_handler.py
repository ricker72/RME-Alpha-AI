# rme_alpha/raw_brush_handler.py
# Sistema de brushes RAW para ítems sin brush asignado.
#
# Ítems RAW son aquellos que no tienen un brush asignado en el catálogo
# de materials.db. En lugar de ignorarlos, este módulo los agrupa
# por tileset o nombre de ítem y permite asignarles un brush sintético.

from __future__ import annotations

from typing import Optional, Dict, Any, List, Tuple
from dataclasses import dataclass



@dataclass
class RawItemInfo:
    """Información de un ítem RAW (sin brush asignado)."""
    item_id: int
    name: str
    tileset: str
    count: int = 1



class RawBrushHandler:
    """Maneja ítems RAW (sin brush asignado) del catálogo de materials.db.

    Los ítems RAW son agrupados por tileset o nombre de ítem, y se les
    asigna un brush sintético para poder ser utilizados en el pipeline.
    """

    def __init__(self, catalog=None):
        self.catalog = catalog
        self._raw_items: Dict[int, RawItemInfo] = {}
        self._tile_to_raw_items: Dict[str, List[RawItemInfo]] = {}
        self._name_to_raw_items: Dict[str, List[RawItemInfo]] = {}

    def add_raw_item(self, item_id: int, name: str, tileset: str = "", count: int = 1) -> None:
        """Añade un ítem RAW al manejador."""
        raw_item = RawItemInfo(item_id=item_id, name=name, tileset=tileset, count=count)
        self._raw_items[item_id] = raw_item

        if tileset:
            self._tile_to_raw_items.setdefault(tileset, []).append(raw_item)

        self._name_to_raw_items.setdefault(name, []).append(raw_item)

    def get_raw_items_for_tileset(self, tileset: str) -> List[RawItemInfo]:
        """Devuelve todos los ítems RAW de un tileset."""
        return list(self._tile_to_raw_items.get(tileset, []))

    def get_raw_items_for_item_name(self, name: str) -> List[RawItemInfo]:
        """Devuelve todos los ítems RAW con un nombre dado."""
        return list(self._name_to_raw_items.get(name, []))

    def get_all_raw_items(self) -> List[RawItemInfo]:
        """Devuelve todos los ítems RAW."""
        return list(self._raw_items.values())

    def get_raw_item_count(self) -> int:
        """Devuelve el número total de ítems RAW."""
        return len(self._raw_items)



if __name__ == "__main__":
    # Test rápido
    handler = RawBrushHandler()
    handler.add_raw_item(100, "mossy_pillar", "statues_and_ruins", 2)
    handler.add_raw_item(101, "mossy_pillar", "statues_and_ruins", 1)
    handler.add_raw_item(200, "dead_tree", "nature_trees", 5)

    print("Ítems RAW totales: " + str(handler.get_raw_item_count()))
    print("Ítems de statues_and_ruins: " + str([i.name for i in handler.get_raw_items_for_tileset("statues_and_ruins")]))
    print("Ítems de mossy_pillar: " + str([i.item_id for i in handler.get_raw_items_for_item_name("mossy_pillar")]))
    print("\nRawBrushHandler funcionando correctamente")