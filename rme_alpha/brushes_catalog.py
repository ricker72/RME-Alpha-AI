# rme_alpha/brushes_catalog.py
# Catálogo inverso ID→Brush para RME-DSL-1.0
#
# Cruza item_id con la tabla brushes de materials.db (schema v6)
# para resolver el nombre del brush y su tipo (Ground, Wall, Doodad,
# Carpet, Table). Ítems sin brush asignado se marcan como UNVERIFIED/RAW.

from __future__ import annotations

import sqlite3
import os
from typing import Optional, Tuple, Dict, List, Set


DEFAULT_DB_PATHS = [
    'resources/materials/materials.db',
    'resources/data-15.33/materials.db',
    'resources/data-15.30/materials.db',
]


# Tablas que contienen item_id (para detectar ítems RAW)
ITEM_ASSIGNMENT_TABLES = [
    'brush_items',
    'doodad_single_items',
    'wall_part_items',
    'carpet_node_items',
    'table_node_items',
]

UNVERIFIED = 'UNVERIFIED'


class BrushesCatalog:
    """Catálogo inverso ID→Brush basado en materials.db (schema v6)."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = self._resolve_db_path(db_path)
        self._item_to_brush: Dict[int, Tuple[str, str]] = {}
        self._brush_to_items: Dict[str, List[int]] = {}
        self._brush_types: Dict[str, str] = {}
        self._raw_item_ids: Set[int] = set()
        self._all_known_item_ids: Set[int] = set()
        self._loaded = False

    def _resolve_db_path(self, db_path: Optional[str]) -> str:
        if db_path and os.path.exists(db_path):
            return db_path
        for candidate in DEFAULT_DB_PATHS:
            if os.path.exists(candidate):
                return candidate
        raise FileNotFoundError(
            'No se encontró materials.db en ninguna ubicación esperada: ' + str(DEFAULT_DB_PATHS)
        )

    def load(self) -> None:
        """Carga el índice inverso item_id → (brush_name, brush_type)."""
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # Cargar brushes: id -> (name, type)
        cur.execute("SELECT id, name, type FROM brushes")
        brush_info: Dict[int, Tuple[str, str]] = {}
        for row in cur.fetchall():
            brush_id, name, btype = row
            if brush_id is not None:
                brush_info[brush_id] = (name, btype)
                self._brush_types[name] = btype

        # Cargar brush_items: brush_id -> item_id
        cur.execute("SELECT brush_id, item_id FROM brush_items")
        for row in cur.fetchall():
            brush_id, item_id = row
            if brush_id is None or item_id is None:
                continue
            if brush_id not in brush_info:
                continue
            brush_name, brush_type = brush_info[brush_id]
            self._item_to_brush[item_id] = (brush_name, brush_type)
            self._brush_to_items.setdefault(brush_name, []).append(item_id)

        # Recopilar todos los item_ids conocidos de todas las tablas de asignación
        for table in ITEM_ASSIGNMENT_TABLES:
            try:
                cur.execute("SELECT item_id FROM " + table)
                for row in cur.fetchall():
                    if row[0] is not None:
                        self._all_known_item_ids.add(row[0])
            except sqlite3.OperationalError:
                # Tabla puede no existir en todos los schemas
                continue

        # Ítems RAW = conocidos pero sin brush asignado
        self._raw_item_ids = self._all_known_item_ids - set(self._item_to_brush.keys())

        conn.close()
        self._loaded = True

    def lookup(self, item_id: int) -> Tuple[str, str]:
        """Busca un item_id y devuelve (brush_name, brush_type).

        Si el ítem no tiene brush asignado, devuelve (UNVERIFIED, 'RAW')
        para que el llamador lo agrupe por tileset o item_name.
        """
        if not self._loaded:
            self.load()
        if item_id in self._item_to_brush:
            return self._item_to_brush[item_id]
        return (UNVERIFIED, 'RAW')

    def is_brush_assigned(self, item_id: int) -> bool:
        """Devuelve True si el ítem tiene un brush asignado en el catálogo."""
        if not self._loaded:
            self.load()
        return item_id in self._item_to_brush

    def get_raw_item_ids(self) -> Set[int]:
        """Devuelve el conjunto de ítems sin brush asignado (RAW)."""
        if not self._loaded:
            self.load()
        return set(self._raw_item_ids)

    def get_items_for_brush(self, brush_name: str) -> List[int]:
        """Devuelve los item_ids asociados a un brush dado."""
        if not self._loaded:
            self.load()
        return list(self._brush_to_items.get(brush_name, []))

    def get_brush_type(self, brush_name: str) -> Optional[str]:
        """Devuelve el tipo de un brush (Ground, Wall, Doodad, etc.) o None."""
        if not self._loaded:
            self.load()
        return self._brush_types.get(brush_name)

    def get_all_brushes(self) -> Dict[str, str]:
        """Devuelve {brush_name: brush_type} para todos los brushes conocidos."""
        if not self._loaded:
            self.load()
        return dict(self._brush_types)


def build_catalog(db_path: Optional[str] = None) -> BrushesCatalog:
    """Factory: crea y carga un BrushesCatalog."""
    cat = BrushesCatalog(db_path)
    cat.load()
    return cat


if __name__ == '__main__':
    cat = build_catalog()
    print(f"Brushes cargados: {len(cat.get_all_brushes())}")
    print(f"I ítems con brush: {len(cat._item_to_brush)}")
    print(f"I ítems RAW (sin brush): {len(cat.get_raw_item_ids())}")
    # Ejemplo de lookup
    for test_id in [1, 2, 100, 16316]:
        name, btype = cat.lookup(test_id)
        print(f"  item_id={test_id} -> brush={name}, type={btype}")
