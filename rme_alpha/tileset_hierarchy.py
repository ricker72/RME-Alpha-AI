# rme_alpha/tileset_hierarchy.py
# Sistema de tilesets jerárquico basado en el sistema de Canary.
#
# Permite organizar tilesets en una jerarquía donde los tilesets padres,
# heredan sus materiales a los tilesets hijos, permitiendo organización
# jerárquica de materiales y brushes.
#
# Inspirado en el sistema de tilesets de Canary.

from __future__ import annotations

from typing import Optional, Dict, Any, List, Set
from dataclasses import dataclass, field
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rme_alpha.brushes_catalog import BrushesCatalog



class TilesetItem:
    """Un ítem dentro de un tileset."""

    def __init__(self, item_id: int, name: str, category: str = "", weight: int = 1):
        self.item_id = item_id
        self.name = name
        self.category = category
        self.weight = weight



class Tileset:
    """Un tileset con nombre, items, y posible tileset padre."""

    def __init__(self, tileset_id: str, name: str, parent_id: Optional[str] = None):
        self.tileset_id = tileset_id
        self.name = name
        self.parent_id = parent_id
        self.items: Dict[int, TilesetItem] = {}
        self.children: List[str] = []
        self.material_categories: Set[str] = set()

    def add_item(self, item_id: int, name: str, category: str = "", weight: int = 1) -> None:
        """Añade un ítem al tileset."""
        self.items[item_id] = TilesetItem(item_id, name, category, weight)

    def get_item(self, item_id: int) -> Optional[TilesetItem]:
        """Devuelve un ítem por su ID."""
        return self.items.get(item_id)

    def has_item(self, item_id: int) -> bool:
        """Devuelve True si el ítem existe en el tileset."""
        return item_id in self.items

    def get_all_item_ids(self) -> List[int]:
        """Devuelve todos los item_ids del tileset."""
        return list(self.items.keys())

    def add_category(self, category: str) -> None:
        """Añade una categoría de material al tileset."""
        self.material_categories.add(category)



class TilesetHierarchy:
    """Gestiona una jerarquía de tilesets con herencia de materiales.

    Permite organizar tilesets en una estructura árbol donde los tilesets
    padres heredan sus materiales a los hijos, permitiendo herencia
    de materiales entre niveles.
    """

    def __init__(self):
        self._tilesets: Dict[str, Tileset] = {}
        self._root_tilesets: List[str] = []

    def add_tileset(
        self,
        tileset_id: str,
        name: str,
        parent_id: Optional[str] = None,
    ) -> Tileset:
        """Añade un tileset a la jerarquía."""
        if tileset_id in self._tilesets:
            raise ValueError("Tileset ya existe: " + tileset_id)
        
        tileset = Tileset(tileset_id, name, parent_id)
        self._tilesets[tileset_id] = tileset

        if parent_id is None:
            self._root_tilesets.append(tileset_id)
        else:
            if parent_id in self._tilesets:
                self._tilesets[parent_id].children.append(tileset_id)

        return tileset

    def get_tileset(self, tileset_id: str) -> Optional[Tileset]:
        """Devuelve un tileset por su ID."""
        return self._tilesets.get(tileset_id)

    def has_tileset(self, tileset_id: str) -> bool:
        """Devuelve True si el tileset existe."""
        return tileset_id in self._tilesets

    def add_item_to_tileset(
        self,
        tileset_id: str,
        item_id: int,
        name: str,
        category: str = "",
        weight: int = 1,
    ) -> bool:
        """Añade un ítem a un tileset."""
        tileset = self._tilesets.get(tileset_id)
        if tileset is None:
            return False
        
        tileset.add_item(item_id, name, category, weight)
        return True

    def get_all_item_ids_for_tileset(
        self,
        tileset_id: str,
        include_inherited: bool = True,
    ) -> List[int]:
        """Devuelve todos los item_ids de un tileset.

        Si include_inherited es True, también incluye ítems
        de tilesets padres.
        """
        tileset = self._tilesets.get(tileset_id)
        if tileset is None:
            return []
        
        item_ids = set(tileset.get_all_item_ids())

        if include_inherited and tileset.parent_id:
            parent_item_ids = self.get_all_item_ids_for_tileset(tileset.parent_id, True)
            item_ids.update(parent_item_ids)
        
        return sorted(item_ids)

    def get_all_item_ids_for_category(
        self,
        category: str,
        tileset_id: Optional[str] = None,
    ) -> List[int]:
        """Devuelve todos los item_ids de una categoría en un tileset."""
        tileset = self._tilesets.get(tileset_id) if tileset_id else None

        item_ids = []
        for tile_id, item in (tileset.items.items() if tileset else {}):
            if item.category == category:
                item_ids.append(item.item_id)

        if tileset and tileset.parent_id:
            parent_ids = self.get_all_item_ids_for_category(category, tileset.parent_id)
            item_ids.extend(parent_ids)

        return sorted(item_ids)

    def get_root_tilesets(self) -> List[str]:
        """Devuelve los IDs de los tilesets raíz."""
        return list(self._root_tilesets)

    def get_children(self, tileset_id: str) -> List[str]:
        """Devuelve los IDs de los tilesets hijos."""
        tileset = self._tilesets.get(tileset_id)
        if tileset is None:
            return []
        return list(tileset.children)

    def get_parent(self, tileset_id: str) -> Optional[str]:
        """Devuelve el ID del tileset padre."""
        tileset = self._tilesets.get(tileset_id)
        if tileset is None:
            return None
        return tileset.parent_id



def create_default_hierarchy() -> TilesetHierarchy:
    """Crea una jerarquía de tilesets por defecto basada en los datos de Canary."""
    hierarchy = TilesetHierarchy()

    # Tilesets raíz
    hierarchy.add_tileset("grounds", "Suelos", None)
    hierarchy.add_tileset("walls", "Paredes", None)
    hierarchy.add_tileset("doodads", "Elementos decorativos", None)
    hierarchy.add_tileset("structures", "Estructuras", None)
    hierarchy.add_tileset("nature", "Naturaleza", None)

    # Tilesets hijos de grounds
    hierarchy.add_tileset("grass", "Hierba", "grounds")
    hierarchy.add_tileset("swamp", "Pantano", "grounds")
    hierarchy.add_tileset("desert", "Desierto", "grounds")
    hierarchy.add_tileset("stone", "Piedra", "grounds")

    # Tilesets hijos de walls
    hierarchy.add_tileset("stone_wall", "Pared de piedra", "walls")
    hierarchy.add_tileset("wood_wall", "Pared de madera", "walls")
    hierarchy.add_tileset("bamboo_wall", "Pared de bambú", "walls")

    # Añadir ítems a grounds
    hierarchy.add_item_to_tileset("grass", 106, "Grass", "ground", 10)
    hierarchy.add_item_to_tileset("grass", 618, "Grass", "ground", 10)
    hierarchy.add_item_to_tileset("swamp", "muddy_floor", "Venore Swamp", "ground", 10)
    hierarchy.add_item_to_tileset("swamp", "dark_swamp", "Dark Swamp", "ground", 10)

    # Añadir ítems a walls
    hierarchy.add_item_to_tileset("stone_wall", "stone_wall", "Stone Wall", "wall", 10)
    hierarchy.add_item_to_tileset("wood_wall", "wooden_wall", "Wooden Wall", "wall", 10)

    return hierarchy



if __name__ == "__main__":
    # Test rápido
    hierarchy = create_default_hierarchy()

    print("Tilesets raíz: " + str(hierarchy.get_root_tilesets()))
    print("Tilesets: " + str(list(hierarchy._tilesets.keys())))

    # Test obtener ítems de un tileset
    grass_items = hierarchy.get_all_item_ids_for_tileset("grass")
    print("Ítems de grass: " + str(grass_items))

    # Test obtener ítems con herencia
    grass_items_with_inherited = hierarchy.get_all_item_ids_for_tileset("grass", True)
    print("Ítems de grass (con herencia): " + str(grass_items_with_inherited))

    # Test obtener ítems por categoría
    grass_items_by_cat = hierarchy.get_all_item_ids_for_category("ground", "grounds")
    print("Ítems de categoría ground en grounds: " + str(grass_items_by_cat))

    print("\nTilesetHierarchy funcionando correctamente")