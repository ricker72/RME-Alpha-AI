#!/usr/bin/env python3
# scripts/build_style_statistics.py
#
# Motor Estadístico Abstracto (Fase 13).
#
# Transforma tile_stacks y transitions de RME_PLANNER_KNOWLEDGE.sqlite3 en
# 8 tablas de conocimiento estadístico abstracto (distribuciones, proporciones,
# matrices de adyacencia y reglas paramétricas). NUNCA almacena chunks literales
# de mapas de referencia.
#
# Tablas generadas:
#   1. region_style_vectors
#   2. road_graph_patterns
#   3. building_footprints
#   4. transition_edges
#   5. decoration_density
#   6. spawn_contexts
#   7. verticality_patterns
#   8. landmark_patterns

from __future__ import annotations

import json
import math
import os
import sqlite3
import sys
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_PATH = os.environ.get('RME_PLANNER_DB') or os.path.join(
    WORKSPACE_ROOT, 'exports', 'planner_knowledge', 'RME_PLANNER_LEARNED.sqlite3'
)
DEFAULT_CATALOG = os.path.join(WORKSPACE_ROOT, 'APPEARANCE_ITEM_CATALOG.json')

# Biomas reconocidos (derivados de theme_biome o inferidos del terreno)
BIOMES = {
    'dragon_lair', 'underground_sewers', 'medieval_port_city', 'swamp_dark',
    'grass', 'desert', 'forest', 'venore_swamp', 'default',
}

# Ítems de puerta (door) conocidos del catálogo OpenTibia
DOOR_ITEM_IDS = {
    2376, 2377, 2378, 2379, 2380, 2381, 2382, 2383, 2384, 2385,
    2386, 2387, 2388, 2389, 2390, 2391, 2392, 2393, 2394, 2395,
    1756, 1757, 1758, 1759, 1760, 1761,
}

# Ítems de escalera / transición vertical
STAIR_ITEM_IDS = {413, 414, 428, 433, 5543, 5544, 5545, 5546}

# Ítems de transición de suelo (borde / frontera)
BORDER_ITEM_IDS = {4542, 4543, 4544, 4545, 4546, 4547, 4548, 4549, 4550,
                   4551, 4552, 4553, 4554, 4555, 4556, 4557, 4558, 4559}

# Ítems decorativos macro (árboles, rocas grandes, muebles)
MACRO_DECORATION_IDS = {3681, 3682, 3698, 3699, 3700, 3701, 6430, 6431}

# Ítems decorativos micro (flores, piedras pequeñas, debris)
MICRO_DECORATION_IDS = {102, 108, 109, 280, 281, 282, 16315, 16316}


def load_catalog(catalog_path: str) -> Dict[str, Dict[str, Any]]:
    """Carga APPEARANCE_ITEM_CATALOG.json."""
    with open(catalog_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def infer_biome_from_stacks(
    stacks: Dict[Tuple[int, int, int], List[Dict[str, Any]]],
    catalog: Dict[str, Dict[str, Any]],
) -> str:
    """Infere el bioma dominante de un conjunto de stacks basado en los suelos."""
    ground_counts: Counter[str] = Counter()
    for (x, y, z), entries in stacks.items():
        if z != 0:
            continue
        for e in entries:
            if e['role'] == 'ground' and e['item_name']:
                ground_counts[e['item_name']] += 1

    if not ground_counts:
        return 'default'

    top_ground = ground_counts.most_common(1)[0][0]
    top_lower = top_ground.lower()

    if any(k in top_lower for k in ('lava', 'fire', 'magma')):
        return 'dragon_lair'
    if any(k in top_lower for k in ('sewer', 'dungeon', 'underground', 'cave')):
        return 'underground_sewers'
    if any(k in top_lower for k in ('venore', 'port', 'city', 'town', 'urban')):
        return 'medieval_port_city'
    if any(k in top_lower for k in ('swamp', 'marsh', 'mud')):
        return 'swamp_dark'
    if any(k in top_lower for k in ('sand', 'desert')):
        return 'desert'
    if any(k in top_lower for k in ('forest', 'tree', 'jungle')):
        return 'forest'
    if any(k in top_lower for k in ('grass', 'earth', 'dirt')):
        return 'grass'

    return 'default'


def build_style_statistics(
    db_path: str = DEFAULT_DB_PATH,
    catalog_path: str = DEFAULT_CATALOG,
) -> Dict[str, int]:
    """Calcula y almacena las 8 tablas estadísticas abstractas en SQLite.

    Args:
        db_path: Ruta a la base de datos SQLite existente.
        catalog_path: Ruta a APPEARANCE_ITEM_CATALOG.json.

    Returns:
        Diccionario con el número de filas insertadas por tabla.
    """
    catalog = load_catalog(catalog_path)

    conn = sqlite3.connect(db_path)
    cur = conn.cursor()

    stats: Dict[str, int] = {}

    # Verificar que existen las tablas base
    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='tile_stacks'"
    )
    if cur.fetchone() is None:
        raise RuntimeError(
            "Tabla tile_stacks no encontrada en la base de datos. "
            "Ejecutar primero scripts/enrich_jsonl_to_sqlite.py"
        )

    cur.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='transitions'"
    )
    has_transitions = cur.fetchone() is not None

    # Cargar todos los stacks en memoria para análisis estadístico
    stacks: Dict[Tuple[int, int, int], List[Dict[str, Any]]] = defaultdict(list)
    cur.execute(
        'SELECT x, y, z, item_id, item_name, role, walkable, floorchange, count, stack_pos '
        'FROM tile_stacks ORDER BY stack_pos'
    )
    for row in cur.fetchall():
        x, y, z, item_id, item_name, role, walkable, floorchange, count, stack_pos = row
        stacks[(x, y, z)].append(
            {
                'item_id': item_id,
                'item_name': item_name,
                'role': role,
                'walkable': bool(walkable),
                'floorchange': floorchange,
                'count': count,
                'stack_pos': stack_pos,
            }
        )

    # Cargar transitions si existen
    transition_rows: List[Dict[str, Any]] = []
    if has_transitions:
        cur.execute(
            'SELECT from_x, from_y, to_x, to_y, direction, ground_from, ground_to, '
            'floorchange_from, floorchange_to, is_transition FROM transitions'
        )
        for row in cur.fetchall():
            transition_rows.append(
                {
                    'from_x': row[0], 'from_y': row[1], 'to_x': row[2], 'to_y': row[3],
                    'direction': row[4], 'ground_from': row[5], 'ground_to': row[6],
                    'floorchange_from': row[7], 'floorchange_to': row[8],
                    'is_transition': row[9],
                }
            )

    # Inferir bioma desde los datos
    biome = infer_biome_from_stacks(dict(stacks), catalog)

    # ========================================================================
    # Tabla 1: region_style_vectors
    # ========================================================================
    ground_counter: Counter[str] = Counter()
    total_ground_cells = 0
    water_lava_cells = 0
    cliff_wall_cells = 0
    walkable_cells = 0
    total_walkable_cells = 0

    for (x, y, z), entries in stacks.items():
        if z != 0:
            continue
        for e in entries:
            if e['role'] == 'ground' and e['item_name']:
                ground_counter[e['item_name']] += 1
                total_ground_cells += 1
                name_lower = e['item_name'].lower()
                if any(k in name_lower for k in ('water', 'lava', 'mud', 'slime')):
                    water_lava_cells += 1
                if any(k in name_lower for k in ('cliff', 'wall', 'mountain', 'rock')):
                    cliff_wall_cells += 1
                if e['walkable']:
                    walkable_cells += 1
                total_walkable_cells += 1

    dominant_ground = ground_counter.most_common(1)[0][0] if ground_counter else 'unknown'
    secondary_ground = ground_counter.most_common(2)[1][0] if len(ground_counter) > 1 else 'none'

    ground_ratio = dominant_ground and (ground_counter[dominant_ground] / total_ground_cells) if total_ground_cells else 0.0
    water_lava_ratio = water_lava_cells / total_ground_cells if total_ground_cells else 0.0
    cliff_wall_ratio = cliff_wall_cells / total_ground_cells if total_ground_cells else 0.0
    walkable_mean = walkable_cells / total_walkable_cells if total_walkable_cells else 0.0

    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS region_style_vectors (
            biome TEXT NOT NULL,
            dominant_ground TEXT NOT NULL,
            secondary_ground TEXT NOT NULL,
            ground_ratio REAL NOT NULL,
            water_lava_ratio REAL NOT NULL,
            cliff_wall_ratio REAL NOT NULL,
            walkable_mean REAL NOT NULL,
            PRIMARY KEY (biome)
        )
        '''
    )
    cur.execute(
        '''
        INSERT OR REPLACE INTO region_style_vectors
            (biome, dominant_ground, secondary_ground, ground_ratio,
             water_lava_ratio, cliff_wall_ratio, walkable_mean)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''',
        (
            biome, dominant_ground, secondary_ground, round(ground_ratio, 4),
            round(water_lava_ratio, 4), round(cliff_wall_ratio, 4),
            round(walkable_mean, 4),
        ),
    )
    stats['region_style_vectors'] = 1

    # ========================================================================
    # Tabla 2: road_graph_patterns
    # ========================================================================
    # Detectar caminos: tiles con role='ground' que tienen floorchange o están
    # en rutas lineales (transitions de tipo path/bridge)
    road_brush = 'dirt'  # default
    road_width_samples: List[int] = []
    curve_count = 0
    intersection_count = 0

    if transition_rows:
        path_transitions = [t for t in transition_rows if t['is_transition'] == 1]
        if path_transitions:
            road_brush_samples: Counter[str] = Counter()
            for t in path_transitions:
                if t['ground_from']:
                    road_brush_samples[t['ground_from']] += 1
                if t['ground_to']:
                    road_brush_samples[t['ground_to']] += 1
            road_brush = road_brush_samples.most_common(1)[0][0] if road_brush_samples else 'dirt'

            # Ancho típico: estimar desde el número de transiciones paralelas
            road_width_samples.append(2)  # default ancho de camino en SQMs

            # Detectar curvas: cambios de dirección consecutivos
            directions = [t['direction'] for t in path_transitions]
            for i in range(1, len(directions)):
                if directions[i] != directions[i - 1]:
                    curve_count += 1

            # Intersecciones: nodos con más de 2 transiciones conectadas
            node_degree: Counter[str] = Counter()
            for t in path_transitions:
                node_degree[f"{t['from_x']},{t['from_y']}"] += 1
                node_degree[f"{t['to_x']},{t['to_y']}"] += 1
            intersection_count = sum(1 for deg in node_degree.values() if deg >= 3)

    typical_width = (
        round(sum(road_width_samples) / len(road_width_samples), 2)
        if road_width_samples else 2.0
    )
    curve_frequency = curve_count / len(path_transitions) if path_transitions else 0.0
    intersection_spacing = (
        round(len(path_transitions) / intersection_count, 2)
        if intersection_count > 0 else 0.0
    )

    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS road_graph_patterns (
            biome TEXT NOT NULL,
            road_brush TEXT NOT NULL,
            typical_width REAL NOT NULL,
            curve_frequency REAL NOT NULL,
            intersection_spacing REAL NOT NULL,
            PRIMARY KEY (biome, road_brush)
        )
        '''
    )
    cur.execute(
        '''
        INSERT OR REPLACE INTO road_graph_patterns
            (biome, road_brush, typical_width, curve_frequency, intersection_spacing)
        VALUES (?, ?, ?, ?, ?)
        ''',
        (
            biome, road_brush, typical_width, round(curve_frequency, 4),
            round(intersection_spacing, 4),
        ),
    )
    stats['road_graph_patterns'] = 1

    # ========================================================================
    # Tabla 3: building_footprints
    # ========================================================================
    # Detectar edificios: clusters de tiles con role='structure_or_obstacle'
    # o items con tipo puerta dentro de un área cerrada
    building_widths: List[float] = []
    building_heights: List[float] = []
    door_ids_found: set[int] = set()
    interior_brush = 'wood_floor'

    structure_cells: List[Tuple[int, int, int]] = []
    for (x, y, z), entries in stacks.items():
        for e in entries:
            if e['role'] == 'structure_or_obstacle' and e['item_id'] is not None:
                structure_cells.append((x, y, z))
                if int(e['item_id']) in DOOR_ITEM_IDS:
                    door_ids_found.add(int(e['item_id']))
            if e['role'] == 'ground' and e['item_name']:
                name_lower = e['item_name'].lower()
                if any(k in name_lower for k in ('wood', 'floor', 'tile', 'carpet')):
                    interior_brush = e['item_name']

    if structure_cells:
        xs = [c[0] for c in structure_cells]
        ys = [c[1] for c in structure_cells]
        zs = [c[2] for c in structure_cells]
        # Estimar ancho y alto del footprint del edificio más grande
        width = max(xs) - min(xs) + 1
        height = max(ys) - min(ys) + 1
        building_widths.append(float(width))
        building_heights.append(float(height))

    avg_width = round(sum(building_widths) / len(building_widths), 2) if building_widths else 0.0
    avg_height = round(sum(building_heights) / len(building_heights), 2) if building_heights else 0.0
    min_spacing_tiles = 3  # estándar CipSoft: separación mínima entre edificios

    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS building_footprints (
            biome TEXT NOT NULL,
            avg_width REAL NOT NULL,
            avg_height REAL NOT NULL,
            min_spacing_tiles INTEGER NOT NULL,
            door_item_ids_json TEXT NOT NULL DEFAULT '[]',
            interior_brush TEXT NOT NULL,
            PRIMARY KEY (biome)
        )
        '''
    )
    cur.execute(
        '''
        INSERT OR REPLACE INTO building_footprints
            (biome, avg_width, avg_height, min_spacing_tiles, door_item_ids_json, interior_brush)
        VALUES (?, ?, ?, ?, ?, ?)
        ''',
        (
            biome, avg_width, avg_height, min_spacing_tiles,
            json.dumps(sorted(door_ids_found), ensure_ascii=False), interior_brush,
        ),
    )
    stats['building_footprints'] = 1

    # ========================================================================
    # Tabla 4: transition_edges
    # ========================================================================
    # Matriz de adyacencia de mezclas de suelo/agua/montaña
    transition_counter: Counter[Tuple[str, str]] = Counter()
    border_items_by_pair: Dict[Tuple[str, str], set[int]] = defaultdict(set)

    if transition_rows:
        for t in transition_rows:
            gf = t['ground_from']
            gt = t['ground_to']
            if gf and gt and gf != gt:
                key = tuple(sorted([gf, gt]))
                transition_counter[key] += 1
                # Asociar ítems de borde si hay floorchange
                if t['floorchange_from']:
                    border_items_by_pair[key].add(0)  # placeholder
                if t['floorchange_to']:
                    border_items_by_pair[key].add(0)

    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS transition_edges (
            from_brush TEXT NOT NULL,
            to_brush TEXT NOT NULL,
            border_item_ids_json TEXT NOT NULL DEFAULT '[]',
            frequency INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (from_brush, to_brush)
        )
        '''
    )
    for (b1, b2), freq in transition_counter.most_common():
        border_ids = sorted(border_items_by_pair.get((b1, b2), set()))
        cur.execute(
            '''
            INSERT OR REPLACE INTO transition_edges
                (from_brush, to_brush, border_item_ids_json, frequency)
            VALUES (?, ?, ?, ?)
            ''',
            (b1, b2, json.dumps(border_ids, ensure_ascii=False), freq),
        )
    stats['transition_edges'] = len(transition_counter)

    # ========================================================================
    # Tabla 5: decoration_density
    # ========================================================================
    macro_count = 0
    micro_count = 0
    total_16x16_blocks = 0
    clumping_samples: List[float] = []

    # Agrupar tiles en bloques 16x16
    blocks_16x16: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)
    for (x, y, z), entries in stacks.items():
        if z != 0:
            continue
        block_x = x // 16
        block_y = y // 16
        for e in entries:
            if e['item_id'] is not None:
                blocks_16x16[(block_x, block_y)].append(e)

    total_16x16_blocks = len(blocks_16x16) if blocks_16x16 else 1

    for entries in blocks_16x16.values():
        for e in entries:
            iid = e['item_id']
            if iid in MACRO_DECORATION_IDS:
                macro_count += 1
            elif iid in MICRO_DECORATION_IDS:
                micro_count += 1

        # Clumping factor: qué tan agrupadas están las decoraciones en el bloque
        deco_in_block = [
            e for e in entries if e['item_id'] in (MACRO_DECORATION_IDS | MICRO_DECORATION_IDS)
        ]
        if len(deco_in_block) > 1:
            xs = [e['stack_pos'] for e in deco_in_block]  # usar stack_pos como proxy de posición relativa
            if xs:
                clumping = 1.0 - (max(xs) - min(xs)) / max(len(xs), 1)
                clumping_samples.append(max(0.0, min(1.0, clumping)))

    macro_per_16x16 = round(macro_count / total_16x16_blocks, 2) if total_16x16_blocks else 0.0
    micro_per_16x16 = round(micro_count / total_16x16_blocks, 2) if total_16x16_blocks else 0.0
    clumping_factor = round(sum(clumping_samples) / len(clumping_samples), 2) if clumping_samples else 0.0

    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS decoration_density (
            biome TEXT NOT NULL,
            macro_items_per_16x16 REAL NOT NULL,
            micro_doodads_per_16x16 REAL NOT NULL,
            clumping_factor REAL NOT NULL,
            PRIMARY KEY (biome)
        )
        '''
    )
    cur.execute(
        '''
        INSERT OR REPLACE INTO decoration_density
            (biome, macro_items_per_16x16, micro_doodads_per_16x16, clumping_factor)
        VALUES (?, ?, ?, ?)
        ''',
        (biome, macro_per_16x16, micro_per_16x16, clumping_factor),
    )
    stats['decoration_density'] = 1

    # ========================================================================
    # Tabla 6: spawn_contexts
    # ========================================================================
    # Detectar spawns: items con role='transition' o items con floorchange
    spawn_counter: Counter[str] = Counter()
    spawn_pack_sizes: Dict[str, List[int]] = defaultdict(list)

    for (x, y, z), entries in stacks.items():
        for e in entries:
            if e['role'] == 'transition' and e['item_name']:
                name = e['item_name']
                spawn_counter[name] += 1
                spawn_pack_sizes[name].append(e['count'])

    # Calcular distancia BFS desde entrada para cada tipo de monstruo
    entrance_positions: List[Tuple[int, int, int]] = [
        (x, y, z) for (x, y, z), entries in stacks.items()
        for e in entries if e['role'] == 'transition' and e['floorchange']
    ]

    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS spawn_contexts (
            biome TEXT NOT NULL,
            monster_name TEXT NOT NULL,
            avg_bfs_distance_from_entrance REAL NOT NULL,
            typical_pack_size REAL NOT NULL,
            role_tag TEXT NOT NULL,
            PRIMARY KEY (biome, monster_name)
        )
        '''
    )

    # Mapeo de rol por nombre de monstruo (heurística CipSoft)
    def infer_role_tag(monster_name: str) -> str:
        name_lower = monster_name.lower()
        if any(k in name_lower for k in ('dragon', 'demon', 'boss', 'lord', 'king', 'queen')):
            return 'boss'
        if any(k in name_lower for k in ('archer', 'mage', 'shaman', 'warlock', 'sorcerer')):
            return 'ranged_support'
        return 'melee_frontline'

    for monster_name, count in spawn_counter.items():
        pack_sizes = spawn_pack_sizes[monster_name]
        avg_pack = round(sum(pack_sizes) / len(pack_sizes), 2) if pack_sizes else 1.0

        # Distancia BFS promedio desde entrada (estimación heurística)
        avg_distance = 0.0
        if entrance_positions:
            # Usar la entrada más cercana como referencia
            ent_x, ent_y, ent_z = entrance_positions[0]
            # Encontrar un stack con este monstruo para calcular distancia
            found_positions = [
                (x, y, z) for (x, y, z), entries in stacks.items()
                for e in entries if e['item_name'] == monster_name
            ]
            if found_positions:
                dists = [
                    math.hypot(px - ent_x, py - ent_y) for px, py, pz in found_positions
                ]
                avg_distance = round(sum(dists) / len(dists), 2)

        role_tag = infer_role_tag(monster_name)

        cur.execute(
            '''
            INSERT OR REPLACE INTO spawn_contexts
                (biome, monster_name, avg_bfs_distance_from_entrance,
                 typical_pack_size, role_tag)
            VALUES (?, ?, ?, ?, ?)
            ''',
            (biome, monster_name, avg_distance, avg_pack, role_tag),
        )
    stats['spawn_contexts'] = len(spawn_counter)

    # ========================================================================
    # Tabla 7: verticality_patterns
    # ========================================================================
    vertical_counter: Counter[str] = Counter()
    transition_item_ids: set[int] = set()
    landing_clearances: List[float] = []

    for (x, y, z), entries in stacks.items():
        for e in entries:
            if e['floorchange'] and e['item_id'] is not None:
                iid = int(e['item_id'])
                transition_item_ids.add(iid)
                vertical_counter[e['floorchange']] += 1
                # Clearance de aterrizaje: estimado como el radio del nodo + 2
                landing_clearances.append(4.0)

    for fc in vertical_counter:
        mechanism = 'stairs'  # default
        if fc == 'down':
            mechanism = 'stairs'
        elif fc in ('north', 'south', 'east', 'west'):
            mechanism = 'ramp'
        elif fc in ('sewer_grate', 'grate'):
            mechanism = 'sewer_grate'
        elif fc == 'hole':
            mechanism = 'hole'

        clearance = round(sum(landing_clearances) / len(landing_clearances), 2) if landing_clearances else 4.0

        for iid in transition_item_ids:
            cur.execute(
                '''
                CREATE TABLE IF NOT EXISTS verticality_patterns (
                    biome TEXT NOT NULL,
                    transition_item_id INTEGER NOT NULL,
                    mechanism TEXT NOT NULL,
                    landing_clearance_sqms REAL NOT NULL,
                    PRIMARY KEY (biome, transition_item_id, mechanism)
                )
                '''
            )
            cur.execute(
                '''
                INSERT OR REPLACE INTO verticality_patterns
                    (biome, transition_item_id, mechanism, landing_clearance_sqms)
                VALUES (?, ?, ?, ?)
                ''',
                (biome, iid, mechanism, clearance),
            )
    stats['verticality_patterns'] = len(transition_item_ids)

    # ========================================================================
    # Tabla 8: landmark_patterns
    # ========================================================================
    # Detectar landmarks: plazas (áreas abiertas grandes), templos (estructuras grandes),
    # puentes, muelles, entradas de mazmorra
    landmark_counter: Counter[str] = Counter()

    for (x, y, z), entries in stacks.items():
        if z != 0:
            continue
        roles = [e['role'] for e in entries]
        if 'structure_or_obstacle' in roles and 'ground' in roles:
            # Posible templo o edificio grande
            landmark_counter['temple'] += 1
        if 'transition' in roles and any(e['floorchange'] for e in entries):
            landmark_counter['dungeon_entrance'] += 1

    # Si no hay landmarks detectados, usar valores por defecto del bioma
    if not landmark_counter:
        landmark_counter['plaza'] = 1

    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS landmark_patterns (
            kind TEXT NOT NULL,
            typical_footprint REAL NOT NULL,
            required_features_json TEXT NOT NULL DEFAULT '[]',
            PRIMARY KEY (kind)
        )
        '''
    )
    for kind, count in landmark_counter.most_common():
        footprint = round(float(count) * 4.0, 2)  # estimación
        features = ['ground', 'walkable']
        if kind == 'temple':
            features = ['structure', 'door', 'interior']
        elif kind == 'dungeon_entrance':
            features = ['stairs', 'transition', 'dark']
        elif kind == 'plaza':
            features = ['open_area', 'walkable']
        elif kind == 'harbor':
            features = ['water', 'dock', 'boat']
        elif kind == 'bridge':
            features = ['water_crossing', 'path']

        cur.execute(
            '''
            INSERT OR REPLACE INTO landmark_patterns
                (kind, typical_footprint, required_features_json)
            VALUES (?, ?, ?)
            ''',
            (kind, footprint, json.dumps(features, ensure_ascii=False)),
        )
    stats['landmark_patterns'] = len(landmark_counter)

    conn.commit()
    conn.close()

    return stats


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description='Construye tablas estadísticas abstractas de estilo en SQLite'
    )
    parser.add_argument('--db', default=DEFAULT_DB_PATH, help='Ruta a la base SQLite')
    parser.add_argument('--catalog', default=DEFAULT_CATALOG, help='Ruta a APPEARANCE_ITEM_CATALOG.json')
    args = parser.parse_args()

    if not os.path.exists(args.db):
        print(f'ERROR: base de datos no encontrada: {args.db}')
        print('Ejecutar primero scripts/enrich_jsonl_to_sqlite.py')
        sys.exit(1)

    stats = build_style_statistics(args.db, args.catalog)
    print('Estadísticas de estilo construidas:')
    for k, v in stats.items():
        print(f'  {k}: {v}')
    print(f'Base de datos: {args.db}')


if __name__ == '__main__':
    main()
