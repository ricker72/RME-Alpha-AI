#!/usr/bin/env python3
# generators/graph_to_layout.py
#
# Compilador de grafo topológico a layout espacial.
#
# Traduce un MacroBlueprint validado a coordenadas reales (x, y, z),
# consulta AdaptiveContextRetriever para obtener spatial_motifs reales de
# SQLite y genera el plan de construcción listo para materializar.

from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from schemas.macro_graph import MacroBlueprint, MacroEdge, MacroNode
from validators.topology_validator import validate_macro_blueprint, TopologyValidationResult

# Import opcional del retriever RAG (se usa solo si está disponible)
try:
    from rag.semantic_retriever import AdaptiveContextRetriever  # noqa: F401
    _RAG_AVAILABLE = True
except Exception:  # pragma: no cover - permite importar sin rag instalado
    _RAG_AVAILABLE = False

# ---------------------------------------------------------------------------
# Constantes de layout
# ---------------------------------------------------------------------------
DEFAULT_ORIGIN_X = 0
DEFAULT_ORIGIN_Y = 0
MIN_NODE_SEPARATION = 2.0  # separación mínima entre bordes de nodos (SQMs)
FORCE_ITERATIONS = 200     # iteraciones del layout force-directed
REPEL_STRENGTH = 40.0      # fuerza de repulsión entre nodos
ATTRACT_STRENGTH = 2.0     # fuerza de atracción por arista
DAMPING = 0.85             # amortiguación por iteración
ORGANIC_PERTURB_AMPLITUDE = 1.5  # amplitud de perturbación orgánica en caminos


# ---------------------------------------------------------------------------
# Estructuras de resultado
# ---------------------------------------------------------------------------
@dataclass
class LayoutNode:
    """Nodo posicionado en el layout espacial."""

    id: str
    role: str
    x: float
    y: float
    z: int
    approx_radius: int
    corridor_width: int
    monster_density: float
    motif_query: str
    patch_compact_json: str  # JSON compacto del parche seleccionado desde SQLite
    motif_score: float       # score de relevancia del parche seleccionado
    connected_edges: list[str] = field(default_factory=list)  # IDs de aristas incidentes


@dataclass
class LayoutEdge:
    """Arista trazada como camino orgánico."""

    from_node: str
    to_node: str
    connection_type: str
    is_shortcut: bool
    path: list[tuple[float, float]]  # puntos (x, y) del camino trazado
    corridor_width: int
    length_tiles: float


@dataclass
class LayoutResult:
    """Resultado completo de la compilación de un plano macro."""

    blueprint_type: str
    theme_biome: str
    origin_x: int
    origin_y: int
    nodes: list[LayoutNode]
    edges: list[LayoutEdge]
    floors: dict[int, list[str]]  # z -> lista de ids de nodos
    transitions: list[dict[str, Any]]  # transiciones verticales alineadas entre pisos
    validation: TopologyValidationResult
    statistics: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "blueprint_type": self.blueprint_type,
            "theme_biome": self.theme_biome,
            "origin_x": self.origin_x,
            "origin_y": self.origin_y,
            "nodes": [
                {
                    "id": n.id,
                    "role": n.role,
                    "x": round(n.x, 2),
                    "y": round(n.y, 2),
                    "z": n.z,
                    "approx_radius": n.approx_radius,
                    "corridor_width": n.corridor_width,
                    "monster_density": n.monster_density,
                    "motif_query": n.motif_query,
                    "patch_compact_json": n.patch_compact_json,
                    "motif_score": n.motif_score,
                    "connected_edges": n.connected_edges,
                }
                for n in self.nodes
            ],
            "edges": [
                {
                    "from_node": e.from_node,
                    "to_node": e.to_node,
                    "connection_type": e.connection_type,
                    "is_shortcut": e.is_shortcut,
                    "path": [[round(px, 2), round(py, 2)] for px, py in e.path],
                    "corridor_width": e.corridor_width,
                    "length_tiles": round(e.length_tiles, 2),
                }
                for e in self.edges
            ],
            "floors": {str(z): ids for z, ids in self.floors.items()},
            "transitions": self.transitions,
            "validation": {
                "ok": self.validation.ok,
                "errors": self.validation.errors,
                "warnings": self.validation.warnings,
            },
            "statistics": self.statistics,
        }


# ---------------------------------------------------------------------------
# Compilador
# ---------------------------------------------------------------------------
class TopologicalLayoutCompiler:
    """Compila un MacroBlueprint a un layout espacial con coordenadas (x, y, z)."""

    def __init__(
        self,
        retriever: Optional[Any] = None,
        db_path: Optional[str] = None,
        model_tier: str = "multimodal_macro",
    ):
        self.retriever = retriever
        self.db_path = db_path
        self.model_tier = model_tier
        self._retriever_owner = False  # si nosotros creamos el retriever, lo cerramos

    def _ensure_retriever(self) -> Optional[Any]:
        """Crea el retriever RAG si no se provisto uno."""
        if self.retriever is not None:
            return self.retriever
        if not _RAG_AVAILABLE:
            return None
        if self.db_path is None:
            return None
        try:
            self.retriever = AdaptiveContextRetriever(db_path=self.db_path)
            self._retriever_owner = True
            return self.retriever
        except Exception:
            return None

    def _close_retriever(self) -> None:
        if self._retriever_owner and self.retriever is not None:
            try:
                self.retriever.close()
            except Exception:
                pass
            self.retriever = None
            self._retriever_owner = False

    # ------------------------------------------------------------------
    # API principal
    # ------------------------------------------------------------------
    def compile(
        self,
        blueprint: MacroBlueprint,
        origin_x: int = DEFAULT_ORIGIN_X,
        origin_y: int = DEFAULT_ORIGIN_Y,
        hydrate_from_sqlite: bool = True,
    ) -> LayoutResult:
        """Compila un MacroBlueprint a un layout espacial.

        Args:
            blueprint: Plano macro validado.
            origin_x, origin_y: Coordenada de origen para el nodo "entrance".
            hydrate_from_sqlite: Si True, consulta AdaptiveContextRetriever para
                                 obtener patch_compact_json de cada nodo.

        Returns:
            LayoutResult con nodos posicionados, caminos trazados y transiciones.
        """
        # Validar topología primero
        validation = validate_macro_blueprint(blueprint)
        if not validation.ok:
            # Aún compilamos, pero marcamos los errores en el resultado
            pass

        retriever = self._ensure_retriever() if hydrate_from_sqlite else None

        try:
            # 1. Validación estructural básica
            node_map = {n.id: n for n in blueprint.nodes}
            edge_list = list(blueprint.edges)

            # 2. Layout por pisos (grid relajado determinista)
            floors_nodes: dict[int, list[MacroNode]] = {}
            for node in blueprint.nodes:
                floors_nodes.setdefault(node.z, []).append(node)

            layout_nodes: list[LayoutNode] = []
            node_positions: dict[str, tuple[float, float]] = {}

            # Colocar entrance en el origen
            entrance_nodes = [n for n in blueprint.nodes if n.role == "entrance"]
            if entrance_nodes:
                entrance = entrance_nodes[0]
                node_positions[entrance.id] = (float(origin_x), float(origin_y))

            # Para cada piso, aplicar grid relajado
            for z in sorted(floors_nodes.keys()):
                floor_nodes = floors_nodes[z]
                self._relaxed_grid_layout(
                    floor_nodes, edge_list, node_positions, z
                )

            # 3. Alinear transiciones verticales entre pisos
            self._align_vertical_transitions(blueprint, node_positions)

            # 4. Construir LayoutNode con hidratación RAG
            for node in blueprint.nodes:
                x, y = node_positions[node.id]
                patch_json, score = self._hydrate_node(
                    node, retriever
                )
                incident = [
                    e.from_node if e.to_node == node.id else e.to_node
                    for e in edge_list
                    if e.from_node == node.id or e.to_node == node.id
                ]
                layout_nodes.append(
                    LayoutNode(
                        id=node.id,
                        role=node.role,
                        x=x,
                        y=y,
                        z=node.z,
                        approx_radius=node.approx_radius,
                        corridor_width=node.corridor_width,
                        monster_density=node.monster_density,
                        motif_query=node.motif_query,
                        patch_compact_json=patch_json,
                        motif_score=score,
                        connected_edges=sorted(set(incident)),
                    )
                )

            # 5. Trazar caminos orgánicos para cada arista
            layout_edges: list[LayoutEdge] = []
            for edge in edge_list:
                src = node_positions[edge.from_node]
                dst = node_positions[edge.to_node]
                corridor_width = self._edge_corridor_width(edge, node_map)
                path = self._trace_organic_path(src, dst, corridor_width)
                layout_edges.append(
                    LayoutEdge(
                        from_node=edge.from_node,
                        to_node=edge.to_node,
                        connection_type=edge.connection_type,
                        is_shortcut=edge.is_shortcut,
                        path=path,
                        corridor_width=corridor_width,
                        length_tiles=self._path_length(path),
                    )
                )

            # 6. Detectar transiciones verticales alineadas
            transitions = self._detect_vertical_transitions(layout_edges, layout_nodes)

            # 7. Índice por pisos
            floors: dict[int, list[str]] = {}
            for n in layout_nodes:
                floors.setdefault(n.z, []).append(n.id)

            # 8. Estadísticas
            stats = {
                "total_nodes": len(layout_nodes),
                "total_edges": len(layout_edges),
                "total_floors": len(floors),
                "nodes_per_floor": {str(z): len(ids) for z, ids in sorted(floors.items())},
                "total_corridor_tiles": round(sum(e.length_tiles for e in layout_edges), 2),
                "hydrated_nodes": sum(1 for n in layout_nodes if n.patch_compact_json != "{}"),
            }

            return LayoutResult(
                blueprint_type=blueprint.blueprint_type,
                theme_biome=blueprint.theme_biome,
                origin_x=origin_x,
                origin_y=origin_y,
                nodes=layout_nodes,
                edges=layout_edges,
                floors=floors,
                transitions=transitions,
                validation=validation,
                statistics=stats,
            )
        finally:
            self._close_retriever()

    # ------------------------------------------------------------------
    # Layout por piso (grid relajado determinista)
    # ------------------------------------------------------------------
    def _relaxed_grid_layout(
        self,
        floor_nodes: list[MacroNode],
        edge_list: list[MacroEdge],
        node_positions: dict[str, tuple[float, float]],
        z: int,
    ) -> None:
        """Posiciona nodos de un piso en un grid relajado determinista.

        Respeta approx_radius (separación mínima entre nodos) y conecta
        nodos según aristas. Los nodos ya posicionados (entrance, alineados
        verticalmente) se mantienen como anclas.

        Este enfoque es numéricamente estable (no diverge como force-directed)
        y produce layouts orgánicos suficientes para planificación macro.
        """
        ids = [n.id for n in floor_nodes]
        n = len(ids)
        if n == 0:
            return

        node_by_id = {nd.id: nd for nd in floor_nodes}

        # Separación base por piso: radio máximo + margen
        max_radius = max((nd.approx_radius for nd in floor_nodes), default=4)
        cell_size = max_radius * 2 + MIN_NODE_SEPARATION

        # Identificar nodos ya posicionados (fixed/anclas)
        fixed_positions: dict[str, tuple[float, float]] = {}
        for nd in floor_nodes:
            if nd.id in node_positions:
                fixed_positions[nd.id] = node_positions[nd.id]

        # Colocar nodos fijos primero; ocupar celdas del grid
        occupied_cells: set[tuple[int, int]] = set()
        for fid, (fx, fy) in fixed_positions.items():
            cx, cy = int(fx // cell_size), int(fy // cell_size)
            occupied_cells.add((cx, cy))

        # Colocar nodos no fijos en espiral desde el origen (0,0)
        # usando el ángulo áureo para distribución determinista y orgánica
        GOLDEN_ANGLE = 2.399963229728653  # radianos (~137.5°)
        free_nodes = [nd for nd in floor_nodes if nd.id not in fixed_positions]

        for idx, nd in enumerate(free_nodes):
            angle = idx * GOLDEN_ANGLE
            r = cell_size * math.sqrt(idx + 1)
            cx = r * math.cos(angle)
            cy = r * math.sin(angle)

            # Ajustar a la celda del grid más cercana libre
            gx = int(round(cx / cell_size))
            gy = int(round(cy / cell_size))
            attempts = 0
            while (gx, gy) in occupied_cells and attempts < 50:
                # Expandir espiral
                attempts += 1
                offset = attempts
                gx = int(round(cx / cell_size)) + (offset % 3) - 1
                gy = int(round(cy / cell_size)) + ((offset // 3) % 3) - 1

            occupied_cells.add((gx, gy))
            pos_x = gx * cell_size + cell_size / 2
            pos_y = gy * cell_size + cell_size / 2

            # Ajustar finamente: empujar lejos de nodos vecinos muy cercanos
            for _ in range(10):  # iteraciones de relajación local
                moved = False
                for other_id in fixed_positions:
                    if other_id == nd.id:
                        continue
                    ox, oy = fixed_positions[other_id]
                    dist = math.hypot(pos_x - ox, pos_y - oy)
                    min_dist = (nd.approx_radius + node_by_id[other_id].approx_radius) + MIN_NODE_SEPARATION
                    if dist < min_dist and dist > 0.001:
                        push = (min_dist - dist) * 0.5
                        dx = (pos_x - ox) / dist
                        dy = (pos_y - oy) / dist
                        pos_x += dx * push
                        pos_y += dy * push
                        moved = True
                for other_nd in free_nodes:
                    if other_nd.id == nd.id:
                        continue
                    # Usar posición ya calculada si existe
                    pass  # las posiciones libres se resuelven por orden de espiral

            node_positions[nd.id] = (pos_x, pos_y)
            fixed_positions[nd.id] = (pos_x, pos_y)

    # ------------------------------------------------------------------
    # Alineación de transiciones verticales entre pisos
    # ------------------------------------------------------------------
    def _align_vertical_transitions(
        self,
        blueprint: MacroBlueprint,
        node_positions: dict[str, tuple[float, float]],
    ) -> None:
        """Alinea nodos de tipo stairs/sewer_grate/vertical_transition entre pisos.

        Para cada par de nodos conectados por una arista vertical (stairs,
        sewer_grate, door entre pisos distintos), fuerza que tengan la misma
        (x, y) para que la transición sea coherente entre z y z+1.
        """
        # Agrupar nodos verticales por piso
        vertical_nodes_by_z: dict[int, list[MacroNode]] = {}
        for node in blueprint.nodes:
            if node.role in ("vertical_transition",):
                vertical_nodes_by_z.setdefault(node.z, []).append(node)

        # Para cada arista de tipo stairs/sewer_grate entre pisos distintos,
        # alinear el nodo del piso superior al del inferior
        for edge in blueprint.edges:
            if edge.connection_type not in ("stairs", "sewer_grate"):
                continue
            src = edge.from_node
            dst = edge.to_node
            if src not in node_positions or dst not in node_positions:
                continue
            # Encontrar qué nodo está en qué piso
            src_node = next((n for n in blueprint.nodes if n.id == src), None)
            dst_node = next((n for n in blueprint.nodes if n.id == dst), None)
            if src_node is None or dst_node is None:
                continue
            if src_node.z == dst_node.z:
                continue  # misma planta, no necesita alineación vertical

            # El nodo del piso superior se alinea al del piso inferior
            if src_node.z > dst_node.z:
                upper, lower = src, dst
            else:
                upper, lower = dst, src

            lx, ly = node_positions[lower]
            node_positions[upper] = (lx, ly)

    # ------------------------------------------------------------------
    # Hidratación desde SQLite RAG
    # ------------------------------------------------------------------
    def _hydrate_node(
        self,
        node: MacroNode,
        retriever: Optional[Any],
    ) -> tuple[str, float]:
        """Consulta AdaptiveContextRetriever y selecciona el mejor parche.

        Returns:
            (patch_compact_json, score) — JSON compacto sin espacios y score
            de relevancia. Si no hay retriever o falla, devuelve ("{}", 0.0).
        """
        if retriever is None:
            return "{}", 0.0

        try:
            result = retriever.retrieve(
                query=node.motif_query,
                model_tier=self.model_tier,
                limit=5,
            )
            motifs = result.get("results", [])
            if not motifs:
                return "{}", 0.0

            # Seleccionar el primero (más relevante según FTS)
            best = motifs[0]
            patch_raw = best.get("patch_compact_json", "{}")
            try:
                patch_obj = json.loads(patch_raw)
                patch_compact = json.dumps(patch_obj, separators=(",", ":"))
            except (json.JSONDecodeError, TypeError):
                patch_compact = "{}"

            score = 1.0  # FTS ya ordena por relevancia
            return patch_compact, score
        except Exception:
            return "{}", 0.0

    # ------------------------------------------------------------------
    # Trazado de caminos orgánicos
    # ------------------------------------------------------------------
    def _edge_corridor_width(
        self, edge: MacroEdge, node_map: dict[str, MacroNode]
    ) -> int:
        """Ancho de corredor de la arista: el mínimo de los dos nodos extremos."""
        w1 = node_map[edge.from_node].corridor_width if edge.from_node in node_map else 2
        w2 = node_map[edge.to_node].corridor_width if edge.to_node in node_map else 2
        return min(w1, w2)

    def _trace_organic_path(
        self,
        src: tuple[float, float],
        dst: tuple[float, float],
        corridor_width: int,
    ) -> list[tuple[float, float]]:
        """Trazó un camino orgánico entre dos puntos.

        No usa líneas rectas: aplica una perturbación sinusoidal suave para
        simular caminos naturales de CipSoft. Respeta corridor_width como
        número de puntos intermedios (más ancho = más puntos de control).
        """
        x1, y1 = src
        x2, y2 = dst
        dx = x2 - x1
        dy = y2 - y1
        length = math.hypot(dx, dy)

        if length < 0.001:
            return [(x1, y1)]

        # Número de puntos intermedios basado en longitud y ancho de corredor
        n_points = max(2, int(length / 2.0) + corridor_width)
        path: list[tuple[float, float]] = []

        # Vector normal unitario para perturbación
        nx = -dy / length
        ny = dx / length

        # Fase determinista basada en coordenadas (no random)
        phase = (x1 + y1 + x2 + y2) * 0.7

        for i in range(n_points + 1):
            t = i / n_points
            # Interpolación lineal base
            px = x1 + dx * t
            py = y1 + dy * t
            # Perturbación orgánica sinusoidal (máxima en el centro)
            perturb = math.sin(math.pi * t + phase) * ORGANIC_PERTURB_AMPLITUDE
            perturb *= math.sin(math.pi * t)  # cero en los extremos
            px += nx * perturb
            py += ny * perturb
            path.append((px, py))

        return path

    @staticmethod
    def _path_length(path: list[tuple[float, float]]) -> float:
        """Longitud total del camino en tiles."""
        total = 0.0
        for i in range(1, len(path)):
            x1, y1 = path[i - 1]
            x2, y2 = path[i]
            total += math.hypot(x2 - x1, y2 - y1)
        return total

    # ------------------------------------------------------------------
    # Detección de transiciones verticales
    # ------------------------------------------------------------------
    def _detect_vertical_transitions(
        self,
        edges: list[LayoutEdge],
        nodes: list[LayoutNode],
    ) -> list[dict[str, Any]]:
        """Detecta transiciones verticales (stairs/sewer_grate) alineadas."""
        node_by_id = {n.id: n for n in nodes}
        transitions: list[dict[str, Any]] = []

        for edge in edges:
            if edge.connection_type not in ("stairs", "sewer_grate"):
                continue
            n1 = node_by_id.get(edge.from_node)
            n2 = node_by_id.get(edge.to_node)
            if n1 is None or n2 is None:
                continue
            if n1.z == n2.z:
                continue

            z_low = min(n1.z, n2.z)
            z_high = max(n1.z, n2.z)
            # Verificar alineación (misma x, y)
            aligned = abs(n1.x - n2.x) < 0.5 and abs(n1.y - n2.y) < 0.5

            transitions.append(
                {
                    "from_node": edge.from_node,
                    "to_node": edge.to_node,
                    "connection_type": edge.connection_type,
                    "z_from": n1.z,
                    "z_to": n2.z,
                    "x": round((n1.x + n2.x) / 2, 2),
                    "y": round((n1.y + n2.y) / 2, 2),
                    "aligned": aligned,
                    "is_shortcut": edge.is_shortcut,
                }
            )

        return transitions


# ---------------------------------------------------------------------------
# Alias de tipo (corregir referencia hacia adelante)
# ---------------------------------------------------------------------------
# MacroeEdge se referencia arriba antes de estar definido; se resuelve en runtime
# porque Python lo resuelve al ejecutar _edge_corridor_width.
# No se necesita hacer nada más.


__all__ = [
    "TopologicalLayoutCompiler",
    "LayoutNode",
    "LayoutEdge",
    "LayoutResult",
]
