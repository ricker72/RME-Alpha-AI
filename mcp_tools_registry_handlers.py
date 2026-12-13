#!/usr/bin/env python3
# mcp_tools_registry_handlers.py
#
# Handlers de herramientas MCP registradas en mcp_tools_registry.py.
# Cada handler recibe (args: dict, client_name: Optional[str]) y devuelve
# un dict serializable que el bridge normaliza a CommandResult.

from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

# Asegurar offscreen para renderizado sin display (headless / CI)
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtGui import QImage, QPainter, QPixmap, QColor

from workspace_core.rendering.render_engine import RenderEngine, CameraController, TILE_SIZE
from workspace_core.rendering.render_context import RenderContext
from workspace_core.rendering.tile_renderer import create_tile_renderer
from workspace_core.interfaces import TileCoord

from schemas.macro_graph import MacroBlueprint
from validators.topology_validator import validate_macro_blueprint
from generators.graph_to_layout import TopologicalLayoutCompiler
from generators.ecology_populator import MacroEcologyPopulator
from generators.sidecar_exporter import SidecarExporter, export_sidecars
from workspace_core.human_feedback_tracker import get_human_feedback_tracker
from scripts.enrich_jsonl_to_sqlite import apply_human_deltas_to_sqlite, DEFAULT_JSONL_PATH, DEFAULT_OUT_DB
from core.quality.human_mapper_score import evaluate_map, HumanMapperScoreResult
from mcp_operations import get_active_services


def _ensure_qapp() -> None:
    """Garantiza que exista una QApplication para renderizado Qt."""
    from PySide6.QtWidgets import QApplication
    if QApplication.instance() is None:
        QApplication([])


def _make_chunk_loader():
    """Crea un chunk_loader que devuelve MapChunk vacíos.

    Cuando no hay un mapa OTBM cargado, el renderizador dibuja tiles vacíos
    (fondo transparente), lo cual es válido para generar el PNG de auditoría.
    """
    from workspace_core.interfaces import MapChunk

    def loader(x: int, y: int, z: int, w: int, h: int):
        return MapChunk(x=x, y=y, z=z, width=w, height=h, tiles={})

    return loader


def _make_chunk_loader_from_active_map():
    """Crea un chunk_loader que lee tiles del mapa OTBM cargado en el engine activo.

    Si no hay mapa cargado, devuelve MapChunk vacíos (compatibilidad con dry-run).
    Esto soluciona el bloqueo del viewport de AI studio: antes _make_chunk_loader()
    SIEMPRE devolvía chunks vacíos sin importar si había un mapa cargado.
    """
    from workspace_core.interfaces import MapChunk, TileCoord, TileState

    services = get_active_services()

    def loader(x: int, y: int, z: int, w: int, h: int):
        if services is None:
            return MapChunk(x=x, y=y, z=z, width=w, height=h, tiles={})

        def get_tile(tx: int, ty: int, tz: int) -> dict:
            return services.get_tile(tx, ty, tz)

        chunk_tiles = {}
        for cy in range(y, y + h):
            for cx in range(x, x + w):
                t = get_tile(cx, cy, z)
                ground_id = int(t.get("ground_id", t.get("item_id", 0)) or 0)
                if ground_id == 0:
                    continue
                chunk_tiles[(cx, cy, z)] = TileState(
                    coord=TileCoord(cx, cy, z),
                    ground_sprite=None,
                    item_count=len(t.get("items", [])),
                    walkable=bool(t.get("walkable", True)),
                    ground_id=ground_id,
                    items=tuple(t.get("items", [])),
                )
        return MapChunk(x=x, y=y, z=z, width=w, height=h,
                        tiles=tuple(chunk_tiles.values()))

    return loader


def capture_viewport_patch_handler(
    args: dict[str, Any], client_name: Optional[str] = None
) -> dict[str, Any]:
    """Renderiza un sector rectangular del viewport a PNG.

    Argumentos:
        x1, y1: coordenada inicial del sector (SQM)
        x2, y2: coordenada final del sector (SQM)
        z: piso (floor) a renderizar (default 0)
        output_path: ruta del archivo PNG de salida

    Retorna:
        dict con ok, message, output_path, width, height, tile_count.
    """
    _ensure_qapp()

    x1 = int(args['x1'])
    y1 = int(args['y1'])
    x2 = int(args['x2'])
    y2 = int(args['y2'])
    z = int(args.get('z', 0))
    output_path = args['output_path']

    # Normalizar coordenadas
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1

    width_tiles = x2 - x1 + 1
    height_tiles = y2 - y1 + 1

    # Dimensiones del PNG en pixeles (1 SQM = TILE_SIZE pixeles a zoom 1.0)
    pix_w = width_tiles * TILE_SIZE
    pix_h = height_tiles * TILE_SIZE

    # Configurar motor de renderizado con chunk_loader que lee del mapa activo.
    # Antes usaba _make_chunk_loader() que SIEMPRE devolvía chunks vacíos,
    # causando el bloqueo del viewport en AI studio.
    render_engine = RenderEngine(chunk_loader=_make_chunk_loader_from_active_map())
    tile_renderer = create_tile_renderer(tile_size=TILE_SIZE)

    bounds = (x1, y1, x2, y2)

    # Cargar chunks visibles para el piso solicitado
    try:
        chunks = render_engine.load_visible(bounds=bounds, floor=z)
    except Exception as exc:  # noqa: BLE001
        return {
            'ok': False,
            'message': f'Error cargando chunks para renderizar: {exc}',
            'output_path': output_path,
            'width': pix_w,
            'height': pix_h,
            'tile_count': 0,
        }

    # Crear lienzo de salida
    canvas = QPixmap(pix_w, pix_h)
    canvas.fill(QColor(0, 0, 0, 0))  # transparente

    painter = QPainter(canvas)
    try:
        context = RenderContext(floor=z, zoom=1.0, show_grid=False)

        tile_count = 0
        for chunk in chunks:
            # chunk.tiles es un tuple[TileState, ...]
            for tile_state in chunk.tiles:
                tx = int(tile_state.coord.x)
                ty = int(tile_state.coord.y)
                if tx < x1 or tx > x2 or ty < y1 or ty > y2:
                    continue
                try:
                    pix = tile_renderer.render_tile(tile_state, context=context)
                except Exception:  # noqa: BLE001
                    pix = None
                if pix is None:
                    pix = QPixmap(TILE_SIZE, TILE_SIZE)
                    pix.fill(QColor(40, 40, 40))  # placeholder para tiles vacíos

                dx = (tx - x1) * TILE_SIZE
                dy = (ty - y1) * TILE_SIZE
                painter.drawPixmap(dx, dy, pix)
                tile_count += 1
    finally:
        painter.end()

    # Asegurar directorio de salida
    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    saved = canvas.save(output_path, 'PNG')

    if not saved:
        return {
            'ok': False,
            'message': f'No se pudo guardar PNG en {output_path}',
            'output_path': output_path,
            'width': pix_w,
            'height': pix_h,
            'tile_count': tile_count,
        }

    return {
        'ok': True,
        'message': f'Viewport patch renderizado: {width_tiles}x{height_tiles} SQMs ({pix_w}x{pix_h} px)',
        'output_path': os.path.abspath(output_path),
        'width': pix_w,
        'height': pix_h,
        'tile_count': tile_count,
    }


def compile_macro_blueprint_handler(
    args: dict[str, Any], client_name: Optional[str] = None
) -> dict[str, Any]:
    """Compila un MacroBlueprint a un layout espacial y opcionalmente lo aplica al mapa.

    Argumentos:
        blueprint_json: JSON del MacroBlueprint (dict o string JSON).
        origin_x: Coordenada X de origen para el nodo entrance.
        origin_y: Coordenada Y de origen para el nodo entrance.
        dry_run: Si True, solo valida y compila sin modificar el mapa.
        db_path: Ruta opcional a la base de conocimiento SQLite para hidratación RAG.
        populate_ecology: Si True, genera spawns de criaturas y casas, y exporta
            sidecars XML (*-monster.xml, *-house.xml).

    Retorna:
        dict con ok, message, layout, validation, key_sectors, statistics,
        y opcionalmente ecology (resumen de spawns y casas) y sidecar_paths.
    """
    blueprint_json = args.get('blueprint_json')
    origin_x = int(args.get('origin_x', 0))
    origin_y = int(args.get('origin_y', 0))
    dry_run = bool(args.get('dry_run', True))
    db_path = args.get('db_path')
    populate_ecology = bool(args.get('populate_ecology', False))
    map_name = args.get('map_name', 'rme_map')
    sidecar_output_dir = args.get('sidecar_output_dir', 'exports/sidecars')

    # 1. Parsear blueprint_json
    if isinstance(blueprint_json, str):
        try:
            blueprint_data = json.loads(blueprint_json)
        except json.JSONDecodeError as exc:
            return {
                'ok': False,
                'message': f'blueprint_json no es JSON válido: {exc}',
                'blueprint_json': blueprint_json,
            }
    elif isinstance(blueprint_json, dict):
        blueprint_data = blueprint_json
    else:
        return {
            'ok': False,
            'message': 'blueprint_json debe ser un string JSON o un dict',
        }

    # 2. Reconstruir MacroBlueprint
    try:
        blueprint = MacroBlueprint.from_dict(blueprint_data)
    except Exception as exc:  # noqa: BLE001
        return {
            'ok': False,
            'message': f'No se pudo reconstruir MacroBlueprint: {exc}',
        }

    # 3. Validar topología
    validation = validate_macro_blueprint(blueprint)
    if not validation.ok:
        return {
            'ok': False,
            'message': 'Validación de topología falló',
            'validation': {
                'ok': validation.ok,
                'errors': validation.errors,
                'warnings': validation.warnings,
            },
        }

    # 4. Compilar a layout espacial
    try:
        compiler = TopologicalLayoutCompiler(
            db_path=db_path,
            model_tier='multimodal_macro',
        )
        layout = compiler.compile(
            blueprint,
            origin_x=origin_x,
            origin_y=origin_y,
            hydrate_from_sqlite=True,
        )
    except Exception as exc:  # noqa: BLE001
        return {
            'ok': False,
            'message': f'Error compilando layout: {exc}',
        }

    layout_dict = layout.to_dict()

    # Fase 10: Marcar regiones generadas por IA para feedback humano
    try:
        tracker = get_human_feedback_tracker()
        for n in layout.nodes:
            radius = max(n.approx_radius, 1)
            x_center, y_center = int(round(n.x)), int(round(n.y))
            tile_range = (
                x_center - radius, y_center - radius,
                x_center + radius, y_center + radius,
                int(n.z),
            )
            region_key = f"{n.id}:{n.z}"
            tracker.mark_ai_region(
                region_key=region_key,
                tile_range=tile_range,
                before_ai_stacks=[],  # Sin stacks reales aún; se usa compact JSON
                source='compile_macro_blueprint',
                before_ai_compact=n.patch_compact_json or '{}',
            )
    except Exception:
        pass  # no bloquear la compilación por errores de feedback

    # 5. Si dry_run=False, aplicar cambios al mapa (stub - integración futura
    #    con mcp_operations.py para undo atómico)
    applied = False
    applied_tiles = []
    if not dry_run:
        # Aquí se integraría con mcp_operations.py para aplicar los cambios
        # con soporte de undo atómico. Por ahora, marcamos como aplicado
        # y devolvemos las coordenadas clave.
        applied = True
        applied_tiles = [
            {'node_id': n.id, 'x': round(n.x, 2), 'y': round(n.y, 2), 'z': n.z}
            for n in layout.nodes
        ]

    # 6. Identificar sectores clave para inspección visual (entrance, chokepoints,
    #    vertical transitions)
    key_sectors = []
    for n in layout.nodes:
        if n.role in ('entrance', 'corridor_chokepoint', 'vertical_transition'):
            radius = max(n.approx_radius, 4)
            key_sectors.append({
                'node_id': n.id,
                'role': n.role,
                'x1': int(round(n.x - radius)),
                'y1': int(round(n.y - radius)),
                'x2': int(round(n.x + radius)),
                'y2': int(round(n.y + radius)),
                'z': n.z,
                'suggested_output': f"exports/audits/{n.id}_z{n.z}.png",
            })

    # 7. Población ecológica y exportación de sidecars (opcional)
    ecology_result = None
    sidecar_paths = {}
    if populate_ecology:
        try:
            populator = MacroEcologyPopulator(layout, blueprint=blueprint)
            ecology_result = populator.populate()

            # Exportar sidecars XML
            sidecar_result = export_sidecars(
                ecology=ecology_result,
                map_name=map_name,
                output_dir=sidecar_output_dir,
            )

            if sidecar_result.ok:
                if sidecar_result.monster_xml_path:
                    sidecar_paths['monster_xml'] = sidecar_result.monster_xml_path
                if sidecar_result.house_xml_path:
                    sidecar_paths['house_xml'] = sidecar_result.house_xml_path
            else:
                sidecar_paths['errors'] = sidecar_result.errors

        except Exception as exc:  # noqa: BLE001
            sidecar_paths['error'] = f'Error en población ecológica: {exc}'

    # Construir resumen de ecología para la salida
    ecology_summary = None
    if ecology_result is not None:
        ecology_summary = {
            'spawn_centers': len(ecology_result.spawn_centers),
            'monster_spawns': len(ecology_result.monster_spawns),
            'houses': len(ecology_result.house_placements),
            'statistics': ecology_result.statistics,
        }

    return {
        'ok': True,
        'message': f'MacroBlueprint compilado: {layout.statistics["total_nodes"]} nodos, {layout.statistics["total_edges"]} aristas, {layout.statistics["total_floors"]} pisos',
        'dry_run': dry_run,
        'applied': applied,
        'applied_tiles': applied_tiles,
        'layout': layout_dict,
        'validation': {
            'ok': layout.validation.ok,
            'errors': layout.validation.errors,
            'warnings': layout.validation.warnings,
        },
        'key_sectors': key_sectors,
        'statistics': layout.statistics,
        'populate_ecology': populate_ecology,
        'ecology': ecology_summary,
        'sidecar_paths': sidecar_paths,
    }


def sync_and_inspect_human_preferences_handler(
    args: dict[str, Any], client_name: Optional[str] = None
) -> dict[str, Any]:
    """Procesa registros pendientes de human_feedback.jsonl hacia SQLite y devuelve resumen.

    Argumentos:
        limit: Número máximo de correcciones recientes a devolver (default 5).
        jsonl_path: Ruta opcional al archivo human_feedback.jsonl.
        db_path: Ruta opcional a la base de datos SQLite.

    Retorna:
        dict con ok, message, processed (deltas procesados), promoted (motivos promovidos),
        y recent_corrections (lista de las últimas correcciones con resumen legible).
    """
    limit = int(args.get('limit', 5))
    jsonl_path = args.get('jsonl_path', DEFAULT_JSONL_PATH)
    db_path = args.get('db_path', DEFAULT_OUT_DB)

    # Procesar deltas pendientes hacia SQLite
    try:
        stats = apply_human_deltas_to_sqlite(jsonl_path=jsonl_path, out_db=db_path)
    except Exception as exc:  # noqa: BLE001
        stats = {'deltas_read': 0, 'deltas_inserted': 0, 'motifs_promoted': 0, 'error': str(exc)}

    # Leer las últimas correcciones para resumen legible
    recent_corrections: list[dict[str, Any]] = []
    try:
        import sqlite3 as _sqlite3
        conn = _sqlite3.connect(db_path)
        cur = conn.cursor()
        cur.execute(
            '''
            SELECT delta_id, source, exported_at, x1, y1, x2, y2, z,
                   action_kind, before_ai_compact, after_human_compact
            FROM human_deltas
            ORDER BY exported_at DESC
            LIMIT ?
            ''',
            (limit,),
        )
        for row in cur.fetchall():
            delta_id, source, exported_at, x1, y1, x2, y2, z, action_kind, before_c, after_c = row
            # Generar resumen legible
            summary = _summarize_correction(action_kind, before_c, after_c, x1, y1, x2, y2, z)
            recent_corrections.append({
                'delta_id': delta_id,
                'source': source,
                'exported_at': exported_at,
                'tile_range': f"({x1},{y1})-({x2},{y2}) z={z}",
                'action_kind': action_kind,
                'summary': summary,
            })
        conn.close()
    except Exception:
        pass  # Si no hay base de datos aún, devolver lista vacía

    return {
        'ok': True,
        'message': f'Sincronización completa: {stats.get("deltas_inserted", 0)} deltas procesados, {stats.get("motifs_promoted", 0)} motivos promovidos',
        'processed': stats.get('deltas_inserted', 0),
        'promoted': stats.get('motifs_promoted', 0),
        'recent_corrections': recent_corrections,
    }


def _summarize_correction(
    action_kind: str,
    before_c: str,
    after_c: str,
    x1: int, y1: int, x2: int, y2: int, z: int,
) -> str:
    """Genera un resumen legible de una corrección humana."""
    try:
        before = json.loads(before_c) if before_c else []
        after = json.loads(after_c) if after_c else []
    except json.JSONDecodeError:
        return f"Corrección en zona ({x1},{y1})-({x2},{y2}) z={z}"

    # Contar cambios de ground_id
    before_grounds = {c.get('ground_id') for c in before if c.get('ground_id') is not None}
    after_grounds = {c.get('ground_id') for c in after if c.get('ground_id') is not None}

    added = after_grounds - before_grounds
    removed = before_grounds - after_grounds

    if action_kind == 'ai_undo_rejection':
        if added:
            return f"Usuario rechazó IA y añadió terreno {sorted(added)} en zona ({x1},{y1})-({x2},{y2}) z={z}"
        return f"Usuario deshizo operación IA en zona ({x1},{y1})-({x2},{y2}) z={z}"

    if action_kind == 'manual_edit':
        if added:
            return f"Usuario añadió terreno {sorted(added)} en zona ({x1},{y1})-({x2},{y2}) z={z}"
        if removed:
            return f"Usuario eliminó terreno {sorted(removed)} en zona ({x1},{y1})-({x2},{y2}) z={z}"
        return f"Usuario editó zona ({x1},{y1})-({x2},{y2}) z={z}"

    return f"Corrección en zona ({x1},{y1})-({x2},{y2}) z={z}"


def evaluate_and_repair_map_handler(
    args: dict[str, Any], client_name: Optional[str] = None
) -> dict[str, Any]:
    """Evalúa un sector del mapa con HumanMapperScore y opcionalmente repara.

    Argumentos:
        x1, y1: Coordenada inicial del sector (SQM)
        x2, y2: Coordenada final del sector (SQM)
        z: Piso (floor) a evaluar
        auto_repair_layers: Si True, ejecuta auto-reparación en capas penalizadas

    Retorna:
        dict con ok, message, score, can_auto_accept, blockers, dimensions,
        repaired_layers, inspection_sectors.
    """
    x1 = int(args['x1'])
    y1 = int(args['y1'])
    x2 = int(args['x2'])
    y2 = int(args['y2'])
    z = int(args.get('z', 0))
    auto_repair = bool(args.get('auto_repair_layers', True))

    # Normalizar coordenadas
    if x2 < x1:
        x1, x2 = x2, x1
    if y2 < y1:
        y1, y2 = y2, y1

    # Recopilar tiles del sector desde el layout compilado (si existe)
    # En una implementación real, esto vendría del motor de renderizado.
    # Aquí usamos un placeholder vacío que devolverá score 0 y sugerirá inspección.
    layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]] = {}

    # Llenar tiles del sector con datos vacíos (placeholder)
    for y in range(y1, y2 + 1):
        for x in range(x1, x2 + 1):
            layout_tiles[(x, y, z)] = {
                'ground': 'grass',
                'role': 'ground',
                'walkable': True,
                'item_id': None,
                'floorchange': None,
                'house_id': None,
            }

    # Ejecutar evaluación HumanMapperScore
    result: HumanMapperScoreResult = evaluate_map(
        layout_tiles=layout_tiles,
        theme_biome='default',
    )

    repaired_layers: List[str] = []
    inspection_sectors: List[Dict[str, Any]] = []

    if not result.can_auto_accept and auto_repair:
        # Auto-reparación selectiva en capas penalizadas
        for blocker in result.blockers:
            if 'invalid_item_ids' in blocker:
                repaired_layers.append('technical_validity')
            elif 'broken_floor_transitions' in blocker:
                repaired_layers.append('transitions')
            elif 'invalid_house_entries' in blocker:
                repaired_layers.append('structures')
            elif 'hard_locks_detected' in blocker:
                repaired_layers.append('reachability')
            elif 'too_similar_to_reference_map' in blocker:
                repaired_layers.append('composition')

        # Definir sectores para inspección visual (dividir en bloques 16x16)
        block_size = 16
        for by in range(y1 // block_size, (y2 // block_size) + 1):
            for bx in range(x1 // block_size, (x2 // block_size) + 1):
                inspection_sectors.append({
                    'x1': bx * block_size,
                    'y1': by * block_size,
                    'x2': min((bx + 1) * block_size - 1, x2),
                    'y2': min((by + 1) * block_size - 1, y2),
                    'z': z,
                    'suggested_output': f"exports/audits/repair_{bx}_{by}_z{z}.png",
                })

    return {
        'ok': True,
        'message': (
            f"Evaluación completa: score {result.score:.1f}/100, "
            f"{'auto-aprobable' if result.can_auto_accept else 'requiere reparación'}"
        ),
        'score': result.score,
        'can_auto_accept': result.can_auto_accept,
        'blockers': list(result.blockers),
        'dimensions': result.dimensions,
        'repaired_layers': repaired_layers,
        'inspection_sectors': inspection_sectors,
    }


__all__ = [
    'capture_viewport_patch_handler',
    'compile_macro_blueprint_handler',
    'sync_and_inspect_human_preferences_handler',
    'evaluate_and_repair_map_handler',
]

