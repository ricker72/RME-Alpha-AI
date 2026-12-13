# rme_alpha/dsl_executor.py
# Ejecutor DSL -> MCP para RME-DSL-1.0
#
# Recibe un documento DSL validado, verifica que todos los brushes existan
# en materials.db y llama a operaciones atomicas de mcp_operations.py o
# Subcore Lua. Incluye soporte para undo.

from __future__ import annotations

import json
import os
import sys
import uuid
from typing import Optional, Dict, Any, List, Tuple, Callable

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rme_alpha.brushes_catalog import BrushesCatalog, UNVERIFIED
from rme_alpha.dsl_validator import DSLValidator



class MCPClient:
    """Interfaz para operaciones MCP (puede ser mcp_operations o Subcore Lua)."""

    def __init__(self, operations: Optional[Dict[str, Callable]] = None):
        self.operations = operations or {}
        self.history: List[Dict[str, Any]] = []

    def register(self, name: str, fn: Callable) -> None:
        """Registra una operacion atomica."""
        self.operations[name] = fn

    def call(self, operation_name: str, *args, **kwargs) -> Any:
        """Ejecuta una operacion registrada y registra en el historial."""
        if operation_name not in self.operations:
            raise ValueError('Operacion MCP no registrada: ' + operation_name)
        fn = self.operations[operation_name]
        result = fn(*args, **kwargs)
        self.history.append({
            'op': operation_name,
            'args': args,
            'kwargs': kwargs,
            'result': result,
        })
        return result

    def undo(self, steps: int = 1) -> None:
        """Deshace las últimas `steps` operaciones (si las operaciones lo soportan)."""
        for _ in range(min(steps, len(self.history))):
            entry = self.history.pop()
            op_name = entry['op']
            undo_op = op_name + '_undo'
            if undo_op in self.operations:
                self.operations[undo_op](*entry['args'], **entry['kwargs'])



class DSLExecutor:
    """Ejecuta un documento RME-DSL-1.0 traduciendolo a operaciones MCP/Lua."""

    def __init__(self, catalog: Optional[BrushesCatalog] = None,
                 mcp_client: Optional[MCPClient] = None):
        self.catalog = catalog or BrushesCatalog()
        if not self.catalog._loaded:
            self.catalog.load()
        self.mcp = mcp_client or MCPClient()
        self.validator = DSLValidator(self.catalog)

    def execute(self, dsl_obj: Dict[str, Any]) -> Dict[str, Any]:
        """Ejecuta un documento DSL completo."""
        ok, errors = self.validator.validate(dsl_obj)
        if not ok:
            return {
                'success': False,
                'errors': errors,
                'executed_layers': [],
            }

        report = {
            'success': True,
            'errors': [],
            'executed_layers': [],
            'operations': [],
        }

        meta = dsl_obj.get('meta', {})
        layers = dsl_obj.get('layers', {})

        if 'ground' in layers:
            res = self._execute_ground(layers['ground'])
            report['executed_layers'].append('ground')
            report['operations'].extend(res.get('operations', []))
            report['errors'].extend(res.get('errors', []))

        if 'borders_and_paths' in layers:
            res = self._execute_borders_and_paths(layers['borders_and_paths'])
            report['executed_layers'].append('borders_and_paths')
            report['operations'].extend(res.get('operations', []))
            report['errors'].extend(res.get('errors', []))

        if 'structures' in layers:
            res = self._execute_structures(layers['structures'])
            report['executed_layers'].append('structures')
            report['operations'].extend(res.get('operations', []))
            report['errors'].extend(res.get('errors', []))

        if 'nature_and_doodads' in layers:
            res = self._execute_nature_and_doodads(layers['nature_and_doodads'])
            report['executed_layers'].append('nature_and_doodads')
            report['operations'].extend(res.get('operations', []))
            report['errors'].extend(res.get('errors', []))

        if 'raw_accents' in layers:
            res = self._execute_raw_accents(layers['raw_accents'])
            report['executed_layers'].append('raw_accents')
            report['operations'].extend(res.get('operations', []))
            report['errors'].extend(res.get('errors', []))

        if 'spawns' in layers:
            res = self._execute_spawns(layers['spawns'], meta)
            report['executed_layers'].append('spawns')
            report['operations'].extend(res.get('operations', []))
            report['errors'].extend(res.get('errors', []))

        report['success'] = len(report['errors']) == 0
        return report

    def _execute_ground(self, ground: Dict[str, Any]) -> Dict[str, Any]:
        ops = []
        errors = []

        primary = ground.get('primary_brush')
        if primary:
            ops.append({'op': 'paint_ground', 'brush': primary, 'coverage': 1.0})
            try:
                self.mcp.call('paint_ground', brush=primary, coverage=1.0)
            except ValueError:
                errors.append('Operacion paint_ground no disponible para ' + primary)

        for sb in ground.get('secondary_brushes', []):
            brush = sb.get('brush')
            coverage = sb.get('coverage', 0.0)
            if brush:
                ops.append({'op': 'paint_ground', 'brush': brush, 'coverage': coverage})
                try:
                    self.mcp.call('paint_ground', brush=brush, coverage=coverage)
                except ValueError:
                    errors.append('Operacion paint_ground no disponible para ' + brush)

        return {'operations': ops, 'errors': errors}

    def _execute_borders_and_paths(self, borders: List[Dict[str, Any]]) -> Dict[str, Any]:
        ops = []
        errors = []

        for bp in borders:
            brush = bp.get('brush')
            pattern = bp.get('pattern', 'straight')
            if brush:
                ops.append({'op': 'paint_border', 'brush': brush, 'pattern': pattern})
                try:
                    self.mcp.call('paint_border', brush=brush, pattern=pattern)
                except ValueError:
                    errors.append('Operacion paint_border no disponible para ' + brush)

        return {'operations': ops, 'errors': errors}

    def _execute_structures(self, structures: List[Dict[str, Any]]) -> Dict[str, Any]:
        ops = []
        errors = []

        for st in structures:
            stype = st.get('type')
            if stype == 'house':
                house = st.get('house', {})
                name = house.get('name', 'unnamed')
                rent = house.get('rent')
                wall_brush = st.get('wall_brush')
                floor_brush = st.get('floor_brush')

                ops.append({'op': 'create_house', 'name': name, 'rent': rent,
                           'wall_brush': wall_brush, 'floor_brush': floor_brush})
                try:
                    self.mcp.call('create_house', name=name, rent=rent,
                                  wall_brush=wall_brush, floor_brush=floor_brush)
                except ValueError:
                    errors.append('Operacion create_house no disponible para ' + name)

        return {'operations': ops, 'errors': errors}

    def _execute_nature_and_doodads(self, nature: List[Dict[str, Any]]) -> Dict[str, Any]:
        ops = []
        errors = []

        for nd in nature:
            brush = nd.get('brush')
            density = nd.get('density', 0.1)
            if brush:
                ops.append({'op': 'scatter_doodad', 'brush': brush, 'density': density})
                try:
                    self.mcp.call('scatter_doodad', brush=brush, density=density)
                except ValueError:
                    errors.append('Operacion scatter_doodad no disponible para ' + brush)

        return {'operations': ops, 'errors': errors}

    def _execute_raw_accents(self, raw_accents: List[Dict[str, Any]]) -> Dict[str, Any]:
        ops = []
        errors = []

        for ra in raw_accents:
            tileset = ra.get('tileset')
            item_name = ra.get('item_name')
            count = ra.get('count', 1)
            ops.append({'op': 'place_raw_item', 'tileset': tileset,
                       'item_name': item_name, 'count': count})
            try:
                self.mcp.call('place_raw_item', tileset=tileset, item_name=item_name, count=count)
            except ValueError:
                errors.append('Operacion place_raw_item no disponible para ' + item_name)

        return {'operations': ops, 'errors': errors}

    def _execute_spawns(self, spawns: Dict[str, Any],
                        meta: Dict[str, Any]) -> Dict[str, Any]:
        ops = []
        errors = []

        profile = spawns.get('profile', 'balanced')
        level_range = spawns.get('level_range', [1, 10])
        creatures = spawns.get('creatures', [])

        ops.append({'op': 'configure_spawns', 'profile': profile,
                   'level_range': level_range, 'creatures': creatures,
                   'biome': meta.get('biome')})
        try:
            self.mcp.call('configure_spawns', profile=profile,
                          level_range=level_range, creatures=creatures,
                          biome=meta.get('biome'))
        except ValueError:
            errors.append('Operacion configure_spawns no disponible')

        return {'operations': ops, 'errors': errors}

    def undo(self, steps: int = 1) -> None:
        self.mcp.undo(steps)


def execute_dsl(dsl_obj: Dict[str, Any],
                catalog: Optional[BrushesCatalog] = None,
                mcp_client: Optional[MCPClient] = None) -> Dict[str, Any]:
    """Funcion de conveniencia: ejecuta un documento DSL."""
    executor = DSLExecutor(catalog, mcp_client)
    return executor.execute(dsl_obj)


if __name__ == '__main__':
    calls = []

    def fake_paint_ground(brush, coverage):
        calls.append('paint_ground(' + brush + ', ' + str(coverage) + ')')
        return {'painted': True}

    def fake_paint_border(brush, pattern):
        calls.append('paint_border(' + brush + ', ' + pattern + ')')
        return {'bordered': True}

    def fake_create_house(name, rent, wall_brush, floor_brush):
        calls.append('create_house(' + name + ', ' + str(rent) + ', ' + wall_brush + ', ' + floor_brush + ')')
        return {'house': name}

    def fake_scatter_doodad(brush, density):
        calls.append('scatter_doodad(' + brush + ', ' + str(density) + ')')
        return {'scattered': True}

    def fake_place_raw_item(tileset, item_name, count):
        calls.append('place_raw_item(' + tileset + ', ' + item_name + ', ' + str(count) + ')')
        return {'placed': count}

    def fake_configure_spawns(profile, level_range, creatures, biome):
        calls.append('configure_spawns(' + profile + ', ' + str(level_range) + ', ' + str(creatures) + ', ' + str(biome) + ')')
        return {'spawns': profile}

    mcp = MCPClient()
    mcp.register('paint_ground', fake_paint_ground)
    mcp.register('paint_border', fake_paint_border)
    mcp.register('create_house', fake_create_house)
    mcp.register('scatter_doodad', fake_scatter_doodad)
    mcp.register('place_raw_item', fake_place_raw_item)
    mcp.register('configure_spawns', fake_configure_spawns)

    dsl = {
        'dsl': 'RME-DSL-1.0',
        'meta': {'biome': 'swamp_dark', 'style_profile': 'classic_tibia', 'chunk_size': [16, 16]},
        'layers': {
            'ground': {
                'primary_brush': 'void',
                'secondary_brushes': [{'brush': 'sea', 'coverage': 0.25}],
            },
            'structures': [{
                'type': 'house',
                'house': {'name': 'Swamp Hut', 'rent': 1200},
                'wall_brush': 'void',
                'floor_brush': 'void',
            }],
            'spawns': {'profile': 'balanced', 'level_range': [1, 10], 'creatures': ['Swamp Troll']},
        },
    }

    report = execute_dsl(dsl, mcp_client=mcp)
    print('Success:', report['success'])
    print('Errors:', report['errors'])
    print('Layers:', report['executed_layers'])
    print('Calls:', calls)
