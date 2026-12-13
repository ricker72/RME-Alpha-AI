# scripts/db_to_dataset.py
# Pipeline: SQLite (chunks, biomas) -> dataset.jsonl (ChatML)
#
# Pasos:
#   Paso 1: ID->Brush (usando rme_alpha.brushes_catalog)
#   Paso 2: Reverse-prompt (usando rme_alpha.prompt_templates)
#   Paso 3: Export JSONL (formato ChatML)

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from typing import Optional, Dict, Any, List


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rme_alpha.brushes_catalog import BrushesCatalog, UNVERIFIED
from rme_alpha.prompt_templates import generate_prompt_from_chunk


DEFAULT_DB_PATHS = [
    'resources/materials/materials.db',
    'resources/data-15.33/materials.db',
    'resources/data-15.30/materials.db',
]

DEFAULT_OUTPUT = 'dataset.jsonl'

SYSTEM_PROMPT = (
    'Eres el agente de RME Alpha AI. Traduce peticiones de mapeo a RME-DSL-1.0 '
    'usando exclusivamente brushes, tilesets y herramientas certificadas del pack activo.'
)


def resolve_db_path(db_path: Optional[str]) -> str:
    """Resuelve la ruta a materials.db."""
    if db_path and os.path.exists(db_path):
        return db_path
    for candidate in DEFAULT_DB_PATHS:
        if os.path.exists(candidate):
            return candidate
    raise FileNotFoundError(
        'No se encontro materials.db: ' + str(DEFAULT_DB_PATHS)
    )


def load_chunks(db_path: str) -> List[Dict[str, Any]]:
    """Carga chunks desde la base de datos SQLite.

    Esta es una funcion esqueleto. La implementacion real depende del
    esquema concreto de tablas chunks/biomes que se confirme en T00.
    """
    # TODO: Implementar consulta real una vez confirmado el esquema de chunks/biomes
    return []


def step1_id_to_brush(chunks: List[Dict[str, Any]], catalog: BrushesCatalog) -> List[Dict[str, Any]]:
    """Paso 1: Traduce item_ids a brushes usando el catalogo inverso.

    Para cada chunk, resuelve los item_ids de sus elementos a (brush_name, brush_type)
    usando BrushesCatalog. Ítems sin brush se marcan como UNVERIFIED/RAW.
    """
    result = []
    for chunk in chunks:
        enriched = dict(chunk)
        brushes_resolved = []
        raw_items = []

        # Obtener items del chunk (pueden estar en distintos campos segun el esquema)
        chunk_items = chunk.get('items', [])
        if not chunk_items and 'item_ids' in chunk:
            chunk_items = [{'item_id': iid} for iid in chunk['item_ids']]

        for item_entry in chunk_items:
            item_id = item_entry.get('item_id') if isinstance(item_entry, dict) else item_entry
            if item_id is None:
                continue
            brush_name, brush_type = catalog.lookup(item_id)
            resolved = {
                'item_id': item_id,
                'brush_name': brush_name,
                'brush_type': brush_type,
            }
            # Preservar metadatos adicionales del item si existen
            if isinstance(item_entry, dict):
                for k, v in item_entry.items():
                    if k not in resolved:
                        resolved[k] = v

            if brush_type == 'RAW' or brush_name == UNVERIFIED:
                raw_items.append(resolved)
            else:
                brushes_resolved.append(resolved)

        enriched['brushes_resolved'] = brushes_resolved
        enriched['raw_items'] = raw_items
        result.append(enriched)
    return result


def step2_reverse_prompt(chunks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Paso 2: Genera prompts de usuario (reverse-prompting) para cada chunk.

    Usa generate_prompt_from_chunk de rme_alpha.prompt_templates para crear
    el texto de usuario a partir de meta y layers de cada chunk.
    """
    result = []
    for chunk in chunks:
        enriched = dict(chunk)
        meta = chunk.get('meta', {})
        layers = chunk.get('layers', {})

        # Si no hay meta/layers, intentar construirlos desde brushes_resolved
        if not meta:
            meta = {
                'biome': chunk.get('biome', 'desconocido'),
                'style_profile': chunk.get('style_profile', 'classic_tibia'),
                'chunk_size': chunk.get('chunk_size', [16, 16]),
            }
        if not layers:
            layers = {'ground': {'primary_brush': chunk.get('primary_brush', 'desconocido')}}

        prompt = generate_prompt_from_chunk(meta, layers)
        enriched['user_prompt'] = prompt
        result.append(enriched)
    return result


def step3_export_jsonl(chunks: List[Dict[str, Any]], output_path: str) -> int:
    """Paso 3: Exporta chunks a dataset.jsonl en formato ChatML.

    Cada registro contiene:
      - system: instruccion del agente RME Alpha AI
      - user: prompt generado en Paso 2 (reverse-prompting)
      - assistant: JSON DSL completo (RME-DSL-1.0) con meta, layers, brushes_resolved, raw_items
    """
    count = 0
    NL = chr(10)
    with open(output_path, 'w', encoding='utf-8') as f:
        for chunk in chunks:
            # Construir el objeto DSL completo para el assistant
            dsl_obj = {
                "dsl": "RME-DSL-1.0",
                "meta": chunk.get('meta', {}),
                "layers": chunk.get('layers', {}),
                "_resolved": {
                    "brushes_resolved": chunk.get('brushes_resolved', []),
                    "raw_items": chunk.get('raw_items', []),
                },
            }

            record = {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": chunk.get('user_prompt', '')},
                    {"role": "assistant", "content": json.dumps(dsl_obj, ensure_ascii=False)},
                ]
            }
            f.write(json.dumps(record, ensure_ascii=False) + NL)
            count += 1
    return count


def run_pipeline(db_path: Optional[str] = None, output_path: str = DEFAULT_OUTPUT) -> int:
    """Ejecuta el pipeline completo DB -> dataset.jsonl."""
    resolved_db = resolve_db_path(db_path)
    catalog = BrushesCatalog(resolved_db)
    chunks = load_chunks(resolved_db)
    chunks = step1_id_to_brush(chunks, catalog)
    chunks = step2_reverse_prompt(chunks)
    count = step3_export_jsonl(chunks, output_path)
    print('Pipeline completado: ' + str(count) + ' registros exportados a ' + output_path)
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description='DB -> dataset.jsonl pipeline')
    parser.add_argument('--db', help='Ruta a materials.db', default=None)
    parser.add_argument('--output', help='Archivo JSONL de salida', default=DEFAULT_OUTPUT)
    args = parser.parse_args()
    run_pipeline(args.db, args.output)


if __name__ == '__main__':
    main()
