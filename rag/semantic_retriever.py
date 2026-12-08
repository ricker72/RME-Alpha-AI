#!/usr/bin/env python3
# rag/semantic_retriever.py
#
# Enrutador RAG adaptativo por tamanio de modelo.
#
# Consulta spatial_motifs_fts (tabla virtual FTS5) de
# exports/planner_knowledge/RME_PLANNER_KNOWLEDGE.sqlite3 y adapta el
# formato de salida segun el parametro model_tier:
#
#   - tier="light" (Ollama local):
#       Maximo 2 spatial_motifs en formato ultra-compacto:
#         summary + patch_compact_json (sin espacios).
#
#   - tier="coding" (DeepSeek / Qwen):
#       Hasta 4 spatial_motifs + reglas de pinceles de materials.xml.
#
#   - tier="multimodal_macro" (Nemotron 3.5 Super VL):
#       Hasta 15 spatial_motifs de la zona + lista completa de transitions
#       para planificacion de flujo (loops de caza / jerarquia urbana).

from __future__ import annotations

import json
import os
import sqlite3
import sys
import xml.etree.ElementTree as ET
from typing import Any, Dict, List, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_DB_PATH = os.environ.get('RME_PLANNER_DB') or os.path.join(
    WORKSPACE_ROOT, 'exports', 'planner_knowledge', 'RME_PLANNER_LEARNED.sqlite3'
)
DEFAULT_MATERIALS_DIR = os.path.join(WORKSPACE_ROOT, 'resources', 'materials')

# Limites maximos de spatial_motifs por tier
TIER_LIMITS: Dict[str, int] = {
    'light': 2,
    'coding': 4,
    'multimodal_macro': 15,
}

VALID_TIERS = tuple(TIER_LIMITS.keys())


class AdaptiveContextRetriever:
    """Retriever RAG adaptativo.

    Consulta la tabla virtual FTS5 `spatial_motifs_fts` y adapta la salida
    al tamano del modelo destino segun `model_tier`.
    """

    def __init__(self, db_path: Optional[str] = None, materials_dir: Optional[str] = None):
        self.db_path = db_path or DEFAULT_DB_PATH
        self.materials_dir = materials_dir or DEFAULT_MATERIALS_DIR
        self._brush_rules: Optional[Dict[str, Any]] = None
        self._conn: Optional[sqlite3.Connection] = None

    # ------------------------------------------------------------------
    # Conexion SQLite
    # ------------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        if self._conn is None:
            if not os.path.exists(self.db_path):
                raise FileNotFoundError(
                    f'Base de conocimiento no encontrada: {self.db_path}'
                )
            self._conn = sqlite3.connect(self.db_path)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> 'AdaptiveContextRetriever':
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Reglas de pinceles (materials.xml) — usadas solo por tier "coding"
    # ------------------------------------------------------------------
    def _load_brush_rules(self) -> Dict[str, Any]:
        if self._brush_rules is not None:
            return self._brush_rules

        rules: Dict[str, Any] = {'brushes': [], 'borders': [], 'tilesets': []}
        materials_dir = self.materials_dir

        brushs_xml = os.path.join(materials_dir, 'brushs.xml')
        if os.path.exists(brushs_xml):
            rules['brushes'] = self._parse_brush_file(brushs_xml)

        borders_xml = os.path.join(materials_dir, 'borders.xml')
        if os.path.exists(borders_xml):
            rules['borders'] = self._parse_border_file(borders_xml)

        tilesets_xml = os.path.join(materials_dir, 'tilesets.xml')
        if os.path.exists(tilesets_xml):
            rules['tilesets'] = self._parse_tileset_file(tilesets_xml)

        self._brush_rules = rules
        return rules

    def _parse_brush_file(self, path: str) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        try:
            tree = ET.parse(path)
            root = tree.getroot()
            for include in root.findall('include'):
                inc_file = include.get('file')
                if inc_file:
                    inc_path = os.path.join(os.path.dirname(path), inc_file)
                    if os.path.exists(inc_path):
                        result.extend(self._parse_brush_file(inc_path))
            for brush in root.findall('brush'):
                result.append({
                    'name': brush.get('name'),
                    'type': brush.get('type'),
                    'lookid': brush.get('lookid'),
                    'draggable': brush.get('draggable'),
                    'on_blocking': brush.get('on_blocking'),
                    'thickness': brush.get('thickness'),
                    'items': [i.get('id') for i in brush.findall('item')],
                })
        except ET.ParseError:
            pass
        return result

    def _parse_border_file(self, path: str) -> List[Dict[str, Any]]:
        result: List[Dict[str, Any]] = []
        try:
            tree = ET.parse(path)
            root = tree.getroot()
            for include in root.findall('include'):
                inc_file = include.get('file')
                if inc_file:
                    inc_path = os.path.join(os.path.dirname(path), inc_file)
                    if os.path.exists(inc_path):
                        result.extend(self._parse_border_file(inc_path))
        except ET.ParseError:
            pass
        return result

    def _parse_tileset_file(self, path: str) -> List[str]:
        result: List[str] = []
        try:
            tree = ET.parse(path)
            root = tree.getroot()
            for include in root.findall('include'):
                inc_file = include.get('file')
                if inc_file:
                    inc_path = os.path.join(os.path.dirname(path), inc_file)
                    if os.path.exists(inc_path):
                        result.extend(self._parse_tileset_file(inc_path))
        except ET.ParseError:
            pass
        return result

    # ------------------------------------------------------------------
    # Consulta FTS5 sobre spatial_motifs_fts
    # ------------------------------------------------------------------
    def _query_fts(
        self,
        query: str,
        limit: int,
        zone_x: Optional[int] = None,
        zone_y: Optional[int] = None,
        zone_w: Optional[int] = None,
        zone_h: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        conn = self._connect()
        cur = conn.cursor()

        fts_query = query.strip() if query and query.strip() else '*'

        rows: List[Dict[str, Any]] = []
        try:
            cur.execute(
                '''
                SELECT m.motif_id, m.origin_x, m.origin_y, m.window_size, m.stride,
                       m.walkable_ratio, m.item_density, m.dominant_brushes,
                       m.gameplay_tag, m.patch_compact_json, m.has_transition,
                       m.floorchanges, m.human_verified, m.preference_score
                FROM spatial_motifs_fts fts
                JOIN spatial_motifs m ON m.motif_id = fts.motif_id
                WHERE spatial_motifs_fts MATCH ?
                ORDER BY m.preference_score DESC, m.human_verified DESC, m.motif_id
                LIMIT ?
                ''',
                (fts_query, limit),
            )
            rows = [dict(r) for r in cur.fetchall()]
        except sqlite3.OperationalError:
            # Fallback si la consulta FTS tiene sintaxis invalida
            cur.execute(
                '''
                SELECT motif_id, origin_x, origin_y, window_size, stride,
                       walkable_ratio, item_density, dominant_brushes,
                       gameplay_tag, patch_compact_json, has_transition,
                       floorchanges, human_verified, preference_score
                FROM spatial_motifs
                WHERE gameplay_tag LIKE ? OR dominant_brushes LIKE ?
                ORDER BY preference_score DESC, human_verified DESC, motif_id
                LIMIT ?
                ''',
                (f'%{query}%', f'%{query}%', limit),
            )
            rows = [dict(r) for r in cur.fetchall()]

        # Filtro por zona (ventana de interes) si se provee
        if zone_x is not None and zone_y is not None and zone_w is not None and zone_h is not None:
            rows = [
                r for r in rows
                if zone_x <= r['origin_x'] < zone_x + zone_w
                and zone_y <= r['origin_y'] < zone_y + zone_h
            ]

        return rows

    # ------------------------------------------------------------------
    # Formateadores por tier
    # ------------------------------------------------------------------
    def _format_light(self, motifs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Ultra-compacto para modelos pequeños (Ollama 7B-14B).

        Cada resultado contiene solo: motif_id, origin_x, origin_y, summary,
        patch_compact_json (sin espacios).
        """
        out: List[Dict[str, Any]] = []
        for m in motifs:
            summary = (
                f"{m['gameplay_tag']} | walkable {m['walkable_ratio']} | "
                f"density {m['item_density']} | trans {m['has_transition']}"
            )
            patch_raw = m.get('patch_compact_json') or '{}'
            try:
                patch_obj = json.loads(patch_raw)
                patch_compact = json.dumps(patch_obj, separators=(',', ':'))
            except (json.JSONDecodeError, TypeError):
                patch_compact = '{}'
            human_tag = ' [VERIFIED HUMAN STYLE]' if m.get('human_verified') else ''
            out.append({
                'motif_id': m['motif_id'],
                'origin_x': m['origin_x'],
                'origin_y': m['origin_y'],
                'summary': summary + human_tag,
                'patch_compact_json': patch_compact,
                'human_verified': bool(m.get('human_verified')),
                'preference_score': m.get('preference_score', 1.0),
            })
        return out

    def _format_coding(self, motifs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Para modelos de code (DeepSeek / Qwen).

        Hasta 4 spatial_motifs con campos estructurados + reglas de pinceles
        de materials.xml como ultimo elemento (_brush_rules).
        """
        brush_rules = self._load_brush_rules()
        out: List[Dict[str, Any]] = []
        for m in motifs:
            human_tag = ' [VERIFIED HUMAN STYLE]' if m.get('human_verified') else ''
            out.append({
                'motif_id': m['motif_id'],
                'origin_x': m['origin_x'],
                'origin_y': m['origin_y'],
                'walkable_ratio': m['walkable_ratio'],
                'item_density': m['item_density'],
                'dominant_brushes': self._json_list(m.get('dominant_brushes')),
                'gameplay_tag': m['gameplay_tag'] + human_tag,
                'has_transition': m['has_transition'],
                'floorchanges': self._json_list(m.get('floorchanges')),
                'patch_compact_json': m.get('patch_compact_json') or '{}',
                'human_verified': bool(m.get('human_verified')),
                'preference_score': m.get('preference_score', 1.0),
            })
        out.append({'_brush_rules': brush_rules})
        return out

    def _format_multimodal_macro(
        self,
        motifs: List[Dict[str, Any]],
        zone_x: Optional[int],
        zone_y: Optional[int],
        zone_w: Optional[int],
        zone_h: Optional[int],
    ) -> Dict[str, Any]:
        """Para Nemotron 3.5 Super VL (ventana 1M tokens).

        Hasta 15 spatial_motifs de la zona + lista completa de transitions
        para planificacion de flujo (loops de caza / jerarquia urbana).
        """
        conn = self._connect()
        cur = conn.cursor()

        if zone_x is not None and zone_y is not None and zone_w is not None and zone_h is not None:
            cur.execute(
                '''
                SELECT transition_id, from_x, from_y, to_x, to_y, direction,
                       ground_from, ground_to, floorchange_from, floorchange_to,
                       is_transition
                FROM transitions
                WHERE from_x BETWEEN ? AND ? AND from_y BETWEEN ? AND ?
                ORDER BY transition_id
                ''',
                (zone_x, zone_x + zone_w - 1, zone_y, zone_y + zone_h - 1),
            )
        else:
            cur.execute(
                '''
                SELECT transition_id, from_x, from_y, to_x, to_y, direction,
                       ground_from, ground_to, floorchange_from, floorchange_to,
                       is_transition
                FROM transitions
                ORDER BY transition_id
                '''
            )
        transitions = [dict(r) for r in cur.fetchall()]

        motifs_out: List[Dict[str, Any]] = []
        for m in motifs:
            human_tag = ' [VERIFIED HUMAN STYLE]' if m.get('human_verified') else ''
            motifs_out.append({
                'motif_id': m['motif_id'],
                'origin_x': m['origin_x'],
                'origin_y': m['origin_y'],
                'walkable_ratio': m['walkable_ratio'],
                'item_density': m['item_density'],
                'dominant_brushes': self._json_list(m.get('dominant_brushes')),
                'gameplay_tag': m['gameplay_tag'] + human_tag,
                'has_transition': m['has_transition'],
                'floorchanges': self._json_list(m.get('floorchanges')),
                'patch_compact_json': m.get('patch_compact_json') or '{}',
                'human_verified': bool(m.get('human_verified')),
                'preference_score': m.get('preference_score', 1.0),
            })

        return {
            'motifs': motifs_out,
            'transitions': transitions,
            'transition_count': len(transitions),
            'zone': {
                'x': zone_x,
                'y': zone_y,
                'w': zone_w,
                'h': zone_h,
            } if all(v is not None for v in [zone_x, zone_y, zone_w, zone_h]) else None,
        }

    @staticmethod
    def _json_list(value: Optional[str]) -> List[Any]:
        if not value:
            return []
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except (json.JSONDecodeError, TypeError):
            return []

    # ------------------------------------------------------------------
    # Estadísticas abstractas de bioma (Fase 13)
    # ------------------------------------------------------------------
    def _get_biome_stats(
        self, biome: Optional[str] = None
    ) -> Dict[str, Any]:
        """Consulta las 8 tablas estadísticas abstractas para un bioma.

        Devuelve un diccionario con los resúmenes de cada tabla, listo para
        inyectar como contexto en el prompt del modelo.
        """
        conn = self._connect()
        cur = conn.cursor()

        stats: Dict[str, Any] = {'biome': biome or 'default'}

        # 1. region_style_vectors
        try:
            cur.execute(
                '''
                SELECT dominant_ground, secondary_ground, ground_ratio,
                       water_lava_ratio, cliff_wall_ratio, walkable_mean
                FROM region_style_vectors WHERE biome = ?
                ''',
                (biome or 'default',),
            )
            row = cur.fetchone()
            if row:
                stats['region_style'] = {
                    'dominant_ground': row[0],
                    'secondary_ground': row[1],
                    'ground_ratio': row[2],
                    'water_lava_ratio': row[3],
                    'cliff_wall_ratio': row[4],
                    'walkable_mean': row[5],
                }
        except sqlite3.OperationalError:
            pass

        # 2. road_graph_patterns
        try:
            cur.execute(
                '''
                SELECT road_brush, typical_width, curve_frequency,
                       intersection_spacing
                FROM road_graph_patterns WHERE biome = ?
                ''',
                (biome or 'default',),
            )
            row = cur.fetchone()
            if row:
                stats['road_pattern'] = {
                    'road_brush': row[0],
                    'typical_width': row[1],
                    'curve_frequency': row[2],
                    'intersection_spacing': row[3],
                }
        except sqlite3.OperationalError:
            pass

        # 3. building_footprints
        try:
            cur.execute(
                '''
                SELECT avg_width, avg_height, min_spacing_tiles,
                       door_item_ids_json, interior_brush
                FROM building_footprints WHERE biome = ?
                ''',
                (biome or 'default',),
            )
            row = cur.fetchone()
            if row:
                stats['building_footprint'] = {
                    'avg_width': row[0],
                    'avg_height': row[1],
                    'min_spacing_tiles': row[2],
                    'door_item_ids': self._json_list(row[3]),
                    'interior_brush': row[4],
                }
        except sqlite3.OperationalError:
            pass

        # 4. transition_edges
        try:
            cur.execute(
                '''
                SELECT from_brush, to_brush, border_item_ids_json, frequency
                FROM transition_edges WHERE from_brush IS NOT NULL
                ORDER BY frequency DESC LIMIT 10
                ''',
            )
            rows = cur.fetchall()
            if rows:
                stats['transition_edges'] = [
                    {
                        'from_brush': r[0], 'to_brush': r[1],
                        'border_item_ids': self._json_list(r[2]),
                        'frequency': r[3],
                    }
                    for r in rows
                ]
        except sqlite3.OperationalError:
            pass

        # 5. decoration_density
        try:
            cur.execute(
                '''
                SELECT macro_items_per_16x16, micro_doodads_per_16x16,
                       clumping_factor
                FROM decoration_density WHERE biome = ?
                ''',
                (biome or 'default',),
            )
            row = cur.fetchone()
            if row:
                stats['decoration_density'] = {
                    'macro_items_per_16x16': row[0],
                    'micro_doodads_per_16x16': row[1],
                    'clumping_factor': row[2],
                }
        except sqlite3.OperationalError:
            pass

        # 6. spawn_contexts
        try:
            cur.execute(
                '''
                SELECT monster_name, avg_bfs_distance_from_entrance,
                       typical_pack_size, role_tag
                FROM spawn_contexts WHERE biome = ?
                ''',
                (biome or 'default',),
            )
            rows = cur.fetchall()
            if rows:
                stats['spawn_contexts'] = [
                    {
                        'monster_name': r[0],
                        'avg_bfs_distance_from_entrance': r[1],
                        'typical_pack_size': r[2],
                        'role_tag': r[3],
                    }
                    for r in rows
                ]
        except sqlite3.OperationalError:
            pass

        # 7. verticality_patterns
        try:
            cur.execute(
                '''
                SELECT transition_item_id, mechanism, landing_clearance_sqms
                FROM verticality_patterns WHERE biome = ?
                ''',
                (biome or 'default',),
            )
            rows = cur.fetchall()
            if rows:
                stats['verticality_patterns'] = [
                    {
                        'transition_item_id': r[0],
                        'mechanism': r[1],
                        'landing_clearance_sqms': r[2],
                    }
                    for r in rows
                ]
        except sqlite3.OperationalError:
            pass

        # 8. landmark_patterns
        try:
            cur.execute(
                '''
                SELECT kind, typical_footprint, required_features_json
                FROM landmark_patterns
                ''',
            )
            rows = cur.fetchall()
            if rows:
                stats['landmark_patterns'] = [
                    {
                        'kind': r[0],
                        'typical_footprint': r[1],
                        'required_features': self._json_list(r[2]),
                    }
                    for r in rows
                ]
        except sqlite3.OperationalError:
            pass

        return stats

    def _biome_stats_summary(self, biome: Optional[str] = None) -> str:
        """Genera un resumen de texto de las estadísticas del bioma."""
        stats = self._get_biome_stats(biome)
        lines: List[str] = []

        rs = stats.get('region_style', {})
        if rs:
            lines.append(
                f"Suelo dominante: {rs.get('dominant_ground', 'N/A')} "
                f"(ratio {rs.get('ground_ratio', 0):.2f}), "
                f"secundario: {rs.get('secondary_ground', 'N/A')}, "
                f"agua/lava: {rs.get('water_lava_ratio', 0):.2f}, "
                f"acantilado/muro: {rs.get('cliff_wall_ratio', 0):.2f}, "
                f"caminable: {rs.get('walkable_mean', 0):.2f}"
            )

        rp = stats.get('road_pattern', {})
        if rp:
            lines.append(
                f"Camino típico: {rp.get('road_brush', 'N/A')} "
                f"ancho {rp.get('typical_width', 0):.1f} SQMs, "
                f"frecuencia de curvas {rp.get('curve_frequency', 0):.2f}, "
                f"espacio entre intersecciones {rp.get('intersection_spacing', 0):.1f}"
            )

        bf = stats.get('building_footprint', {})
        if bf:
            lines.append(
                f"Edificio: ancho {bf.get('avg_width', 0):.1f} x alto "
                f"{bf.get('avg_height', 0):.1f} SQMs, separación mínima "
                f"{bf.get('min_spacing_tiles', 0)} SQMs, pincel interior "
                f"{bf.get('interior_brush', 'N/A')}"
            )

        te = stats.get('transition_edges', [])
        if te:
            top = te[0]
            lines.append(
                f"Transición principal: {top.get('from_brush', 'N/A')} -> "
                f"{top.get('to_brush', 'N/A')} (frecuencia {top.get('frequency', 0)})"
            )

        dd = stats.get('decoration_density', {})
        if dd:
            lines.append(
                f"Decoración: {dd.get('macro_items_per_16x16', 0)} items macro "
                f"y {dd.get('micro_doodads_per_16x16', 0)} micro por 16x16, "
                f"agrupamiento {dd.get('clumping_factor', 0):.2f}"
            )

        sc = stats.get('spawn_contexts', [])
        if sc:
            spawns = ', '.join(
                f"{s['monster_name']} ({s['role_tag']}, pack {s['typical_pack_size']})"
                for s in sc[:3]
            )
            lines.append(f"Spawns: {spawns}")

        vp = stats.get('verticality_patterns', [])
        if vp:
            vps = ', '.join(
                f"item {v['transition_item_id']} ({v['mechanism']}, clearance "
                f"{v['landing_clearance_sqms']} SQMs)"
                for v in vp[:3]
            )
            lines.append(f"Transiciones verticales: {vps}")

        lp = stats.get('landmark_patterns', [])
        if lp:
            lps = ', '.join(
                f"{l['kind']} (footprint {l['typical_footprint']:.1f})"
                for l in lp[:3]
            )
            lines.append(f"Landmarks: {lps}")

        return ' | '.join(lines) if lines else 'Sin estadísticas de bioma disponibles'

    # ------------------------------------------------------------------
    # API principal
    # ------------------------------------------------------------------
    def retrieve(
        self,
        query: str,
        model_tier: str = 'light',
        limit: Optional[int] = None,
        zone_x: Optional[int] = None,
        zone_y: Optional[int] = None,
        zone_w: Optional[int] = None,
        zone_h: Optional[int] = None,
        biome: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Consulta spatial_motifs_fts y adapta el resultado al model_tier.

        Args:
            query: Texto de busqueda FTS5 (ej. 'open_area', 'corridor',
                   'transition_zone').
            model_tier: 'light' | 'coding' | 'multimodal_macro'.
            limit: Limite manual de resultados (sobrescribe el del tier).
            zone_x, zone_y, zone_w, zone_h: Zona de interes para filtrar motifs.
            biome: Bioma para inyectar estadísticas abstractas (ej. 'dragon_lair').

        Returns:
            Diccionario con 'tier', 'query', 'count', 'results' y campos
            extras segun el tier, incluyendo 'biome_stats' si se provee biome.
        """
        if model_tier not in TIER_LIMITS:
            raise ValueError(
                f"model_tier invalido: {model_tier}. Validos: {list(VALID_TIERS)}"
            )

        effective_limit = limit if limit is not None else TIER_LIMITS[model_tier]

        motifs = self._query_fts(
            query, effective_limit, zone_x, zone_y, zone_w, zone_h
        )
        motifs = motifs[:effective_limit]

        result: Dict[str, Any] = {
            'tier': model_tier,
            'query': query,
            'count': len(motifs),
        }

        # Inyectar resumen estadístico del bioma si se provee
        if biome:
            result['biome'] = biome
            result['biome_stats'] = self._get_biome_stats(biome)
            result['biome_stats_summary'] = self._biome_stats_summary(biome)

        if model_tier == 'light':
            result['results'] = self._format_light(motifs)
        elif model_tier == 'coding':
            result['results'] = self._format_coding(motifs)
        elif model_tier == 'multimodal_macro':
            macro = self._format_multimodal_macro(
                motifs, zone_x, zone_y, zone_w, zone_h
            )
            result.update(macro)
            result['results'] = macro['motifs']

        return result


def quick_retrieve(
    query: str,
    model_tier: str = 'light',
    db_path: Optional[str] = None,
    biome: Optional[str] = None,
    **kwargs: Any,
) -> Dict[str, Any]:
    """Funcion de conveniencia: abre, consulta y cierra el retriever."""
    with AdaptiveContextRetriever(db_path=db_path) as retriever:
        return retriever.retrieve(
            query, model_tier=model_tier, biome=biome, **kwargs
        )


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(description='AdaptiveContextRetriever CLI')
    parser.add_argument('query', help='Consulta FTS5')
    parser.add_argument('--tier', default='light', choices=list(VALID_TIERS))
    parser.add_argument('--db', default=None, help='Ruta a la base SQLite')
    args = parser.parse_args()

    with AdaptiveContextRetriever(db_path=args.db) as r:
        out = r.retrieve(args.query, model_tier=args.tier)
    print(json.dumps(out, ensure_ascii=False, indent=1))
