# rme_alpha/preview_layer.py
# Capa de preview (no mutar mapa) para RME-DSL-1.0
#
# Permite renderizar un documento DSL en una capa temporal sin afectar
# el mapa principal. Solo se aplica al mapa real cuando el usuario confirma
# mediante commit(). Integra validación de reachability antes de aplicar.

from __future__ import annotations

import copy
import uuid
from typing import Optional, Dict, Any, List

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rme_alpha.reachability import ReachabilityValidator, validate_dsl_reachability


class PreviewLayer:
    """Capa temporal para previsualizar cambios DSL antes de aplicarlos."""

    def __init__(self, width: int = 16, height: int = 16,
                 base_layers: Optional[Dict[str, Any]] = None):
        self.preview_id = str(uuid.uuid4())[:8]
        self.width = width
        self.height = height
        self._base_layers = copy.deepcopy(base_layers) if base_layers else {}
        self._pending_layers: Optional[Dict[str, Any]] = None
        self._applied = False
        self._validation_result: Optional[Dict[str, Any]] = None
        self._history: List[Dict[str, Any]] = []

    def apply_dsl(self, dsl_layers: Dict[str, Any],
                  validate_reachability: bool = True) -> Dict[str, Any]:
        """Aplica un DSL a la capa de preview sin mutar el mapa real.

        Args:
            dsl_layers: Las layers del DSL (ground, borders_and_paths, etc.)
            validate_reachability: Si se debe validar reachability antes de aceptar

        Returns:
            Dict con:
              - preview_id: id de esta preview
              - valid: bool, si el DSL es válido
              - validation: resultado de validación de reachability (si se pidió)
              - layers: copia de las layers que se aplicarían
        """
        self._pending_layers = copy.deepcopy(dsl_layers)

        validation = None
        if validate_reachability and ReachabilityValidator is not None:
            validator = ReachabilityValidator()
            validation = validator.validate_dsl_layers(
                dsl_layers, self.width, self.height, 0, 0
            )
            self._validation_result = validation

        # Registrar en historial
        self._history.append({
            'action': 'apply_dsl',
            'preview_id': self.preview_id,
            'reachable': validation.get('reachable') if validation else None,
            'unreachable_count': len(validation.get('unreachable_cells', [])) if validation else 0,
        })

        return {
            'preview_id': self.preview_id,
            'valid': validation is None or validation.get('reachable', False),
            'validation': validation,
            'layers': self._pending_layers,
        }

    def clear(self) -> None:
        """Limpia la capa de preview."""
        self._pending_layers = None
        self._validation_result = None
        self._applied = False

    def get_render_data(self) -> Optional[Dict[str, Any]]:
        """Devuelve los datos de preview listos para renderizar.

        Devuelve None si no hay layers pendientes.
        """
        if self._pending_layers is None:
            return None
        return {
            'preview_id': self.preview_id,
            'width': self.width,
            'height': self.height,
            'layers': copy.deepcopy(self._pending_layers),
            'validation': self._validation_result,
            'applied': self._applied,
        }

    def commit(self, target_map: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Aplica las layers de preview al mapa destino.

        Args:
            target_map: Diccionario del mapa donde aplicar. Si es None,
                solo marca como aplicado sin modificar nada externo.

        Returns:
            Dict con resultado de la operación.
        """
        if self._pending_layers is None:
            return {
                'success': False,
                'error': 'No hay layers pendientes para aplicar',
                'preview_id': self.preview_id,
            }

        # Verificar reachability antes de commit
        if self._validation_result is not None and not self._validation_result.get('reachable', True):
            return {
                'success': False,
                'error': 'No se puede commit: hay zonas inaccesibles en el preview',
                'preview_id': self.preview_id,
                'validation': self._validation_result,
            }

        if target_map is not None:
            # Fusionar layers en el mapa destino
            target_layers = target_map.setdefault('layers', {})
            for key, value in self._pending_layers.items():
                if key in target_layers:
                    # Fusionar: para listas, extender; para dicts, actualizar
                    if isinstance(value, list) and isinstance(target_layers[key], list):
                        target_layers[key].extend(value)
                    elif isinstance(value, dict) and isinstance(target_layers[key], dict):
                        target_layers[key].update(value)
                    else:
                        target_layers[key] = value
                else:
                    target_layers[key] = copy.deepcopy(value)

        self._applied = True
        self._history.append({
            'action': 'commit',
            'preview_id': self.preview_id,
            'success': True,
        })

        return {
            'success': True,
            'preview_id': self.preview_id,
            'layers_applied': list(self._pending_layers.keys()),
        }

    def discard(self) -> None:
        """Descarta la preview sin aplicar nada."""
        self._history.append({
            'action': 'discard',
            'preview_id': self.preview_id,
        })
        self.clear()

    def is_applied(self) -> bool:
        """Devuelve True si la preview ya fue aplicada (commit)."""
        return self._applied

    def get_history(self) -> List[Dict[str, Any]]:
        """Devuelve el historial de acciones de esta preview."""
        return list(self._history)


# ---------------------------------------------------------------------------
# Funciones de conveniencia
# ---------------------------------------------------------------------------

def create_preview(width: int = 16, height: int = 16,
                   base_layers: Optional[Dict[str, Any]] = None) -> PreviewLayer:
    """Factory: crea una PreviewLayer."""
    return PreviewLayer(width, height, base_layers)


def preview_and_validate(dsl_layers: Dict[str, Any],
                         width: int = 16,
                         height: int = 16,
                         base_layers: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Crea una preview, aplica DSL y valida reachability en un solo paso."""
    preview = create_preview(width, height, base_layers)
    result = preview.apply_dsl(dsl_layers, validate_reachability=True)
    return {
        'preview': preview,
        'result': result,
        'render_data': preview.get_render_data(),
    }


if __name__ == '__main__':
    # Test 1: Crear preview y aplicar DSL válido
    preview = create_preview(16, 16)
    dsl_layers = {
        'ground': {
            'primary_brush': 'grass',
            'secondary_brushes': [
                {'brush': 'dirt_trail', 'coverage': 0.1, 'x': 0, 'y': 0, 'width': 16, 'height': 1}
            ],
        },
        'borders_and_paths': [],
        'structures': [],
        'nature_and_doodads': [],
        'spawns': {
            'profile': 'balanced',
            'level_range': [1, 10],
            'creatures': ['Rat'],
        },
    }

    result = preview.apply_dsl(dsl_layers, validate_reachability=True)
    print(f"Test 1 - Preview válido: {result['valid']}")
    print(f"  preview_id: {result['preview_id']}")
    print(f"  reachable: {result['validation']['reachable'] if result['validation'] else 'N/A'}")

    # Test 2: Render data
    render = preview.get_render_data()
    print(f"Test 2 - Render data:")
    print(f"  preview_id: {render['preview_id']}")
    print(f"  dimensions: {render['width']}x{render['height']}")
    print(f"  applied: {render['applied']}")

    # Test 3: Commit
    target_map = {'layers': {}}
    commit_result = preview.commit(target_map)
    print(f"Test 3 - Commit: success={commit_result['success']}")
    print(f"  applied: {preview.is_applied()}")
    print(f"  target layers keys: {list(target_map['layers'].keys())}")

    # Test 4: Preview con zona inaccesible (debería fallar al commit)
    preview2 = create_preview(10, 10)
    bad_layers = {
        'ground': {
            'primary_brush': 'grass',
            'secondary_brushes': [],
        },
        'borders_and_paths': [
            {'brush': 'stone_wall', 'pattern': 'border_transition', 'edge': 'all',
             'from_brush': 'grass', 'to_brush': 'void'},
        ],
    }
    result2 = preview2.apply_dsl(bad_layers, validate_reachability=True)
    print(f"Test 4 - Preview con pared en borde:")
    print(f"  valid: {result2['valid']}")
    print(f"  unreachable: {len(result2['validation']['unreachable_cells']) if result2['validation'] else 'N/A'}")

    commit_result2 = preview2.commit()
    print(f"  commit success: {commit_result2['success']}")
    print(f"  commit error: {commit_result2.get('error', 'N/A')}")

    # Test 5: Discard
    preview3 = create_preview(8, 8)
    preview3.apply_dsl({'ground': {'primary_brush': 'dirt'}})
    print(f"Test 5 - Antes de discard: applied={preview3.is_applied()}")
    preview3.discard()
    print(f"  Después de discard: applied={preview3.is_applied()}, render_data={preview3.get_render_data()}")

    # Test 6: Historial
    print(f"Test 6 - Historial de preview1:")
    for h in preview.get_history():
        print(f"  - {h['action']}: {h.get('success', 'N/A')}")
