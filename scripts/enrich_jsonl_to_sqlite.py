#!/usr/bin/env python3
# scripts/enrich_jsonl_to_sqlite.py
#
# Post-procesador semantico de JSONL crudo -> SQLite enriquecido.
#
# Lee registros planos (.jsonl) en streaming (tile, item, town, house),
# cruza cada item_id con APPEARANCE_ITEM_CATALOG.json y resources/materials/*.xml
# para determinar role / walkable / floorchange, y genera:
#   - tile_stacks: apilamiento de items por SQM (x, y, z)
#   - transitions: cambios de piso/terreno entre SQMs adyacentes
#   - spatial_motifs: ventanas 11x11 SQM (stride 8) con metricas de juego
#   - spatial_motifs_fts: tabla virtual FTS5 sobre spatial_motifs
#
# Salida: exports/planner_knowledge/RME_PLANNER_KNOWLEDGE.sqlite3

from __future__ import annotations

import argparse
import json
import math
import os
import sqlite3
import sys
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CATALOG = os.path.join(WORKSPACE_ROOT, 'APPEARANCE_ITEM_CATALOG.json')
DEFAULT_JSONL_PATH = os.path.join(
    WORKSPACE_ROOT, 'exports', 'planner_knowledge', 'human_feedback.jsonl'
)
MATERIALS_DIR = os.path.join(WORKSPACE_ROOT, 'resources', 'materials')
# The learned corpus is written to its own database.  The reference
# ``RME_PLANNER_KNOWLEDGE.sqlite3`` is built by
# ``scripts/build_planner_knowledge.py`` and uses a different schema, so the two
# pipelines must never share a file.
DEFAULT_OUT_DB = os.path.join(
    WORKSPACE_ROOT, 'exports', 'planner_knowledge', 'RME_PLANNER_LEARNED.sqlite3'
)

MOTIF_WINDOW = 11
MOTIF_STRIDE = 8

# Roles reconocidos
VALID_ROLES = {
    'ground', 'border', 'transition', 'light_source',
    'container', 'structure_or_obstacle', 'detail',
}

# Role families used to derive the flat role from the rich catalog's ``roles``.
_ROLE_FAMILIES = (
    ('ground', {'GROUND', 'WATER', 'NATURE', 'ROAD', 'BRIDGE', 'DOCK',
                'HOUSE', 'TEMPLE', 'SHOP', 'DEPOT'}),
    ('structure_or_obstacle', {'WALL', 'ROCK', 'MOUNTAIN'}),
    ('transition', {'DOOR', 'STAIR', 'RAMP'}),
    ('decoration', {'TREE', 'DECORATION', 'INTERACTIVE_OBJECT',
                    'QUEST_OBJECT', 'SPAWN_OBJECT'}),
)

_WALKABLE_ROLES = {'GROUND', 'WATER', 'ROAD', 'BRIDGE', 'DOCK', 'HOUSE',
                   'TEMPLE', 'SHOP', 'DEPOT', 'STAIR', 'RAMP'}


def _guard_output_database(out_db: str) -> None:
    """Refuse to delete the reference Planner knowledge database by accident."""
    name = os.path.basename(str(out_db)).lower()
    if name.startswith('rme_planner_knowledge') and \
            os.environ.get('RME_ALLOW_REFERENCE_DB_OVERWRITE') != '1':
        raise RuntimeError(
            'refusing to overwrite the reference Planner database '
            f'{out_db!r}; use --out with a different file or set '
            'RME_ALLOW_REFERENCE_DB_OVERWRITE=1'
        )


# ---------------------------------------------------------------------------
# Carga del catalogo de items
# ---------------------------------------------------------------------------
def load_catalog(catalog_path: str) -> Dict[str, Dict[str, Any]]:
    """Carga APPEARANCE_ITEM_CATALOG.json (diccionario item_id -> atributos)."""
    with open(catalog_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def _canonical_role(roles) -> str:
    """Map the rich catalog's uppercase ``roles`` to this pipeline's vocabulary."""
    normalized = {str(role).upper() for role in (roles or ())}
    for family, members in _ROLE_FAMILIES:
        if normalized & members:
            return family
    return 'detail'


def normalize_catalog_entry(entry: Any) -> Dict[str, Any]:
    """Accept both catalog shapes and return flat role/walkable/floorchange.

    * Legacy flat catalog: ``{"role": "ground", "walkable": "1", ...}``.
    * Rich workspace catalog: ``{"roles": ["GROUND", ...], ``server_attributes``}``.

    The rich catalog is the one shipped by the desktop workspace; the legacy
    shape is produced by ``scripts/build_item_catalog.py``.  Keeping the
    normalization in one place avoids silently degrading every item to
    ``detail`` when the schema changes.
    """
    if not isinstance(entry, dict):
        return {}
    if 'role' in entry or 'walkable' in entry or 'floorchange' in entry:
        return entry

    roles = [str(role).upper() for role in (entry.get('roles') or ())]
    attrs = entry.get('server_attributes') or {}
    floorchange = attrs.get('floorchange') or None
    role = _canonical_role(roles)
    primary = str(attrs.get('primarytype') or '').lower()
    if primary == 'ground' and role == 'detail':
        role = 'ground'
    walkable = bool(set(roles) & _WALKABLE_ROLES) and not floorchange
    return {
        'role': role,
        'walkable': walkable,
        'floorchange': floorchange,
        'name': entry.get('name'),
    }


def item_props(
    catalog: Dict[str, Dict[str, Any]], item_id: Any
) -> Dict[str, Any]:
    """Devuelve las propiedades resueltas de un item_id (role, walkable, floorchange)."""
    if item_id is None:
        return {'role': 'detail', 'walkable': True, 'floorchange': None, 'name': None}
    key = str(item_id)
    entry = normalize_catalog_entry(catalog.get(key) or {})
    if not entry:
        return {
            'role': 'detail',
            'walkable': True,
            'floorchange': None,
            'name': f'unknown_{item_id}',
        }
    blocking = entry.get('blocking')
    walkable_raw = entry.get('walkable')
    if isinstance(walkable_raw, bool):
        walkable = walkable_raw
    elif walkable_raw is not None:
        walkable = str(walkable_raw) == '1'
    elif isinstance(blocking, bool):
        walkable = not blocking
    else:
        walkable = str(blocking) != '1'
    return {
        'role': entry.get('role', 'detail'),
        'walkable': bool(walkable),
        'floorchange': entry.get('floorchange'),
        'name': entry.get('name'),
    }


# ---------------------------------------------------------------------------
# Lectura streaming de JSONL
# ---------------------------------------------------------------------------
def iter_jsonl_records(jsonl_path: str):
    """Yield registros JSON uno a la vez sin cargar el archivo entero en RAM."""
    with open(jsonl_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                # Linea corrupta: se salta para no romper el streaming
                continue


# ---------------------------------------------------------------------------
# Construccion del modelo espacial
# ---------------------------------------------------------------------------
def build_tile_stacks(
    records, catalog
) -> Tuple[Dict[Tuple[int, int, int], List[Dict[str, Any]]], set]:
    """
    Agrupa registros de tipo 'tile' por (x, y, z) en pilas ordenadas.
    Devuelve (stacks, tile_positions) donde:
      - stacks: {(x,y,z): [{item_id, role, walkable, floorchange, count, name}, ...]}
      - tile_positions: set de (x, y) que tienen al menos un tile
    """
    stacks: Dict[Tuple[int, int, int], List[Dict[str, Any]]] = defaultdict(list)
    tile_positions: set = set()

    for rec in records:
        rtype = rec.get('type')
        if rtype == 'tile':
            x = rec.get('x')
            y = rec.get('y')
            z = rec.get('z', 0)
            if x is None or y is None:
                continue
            pos = (int(x), int(y), int(z))
            tile_positions.add((int(x), int(y)))

            item_id = rec.get('item_id', rec.get('ground_id'))
            count = int(rec.get('count', rec.get('item_count', 1)))
            props = item_props(catalog, item_id)

            stacks[pos].append(
                {
                    'item_id': item_id,
                    'count': count,
                    'role': props['role'],
                    'walkable': props['walkable'],
                    'floorchange': props['floorchange'],
                    'name': props['name'],
                }
            )
        elif rtype == 'item':
            # Registros sueltos de items: se indexan por item_id para referencia
            pass

    # Ordenar cada pila: ground primero, luego border/estructura, luego detail/light
    role_order = {
        'ground': 0, 'border': 1, 'transition': 2, 'structure_or_obstacle': 3,
        'container': 4, 'light_source': 5, 'detail': 6,
    }
    for pos in stacks:
        stacks[pos].sort(key=lambda e: (role_order.get(e['role'], 99), str(e['name'] or '')))

    return dict(stacks), tile_positions


def build_transitions(
    stacks: Dict[Tuple[int, int, int], List[Dict[str, Any]]],
    tile_positions: set,
) -> List[Dict[str, Any]]:
    """
    Detecta transiciones entre SQMs adyacentes (N/S/E/O) donde el ground
    cambia o hay floorchange. Cada registro es un par (origen, destino).
    """
    transitions: List[Dict[str, Any]] = []
    seen = set()

    # Ground de cada (x,y) = el primer elemento con role 'ground' de la pila en z=0
    ground_of: Dict[Tuple[int, int], Optional[str]] = {}
    for (x, y, z), entries in stacks.items():
        if z != 0:
            continue
        for e in entries:
            if e['role'] == 'ground':
                ground_of[(x, y)] = e['name']
                break

    directions = [(1, 0, 'east'), (-1, 0, 'west'), (0, 1, 'south'), (0, -1, 'north')]
    for (x, y) in tile_positions:
        g_origin = ground_of.get((x, y))
        for dx, dy, dir_name in directions:
            nx, ny = x + dx, y + dy
            if (nx, ny) not in tile_positions:
                continue
            g_dest = ground_of.get((nx, ny))
            key = tuple(sorted([(x, y), (nx, ny)]))
            if key in seen:
                continue
            seen.add(key)
            changed = g_origin != g_dest
            # floorchange en la pila de origen o destino
            fc_origin = None
            fc_dest = None
            for e in stacks.get((x, y, 0), []):
                if e['floorchange']:
                    fc_origin = e['floorchange']
            for e in stacks.get((nx, ny, 0), []):
                if e['floorchange']:
                    fc_dest = e['floorchange']
            if changed or fc_origin or fc_dest:
                transitions.append(
                    {
                        'from_x': x,
                        'from_y': y,
                        'to_x': nx,
                        'to_y': ny,
                        'direction': dir_name,
                        'ground_from': g_origin,
                        'ground_to': g_dest,
                        'floorchange_from': fc_origin,
                        'floorchange_to': fc_dest,
                        'is_transition': 1 if (changed or fc_origin or fc_dest) else 0,
                    }
                )

    return transitions


# ---------------------------------------------------------------------------
# Spatial motifs (ventanas 11x11, stride 8)
# ---------------------------------------------------------------------------
def build_spatial_motifs(
    stacks, tile_positions, transitions
) -> List[Dict[str, Any]]:
    """
    Genera ventanas 11x11 SQM con stride 8 sobre la grilla de tiles.
    Metricas: walkable_ratio, item_density, dominant_brushes, gameplay_tag,
    patch_compact_json.
    """
    if not tile_positions:
        return []

    xs = [p[0] for p in tile_positions]
    ys = [p[1] for p in tile_positions]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    # Indice de transiciones por (x,y) para consulta rapida
    trans_by_pos: Dict[Tuple[int, int], List[Dict[str, Any]]] = defaultdict(list)
    for t in transitions:
        trans_by_pos[(t['from_x'], t['from_y'])].append(t)

    motifs: List[Dict[str, Any]] = []
    motif_id = 0

    y = min_y
    while y <= max_y:
        x = min_x
        while x <= max_x:
            # Recolectar SQMs dentro de la ventana [x, x+10] x [y, y+10]
            window_cells: Dict[Tuple[int, int], List[Dict[str, Any]]] = {}
            total_items = 0
            walkable_cells = 0
            total_cells = 0
            brush_counts: Dict[str, int] = defaultdict(int)
            has_transition = False
            has_ground = False
            floorchanges: List[str] = []

            for wy in range(y, y + MOTIF_WINDOW):
                for wx in range(x, x + MOTIF_WINDOW):
                    cell_entries = []
                    cell_has_ground = False
                    cell_walkable = True
                    cell_item_count = 0
                    for (tx, ty, tz), entries in stacks.items():
                        if tz == 0 and tx == wx and ty == wy:
                            cell_entries = entries
                            break
                    if not cell_entries:
                        continue
                    total_cells += 1
                    for e in cell_entries:
                        total_items += e['count']
                        cell_item_count += e['count']
                        if e['role'] == 'ground':
                            cell_has_ground = True
                            has_ground = True
                            brush_counts[e['name'] or 'unknown'] += 1
                        if not e['walkable']:
                            cell_walkable = False
                        if e['floorchange']:
                            floorchanges.append(e['floorchange'])
                    if cell_walkable and cell_has_ground:
                        walkable_cells += 1

            if total_cells == 0:
                x += MOTIF_STRIDE
                continue

            walkable_ratio = walkable_cells / total_cells if total_cells else 0.0
            item_density = total_items / total_cells if total_cells else 0.0

            # Dominant brushes (top 3 por conteo)
            dominant = sorted(brush_counts.items(), key=lambda kv: kv[1], reverse=True)[:3]
            dominant_brushes = [b for b, _ in dominant]

            # Transiciones dentro de la ventana
            for wy in range(y, y + MOTIF_WINDOW):
                for wx in range(x, x + MOTIF_WINDOW):
                    if (wx, wy) in trans_by_pos:
                        has_transition = True
                        break
                if has_transition:
                    break

            # Gameplay tag
            if has_transition:
                gameplay_tag = 'transition_zone'
            elif walkable_ratio >= 0.8:
                gameplay_tag = 'open_area'
            elif walkable_ratio >= 0.4:
                gameplay_tag = 'corridor'
            else:
                gameplay_tag = 'obstructed'

            # patch_compact_json: representacion compacta de la ventana (sin espacios)
            patch_cells = []
            for wy in range(y, y + MOTIF_WINDOW):
                row = []
                for wx in range(x, x + MOTIF_WINDOW):
                    cell_entries = []
                    for (tx, ty, tz), entries in stacks.items():
                        if tz == 0 and tx == wx and ty == wy:
                            cell_entries = entries
                            break
                    if cell_entries:
                        top = cell_entries[0]
                        row.append(
                            {
                                'x': wx,
                                'y': wy,
                                'ground': top.get('name'),
                                'role': top.get('role'),
                                'walkable': top.get('walkable'),
                            }
                        )
                    else:
                        row.append({'x': wx, 'y': wy, 'ground': None, 'role': None, 'walkable': None})
                patch_cells.append(row)
            patch_compact_json = json.dumps(patch_cells, ensure_ascii=False, separators=(',', ':'))

            motifs.append(
                {
                    'motif_id': motif_id,
                    'origin_x': x,
                    'origin_y': y,
                    'window_size': MOTIF_WINDOW,
                    'stride': MOTIF_STRIDE,
                    'walkable_ratio': round(walkable_ratio, 4),
                    'item_density': round(item_density, 4),
                    'dominant_brushes': json.dumps(dominant_brushes, ensure_ascii=False),
                    'gameplay_tag': gameplay_tag,
                    'patch_compact_json': patch_compact_json,
                    'has_transition': 1 if has_transition else 0,
                    'floorchanges': json.dumps(sorted(set(floorchanges)), ensure_ascii=False),
                }
            )
            motif_id += 1
            x += MOTIF_STRIDE
        y += MOTIF_STRIDE

    return motifs


# ---------------------------------------------------------------------------
# Escritura SQLite
# ---------------------------------------------------------------------------
def write_sqlite(
    out_db: str,
    stacks,
    transitions,
    motifs,
) -> None:
    _guard_output_database(out_db)
    os.makedirs(os.path.dirname(out_db), exist_ok=True)
    if os.path.exists(out_db):
        os.remove(out_db)

    conn = sqlite3.connect(out_db)
    cur = conn.cursor()

    cur.execute('PRAGMA journal_mode=WAL')
    cur.execute('PRAGMA synchronous=NORMAL')

    # Tabla tile_stacks
    cur.execute(
        '''
        CREATE TABLE tile_stacks (
            stack_id INTEGER PRIMARY KEY AUTOINCREMENT,
            x INTEGER NOT NULL,
            y INTEGER NOT NULL,
            z INTEGER NOT NULL,
            item_id INTEGER NOT NULL,
            item_name TEXT,
            role TEXT NOT NULL,
            walkable INTEGER NOT NULL,
            floorchange TEXT,
            count INTEGER NOT NULL DEFAULT 1,
            stack_pos INTEGER NOT NULL DEFAULT 0,
            UNIQUE(x, y, z, stack_pos)
        )
        '''
    )
    cur.execute('CREATE INDEX idx_tile_stacks_xyz ON tile_stacks(x, y, z)')
    cur.execute('CREATE INDEX idx_tile_stacks_role ON tile_stacks(role)')

    stack_id = 0
    for (x, y, z), entries in stacks.items():
        for pos, e in enumerate(entries):
            stack_id += 1
            cur.execute(
                '''
                INSERT INTO tile_stacks
                    (x, y, z, item_id, item_name, role, walkable, floorchange, count, stack_pos)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    x, y, z,
                    e['item_id'], e['name'], e['role'],
                    1 if e['walkable'] else 0,
                    e['floorchange'], e['count'], pos,
                ),
            )

    # Tabla transitions
    cur.execute(
        '''
        CREATE TABLE transitions (
            transition_id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_x INTEGER NOT NULL,
            from_y INTEGER NOT NULL,
            to_x INTEGER NOT NULL,
            to_y INTEGER NOT NULL,
            direction TEXT NOT NULL,
            ground_from TEXT,
            ground_to TEXT,
            floorchange_from TEXT,
            floorchange_to TEXT,
            is_transition INTEGER NOT NULL DEFAULT 0
        )
        '''
    )
    cur.execute('CREATE INDEX idx_transitions_from ON transitions(from_x, from_y)')

    for t in transitions:
        cur.execute(
            '''
            INSERT INTO transitions
                (from_x, from_y, to_x, to_y, direction, ground_from, ground_to,
                 floorchange_from, floorchange_to, is_transition)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                t['from_x'], t['from_y'], t['to_x'], t['to_y'], t['direction'],
                t['ground_from'], t['ground_to'], t['floorchange_from'],
                t['floorchange_to'], t['is_transition'],
            ),
        )

    # Tabla spatial_motifs
    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS spatial_motifs (
            motif_id INTEGER PRIMARY KEY,
            origin_x INTEGER NOT NULL,
            origin_y INTEGER NOT NULL,
            window_size INTEGER NOT NULL,
            stride INTEGER NOT NULL,
            walkable_ratio REAL NOT NULL,
            item_density REAL NOT NULL,
            dominant_brushes TEXT NOT NULL,
            gameplay_tag TEXT NOT NULL,
            patch_compact_json TEXT NOT NULL,
            has_transition INTEGER NOT NULL DEFAULT 0,
            floorchanges TEXT NOT NULL DEFAULT '',
            human_verified INTEGER NOT NULL DEFAULT 0,
            preference_score REAL NOT NULL DEFAULT 1.0
        )
        '''
    )

    # Migración segura si la tabla ya existía sin las nuevas columnas
    existing_columns = {row[1] for row in cur.execute('PRAGMA table_info(spatial_motifs)').fetchall()}
    if 'human_verified' not in existing_columns:
        cur.execute('ALTER TABLE spatial_motifs ADD COLUMN human_verified INTEGER NOT NULL DEFAULT 0')
    if 'preference_score' not in existing_columns:
        cur.execute('ALTER TABLE spatial_motifs ADD COLUMN preference_score REAL NOT NULL DEFAULT 1.0')

    cur.execute('CREATE INDEX IF NOT EXISTS idx_motifs_origin ON spatial_motifs(origin_x, origin_y)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_motifs_tag ON spatial_motifs(gameplay_tag)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_motifs_pref ON spatial_motifs(preference_score DESC, human_verified DESC)')

    for m in motifs:
        cur.execute(
            '''
            INSERT INTO spatial_motifs
                (motif_id, origin_x, origin_y, window_size, stride,
                 walkable_ratio, item_density, dominant_brushes, gameplay_tag,
                 patch_compact_json, has_transition, floorchanges,
                 human_verified, preference_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                m['motif_id'], m['origin_x'], m['origin_y'], m['window_size'],
                m['stride'], m['walkable_ratio'], m['item_density'],
                m['dominant_brushes'], m['gameplay_tag'], m['patch_compact_json'],
                m['has_transition'], m['floorchanges'],
                m.get('human_verified', 0), m.get('preference_score', 1.0),
            ),
        )

    # Tabla human_deltas: historial de rechazos/correcciones del usuario
    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS human_deltas (
            delta_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            exported_at TEXT NOT NULL,
            x1 INTEGER NOT NULL, y1 INTEGER NOT NULL,
            x2 INTEGER NOT NULL, y2 INTEGER NOT NULL, z INTEGER NOT NULL,
            action_kind TEXT NOT NULL,
            before_ai_compact TEXT NOT NULL,
            after_human_compact TEXT NOT NULL,
            applied_to_motif INTEGER,  -- motif_id si se aplicó a un spatial_motif existente
            FOREIGN KEY (applied_to_motif) REFERENCES spatial_motifs(motif_id)
        )
        '''
    )
    cur.execute('CREATE INDEX IF NOT EXISTS idx_human_deltas_action ON human_deltas(action_kind)')
    cur.execute('CREATE INDEX IF NOT EXISTS idx_human_deltas_z ON human_deltas(z)')

    # Tabla virtual FTS5 sobre spatial_motifs (recrear si existe)
    cur.execute('DROP TABLE IF EXISTS spatial_motifs_fts')
    cur.execute(
        '''
        CREATE VIRTUAL TABLE spatial_motifs_fts USING fts5(
            motif_id UNINDEXED,
            gameplay_tag,
            dominant_brushes,
            content='spatial_motifs',
            content_rowid='motif_id'
        )
        '''
    )

    # Poblar FTS con los motivos existentes
    cur.execute('SELECT motif_id, gameplay_tag, dominant_brushes FROM spatial_motifs')
    for row in cur.fetchall():
        cur.execute(
            'INSERT INTO spatial_motifs_fts (motif_id, gameplay_tag, dominant_brushes) VALUES (?, ?, ?)',
            row,
        )

    # Reconstruir índice FTS para garantizar consistencia con la tabla de contenido
    cur.execute("INSERT INTO spatial_motifs_fts(spatial_motifs_fts) VALUES('rebuild')")

    # --- Aplicar deltas humanos (Fase 11) ---
    # 1. Penalizar motivos originales rechazados (ai_undo_rejection -> preference_score 0.3)
    cur.execute(
        '''
        UPDATE spatial_motifs
        SET preference_score = 0.3
        WHERE motif_id IN (
            SELECT applied_to_motif FROM human_deltas
            WHERE action_kind = 'ai_undo_rejection' AND applied_to_motif IS NOT NULL
        )
        '''
    )

    # 2. Insertar nuevos motivos verificados por humano desde after_human_compact
    cur.execute(
        '''
        SELECT delta_id, x1, y1, x2, y2, z, after_human_compact, applied_to_motif
        FROM human_deltas
        WHERE action_kind = 'ai_undo_rejection' AND after_human_compact IS NOT NULL
        '''
    )
    next_motif_id = cur.execute('SELECT COALESCE(MAX(motif_id), 0) + 1 FROM spatial_motifs').fetchone()[0]
    for delta_id, x1, y1, x2, y2, z, after_human_compact, applied_to_motif in cur.fetchall():
        # Calcular métricas del parche humano
        try:
            patch = json.loads(after_human_compact)
        except (json.JSONDecodeError, TypeError):
            patch = []
        walkable_count = sum(1 for c in patch if c.get('walkable'))
        total_cells = len(patch) if patch else 1
        walkable_ratio = walkable_count / total_cells if total_cells else 0.0
        item_density = sum(c.get('item_count', 0) for c in patch) / total_cells if total_cells else 0.0

        # Determinar gameplay_tag
        if walkable_ratio >= 0.8:
            gameplay_tag = 'open_area'
        elif walkable_ratio >= 0.4:
            gameplay_tag = 'corridor'
        else:
            gameplay_tag = 'obstructed'

        dominant_brushes = json.dumps(['human_verified'], ensure_ascii=False)
        patch_compact = after_human_compact

        cur.execute(
            '''
            INSERT INTO spatial_motifs
                (motif_id, origin_x, origin_y, window_size, stride,
                 walkable_ratio, item_density, dominant_brushes, gameplay_tag,
                 patch_compact_json, has_transition, floorchanges,
                 human_verified, preference_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                next_motif_id, x1, y1, 11, 8,
                walkable_ratio, item_density, dominant_brushes, gameplay_tag,
                patch_compact, 0, '',
                1, 2.5,
            ),
        )
        next_motif_id += 1

    conn.commit()
    conn.close()


def apply_human_deltas_to_sqlite(
    jsonl_path: str = DEFAULT_JSONL_PATH,
    out_db: str = DEFAULT_OUT_DB,
) -> Dict[str, int]:
    """Procesa human_feedback.jsonl y aplica los deltas a la base SQLite.

    Lee los registros pendientes de human_feedback.jsonl, los inserta en
    la tabla human_deltas y promueve los parches corregidos por humano como
    nuevos spatial_motifs con human_verified=1 y preference_score=2.5.

    Args:
        jsonl_path: Ruta al archivo human_feedback.jsonl.
        out_db: Ruta a la base de datos SQLite.

    Returns:
        Diccionario con estadísticas del proceso.
    """
    import json as _json

    stats = {'deltas_read': 0, 'deltas_inserted': 0, 'motifs_promoted': 0}

    if not os.path.exists(jsonl_path):
        return stats

    conn = sqlite3.connect(out_db)
    cur = conn.cursor()

    # Asegurar que la tabla human_deltas existe
    cur.execute(
        '''
        CREATE TABLE IF NOT EXISTS human_deltas (
            delta_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            exported_at TEXT NOT NULL,
            x1 INTEGER NOT NULL, y1 INTEGER NOT NULL,
            x2 INTEGER NOT NULL, y2 INTEGER NOT NULL, z INTEGER NOT NULL,
            action_kind TEXT NOT NULL,
            before_ai_compact TEXT NOT NULL,
            after_human_compact TEXT NOT NULL,
            applied_to_motif INTEGER,
            FOREIGN KEY (applied_to_motif) REFERENCES spatial_motifs(motif_id)
        )
        '''
    )

    # Leer JSONL e insertar deltas no procesados
    existing_ids = {
        row[0] for row in cur.execute('SELECT delta_id FROM human_deltas').fetchall()
    }

    with open(jsonl_path, 'r', encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                rec = _json.loads(line)
            except _json.JSONDecodeError:
                continue
            if rec.get('type') != 'human_preference_delta':
                continue
            delta_id = rec.get('delta_id')
            if delta_id in existing_ids:
                continue
            stats['deltas_read'] += 1

            tr = rec.get('tile_range', {})
            cur.execute(
                '''
                INSERT INTO human_deltas
                    (delta_id, source, exported_at, x1, y1, x2, y2, z,
                     action_kind, before_ai_compact, after_human_compact)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    delta_id, rec.get('source', ''), rec.get('exported_at', ''),
                    tr.get('x1', 0), tr.get('y1', 0), tr.get('x2', 0),
                    tr.get('y2', 0), tr.get('z', 0),
                    rec.get('action_kind', 'manual_edit'),
                    rec.get('before_ai_compact', '{}'),
                    rec.get('after_human_compact', '{}'),
                ),
            )
            stats['deltas_inserted'] += 1

    conn.commit()
    conn.close()

    # Ahora aplicar los deltas (penalizar originales + promover parches humanos)
    # Re-abrir para aplicar cambios
    conn = sqlite3.connect(out_db)
    cur = conn.cursor()

    # Penalizar motivos originales rechazados
    cur.execute(
        '''
        UPDATE spatial_motifs
        SET preference_score = 0.3
        WHERE motif_id IN (
            SELECT applied_to_motif FROM human_deltas
            WHERE action_kind = 'ai_undo_rejection' AND applied_to_motif IS NOT NULL
        )
        '''
    )

    # Insertar nuevos motivos verificados por humano
    cur.execute(
        '''
        SELECT delta_id, x1, y1, x2, y2, z, after_human_compact
        FROM human_deltas
        WHERE action_kind = 'ai_undo_rejection' AND after_human_compact IS NOT NULL
        '''
    )
    next_motif_id = cur.execute('SELECT COALESCE(MAX(motif_id), 0) + 1 FROM spatial_motifs').fetchone()[0]
    for delta_id, x1, y1, x2, y2, z, after_human_compact in cur.fetchall():
        try:
            patch = _json.loads(after_human_compact)
        except (_json.JSONDecodeError, TypeError):
            patch = []
        walkable_count = sum(1 for c in patch if c.get('walkable'))
        total_cells = len(patch) if patch else 1
        walkable_ratio = walkable_count / total_cells if total_cells else 0.0
        item_density = sum(c.get('item_count', 0) for c in patch) / total_cells if total_cells else 0.0

        if walkable_ratio >= 0.8:
            gameplay_tag = 'open_area'
        elif walkable_ratio >= 0.4:
            gameplay_tag = 'corridor'
        else:
            gameplay_tag = 'obstructed'

        dominant_brushes = _json.dumps(['human_verified'], ensure_ascii=False)

        cur.execute(
            '''
            INSERT INTO spatial_motifs
                (motif_id, origin_x, origin_y, window_size, stride,
                 walkable_ratio, item_density, dominant_brushes, gameplay_tag,
                 patch_compact_json, has_transition, floorchanges,
                 human_verified, preference_score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                next_motif_id, x1, y1, 11, 8,
                walkable_ratio, item_density, dominant_brushes, gameplay_tag,
                after_human_compact, 0, '',
                1, 2.5,
            ),
        )
        stats['motifs_promoted'] += 1
        next_motif_id += 1

    conn.commit()
    conn.close()
    return stats


# ---------------------------------------------------------------------------
# Orquestacion principal
# ---------------------------------------------------------------------------
def enrich(
    jsonl_paths: List[str],
    catalog_path: str = DEFAULT_CATALOG,
    out_db: str = DEFAULT_OUT_DB,
) -> Dict[str, int]:
    catalog = load_catalog(catalog_path)

    # Leer todos los registros en streaming (un archivo a la vez)
    all_records = []
    for jp in jsonl_paths:
        for rec in iter_jsonl_records(jp):
            all_records.append(rec)

    stacks, tile_positions = build_tile_stacks(all_records, catalog)
    transitions = build_transitions(stacks, tile_positions)
    motifs = build_spatial_motifs(stacks, tile_positions, transitions)

    write_sqlite(out_db, stacks, transitions, motifs)

    return {
        'records': len(all_records),
        'stacks': len(stacks),
        'transitions': len(transitions),
        'motifs': len(motifs),
    }


def main():
    parser = argparse.ArgumentParser(
        description='Enriquece JSONL crudo a SQLite semantico (tile_stacks, transitions, spatial_motifs + FTS5)'
    )
    parser.add_argument('jsonl', nargs='+', help='Archivo(s) .jsonl de entrada')
    parser.add_argument('--catalog', default=DEFAULT_CATALOG, help='Ruta a APPEARANCE_ITEM_CATALOG.json')
    parser.add_argument('--out', default=DEFAULT_OUT_DB, help='Base de datos SQLite de salida')
    args = parser.parse_args()

    stats = enrich(args.jsonl, args.catalog, args.out)
    print('Enriquecimiento completado:')
    for k, v in stats.items():
        print(f'  {k}: {v}')
    print(f'Salida: {args.out}')


if __name__ == '__main__':
    main()
