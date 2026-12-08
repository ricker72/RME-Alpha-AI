#!/usr/bin/env python3
# =============================================================================
# PRUEBA END-TO-END COMPLETA - RME-Alpha-AI Pipeline (Fases 1-15)
# Disena un mapa de caza subterranea y verifica todo el flujo funciona.
# =============================================================================

import sys
import os
import json
import math
import sqlite3
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.world_generator.design_graph import (
    DesignNode, DesignEdge, WorldDesignGraph
)
from generators.layered_compiler import EightLayerMapCompiler
from generators.ecology_populator import MacroEcologyPopulator
from core.quality.human_mapper_score import evaluate_map, HumanMapperScoreResult
from scripts.build_style_statistics import build_style_statistics
from scripts.enrich_jsonl_to_sqlite import enrich


class FakeLayoutNode:
    """Nodo sintetico para adaptar CompilationResult a MacroEcologyPopulator."""
    def __init__(self, node_id, role, x, y, z, approx_radius, corridor_width,
                 monster_density, motif_query, patch_compact_json="{}"):
        self.id = node_id
        self.role = role
        self.x = x
        self.y = y
        self.z = z
        self.approx_radius = approx_radius
        self.corridor_width = corridor_width
        self.monster_density = monster_density
        self.motif_query = motif_query
        self.patch_compact_json = patch_compact_json


def print_header(title):
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


def print_step(num, title):
    print(f"\n  [Paso {num}] {title}")


def main():
    print_header("RME-Alpha-AI - Prueba End-to-End Completa (Fases 1-15)")
    print("  Disenando una hunt subterranea de 2 pisos con loop de caza")

    # =========================================================================
    # PASO 1: Crear MacroBlueprint valido (Fase 4)
    # =========================================================================
    print_step(1, "Crear MacroBlueprint valido")

    nodes = (
        # Piso 0 - Superficie
        DesignNode(
            node_id="n_entrance", role="entrance", z=0,
            approx_radius=4, corridor_width=4,
            monster_density=0.0, motif_query="open_area",
            theme_biome="underground_sewers",
            x=100, y=100,
        ),
        DesignNode(
            node_id="n_choke_knights", role="corridor_chokepoint", z=0,
            approx_radius=3, corridor_width=2,
            monster_density=0.3, motif_query="open_area",
            theme_biome="underground_sewers",
            anchor="east_of:n_entrance",
        ),
        DesignNode(
            node_id="n_arena_aoe", role="aoe_arena", z=0,
            approx_radius=7, corridor_width=4,
            monster_density=0.8, motif_query="open_area",
            theme_biome="underground_sewers",
            anchor="east_of:n_choke_knights",
        ),
        DesignNode(
            node_id="n_treasure", role="treasure_pocket", z=0,
            approx_radius=3, corridor_width=2,
            monster_density=0.2, motif_query="transition_zone",
            theme_biome="underground_sewers",
            anchor="east_of:n_arena_aoe",
        ),
        DesignNode(
            node_id="n_stairs_down", role="vertical_transition", z=0,
            approx_radius=3, corridor_width=2,
            monster_density=0.1, motif_query="open_area",
            theme_biome="underground_sewers",
            anchor="south_of:n_arena_aoe",
        ),
        # Piso 1 - Subterraneo
        DesignNode(
            node_id="n_stairs_up", role="vertical_transition", z=1,
            approx_radius=3, corridor_width=2,
            monster_density=0.1, motif_query="open_area",
            theme_biome="underground_sewers",
            anchor="south_of:n_stairs_down",
        ),
        DesignNode(
            node_id="n_choke_l2", role="corridor_chokepoint", z=1,
            approx_radius=3, corridor_width=2,
            monster_density=0.5, motif_query="open_area",
            theme_biome="underground_sewers",
            anchor="east_of:n_stairs_up",
        ),
        DesignNode(
            node_id="n_arena_l2", role="aoe_arena", z=1,
            approx_radius=7, corridor_width=4,
            monster_density=0.9, motif_query="open_area",
            theme_biome="underground_sewers",
            anchor="east_of:n_choke_l2",
        ),
    )

    edges = (
        # Piso 0: entrada -> chokepoint(2 SQM Knights) -> arena(AoE) -> tesoro -> chokepoint (loop)
        DesignEdge("n_entrance", "n_choke_knights", "path", corridor_width=2),
        DesignEdge("n_choke_knights", "n_arena_aoe", "path", corridor_width=2),
        DesignEdge("n_arena_aoe", "n_treasure", "path", corridor_width=2),
        DesignEdge("n_treasure", "n_choke_knights", "path", corridor_width=2, is_shortcut=True),
        DesignEdge("n_arena_aoe", "n_stairs_down", "stairs", corridor_width=2),
        # Escalera entre pisos
        DesignEdge("n_stairs_down", "n_stairs_up", "stairs", corridor_width=2),
        # Piso 1: stairs_up -> chokepoint -> arena -> stairs_up (loop)
        DesignEdge("n_stairs_up", "n_choke_l2", "path", corridor_width=2),
        DesignEdge("n_choke_l2", "n_arena_l2", "path", corridor_width=2),
        DesignEdge("n_arena_l2", "n_stairs_up", "path", corridor_width=2, is_shortcut=True),
    )

    blueprint = WorldDesignGraph(
        graph_id="hunt_underground_2floors_test",
        theme_biome="underground_sewers",
        nodes=nodes,
        edges=edges,
    )

    print(f"    Blueprint creado: {len(blueprint.nodes)} nodos, {len(blueprint.edges)} aristas")
    print(f"    Tiene ciclo (loop de caza): {blueprint.has_cycle()}")
    assert blueprint.has_cycle(), "El hunt debe tener al menos un loop de caza"
    print("    [OK] Loop de caza detectado correctamente")

    # =========================================================================
    # PASO 2: Compilar con EightLayerMapCompiler (Fase 14)
    # =========================================================================
    print_step(2, "Compilar con EightLayerMapCompiler (8 capas)")

    compiler = EightLayerMapCompiler(db_path=None, map_width=256, map_height=256)
    layout = compiler.compile(blueprint, biome="underground_sewers")

    print(f"    Nodos compilados: {layout.statistics['total_nodes']}")
    print(f"    Aristas compiladas: {layout.statistics['total_edges']}")
    print(f"    Total tiles: {layout.statistics['total_tiles']}")
    print(f"    Capas completadas: {layout.statistics['layers_completed']}")
    assert layout.statistics['layers_completed'] == 8, "Todas las 8 capas deben ejecutarse"
    print("    [OK] Todas las 8 capas ejecutadas correctamente")

    # =========================================================================
    # PASO 3: Poblacion ecologica (Fase 7)
    # =========================================================================
    print_step(3, "Poblacion ecologica (spawns y casas)")

    # Crear nodos sinteticos para adaptar CompilationResult a MacroEcologyPopulator
    fake_nodes = []
    for node in blueprint.nodes:
        pos = layout.node_positions.get(node.node_id, (0, 0, 0))
        fake_nodes.append(FakeLayoutNode(
            node_id=node.node_id,
            role=node.role,
            x=pos[0], y=pos[1], z=pos[2],
            approx_radius=node.approx_radius,
            corridor_width=node.corridor_width,
            monster_density=node.monster_density,
            motif_query=node.motif_query,
            patch_compact_json="{}",
        ))

    populator = MacroEcologyPopulator(
        layout, blueprint=blueprint, layout_nodes=fake_nodes
    )
    ecology = populator.populate()

    print(f"    Centros de spawn: {ecology.statistics['spawn_centers']}")
    print(f"    Monstruos generados: {ecology.statistics['monster_spawns']}")
    print(f"    Casas generadas: {ecology.statistics['houses']}")
    assert ecology.statistics['spawn_centers'] > 0, "Debe haber al menos un centro de spawn"
    assert ecology.statistics['monster_spawns'] > 0, "Debe haber al menos un monstruo"
    print("    [OK] Poblacion ecologica completada")

    # =========================================================================
    # PASO 4: Construir estadisticas abstractas de estilo (Fase 13)
    # =========================================================================
    print_step(4, "Construir estadisticas abstractas de estilo")

    # Crear SQLite temporal para probar las estadisticas
    tmp_db = tempfile.mktemp(suffix='.sqlite3')

    # Crear tabla tile_stacks y transitions con datos del layout
    conn = sqlite3.connect(tmp_db)
    cur = conn.cursor()
    cur.execute('PRAGMA journal_mode=WAL')
    cur.execute('PRAGMA synchronous=NORMAL')

    cur.execute(
        '''
        CREATE TABLE tile_stacks (
            stack_id INTEGER PRIMARY KEY AUTOINCREMENT,
            x INTEGER NOT NULL, y INTEGER NOT NULL, z INTEGER NOT NULL,
            item_id INTEGER NOT NULL, item_name TEXT, role TEXT NOT NULL,
            walkable INTEGER NOT NULL, floorchange TEXT,
            count INTEGER NOT NULL DEFAULT 1, stack_pos INTEGER NOT NULL DEFAULT 0,
            UNIQUE(x, y, z, stack_pos)
        )
        '''
    )
    cur.execute(
        '''
        CREATE TABLE transitions (
            transition_id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_x INTEGER NOT NULL, from_y INTEGER NOT NULL,
            to_x INTEGER NOT NULL, to_y INTEGER NOT NULL,
            direction TEXT NOT NULL, ground_from TEXT, ground_to TEXT,
            floorchange_from TEXT, floorchange_to TEXT,
            is_transition INTEGER NOT NULL DEFAULT 0
        )
        '''
    )

    # Insertar stacks del layout
    stack_id = 0
    for (x, y, z), tile in layout.final_tiles.items():
        stack_id += 1
        cur.execute(
            'INSERT INTO tile_stacks (x, y, z, item_id, item_name, role, walkable, floorchange, count, stack_pos) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
            (x, y, z, 1, tile.ground or 'grass', tile.role or 'ground', 1 if tile.walkable else 0, None, 1, 0),
        )

    # Insertar transitions de las aristas
    for (from_node, to_node), path in layout.edge_paths.items():
        for i in range(len(path) - 1):
            tx1, ty1, tz1 = path[i]
            tx2, ty2, tz2 = path[i + 1]
            cur.execute(
                'INSERT INTO transitions (from_x, from_y, to_x, to_y, direction, ground_from, ground_to, floorchange_from, floorchange_to, is_transition) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                (tx1, ty1, tx2, ty2, 'east', tile.ground or 'grass', tile.ground or 'grass', None, None, 1),
            )

    conn.commit()
    conn.close()

    # Ejecutar estadisticas
    stats = build_style_statistics(tmp_db)
    print(f"    Tablas estadisticas creadas: {len(stats)}")
    print(f"    Detalles: {stats}")
    assert len(stats) == 8, "Deben crearse las 8 tablas estadisticas"
    print("    [OK] 8 tablas estadisticas abstractas creadas")

    # =========================================================================
    # PASO 5: Evaluar con HumanMapperScore (Fase 15)
    # =========================================================================
    print_step(5, "Evaluar con HumanMapperScore")

    # Convertir layout a diccionarios para la evaluacion
    tiles_dict = {}
    for (x, y, z), tile in layout.final_tiles.items():
        tiles_dict[(x, y, z)] = {
            'ground': tile.ground,
            'role': tile.role,
            'walkable': tile.walkable,
            'item_id': None,
            'floorchange': None,
            'house_id': None,
        }

    edges_dict = []
    for (from_node, to_node), path in layout.edge_paths.items():
        edges_dict.append({
            'from_node': from_node,
            'to_node': to_node,
            'connection_type': 'path',
        })

    nodes_dict = []
    for node in blueprint.nodes:
        pos = layout.node_positions.get(node.node_id, (0, 0, 0))
        nodes_dict.append({
            'node_id': node.node_id,
            'role': node.role,
            'x': pos[0],
            'y': pos[1],
            'z': pos[2],
            'monster_density': node.monster_density,
        })

    # Cargar catalogo y estilo_stats para la evaluacion
    catalog_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'APPEARANCE_ITEM_CATALOG.json')
    catalog = {}
    if os.path.exists(catalog_path):
        with open(catalog_path, 'r') as f:
            catalog = json.load(f)

    style_stats_dict = {
        "region_style_vectors": [{
            "dominant_ground": "grass",
            "secondary_ground": "dirt",
            "ground_ratio": 0.9,
            "water_lava_ratio": 0.1,
            "cliff_wall_ratio": 0.0,
            "walkable_mean": 0.95,
        }],
        "road_graph_patterns": [{
            "road_brush": "dirt",
            "typical_width": 2.0,
            "curve_frequency": 0.3,
            "intersection_spacing": 10.0,
        }],
        "building_footprints": [{
            "avg_width": 6.0,
            "avg_height": 6.0,
            "min_spacing_tiles": 3,
            "door_item_ids_json": "[2376]",
            "interior_brush": "wood_floor",
        }],
        "transition_edges": [{
            "from_brush": "grass",
            "to_brush": "dirt",
            "border_item_ids_json": "[]",
            "frequency": 15,
        }],
        "decoration_density": [{
            "macro_items_per_16x16": 2.0,
            "micro_doodads_per_16x16": 8.0,
            "clumping_factor": 0.5,
        }],
        "spawn_contexts": [
            {
                "monster_name": "Orc Warrior",
                "avg_bfs_distance_from_entrance": 15.0,
                "typical_pack_size": 3.0,
                "role_tag": "melee_frontline",
            },
            {
                "monster_name": "Dragon",
                "avg_bfs_distance_from_entrance": 30.0,
                "typical_pack_size": 2.0,
                "role_tag": "boss",
            },
        ],
        "verticality_patterns": [{
            "transition_item_id": 413,
            "mechanism": "stairs",
            "landing_clearance_sqms": 4.0,
        }],
        "landmark_patterns": [{
            "kind": "temple",
            "typical_footprint": 24.0,
            "required_features_json": "[\"structure\", \"door\", \"interior\"]",
        }],
    }

    score_result: HumanMapperScoreResult = evaluate_map(
        layout_tiles=tiles_dict,
        layout_edges=edges_dict,
        layout_nodes=nodes_dict,
        theme_biome='underground_sewers',
        catalog=catalog,
        style_stats=style_stats_dict,
        reference_maps=[],  # Sin mapas de referencia para esta prueba
    )

    print(f"    Score total: {score_result.score}/100")
    print(f"    Auto-aprobable: {score_result.can_auto_accept}")
    print(f"    Blockers: {score_result.blockers}")
    print(f"    Dimensiones:")
    for dim, val in score_result.dimensions.items():
        print(f"      {dim}: {val}")

    # =========================================================================
    # PASO 6: Verificar resultado final
    # =========================================================================
    print_step(6, "Verificar resultado final")

    print(f"\n  {'=' * 70}")
    print(f"  RESULTADO FINAL")
    print(f"  {'=' * 70}")
    print(f"  Score: {score_result.score:.1f}/100")
    print(f"  Puede auto-aprobarse: {score_result.can_auto_accept}")
    print(f"  Blockers: {len(score_result.blockers)}")
    if score_result.blockers:
        for b in score_result.blockers:
            print(f"    - {b}")

    # Criterios de aceptacion
    score_ok = score_result.score >= 88
    blockers_ok = len(score_result.blockers) == 0

    print(f"\n  Criterios de aceptacion:")
    print(f"    Score >= 88: {'[OK] CUMPLE' if score_ok else '[X] NO CUMPLE'} ({score_result.score:.1f})")
    print(f"    Sin blockers: {'[OK] CUMPLE' if blockers_ok else '[X] NO CUMPLE'} ({len(score_result.blockers)} blockers)")

    if score_ok and blockers_ok:
        print(f"\n  {'=' * 70}")
        print(f"  MAPA APROBADO - Todo el pipeline funciona correctamente")
        print(f"  {'=' * 70}")
    else:
        print(f"\n  {'=' * 70}")
        print(f"  MAPA REQUIERE AJUSTES - Revisar dimensiones y blockers")
        print(f"  {'=' * 70}")

    # Limpiar
    try:
        os.remove(tmp_db)
    except PermissionError:
        pass

    return score_ok and blockers_ok


if __name__ == '__main__':
    success = main()
    sys.exit(0 if success else 1)
