# rme_alpha/reachability.py
# Validador de reachability (conectividad caminable) para RME-DSL-1.0
#
# Usa BFS/flood fill para verificar que todo el suelo de un chunk
# es alcanzable desde un punto de inicio, detectando zonas muertas
# (dead zones) que un maper humano no dejaría.

from __future__ import annotations

from typing import Optional, Dict, Any, List, Set, Tuple
from collections import deque


# Tipos de suelo considerados caminables (transitables)
WALKABLE_BRUSHES = {
    'grass', 'dirt', 'cobblestone', 'wooden_floor', 'stone_floor',
    'marble', 'wooden_planks', 'void', 'sand', 'mud',
    'venore_swamp', 'dark_swamp', 'pine_needles',
}

# Brushes que bloquean el movimiento
NON_WALKABLE_BRUSHES = {
    'sea', 'water', 'lava', 'wall', 'stone_wall', 'marble_wall',
    'wooden_wall', 'dungeon_wall', 'tree', 'rock',
}


class ReachabilityValidator:
    """Valida que un grid de suelo sea totalmente caminable."""

    def __init__(self, walkable_brushes: Optional[Set[str]] = None,
                 non_walkable_brushes: Optional[Set[str]] = None):
        self.walkable = walkable_brushes or set(WALKABLE_BRUSHES)
        self.non_walkable = non_walkable_brushes or set(NON_WALKABLE_BRUSHES)

    def is_walkable(self, brush: str) -> bool:
        """Devuelve True si el brush es caminable."""
        if brush in self.non_walkable:
            return False
        if brush in self.walkable:
            return True
        # Por defecto, considerar desconocido como no caminable
        return False

    def validate_grid(self, grid: List[List[Optional[str]]],
                      start_x: int = 0, start_y: int = 0) -> Dict[str, Any]:
        """Valida que todas las celdas caminables sean alcanzables.

        Args:
            grid: Matriz de brushes (None = sin dato)
            start_x, start_y: Punto de inicio para el BFS

        Returns:
            Dict con:
              - reachable: bool, si todo es alcanzable
              - total_walkable: int, total de celdas caminables
              - reached_walkable: int, celdas caminables alcanzadas
              - unreachable_cells: lista de (x, y) inaccesibles
              - unreachable_zones: lista de zonas conectadas inaccesibles
              - start_reachable: bool, si el punto de inicio es caminable
        """
        if not grid or not grid[0]:
            return {
                'reachable': True,
                'total_walkable': 0,
                'reached_walkable': 0,
                'unreachable_cells': [],
                'unreachable_zones': [],
                'start_reachable': True,
            }

        height = len(grid)
        width = len(grid[0])

        # Verificar que el punto de inicio sea válido
        start_reachable = False
        if 0 <= start_x < width and 0 <= start_y < height:
            start_brush = grid[start_y][start_x]
            start_reachable = start_brush is not None and self.is_walkable(start_brush)

        if not start_reachable:
            # Encontrar cualquier celda caminable como inicio alternativo
            for y in range(height):
                for x in range(width):
                    brush = grid[y][x]
                    if brush is not None and self.is_walkable(brush):
                        start_x, start_y = x, y
                        start_reachable = True
                        break
                if start_reachable:
                    break

        # BFS desde el punto de inicio
        visited: Set[Tuple[int, int]] = set()
        queue = deque()

        if start_reachable:
            queue.append((start_x, start_y))
            visited.add((start_x, start_y))

        while queue:
            x, y = queue.popleft()

            for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                nx, ny = x + dx, y + dy
                if 0 <= nx < width and 0 <= ny < height:
                    if (nx, ny) not in visited:
                        brush = grid[ny][nx]
                        if brush is not None and self.is_walkable(brush):
                            visited.add((nx, ny))
                            queue.append((nx, ny))

        # Calcular celdas caminables no alcanzadas
        unreachable_cells: List[Tuple[int, int]] = []
        for y in range(height):
            for x in range(width):
                brush = grid[y][x]
                if brush is not None and self.is_walkable(brush):
                    if (x, y) not in visited:
                        unreachable_cells.append((x, y))

        # Encontrar zonas de inaccesibilidad conectadas
        unreachable_zones = self._find_unreachable_zones(grid, visited, width, height)

        total_walkable = len(visited) + len(unreachable_cells)
        reached_walkable = len(visited)

        return {
            'reachable': len(unreachable_cells) == 0,
            'total_walkable': total_walkable,
            'reached_walkable': reached_walkable,
            'unreachable_cells': unreachable_cells,
            'unreachable_zones': unreachable_zones,
            'start_reachable': start_reachable,
        }

    def _find_unreachable_zones(self, grid: List[List[Optional[str]]],
                                 visited: Set[Tuple[int, int]],
                                 width: int, height: int) -> List[Dict[str, Any]]:
        """Encuentra zonas conectadas de celdas inaccesibles."""
        zones = []
        zone_visited: Set[Tuple[int, int]] = set()

        for y in range(height):
            for x in range(width):
                if (x, y) in zone_visited:
                    continue
                brush = grid[y][x]
                if brush is None or not self.is_walkable(brush):
                    continue
                if (x, y) in visited:
                    zone_visited.add((x, y))
                    continue

                # BFS para encontrar esta zona inaccesible
                zone_cells: List[Tuple[int, int]] = []
                zone_queue = deque()
                zone_queue.append((x, y))
                zone_visited.add((x, y))
                zone_cells.append((x, y))

                while zone_queue:
                    qx, qy = zone_queue.popleft()
                    for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                        nqx, nqy = qx + dx, qy + dy
                        if 0 <= nqx < width and 0 <= nqy < height:
                            if (nqx, nqy) not in zone_visited:
                                nbrush = grid[nqy][nqx]
                                if nbrush is not None and self.is_walkable(nbrush) and (nqx, nqy) not in visited:
                                    zone_visited.add((nqx, nqy))
                                    zone_queue.append((nqx, nqy))
                                    zone_cells.append((nqx, nqy))

                zones.append({
                    'cells': zone_cells,
                    'cell_count': len(zone_cells),
                    'center_x': sum(c[0] for c in zone_cells) / len(zone_cells),
                    'center_y': sum(c[1] for c in zone_cells) / len(zone_cells),
                })

        return zones

    def validate_dsl_layers(self, layers: Dict[str, Any],
                            chunk_width: int = 16,
                            chunk_height: int = 16,
                            start_x: int = 0,
                            start_y: int = 0) -> Dict[str, Any]:
        """Valida reachability de las layers de un DSL.

        Construye un grid a partir de ground.primary_brush y
        ground.secondary_brushes, luego valida conectividad.
        """
        # Inicializar grid con el brush primario
        primary = layers.get('ground', {}).get('primary_brush', 'void')
        grid = [[primary for _ in range(width)] for width in [chunk_width] for _ in range(chunk_height)]

        # Aplicar secondary_brushes (sobrescriben en sus áreas)
        for sb in layers.get('ground', {}).get('secondary_brushes', []):
            brush = sb.get('brush')
            x = sb.get('x', 0)
            y = sb.get('y', 0)
            w = sb.get('width', 1)
            h = sb.get('height', 1)
            coverage = sb.get('coverage', 1.0)

            for dy in range(h):
                for dx in range(w):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < chunk_width and 0 <= ny < chunk_height:
                        if brush:
                            grid[ny][nx] = brush

        # Aplicar transiciones (bordes)
        for t in layers.get('ground', {}).get('transitions', []):
            edge = t.get('edge', 'all')
            t_brush = t.get('transition_brush')
            if not t_brush:
                continue
            if edge == 'north' or edge == 'all':
                for x in range(chunk_width):
                    grid[0][x] = t_brush
            if edge == 'south' or edge == 'all':
                for x in range(chunk_width):
                    grid[chunk_height - 1][x] = t_brush
            if edge == 'west' or edge == 'all':
                for y in range(chunk_height):
                    grid[y][0] = t_brush
            if edge == 'east' or edge == 'all':
                for y in range(chunk_height):
                    grid[y][chunk_width - 1] = t_brush

        return self.validate_grid(grid, start_x, start_y)

    def suggest_fixes(self, validation_result: Dict[str, Any],
                      grid: List[List[Optional[str]]]) -> List[Dict[str, Any]]:
        """Sugiere arreglos para zonas inaccesibles.

        Para cada zona inaccesible, sugiere:
        - Conectar con un camino de suelo caminable
        - O cambiar el suelo a algo caminable
        """
        fixes = []
        for zone in validation_result.get('unreachable_zones', []):
            cells = zone['cells']
            if not cells:
                continue
            # Encontrar una celda caminable más cercana en el borde de la zona
            cx, cy = cells[0]
            fixes.append({
                'zone_id': f"zone_{len(fixes)}",
                'cells': cells,
                'cell_count': len(cells),
                'center_x': zone['center_x'],
                'center_y': zone['center_y'],
                'suggested_action': 'add_path',
                'suggested_brush': 'dirt_trail',
                'description': f'Zona de {len(cells)} celdas inaccesibles. '
                               f'Añadir camino de tierra desde ({cx}, {cy}) hacia el área caminable más cercana.',
            })
        return fixes


def validate_dsl_reachability(layers: Dict[str, Any],
                              chunk_width: int = 16,
                              chunk_height: int = 16,
                              start_x: int = 0,
                              start_y: int = 0) -> Dict[str, Any]:
    """Función de conveniencia: valida reachability de layers DSL."""
    validator = ReachabilityValidator()
    return validator.validate_dsl_layers(layers, chunk_width, chunk_height, start_x, start_y)


if __name__ == '__main__':
    validator = ReachabilityValidator()

    # Test 1: Grid completamente caminable
    grid1 = [['grass' for _ in range(10)] for _ in range(10)]
    result1 = validator.validate_grid(grid1, 0, 0)
    print(f"Test 1 - Grid 10x10 todo grass: reachable={result1['reachable']}, "
          f"walkable={result1['total_walkable']}, reached={result1['reached_walkable']}")

    # Test 2: Grid con zona inaccesible (pared en medio)
    grid2 = [['grass' for _ in range(10)] for _ in range(10)]
    for y in range(10):
        grid2[y][5] = 'stone_wall'  # Muro vertical que divide el grid
    result2 = validator.validate_grid(grid2, 0, 0)
    print(f"Test 2 - Grid con muro vertical: reachable={result2['reachable']}, unreachable={len(result2['unreachable_cells'])}, zones={len(result2['unreachable_zones'])}")

    # Test 3: Grid con inicio no caminable (agua)
    grid3 = [['sea' for _ in range(10)] for _ in range(10)]
    grid3[5][5] = 'grass'  # Isla de grass en medio del mar
    result3 = validator.validate_grid(grid3, 0, 0)
    print(f"Test 3 - Isla de grass en mar: start_reachable={result3['start_reachable']}, reachable={result3['reachable']}, reached={result3['reached_walkable']}")

    # Test 4: Validar layers DSL
    layers = {
        'ground': {
            'primary_brush': 'grass',
            'secondary_brushes': [
                {'brush': 'dirt_trail', 'x': 0, 'y': 0, 'width': 16, 'height': 1, 'coverage': 1.0}
            ],
        },
        'borders_and_paths': [],
    }
    result4 = validator.validate_dsl_layers(layers, 16, 16, 0, 0)
    print(f"Test 4 - DSL layers grass con camino: reachable={result4['reachable']}, walkable={result4['total_walkable']}")

    # Test 5: Sugerir arreglos
    fixes = validator.suggest_fixes(result2, grid2)
    print(f"Test 5 - Arreglos sugeridos: {len(fixes)}")
    for f in fixes:
        print(f"  - {f['description']}")
