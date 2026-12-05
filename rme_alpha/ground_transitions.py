# rme_alpha/ground_transitions.py
# Transiciones de suelo para RME-DSL-1.0
#
# Define transiciones entre tipos de suelo (ground_a -> ground_b) por borde
# (norte, sur, este, oeste). Usa reference_ground_transitions del
# RME_PLANNER_KNOWLEDGE.sqlite3 para definir bordes naturales al estilo
# CipSoft (hierba->barro, agua->arena, etc.).

from __future__ import annotations

import json
import os
import sqlite3
import sys
from typing import Optional, Dict, Any, List, Tuple


DEFAULT_DB_PATHS = [
    'resources/materials/materials.db',
    'resources/data-15.33/materials.db',
    'resources/data-15.30/materials.db',
    'dist_current/RME_Alpha_AI/_internal/exports/planner_knowledge/RME_PLANNER_KNOWLEDGE.sqlite3',
]

VALID_EDGES = {'north', 'south', 'east', 'west', 'all'}


class GroundTransition:
    """Una transición de suelo entre dos brushes por un borde específico."""

    def __init__(self, from_brush: str, to_brush: str, edge: str,
                 transition_brush: str, weight: float = 1.0):
        self.from_brush = from_brush
        self.to_brush = to_brush
        self.edge = edge  # north, south, east, west, all
        self.transition_brush = transition_brush
        self.weight = weight

    def matches(self, from_brush: str, to_brush: str, edge: str) -> bool:
        """Devuelve True si esta transición se aplica a los parámetros dados."""
        if self.from_brush != from_brush or self.to_brush != to_brush:
            return False
        # Si la consulta es 'all', coincide con cualquier edge específico o 'all'
        # Si la consulta es un edge específico, coincide con ese edge o 'all'
        if edge == 'all':
            return True  # Cualquier transición coincide al consultar por 'all'
        if self.edge == 'all' or self.edge == edge:
            return True
        return False

    def to_dict(self) -> Dict[str, Any]:
        return {
            'from_brush': self.from_brush,
            'to_brush': self.to_brush,
            'edge': self.edge,
            'transition_brush': self.transition_brush,
            'weight': self.weight,
        }


class GroundTransitionManager:
    """Gestiona transiciones de suelo cargadas de la base de datos."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = self._resolve_db_path(db_path)
        self._transitions: List[GroundTransition] = []
        self._loaded = False

    def _resolve_db_path(self, db_path: Optional[str]) -> str:
        if db_path and os.path.exists(db_path):
            return db_path
        for candidate in DEFAULT_DB_PATHS:
            if os.path.exists(candidate):
                return candidate
        raise FileNotFoundError(
            'No se encontró materials.db: ' + str(DEFAULT_DB_PATHS)
        )

    def load(self) -> None:
        """Carga transiciones de la tabla reference_ground_transitions."""
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()

        # Verificar que la tabla existe
        cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name='reference_ground_transitions'"
        )
        if not cur.fetchone():
            # Tabla no existe en este DB; usar transiciones por defecto
            self._load_default_transitions()
            conn.close()
            self._loaded = True
            return

        cur.execute(
            "SELECT ground_a, ground_b, edge_count FROM reference_ground_transitions"
        )
        for row in cur.fetchall():
            ground_a, ground_b, edge_count = row
            if ground_a is None or ground_b is None:
                continue
            # Crear transición bidireccional con peso basado en edge_count
            weight = min(edge_count / 100.0, 1.0) if edge_count else 0.5
            for edge in ('north', 'south', 'east', 'west'):
                self._transitions.append(GroundTransition(
                    from_brush=str(ground_a),
                    to_brush=str(ground_b),
                    edge=edge,
                    transition_brush=str(ground_b),  # El brush de destino es la transición
                    weight=weight,
                ))
                self._transitions.append(GroundTransition(
                    from_brush=str(ground_b),
                    to_brush=str(ground_a),
                    edge=edge,
                    transition_brush=str(ground_a),
                    weight=weight,
                ))

        conn.close()
        self._loaded = True

    def _load_default_transitions(self) -> None:
        """Carga transiciones por defecto cuando no hay tabla en el DB."""
        defaults = [
            ('venore_swamp', 'grass', 'north', 'swamp_edge'),
            ('venore_swamp', 'grass', 'south', 'swamp_edge'),
            ('venore_swamp', 'grass', 'east', 'swamp_edge'),
            ('venore_swamp', 'grass', 'west', 'swamp_edge'),
            ('grass', 'sea', 'north', 'shore'),
            ('grass', 'sea', 'south', 'shore'),
            ('grass', 'sea', 'east', 'shore'),
            ('grass', 'sea', 'west', 'shore'),
            ('swamp', 'dark_swamp', 'all', 'swamp_border'),
            ('dark_swamp', 'venore_swamp', 'all', 'swamp_transition'),
            ('sand', 'dirt', 'all', 'desert_edge'),
            ('stone_floor', 'dirt', 'all', 'dungeon_edge'),
        ]
        for from_b, to_b, edge, trans_b in defaults:
            self._transitions.append(GroundTransition(
                from_brush=from_b,
                to_brush=to_b,
                edge=edge,
                transition_brush=trans_b,
                weight=0.8,
            ))

    def get_transitions(self, from_brush: str, to_brush: str,
                        edge: str = 'all') -> List[GroundTransition]:
        """Devuelve todas las transiciones que coinciden."""
        if not self._loaded:
            self.load()
        return [t for t in self._transitions
                if t.matches(from_brush, to_brush, edge)]

    def get_transition_brush(self, from_brush: str, to_brush: str,
                             edge: str = 'all') -> Optional[str]:
        """Devuelve el brush de transición más adecuado o None."""
        transitions = self.get_transitions(from_brush, to_brush, edge)
        if not transitions:
            return None
        # Devolver el de mayor peso
        best = max(transitions, key=lambda t: t.weight)
        return best.transition_brush

    def all_transitions(self) -> List[GroundTransition]:
        if not self._loaded:
            self.load()
        return list(self._transitions)


# ---------------------------------------------------------------------------
# Aplicación de transiciones a layers DSL
# ---------------------------------------------------------------------------

def apply_transitions_to_layers(layers: Dict[str, Any],
                                manager: GroundTransitionManager,
                                ground_primary: str,
                                ground_secondary: Optional[List[str]] = None,
                                chunk_width: int = 16,
                                chunk_height: int = 16) -> Dict[str, Any]:
    """Aplica transiciones de suelo a las layers de DSL.

    Añade elementos a borders_and_paths para representar transiciones
    entre el suelo primario y secundarios por los bordes del chunk.
    """
    if ground_secondary is None:
        ground_secondary = []

    borders = layers.get('borders_and_paths', [])

    # Para cada suelo secundario, añadir transición en un borde
    for i, secondary in enumerate(ground_secondary):
        transition_brush = manager.get_transition_brush(
            ground_primary, secondary, 'all'
        )
        if transition_brush:
            # Rotar bordes para distribuir transiciones
            edge = ['north', 'east', 'south', 'west'][i % 4]
            borders.append({
                'brush': transition_brush,
                'pattern': 'border_transition',
                'edge': edge,
                'from_brush': ground_primary,
                'to_brush': secondary,
            })

    layers['borders_and_paths'] = borders
    return layers


def build_ground_layer(primary_brush: str,
                       secondary_brushes: Optional[List[Dict[str, Any]]] = None,
                       transitions: Optional[List[Dict[str, Any]]] = None,
                       manager: Optional[GroundTransitionManager] = None) -> Dict[str, Any]:
    """Construye el objeto layers.ground completo con transiciones.

    Args:
        primary_brush: Brush principal del suelo
        secondary_brushes: Lista de {brush, coverage, x, y, width, height}
        transitions: Lista de {from_brush, to_brush, edge, transition_brush}
        manager: GroundTransitionManager para resolver transiciones automáticamente
    """
    ground: Dict[str, Any] = {
        'primary_brush': primary_brush,
        'secondary_brushes': secondary_brushes or [],
    }

    if transitions:
        ground['transitions'] = transitions

    if manager and secondary_brushes:
        # Aplicar transiciones automáticas desde el manager
        for sb in secondary_brushes:
            sb_brush = sb.get('brush')
            if sb_brush:
                tb = manager.get_transition_brush(primary_brush, sb_brush, 'all')
                if tb:
                    ground.setdefault('transitions', []).append({
                        'from_brush': primary_brush,
                        'to_brush': sb_brush,
                        'edge': 'all',
                        'transition_brush': tb,
                    })

    return ground


if __name__ == '__main__':
    manager = GroundTransitionManager()
    manager.load()
    print(f"Transiciones cargadas: {len(manager.all_transitions())}")

    # Test: transición entre venore_swamp y grass
    tb = manager.get_transition_brush('venore_swamp', 'grass', 'all')
    print(f"Transición venore_swamp -> grass: {tb}")

    tb2 = manager.get_transition_brush('grass', 'sea', 'all')
    print(f"Transición grass -> sea: {tb2}")

    # Test: build_ground_layer
    ground = build_ground_layer(
        'venore_swamp',
        secondary_brushes=[{'brush': 'grass', 'coverage': 0.25}],
        manager=manager,
    )
    print(f"Ground layer: primary={ground['primary_brush']}")
    print(f"Transitions: {ground.get('transitions', [])}")

    # Test: apply_transitions_to_layers
    layers = {
        'ground': {'primary_brush': 'swamp', 'secondary_brushes': []},
        'borders_and_paths': [],
    }
    layers = apply_transitions_to_layers(
        layers, manager, 'swamp', ['grass', 'sea'], 16, 16
    )
    print(f"Borders after transitions: {len(layers['borders_and_paths'])}")
    for b in layers['borders_and_paths']:
        print(f"  - {b['brush']} edge={b['edge']} pattern={b['pattern']}")
