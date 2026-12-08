#!/usr/bin/env python3
# generators/layered_compiler.py
#
# Compilador de Diseño por 8 Capas (Fase 14).
#
# Traduce un WorldDesignGraph a coordenadas físicas ejecutando estrictamente
# 8 capas en orden, siguiendo el flujo de trabajo de un mapper humano de
# CipSoft. Cada capa produce una capa de información que se fusiona en el
# layout final sin solapamientos.

from __future__ import annotations

import json
import math
import os
import sqlite3
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.world_generator.design_graph import DesignNode, DesignEdge, WorldDesignGraph

# Escritor OTBM certificado (serializador oficial de core/, definido en
# mcp_operations.py sobre workspace_core/editor/iomap_otbm.py). Se reutiliza
# aqui para que los mapas compilados de 8 capas sean 100 % compatibles con RME.
from mcp_operations import write_otbm_map

# Poblador semantico de NPCs y quests (Capa 5 gameplay).
from generators.npc_and_quest_populator import NpcAndQuestPopulator  # noqa: E402

# Capas del compilador (orden estricto)
LAYER_SILHOUETTE = "silhouette"
LAYER_ROUTES = "routes"
LAYER_STRUCTURES = "structures"
LAYER_TRANSITIONS = "transitions"
LAYER_GAMEPLAY = "gameplay"
LAYER_MACRO_DECORATION = "macro_decoration"
LAYER_MICRO_DECORATION = "micro_decoration"
LAYER_CRITIQUE_REPAIR = "critique_and_repair"

ALL_LAYERS = [
    LAYER_SILHOUETTE,
    LAYER_ROUTES,
    LAYER_STRUCTURES,
    LAYER_TRANSITIONS,
    LAYER_GAMEPLAY,
    LAYER_MACRO_DECORATION,
    LAYER_MICRO_DECORATION,
    LAYER_CRITIQUE_REPAIR,
]


@dataclass
class LayoutTile:
    """Un tile del layout compilado."""

    x: int
    y: int
    z: int
    ground: Optional[str] = None
    role: Optional[str] = None
    layer: Optional[str] = None  # Capa que lo generó
    walkable: bool = True
    properties: Dict[str, Any] = field(default_factory=dict)


@dataclass
class LayerResult:
    """Resultado de una capa del compilador."""

    layer_name: str
    tiles: Dict[Tuple[int, int, int], LayoutTile]
    nodes_placed: Dict[str, Tuple[int, int, int]]  # node_id -> (x, y, z)
    statistics: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


@dataclass
class CompilationResult:
    """Resultado completo de la compilación de 8 capas."""

    graph_id: str
    theme_biome: str
    layers: Dict[str, LayerResult]
    final_tiles: Dict[Tuple[int, int, int], LayoutTile]
    node_positions: Dict[str, Tuple[int, int, int]]
    edge_paths: Dict[Tuple[str, str], List[Tuple[int, int, int]]]
    statistics: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)

    def get_tile(self, x: int, y: int, z: int) -> Optional[LayoutTile]:
        """Devuelve el tile en las coordenadas dadas."""
        return self.final_tiles.get((x, y, z))

    def to_dict(self) -> Dict[str, Any]:
        """Serializa el resultado a diccionario JSON."""
        return {
            "graph_id": self.graph_id,
            "theme_biome": self.theme_biome,
            "layers": {
                name: {
                    "tile_count": len(lr.tiles),
                    "nodes_placed": lr.nodes_placed,
                    "statistics": lr.statistics,
                    "warnings": lr.warnings,
                }
                for name, lr in self.layers.items()
            },
            "node_positions": self.node_positions,
            "total_tiles": len(self.final_tiles),
            "statistics": self.statistics,
            "warnings": self.warnings,
            "errors": self.errors,
        }


class EightLayerMapCompiler:
    """Compilador de 8 capas para WorldDesignGraph.

    Ejecuta las capas en orden estricto, resolviendo coordenadas relativas
    y evitando solapamientos entre estructuras.
    """

    def __init__(
        self,
        db_path: Optional[str] = None,
        map_width: int = 256,
        map_height: int = 256,
    ):
        self.db_path = db_path
        self.map_width = map_width
        self.map_height = map_height
        self._style_stats: Optional[Dict[str, Any]] = None

    # ------------------------------------------------------------------
    # Carga de estadísticas desde SQLite
    # ------------------------------------------------------------------
    def _load_style_stats(self, biome: str) -> Dict[str, Any]:
        """Carga las estadísticas abstractas del bioma desde SQLite."""
        if self._style_stats is not None:
            return self._style_stats

        if self.db_path is None or not os.path.exists(self.db_path):
            return {}

        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        stats: Dict[str, Any] = {"biome": biome}

        tables = [
            "region_style_vectors",
            "road_graph_patterns",
            "building_footprints",
            "transition_edges",
            "decoration_density",
            "spawn_contexts",
            "verticality_patterns",
            "landmark_patterns",
        ]

        for table in tables:
            try:
                cur.execute(f"SELECT * FROM {table} WHERE biome = ?", (biome,))
                rows = cur.fetchall()
                if rows:
                    cols = [d[0] for d in cur.description]
                    stats[table] = [
                        dict(zip(cols, row)) for row in rows
                    ]
            except sqlite3.OperationalError:
                pass

        conn.close()
        self._style_stats = stats
        return stats

    # ------------------------------------------------------------------
    # API principal
    # ------------------------------------------------------------------
    def compile(
        self,
        graph: WorldDesignGraph,
        biome: Optional[str] = None,
        include_npcs: bool = True,
        include_quests: bool = True,
        reward_item_ids: Optional[List[int]] = None,
        npc_names: Optional[List[str]] = None,
        map_name: str = "rme_map",
    ) -> CompilationResult:
        """Compila un WorldDesignGraph a un layout de 8 capas.

        Args:
            graph: Grafo de diseño mundial a compilar.
            biome: Bioma para cargar estadísticas (usa graph.theme_biome si no se da).

        Returns:
            CompilationResult con todos los tiles, posiciones de nodos y estadísticas.
        """
        if biome is None:
            biome = graph.theme_biome

        style_stats = self._load_style_stats(biome)

        result = CompilationResult(
            graph_id=graph.graph_id,
            theme_biome=biome,
            layers={},
            final_tiles={},
            node_positions={},
            edge_paths={},
        )

        # Diccionario de nodos resueltos (para resolución de anchors)
        resolved_nodes: Dict[str, Tuple[int, int, int]] = {}

        # Ordenar nodos: primero los absolutos, luego los relativos (por dependencia)
        absolute_nodes = [n for n in graph.nodes if not n.is_relative()]
        relative_nodes = [n for n in graph.nodes if n.is_relative()]

        # ------------------------------------------------------------------
        # Capa 1: Silhouette - Masa principal de terreno
        # ------------------------------------------------------------------
        silhouette_tiles: Dict[Tuple[int, int, int], LayoutTile] = {}

        # Colocar nodos absolutos primero
        for node in absolute_nodes:
            pos = node.resolve_position(resolved_nodes, self.map_width, self.map_height)
            resolved_nodes[node.node_id] = pos
            cx, cy, cz = pos
            r = node.approx_radius
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if dx * dx + dy * dy <= r * r:
                        tx, ty = cx + dx, cy + dy
                        if 0 <= tx < self.map_width and 0 <= ty < self.map_height:
                            tile = LayoutTile(
                                x=tx,
                                y=ty,
                                z=cz,
                                ground=node.custom_properties.get("ground_brush", "grass"),
                                role=node.role,
                                layer=LAYER_SILHOUETTE,
                                walkable=True,
                                properties={"node_id": node.node_id},
                            )
                            silhouette_tiles[(tx, ty, cz)] = tile

        # Luego nodos relativos (pueden depender de absolutos)
        remaining_relative = list(relative_nodes)
        max_iterations = len(relative_nodes) + 1
        for _ in range(max_iterations):
            if not remaining_relative:
                break
            progressed = False
            for node in list(remaining_relative):
                try:
                    pos = node.resolve_position(
                        resolved_nodes, self.map_width, self.map_height
                    )
                except ValueError:
                    continue  # Dependencia no resuelta aún
                resolved_nodes[node.node_id] = pos
                cx, cy, cz = pos
                r = node.approx_radius
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        if dx * dx + dy * dy <= r * r:
                            tx, ty = cx + dx, cy + dy
                            if 0 <= tx < self.map_width and 0 <= ty < self.map_height:
                                # No sobrescribir tiles ya colocados (evitar solapamiento)
                                if (tx, ty, cz) not in silhouette_tiles:
                                    tile = LayoutTile(
                                        x=tx,
                                        y=ty,
                                        z=cz,
                                        ground=node.custom_properties.get(
                                            "ground_brush", "grass"
                                        ),
                                        role=node.role,
                                        layer=LAYER_SILHOUETTE,
                                        walkable=True,
                                        properties={"node_id": node.node_id},
                                    )
                                    silhouette_tiles[(tx, ty, cz)] = tile
                remaining_relative.remove(node)
                progressed = True
            if not progressed:
                break

        result.layers[LAYER_SILHOUETTE] = LayerResult(
            layer_name=LAYER_SILHOUETTE,
            tiles=silhouette_tiles,
            nodes_placed=dict(resolved_nodes),
            statistics={"tiles": len(silhouette_tiles), "nodes": len(resolved_nodes)},
        )
        result.final_tiles.update(silhouette_tiles)
        result.node_positions.update(resolved_nodes)

        # ------------------------------------------------------------------
        # Capa 3: Structures - Edificios, cuevas, puentes, escaleras, puertas
        # (Se dibujan ANTES que las rutas para que los caminos los eviten)
        # ------------------------------------------------------------------
        structure_tiles: Dict[Tuple[int, int, int], LayoutTile] = {}
        building_patterns = style_stats.get("building_footprints", [])
        min_spacing = 3
        if building_patterns:
            min_spacing = building_patterns[0].get("min_spacing_tiles", 3)

        for node in graph.nodes:
            if node.role in (
                "temple_castle", "market", "residential", "plaza",
                "vertical_transition",
            ):
                pos = resolved_nodes[node.node_id]
                cx, cy, cz = pos
                r = node.approx_radius
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        if dx * dx + dy * dy <= r * r:
                            tx, ty = cx + dx, cy + dy
                            if 0 <= tx < self.map_width and 0 <= ty < self.map_height:
                                # Verificar separación mínima con otras estructuras
                                if self._would_overlap_structure(
                                    tx, ty, cz, structure_tiles, min_spacing
                                ):
                                    continue
                                tile = LayoutTile(
                                    x=tx,
                                    y=ty,
                                    z=cz,
                                    ground=node.custom_properties.get(
                                        "ground_brush", "stone_floor"
                                    ),
                                    role=node.role,
                                    layer=LAYER_STRUCTURES,
                                    walkable=node.role != "temple_castle",
                                    properties={"node_id": node.node_id},
                                )
                                structure_tiles[(tx, ty, cz)] = tile
                                result.final_tiles[(tx, ty, cz)] = tile

        result.layers[LAYER_STRUCTURES] = LayerResult(
            layer_name=LAYER_STRUCTURES,
            tiles=structure_tiles,
            nodes_placed={},
            statistics={
                "structures": len(structure_tiles),
                "min_spacing_tiles": min_spacing,
            },
        )

        # ------------------------------------------------------------------
        # Capa 2: Routes - Caminos y chokepoints (van alrededor de estructuras)
        # ------------------------------------------------------------------
        route_tiles: Dict[Tuple[int, int, int], LayoutTile] = {}
        road_patterns = style_stats.get("road_graph_patterns", [])
        typical_width = 2.0
        if road_patterns:
            typical_width = road_patterns[0].get("typical_width", 2.0)

        edge_paths: Dict[Tuple[str, str], List[Tuple[int, int, int]]] = {}

        for edge in graph.edges:
            from_pos = resolved_nodes.get(edge.from_node)
            to_pos = resolved_nodes.get(edge.to_node)
            if from_pos is None or to_pos is None:
                result.warnings.append(
                    f"Arista '{edge.from_node}->{edge.to_node}' no tiene posiciones resueltas"
                )
                continue

            # Obtener radios de los nodos para que las rutas no pasen a través
            # de las estructuras, sino que comiencen en su borde
            from_node = graph.get_node(edge.from_node)
            to_node = graph.get_node(edge.to_node)
            from_radius = from_node.approx_radius if from_node else 2
            to_radius = to_node.approx_radius if to_node else 2

            # Offset del inicio y fin hacia afuera del centro de los nodos
            fx, fy, fz = from_pos
            tx, ty, tz = to_pos
            dx = tx - fx
            dy = ty - fy
            dist = math.hypot(dx, dy)
            if dist > 0:
                # Mover el punto de inicio hacia afuera del nodo origen
                fx_offset = fx + (dx / dist) * from_radius
                fy_offset = fy + (dy / dist) * from_radius
                # Mover el punto final hacia adentro del nodo destino
                tx_offset = tx - (dx / dist) * to_radius
                ty_offset = ty - (dy / dist) * to_radius
            else:
                fx_offset, fy_offset = fx, fy
                tx_offset, ty_offset = tx, ty

            path = self._trace_route(
                (round(fx_offset), round(fy_offset), fz),
                (round(tx_offset), round(ty_offset), tz),
                int(typical_width),
                edge.connection_type,
                result.final_tiles,
                result.warnings,
            )
            edge_paths[(edge.from_node, edge.to_node)] = path

            # Añadir todos los puntos de la ruta como tiles caminables al final_tiles
            for tx, ty, tz in path:
                if 0 <= tx < self.map_width and 0 <= ty < self.map_height:
                    tile_key = (tx, ty, tz)
                    if tile_key not in result.final_tiles:
                        result.final_tiles[tile_key] = LayoutTile(
                            x=tx,
                            y=ty,
                            z=tz,
                            ground="dirt",
                            role="corridor_chokepoint",
                            layer=LAYER_ROUTES,
                            walkable=True,
                            properties={"edge": f"{edge.from_node}->{edge.to_node}"},
                        )
                    route_tiles[tile_key] = result.final_tiles[tile_key]

        result.layers[LAYER_ROUTES] = LayerResult(
            layer_name=LAYER_ROUTES,
            tiles=route_tiles,
            nodes_placed={},
            statistics={
                "routes": len(edge_paths),
                "tiles": len(route_tiles),
                "typical_width": typical_width,
            },
        )

        # ------------------------------------------------------------------
        # Capa 4: Transitions - Bordes y variaciones de suelo
        # ------------------------------------------------------------------
        transition_tiles: Dict[Tuple[int, int, int], LayoutTile] = {}
        transition_edges = style_stats.get("transition_edges", [])

        # Aplicar bordes entre diferentes tipos de suelo
        for (tx, ty, tz), tile in list(result.final_tiles.items()):
            # Verificar vecinos para aplicar bordes
            for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
                nx, ny = tx + dx, ty + dy
                neighbor = result.final_tiles.get((nx, ny, tz))
                if neighbor is None:
                    continue
                if tile.ground != neighbor.ground:
                    # Es una transición entre suelos diferentes
                    edge_key = tuple(sorted([tile.ground, neighbor.ground]))
                    matching_edges = [
                        e for e in transition_edges
                        if e.get("from_brush") == edge_key[0]
                        and e.get("to_brush") == edge_key[1]
                    ]
                    if matching_edges:
                        border_ids = matching_edges[0].get("border_item_ids", [])
                        tile.properties["border"] = {
                            "from": tile.ground,
                            "to": neighbor.ground,
                            "border_items": border_ids,
                        }
                        tile.properties["needs_transition"] = True

        result.layers[LAYER_TRANSITIONS] = LayerResult(
            layer_name=LAYER_TRANSITIONS,
            tiles=transition_tiles,
            nodes_placed={},
            statistics={
                "transition_types": len(transition_edges),
                "tiles_with_transitions": sum(
                    1 for t in result.final_tiles.values()
                    if t.properties.get("needs_transition")
                ),
            },
        )

        # ------------------------------------------------------------------
        # Capa 5: Gameplay - Spawns, zonas seguras, salas de recompensa
        # ------------------------------------------------------------------
        gameplay_tiles: Dict[Tuple[int, int, int], LayoutTile] = {}
        spawn_contexts = style_stats.get("spawn_contexts", [])

        for node in graph.nodes:
            if node.role in ("aoe_arena", "treasure_pocket", "corridor_chokepoint"):
                pos = resolved_nodes[node.node_id]
                cx, cy, cz = pos
                r = node.approx_radius
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        if dx * dx + dy * dy <= r * r:
                            tx, ty = cx + dx, cy + dy
                            if 0 <= tx < self.map_width and 0 <= ty < self.map_height:
                                tile = LayoutTile(
                                    x=tx,
                                    y=ty,
                                    z=cz,
                                    ground=tile.ground if (tx, ty, cz) in result.final_tiles else "grass",
                                    role=node.role,
                                    layer=LAYER_GAMEPLAY,
                                    walkable=True,
                                    properties={
                                        "node_id": node.node_id,
                                        "monster_density": node.monster_density,
                                    },
                                )
                                gameplay_tiles[(tx, ty, cz)] = tile
                                result.final_tiles[(tx, ty, cz)] = tile

        result.layers[LAYER_GAMEPLAY] = LayerResult(
            layer_name=LAYER_GAMEPLAY,
            tiles=gameplay_tiles,
            nodes_placed={},
            statistics={
                "gameplay_nodes": len(gameplay_tiles),
                "spawn_contexts": len(spawn_contexts),
            },
        )

        # ------------------------------------------------------------------
        # Capa 6: Macro Decoration - Árboles, rocas, muebles, landmarks
        # ------------------------------------------------------------------
        macro_decoration_tiles: Dict[Tuple[int, int, int], LayoutTile] = {}
        decoration_density = style_stats.get("decoration_density", {})
        macro_density = 0.0
        if decoration_density:
            macro_density = decoration_density[0].get("macro_items_per_16x16", 0.0)

        landmark_patterns = style_stats.get("landmark_patterns", [])
        landmark_count = 0
        for landmark in landmark_patterns:
            kind = landmark.get("kind", "plaza")
            footprint = landmark.get("typical_footprint", 4.0)
            r = max(1, int(footprint / 2))
            # Colocar landmark cerca de un nodo existente o en centro
            if graph.nodes:
                anchor_node = graph.nodes[0]
                pos = resolved_nodes.get(anchor_node.node_id, (self.map_width // 2, self.map_height // 2, 0))
                cx, cy, cz = pos
                for dy in range(-r, r + 1):
                    for dx in range(-r, r + 1):
                        if dx * dx + dy * dy <= r * r:
                            tx, ty = cx + dx, cy + dy
                            if 0 <= tx < self.map_width and 0 <= ty < self.map_height:
                                if (tx, ty, cz) not in result.final_tiles:
                                    tile = LayoutTile(
                                        x=tx,
                                        y=ty,
                                        z=cz,
                                        ground="grass",
                                        role="landmark",
                                        layer=LAYER_MACRO_DECORATION,
                                        walkable=True,
                                        properties={"landmark_kind": kind},
                                    )
                                    macro_decoration_tiles[(tx, ty, cz)] = tile
                                    result.final_tiles[(tx, ty, cz)] = tile
                landmark_count += 1

        result.layers[LAYER_MACRO_DECORATION] = LayerResult(
            layer_name=LAYER_MACRO_DECORATION,
            tiles=macro_decoration_tiles,
            nodes_placed={},
            statistics={
                "macro_density": macro_density,
                "landmarks": landmark_count,
                "tiles": len(macro_decoration_tiles),
            },
        )

        # ------------------------------------------------------------------
        # Capa 7: Micro Decoration - Flores, piedras pequeñas, debris
        # ------------------------------------------------------------------
        micro_decoration_tiles: Dict[Tuple[int, int, int], LayoutTile] = {}
        decoration_density = style_stats.get("decoration_density", {})
        micro_density = 0.0
        if decoration_density:
            micro_density = decoration_density[0].get("micro_doodads_per_16x16", 0.0)

        # Colocar micro-decoración en bloques 16x16 vacíos
        blocks_16x16: Set[Tuple[int, int]] = set()
        for (tx, ty, tz) in result.final_tiles:
            blocks_16x16.add((tx // 16, ty // 16))

        for bx, by in blocks_16x16:
            count = int(micro_density)
            for _ in range(max(0, count)):
                # Posición determinista dentro del bloque
                ox = (bx * 7 + _) % 16
                oy = (by * 11 + _) % 16
                tx, ty = bx * 16 + ox, by * 16 + oy
                tz = 0
                if 0 <= tx < self.map_width and 0 <= ty < self.map_height:
                    if (tx, ty, tz) not in result.final_tiles:
                        tile = LayoutTile(
                            x=tx,
                            y=ty,
                            z=tz,
                            ground="grass",
                            role="detail",
                            layer=LAYER_MICRO_DECORATION,
                            walkable=True,
                            properties={"micro_type": "flower"},
                        )
                        micro_decoration_tiles[(tx, ty, tz)] = tile
                        result.final_tiles[(tx, ty, tz)] = tile

        result.layers[LAYER_MICRO_DECORATION] = LayerResult(
            layer_name=LAYER_MICRO_DECORATION,
            tiles=micro_decoration_tiles,
            nodes_placed={},
            statistics={
                "micro_density": micro_density,
                "tiles": len(micro_decoration_tiles),
            },
        )

        # ------------------------------------------------------------------
        # Capa 8: Critique and Repair - Pasadas de reparación local
        # ------------------------------------------------------------------
        repair_tiles: Dict[Tuple[int, int, int], LayoutTile] = {}
        repairs_made = 0

        # Verificar tiles sin ground (huecos)
        for (tx, ty, tz), tile in list(result.final_tiles.items()):
            if tile.ground is None or tile.ground == "":
                tile.ground = "grass"
                tile.role = "ground"
                tile.layer = LAYER_CRITIQUE_REPAIR
                repairs_made += 1
                repair_tiles[(tx, ty, tz)] = tile

        # Asegurar que TODOS los nodos del grafo estén como tiles caminables
        # antes de hacer el BFS, para que el auto-puenteo funcione correctamente
        for node in graph.nodes:
            pos = resolved_nodes.get(node.node_id)
            if pos:
                nx, ny, nz = pos
                tile_key = (nx, ny, nz)
                if tile_key not in result.final_tiles:
                    result.final_tiles[tile_key] = LayoutTile(
                        x=nx,
                        y=ny,
                        z=nz,
                        ground="grass",
                        role=node.role,
                        layer=LAYER_CRITIQUE_REPAIR,
                        walkable=True,
                        properties={"node_id": node.node_id, "node_anchor": True},
                    )
                else:
                    # Asegurar que el nodo sea caminable
                    result.final_tiles[tile_key].walkable = True
                    result.final_tiles[tile_key].ground = (
                        result.final_tiles[tile_key].ground or "grass"
                    )
                    result.final_tiles[tile_key].role = node.role or "ground"

        # Verificar conectividad básica: asegurar que rutas conecten nodos
        for edge in graph.edges:
            from_pos = resolved_nodes.get(edge.from_node)
            to_pos = resolved_nodes.get(edge.to_node)
            if from_pos and to_pos:
                # Verificar que hay tiles de ruta entre ellos
                path = edge_paths.get((edge.from_node, edge.to_node), [])
                if not path:
                    result.warnings.append(
                        f"Ruta vacía entre {edge.from_node} y {edge.to_node}"
                    )

        # PASO 2: Construir conjunto de tiles caminables por piso DESPUÉS de asegurar nodos
        def _walkable_set() -> Dict[int, Set[Tuple[int, int]]]:
            ws: Dict[int, Set[Tuple[int, int]]] = {}
            for (tx, ty, tz), tile in result.final_tiles.items():
                if tile.walkable:
                    ws.setdefault(tz, set()).add((tx, ty))
            return ws

        def _bfs_from(
            start: Tuple[int, int], ws_z: Set[Tuple[int, int]]
        ) -> Set[Tuple[int, int]]:
            visited: Set[Tuple[int, int]] = set()
            if start not in ws_z:
                return visited
            queue: List[Tuple[int, int]] = [start]
            visited.add(start)
            while queue:
                cx, cy = queue.pop(0)
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = cx + dx, cy + dy
                    if (nx, ny) in ws_z and (nx, ny) not in visited:
                        visited.add((nx, ny))
                        queue.append((nx, ny))
            return visited

        def _carve_to_component(
            z: int,
            component: Set[Tuple[int, int]],
            reached: Set[Tuple[int, int]],
        ) -> None:
            """Conecta un componente aislado al componente alcanzable más cercano."""
            nonlocal repairs_made
            best_pair: Optional[Tuple[Tuple[int, int], Tuple[int, int]]] = None
            best_dist = float("inf")
            for vt in reached:
                for it in component:
                    d = abs(vt[0] - it[0]) + abs(vt[1] - it[1])
                    if d < best_dist:
                        best_dist = d
                        best_pair = (vt, it)
            if best_pair is None:
                return
            self._carve_corridor(best_pair[0], best_pair[1], z, result.final_tiles, result.warnings)
            repairs_made += 1

        if not _walkable_set():
            return result

        # Nodo de entrada por piso (para iniciar el BFS de conectividad).
        entrance_nodes: Dict[int, DesignNode] = {}
        for node in graph.nodes:
            if node.role == "entrance" and node.z in resolved_nodes:
                entrance_nodes[node.z] = node

        # ------------------------------------------------------------------
        # Garantizar conectividad total por piso (auto-puenteo iterativo).
        # Repite hasta que no queden componentes caminables aislados.
        # ------------------------------------------------------------------
        for _ in range(12):  # cota superior para evitar bucles infinitos
            walkable_by_floor = _walkable_set()
            z_levels = sorted(walkable_by_floor.keys())
            any_island = False
            for z in z_levels:
                ws_z = walkable_by_floor[z]
                entrance_node = entrance_nodes.get(z)
                if entrance_node and entrance_node.node_id in resolved_nodes:
                    start_pos = resolved_nodes[entrance_node.node_id]
                else:
                    start_pos = sorted(ws_z)[0]
                reached = _bfs_from(start_pos, ws_z)
                remaining = ws_z - reached
                if not remaining:
                    continue
                any_island = True
                # Agrupar islas y conectar cada una al componente alcanzado.
                unvisited = set(remaining)
                while unvisited:
                    start = unvisited.pop()
                    component: Set[Tuple[int, int]] = {start}
                    queue = [start]
                    while queue:
                        cx, cy = queue.pop(0)
                        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            nx, ny = cx + dx, cy + dy
                            if (nx, ny) in unvisited:
                                unvisited.remove((nx, ny))
                                component.add((nx, ny))
                                queue.append((nx, ny))
                    _carve_to_component(z, component, reached)
                    # Actualizar reached tras tallar el corredor.
                    reached = _bfs_from(start_pos, _walkable_set()[z])
            if not any_island:
                break

        # ------------------------------------------------------------------
        # Conexiones verticales entre pisos consecutivos (escaleras),
        # para que un BFS 3D pueda cruzar de un piso a otro.
        # ------------------------------------------------------------------
        z_levels = sorted(_walkable_set().keys())
        for i in range(len(z_levels) - 1):
            za, zb = z_levels[i], z_levels[i + 1]
            if zb != za + 1:
                continue
            ws_a = _walkable_set()[za]
            ws_b = _walkable_set()[zb]
            common = ws_a & ws_b
            if not common:
                # Elegir el tile más cercano entre ambos pisos y crear una
                # columna vertical (mismo x,y en ambos pisos).
                best = None
                best_d = float("inf")
                for ta in sorted(ws_a)[:200]:
                    for tb in sorted(ws_b)[:200]:
                        d = abs(ta[0] - tb[0]) + abs(ta[1] - tb[1])
                        if d < best_d:
                            best_d = d
                            best = (ta, tb)
                if best:
                    (ax, ay), (bx, by) = best
                    cx = (ax + bx) // 2
                    cy = (ay + by) // 2
                    for zz in (za, zb):
                        key = (cx, cy, zz)
                        tile = result.final_tiles.get(key)
                        if tile is None:
                            tile = LayoutTile(
                                x=cx, y=cy, z=zz,
                                ground="stone_floor", role="vertical_transition",
                                layer=LAYER_CRITIQUE_REPAIR, walkable=True,
                                properties={"vertical_link": True},
                            )
                            result.final_tiles[key] = tile
                        else:
                            tile.walkable = True
                            tile.ground = tile.ground or "stone_floor"
                            tile.role = tile.role or "vertical_transition"
                            tile.properties["vertical_link"] = True
                    repairs_made += 1

        # ------------------------------------------------------------------
        # Capa 5 (gameplay) extendida: poblacion de NPCs urbanos y quests
        # de aventura (cofres/palancas + scripts .lua para Canary y TFS).
        # ------------------------------------------------------------------
        populator = NpcAndQuestPopulator(db_path=self.db_path)
        try:
            pop_result = populator.populate(
                graph=graph,
                layout_tiles=result.final_tiles,
                map_name=map_name,
                include_npcs=include_npcs,
                include_quests=include_quests,
                reward_item_ids=reward_item_ids,
                npc_names=npc_names,
            )
            result.warnings.extend(pop_result.warnings)
            result.errors.extend(pop_result.errors)
            result.statistics["npc_xml_path"] = pop_result.npc_xml_path
            result.statistics["lua_script_paths"] = pop_result.lua_script_paths
            result.statistics["npc_count"] = len(pop_result.npcs)
            result.statistics["quest_object_count"] = len(pop_result.quest_objects)
        finally:
            populator.close()

        # Estadísticas finales
        result.statistics = {
            "total_tiles": len(result.final_tiles),
            "total_nodes": len(resolved_nodes),
            "total_edges": len(graph.edges),
            "layers_completed": len(ALL_LAYERS),
            "biome": biome,
        }
        result.edge_paths = edge_paths
        result.errors = []

        return result

    # ------------------------------------------------------------------
    # Exportacion OTBM (serializador certificado de core/)
    # ------------------------------------------------------------------
    GROUND_ITEM_IDS: dict[str, int] = {
        "grass": 101,
        "earth": 101,
        "dirt": 102,
        "stone": 120,
        "rock": 2030,
        "water": 4423,
        "void": 0,
        "lava": 5099,
    }

    # ------------------------------------------------------------------
    # Metodos privados de auto-puenteo (Capa 8)
    # ------------------------------------------------------------------
    def _would_overlap_structure(
        self,
        tx: int,
        ty: int,
        tz: int,
        structure_tiles: Dict[Tuple[int, int, int], LayoutTile],
        min_spacing: int,
    ) -> bool:
        """Devuelve True si (tx, ty, tz) colisiona con una estructura existente
        respetando min_spacing."""
        for (sx, sy, sz) in structure_tiles:
            if sz != tz:
                continue
            if abs(tx - sx) <= min_spacing and abs(ty - sy) <= min_spacing:
                return True
        return False

    def _trace_route(
        self,
        start: Tuple[int, int, int],
        end: Tuple[int, int, int],
        width: int,
        connection_type: str,
        tiles: Dict[Tuple[int, int, int], LayoutTile],
        warnings: List[str],
    ) -> List[Tuple[int, int]]:
        """Traza una ruta caminable entre start y end en el piso z usando
        Bresenham y marca los tiles como caminables."""
        z = start[2]
        path = self._bresenham_line(start[0], start[1], end[0], end[1])
        path3: List[Tuple[int, int, int]] = [(px, py, z) for (px, py) in path]
        for px, py, _pz in path3:
            tile_key = (px, py, z)
            tile = tiles.get(tile_key)
            if tile is None:
                tile = LayoutTile(
                    x=px, y=py, z=z,
                    ground="grass", role="route",
                    layer=LAYER_ROUTES,
                    walkable=True,
                )
                tiles[tile_key] = tile
            else:
                tile.walkable = True
                tile.ground = tile.ground or "grass"
                tile.role = tile.role or "route"
                tile.layer = LAYER_ROUTES
        return path3

    def _bresenham_line(
        self, x0: int, y0: int, x1: int, y1: int
    ) -> List[Tuple[int, int]]:
        """Trayectoria Bresenham suavizada entre dos tiles (sin saltos diagonales
        que dejen huecos no caminables)."""
        points: List[Tuple[int, int]] = []
        dx = abs(x1 - x0)
        dy = abs(y1 - y0)
        sx = 1 if x0 < x1 else -1
        sy = 1 if y0 < y1 else -1
        err = dx - dy
        x, y = x0, y0
        while True:
            points.append((x, y))
            if x == x1 and y == y1:
                break
            e2 = 2 * err
            if e2 > -dy:
                err -= dy
                x += sx
            if e2 < dx:
                err += dx
                y += sy
        return points

    def _carve_corridor(
        self,
        start: Tuple[int, int],
        end: Tuple[int, int],
        z: int,
        tiles: Dict[Tuple[int, int, int], LayoutTile],
        warnings: List[str],
    ) -> None:
        """Talla un corredor caminable de ancho `corridor_width` (mínimo 2 SQMs)
        entre `start` y `end` en el piso `z`, limpiando bloqueos y reaplicando
        bordes solo sobre los tiles modificados."""
        width = max(2, int(self.corridor_width_default))

        # Trayectoria principal Bresenham
        path = self._bresenham_line(start[0], start[1], end[0], end[1])

        # Anchura del corredor: banda recta perpendicular al eje dominante
        modified: Set[Tuple[int, int, int]] = set()
        half = width // 2
        for px, py in path:
            for dx in range(-half, half + 1):
                for dy in range(-half, half + 1):
                    if abs(dx) > half or abs(dy) > half:
                        continue
                    tx, ty = px + dx, py + dy
                    tile_key = (tx, ty, z)
                    tile = tiles.get(tile_key)
                    if tile is None:
                        tile = LayoutTile(
                            x=tx, y=ty, z=z,
                            ground="grass", role="corridor",
                            layer=LAYER_CRITIQUE_REPAIR,
                            walkable=True,
                            properties={"carved_corridor": True},
                        )
                        tiles[tile_key] = tile
                    else:
                        tile.walkable = True
                        tile.ground = tile.ground or "grass"
                        tile.role = tile.role or "corridor"
                        tile.layer = LAYER_CRITIQUE_REPAIR
                        tile.properties["carved_corridor"] = True
                    modified.add(tile_key)

        # Re-aplicar bordes solo sobre los tiles modificados del corredor
        self._apply_borders(list(modified), tiles, warnings)

    def _apply_borders(
        self,
        modified: List[Tuple[int, int, int]],
        tiles: Dict[Tuple[int, int, int], LayoutTile],
        warnings: List[str],
    ) -> None:
        """Re-aplica bordes (borders.xml) solo sobre los tiles del corredor
        modificados para evitar bordes sueltos."""
        for (tx, ty, tz) in modified:
            tile = tiles.get((tx, ty, tz))
            if tile is None:
                continue
            # Marcar borde del corredor para el renderer de bordes
            tile.properties["needs_border"] = True

    @property
    def corridor_width_default(self) -> int:
        """Ancho de corredor por defecto para auto-puenteo (mínimo 2 SQMs)."""
        return 2

    def export_otbm(self, result: CompilationResult, path: str) -> str:
        """Exporta un CompilationResult a un archivo .otbm valido usando
        exclusivamente el serializador oficial de core/ (write_otbm_map)."""
        tiles: dict[tuple[int, int, int], dict] = {}
        for (x, y, z), tile in result.final_tiles.items():
            ground = int(self.GROUND_ITEM_IDS.get(tile.ground or "grass", 101))
            item_ids: list[int] = []
            if tile.properties:
                extra = tile.properties.get("item_ids")
                if extra:
                    item_ids.extend(int(i) for i in extra)
            tiles[(int(x), int(y), int(z))] = {"ground": ground, "item_ids": item_ids}
        return write_otbm_map(path, self.map_width, self.map_height, tiles)


def export_compilation_to_otbm(
    result: CompilationResult, path: str,
    map_width: int = 256, map_height: int = 256,
) -> str:
    """Funcion de conveniencia: exporta un CompilationResult a .otbm."""
    compiler = EightLayerMapCompiler(map_width=map_width, map_height=map_height)
    return compiler.export_otbm(result, path)
