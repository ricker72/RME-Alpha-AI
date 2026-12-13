# rme_alpha/house_builder_adapter.py
# Adaptador entre el modelo de mundo de House Builder y el formato TileState
# de RME Alpha AI.
#
# House Builder usa World.tiles: dict[(x, y, z), Tile] donde cada Tile tiene
# ground (appearance_id) e items (lista de appearance_ids).
# RME Alpha AI usa TileState con ground_id, items (tuple), house_id, flags.
# Ambos usan los mismos appearance IDs del cliente Tibia, por lo que la
# conversion es directa sin necesidad de mapeo de IDs.
#
# Este adaptador NO importa el paquete hb (que requiere PySide6). Trabaja
# con diccionarios Python que reflejan la misma estructura, lo que permite
# intercambiar datos entre House Builder y RME sin dependencias cruzadas.

from __future__ import annotations

import json
import os
import sys
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from workspace_core.interfaces import CoreOperationResult, TileCoord, TileState


# Estructura interna para representar un tile de House Builder
# en formato dict puro (sin importar hb.model.world):
#   HBTile = {"ground": int|None, "items": [int, ...], "op_border": bool}
#   HBWorld = {"tiles": {(x,y,z): HBTile, ...}}



class HouseBuilderAdapter:
    """Convierte entre el modelo de mundo de House Builder y TileState de RME."""

    # ------------------------------------------------------------------
    # World (House Builder) -> TileState / ClipboardSnapshot (RME)
    # ------------------------------------------------------------------

    @staticmethod
    def world_to_tile_states(world: Any,
                             origin_x: int = 0,
                             origin_y: int = 0,
                             origin_z: int = 0) -> list[TileState]:
        """Convierte un mundo (dict o objeto World de HB) en lista de TileState."""
        tile_states: list[TileState] = []

        # Obtener los tiles del mundo (dict o objeto World)
        tiles_dict = HouseBuilderAdapter._get_tiles_dict(world)
        
        for (x, y, z), tile in tiles_dict.items():
            tx = x + origin_x
            ty = y + origin_y
            tz = z + origin_z
            
            # Ground: appearance_id del suelo
            tile_data = tile if isinstance(tile, dict) else vars(tile)
            ground_id = tile_data.get('ground')
            
            # Items: pila de objetos sobre el suelo
            items = tuple(tile_data.get('items', [])) if tile_data.get('items') else ()
            
            # Flags: op_border si es accion de borde opcional
            flags = 1 if tile_data.get('op_border', False) else 0
            
            tile_states.append(TileState(
                coord=TileCoord(tx, ty, tz),
                ground_sprite=None,
                item_count=len(items),
                walkable=ground_id is not None,
                ground_id=ground_id,
                items=items,
                house_id=None,
                flags=flags,
            ))
        
        return tile_states

    @staticmethod
    def _get_tiles_dict(world: Any) -> dict:
        """Extrae el diccionario de tiles de un mundo (dict o objeto World HB)."""
        if isinstance(world, dict):
            return world.get('tiles', {})
        # Objeto World de House Builder: tiene atributo .tiles
        if hasattr(world, 'tiles'):
            return world.tiles
        return {}

    @staticmethod
    def world_to_clipboard_snapshot(world: Any,
                                    origin_x: int = 0,
                                    origin_y: int = 0,
                                    origin_z: int = 0,
                                    project_name: str = 'House Builder') -> dict:
        """Convierte un World de House Builder en un dict serializable
        compatible con el portapapeles de RME."""
        tile_states = HouseBuilderAdapter.world_to_tile_states(
            world, origin_x, origin_y, origin_z
        )
        
        if not tile_states:
            return {
                'format': 'house-builder-clipboard',
                'version': 1,
                'project_name': project_name,
                'tile_count': 0,
                'bounds': [0, 0, 0, 0, 0, 0],
                'entries': [],
            }
        
        # Calcular bounds
        xs = [ts.coord.x for ts in tile_states]
        ys = [ts.coord.y for ts in tile_states]
        zs = [ts.coord.z for ts in tile_states]
        bounds = [min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)]
        
        # Construir entries con coordenadas relativas (relativas al min)
        min_x, min_y, min_z = bounds[0], bounds[1], bounds[2]
        entries = []
        for ts in tile_states:
            entries.append({
                'relative_x': ts.coord.x - min_x,
                'relative_y': ts.coord.y - min_y,
                'relative_z': ts.coord.z - min_z,
                'snapshot': {
                    'ground_id': ts.ground_id,
                    'items': list(ts.items),
                    'house_id': ts.house_id,
                    'flags': ts.flags,
                },
            })
        
        return {
            'format': 'house-builder-clipboard',
            'version': 1,
            'project_name': project_name,
            'tile_count': len(entries),
            'bounds': bounds,
            'entries': entries,
        }

    @staticmethod
    def world_to_json(world: Any,
                      project_name: str = 'House Builder',
                      project_town: str = '',
                      project_notes: str = '') -> str:
        """Serializa un World de House Builder a JSON para intercambio."""
        tile_states = HouseBuilderAdapter.world_to_tile_states(world)
        
        xs = [ts.coord.x for ts in tile_states] if tile_states else [0]
        ys = [ts.coord.y for ts in tile_states] if tile_states else [0]
        zs = [ts.coord.z for ts in tile_states] if tile_states else [0]
        
        data = {
            'format': 'house-builder-exchange',
            'version': 1,
            'project_name': project_name,
            'project_town': project_town,
            'project_notes': project_notes,
            'bounds': {
                'min_x': min(xs),
                'min_y': min(ys),
                'min_z': min(zs),
                'max_x': max(xs),
                'max_y': max(ys),
                'max_z': max(zs),
            },
            'tiles': [],
        }
        
        for ts in tile_states:
            data['tiles'].append({
                'x': ts.coord.x,
                'y': ts.coord.y,
                'z': ts.coord.z,
                'ground_id': ts.ground_id,
                'items': list(ts.items),
                'house_id': ts.house_id,
                'flags': ts.flags,
            })
        
        return json.dumps(data, indent=2, ensure_ascii=False)

    # ------------------------------------------------------------------
    # TileState / ClipboardSnapshot -> World (House Builder)
    # ------------------------------------------------------------------

    @staticmethod
    def tile_states_to_world(tile_states: list[TileState],
                             offset_x: int = 0,
                             offset_y: int = 0,
                             offset_z: int = 0) -> dict:
        """Convierte una lista de TileState en un dict-mundo de House Builder."""
        world: dict[str, Any] = {'tiles': {}}
        for ts in tile_states:
            tx = ts.coord.x + offset_x
            ty = ts.coord.y + offset_y
            tz = ts.coord.z + offset_z
            
            tile: dict[str, Any] = {'ground': ts.ground_id, 'items': list(ts.items)}
            if ts.flags & 1:
                tile['op_border'] = True
            
            world['tiles'][(tx, ty, tz)] = tile
        
        return world

    @staticmethod
    def clipboard_snapshot_to_world(data: dict,
                                    offset_x: int = 0,
                                    offset_y: int = 0,
                                    offset_z: int = 0) -> dict:
        """Convierte un dict del portapapeles en un dict-mundo de House Builder."""
        world: dict[str, Any] = {'tiles': {}}
        
        for entry in data.get('entries', []):
            rx = entry.get('relative_x', 0)
            ry = entry.get('relative_y', 0)
            rz = entry.get('relative_z', 0)
            tx = rx + offset_x
            ty = ry + offset_y
            tz = rz + offset_z
            
            snap = entry.get('snapshot', {})
            tile: dict[str, Any] = {
                'ground': snap.get('ground_id'),
                'items': list(snap.get('items', [])),
            }
            if snap.get('flags', 0) & 1:
                tile['op_border'] = True
            
            world['tiles'][(tx, ty, tz)] = tile
        
        return world

    @staticmethod
    def json_to_world(json_str: str,
                      offset_x: int = 0,
                      offset_y: int = 0,
                      offset_z: int = 0) -> dict:
        """Convierte un JSON (formato house-builder-exchange) en un dict-mundo."""
        data = json.loads(json_str)
        world: dict[str, Any] = {'tiles': {}}
        for tile_data in data.get('tiles', []):
            tx = tile_data.get('x', 0) + offset_x
            ty = tile_data.get('y', 0) + offset_y
            tz = tile_data.get('z', 0) + offset_z
            tile: dict[str, Any] = {
                'ground': tile_data.get('ground_id'),
                'items': list(tile_data.get('items', [])),
            }
            if tile_data.get('flags', 0) & 1:
                tile['op_border'] = True
            world['tiles'][(tx, ty, tz)] = tile
        return world

    # ------------------------------------------------------------------
    # Estadisticas y utilidades
    # ------------------------------------------------------------------

    @staticmethod
    def world_stats(world: Any) -> dict:
        """Devuelve estadisticas de un mundo (dict o objeto World HB)."""
        tiles_dict = HouseBuilderAdapter._get_tiles_dict(world)
        
        item_count = 0
        zs = set()
        for tile in tiles_dict.values():
            tile_data = tile if isinstance(tile, dict) else vars(tile)
            item_count += len(tile_data.get('items', []))
            pass
        
        # Obtener z de las claves
        zs = {key[2] for key in tiles_dict.keys()} if tiles_dict else set()
        
        return {
            'tiles': len(tiles_dict),
            'items': item_count,
            'floors': sorted(zs),
            'bounds': None,
        }


if __name__ == '__main__':
    # Test rapido: crear un mundo simple y convertir
    world = {
        'tiles': {
            (0, 0, 7): {'ground': 100, 'items': [200, 201]},
            (1, 0, 7): {'ground': 100},
            (0, 1, 7): {'ground': 101},
        }
    }
    
    print('TileStates generados:')
    tss = HouseBuilderAdapter.world_to_tile_states(world, 10, 20, 7)
    print(f'  count={len(tss)}')
    for ts in tss:
        print(f'  ({ts.coord.x}, {ts.coord.y}, {ts.coord.z}) ground={ts.ground_id} items={ts.items}')
    
    print('\nJSON generado:')
    json_str = HouseBuilderAdapter.world_to_json(world, 'Test House', 'Swamp', 'Test')
    print(json_str[:300])
    
    print('\nJSON -> mundo reconstruido:')
    world2 = HouseBuilderAdapter.json_to_world(json_str, 0, 0, 0)
    stats = HouseBuilderAdapter.world_stats(world2)
    print(f'  tiles={stats["tiles"]} items={stats["items"]} floors={stats["floors"]}')
    
    print('\nClipboard snapshot:')
    snap = HouseBuilderAdapter.world_to_clipboard_snapshot(world, 0, 0, 0, 'Test')
    print(f'  tile_count={snap["tile_count"]} bounds={snap["bounds"]}')
    print('Adaptador House Builder funcionando correctamente')