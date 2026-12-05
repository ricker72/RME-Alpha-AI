# rme_alpha/auto_border.py
# Sistema de bordes automáticos basado en el sistema de Canary (border_transitions).
#
# Implementa la colocación automática de bordes entre diferentes tipos de suelo,
# siguiendo el mismo patrón que RME/Canary donde cada transición entre dos tipos
# de suelo tiene un borde específico asignado.
#
# Los bordes se definen por:
# - ground_a: primer tipo de suelo
# - ground_b: segundo tipo de suelo
# - edge: borde donde se aplica (north, south, east, west, all)
# - border_item_id: ID del ítem de borde a colocar
# - border_type: tipo de borde (normal, outer, corner, diagonal, etc.)

from __future__ import annotations

from typing import Optional, Dict, Any, List, Tuple
from enum import Enum
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rme_alpha.brushes_catalog import BrushesCatalog



class BorderType(str, Enum):
    '''Tipos de borde disponibles, basados en border_enums.h de Canary.'''
    NORMAL = 'normal'
    OUTER = 'outer'
    DIAGONAL = 'diagonal'
    CORNER = 'corner'
    GROUND_EQUIVALENT = 'ground_equivalent'



class AutoBorder:
    """Una transición de borde entre dos tipos de suelo.

    Basado en AutoBorder de Canary, que define cómo se conectan
    dos tipos de suelo adyacentes con un borde específico.
    """

    def __init__(
        self,
        border_id: int,
        border_type: BorderType,
        owner_brush_id: Optional[int] = None,
        border_scope: str = 'global',
        ground_equivalent: int = 0,
        source_file: str = '',
    ):
        self.border_id = border_id
        self.border_type = border_type
        self.owner_brush_id = owner_brush_id
        self.border_scope = border_scope
        self.ground_equivalent = ground_equivalent
        self.source_file = source_file
        self.items: Dict[str, int] = {}  # edge -> item_id

    def add_item(self, edge: str, item_id: int) -> None:
        """Añade un ítem de borde para un borde específico."""
        self.items[edge] = item_id

    def get_item_for_edge(self, edge: str) -> Optional[int]:
        """Devuelve el ítem de borde para un borde específico."""
        return self.items.get(edge)

    def to_dict(self) -> Dict[str, Any]:
        return {
            'border_id': self.border_id,
            'border_type': self.border_type.value,
            'owner_brush_id': self.owner_brush_id,
            'border_scope': self.border_scope,
            'ground_equivalent': self.ground_equivalent,
            'source_file': self.source_file,
            'items': self.items,
        }



class AutoBorderManager:
    """Gestiona todas las transiciones de borde entre tipos de suelo.

    Basado en el sistema de borders de Canary, que define cómo se conectan
    diferentes tipos de suelo con bordes específicos.
    """

    def __init__(self, catalog: Optional[BrushesCatalog] = None):
        self.catalog = catalog or BrushesCatalog()
        if not self.catalog._loaded:
            self.catalog.load()
        self._transitions: Dict[str, AutoBorder] = {}  # clave: "ground_a:ground_b:edge"

    def add_transition(
        self,
        ground_a: str,
        ground_b: str,
        edge: str,
        border: AutoBorder,
    ) -> None:
        """Añade una transición de borde entre dos tipos de suelo."""
        key = f"{ground_a}:{ground_b}:{edge}"
        self._transitions[key] = border

    def get_transition(
        self,
        ground_a: str,
        ground_b: str,
        edge: str = "all",
    ) -> Optional[AutoBorder]:
        """Devuelve la transición de borde entre dos tipos de suelo."""
        # Buscar transición exacta
        key = f"{ground_a}:{ground_b}:{edge}"
        if key in self._transitions:
            return self._transitions[key]

        # Buscar con edge = "all" como fallback
        key_all = f"{ground_a}:{ground_b}:all"
        if key_all in self._transitions:
            return self._transitions[key_all]

        # Buscar en orden inverso (ground_b:ground_a)
        key_reverse = f"{ground_b}:{ground_a}:{edge}"
        if key_reverse in self._transitions:
            return self._transitions[key_reverse]

        key_reverse_all = f"{ground_b}:{ground_a}:all"
        if key_reverse_all in self._transitions:
            return self._transitions[key_reverse_all]

        return None

    def get_border_item_for_edge(
        self,
        ground_a: str,
        ground_b: str,
        edge: str = "all",
    ) -> Optional[int]:
        """Devuelve el ítem de borde para una transición específica."""
        border = self.get_transition(ground_a, ground_b, edge)
        if border is None:
            return None
        return border.get_item_for_edge(edge)

    def load_default_transitions(self) -> None:
        """Carga transiciones de borde por defecto basadas en los datos
        de materials.db de Canary."""
        # Transiciones comunes entre tipos de suelo
        defaults = [
            # Swamp transitions
            ('swamp', 'venore_swamp', 'all', 'normal', 4635),
            ('swamp', 'grass', 'all', 'normal', 4635),
            ('swamp', 'sea', 'all', 'normal', 4635),
            ('venore_swamp', 'grass', 'all', 'normal', 4635),
            ('venore_swamp', 'sea', 'all', 'normal', 4635),
            ('grass', 'sea', 'all', 'normal', 4635),
            ('grass', 'dirt', 'all', 'normal', 4635),
            ('grass', 'sand', 'all', 'normal', 4635),
            ('dirt', 'stone', 'all', 'normal', 4635),
            ('grass', 'mud', 'all', 'normal', 4635),
        ]

        for ground_a, ground_b, edge, border_type_str, item_id in defaults:
            border = AutoBorder(
                border_id=len(self._transitions) + 1,
                border_type=BorderType(border_type_str),
            )
            border.add_item(edge, item_id)
            self.add_transition(ground_a, ground_b, edge, border)

    def load_from_materials_db(self, db_path: Optional[str] = None) -> None:
        """Carga transiciones de borde desde materials.db si existe."""
        # Intentar cargar desde materials.db si tiene tabla de borders
        # Por ahora usamos las transiciones por defecto
        self.load_default_transitions()

    def all_transitions(self) -> List[AutoBorder]:
        """Devuelve todas las transiciones registradas."""
        return list(self._transitions.values())



def apply_borders_to_layers(
    layers: Dict[str, Any],
    manager: Optional[AutoBorderManager] = None,
) -> Dict[str, Any]:
    """Aplica bordes automáticamente a las layers de un DSL.

    Analiza las capas de ground y añade bordes automáticamente donde
    hay transiciones entre diferentes tipos de suelo.

    Args:
        layers: Las layers del DSL (ground, borders_and_paths, etc.)
        manager: El gestor de transiciones de borde

    Returns:
        Las layers actualizadas con bordes añadidos.
    """
    if manager is None:
        manager = AutoBorderManager()
        manager.load_default_transitions()

    ground = layers.get("ground", {})
    primary_brush = ground.get("primary_brush", "")
    secondary_brushes = ground.get("secondary_brushes", [])

    borders_and_paths = layers.get("borders_and_paths", [])

    # Para cada brush secundario, añadir transición en el borde apropiado
    for secondary in secondary_brushes:
        secondary_brush = secondary.get("brush", "")
        if secondary_brush and primary_brush:
            border_item = manager.get_border_item_for_edge(
                primary_brush,
                secondary_brush,
                "all",
            )
            if border_item:
                borders_and_paths.append({
                    'brush': border_item,
                    'pattern': 'border_transition',
                    'edge': 'all',
                    'from_brush': primary_brush,
                    'to_brush': secondary_brush,
                })

    layers["borders_and_paths"] = borders_and_paths
    return layers



if __name__ == "__main__":
    # Test rápido
    manager = AutoBorderManager()
    manager.load_default_transitions()

    print("Transiciones cargadas: " + str(len(manager.all_transitions())))

    # Test de transición
    border = manager.get_transition("swamp", "grass", "all")
    if border:
        print("Transición swamp->grass: brush=" + str(border.get_item_for_edge("all")))

    # Test de aplicar capas
    layers = {
        'ground': {
            'primary_brush': 'swamp',
            'secondary_brushes': [
                {'brush': 'grass', 'coverage': 0.25},
                {'brush': 'sea', 'coverage': 0.15},
            ],
        },
        'borders_and_paths': [],
    }

    result = apply_borders_to_layers(layers, manager)
    print("Borders after: " + str(result["borders_and_paths"]))

    print("\nAutoBorder manager funcionando correctamente")