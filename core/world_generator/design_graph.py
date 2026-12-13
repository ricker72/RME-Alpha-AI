#!/usr/bin/env python3
# core/world_generator/design_graph.py
#
# Motor de Planificación por Grafos de Diseño Mundial (Fase 14).
#
# Define dataclasses inmutables para representar nodos y aristas de un
# grafo de diseño mundial, permitiendo posicionamiento tanto absoluto
# (x, y, z) como relativo (anchor) para evitar solapamientos entre
# estructuras cuando los LLMs diseñan mapas.

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

# Anclas de posicionamiento relativo soportadas
VALID_ANCHORS = {
    "center",           # Centro del mapa
    "north_of",         # Al norte de otro nodo
    "south_of",         # Al sur de otro nodo
    "east_of",          # Al este de otro nodo
    "west_of",          # Al oeste de otro nodo
    "north_east_of",    # Noreste de otro nodo
    "north_west_of",    # Noroeste de otro nodo
    "south_east_of",    # Sureste de otro nodo
    "south_west_of",    # Suroeste de otro nodo
}


@dataclass(frozen=True)
class DesignNode:
    """Nodo de diseño inmutable.

    Puede posicionarse de dos formas:
      - Absoluto: x, y, z proporcionados directamente.
      - Relativo: anchor referencia otro node_id con una dirección,
        y el compilador resuelve las coordenadas finales en la Capa 1.
    """

    node_id: str
    role: str  # entrance, plaza, temple, market, residential, harbor, etc.
    approx_radius: int  # en SQMs, usado para evitar solapamientos

    # Posicionamiento absoluto (opcional)
    x: Optional[int] = None
    y: Optional[int] = None
    z: int = 0

    # Posicionamiento relativo (opcional, se usa si x/y no se dan)
    anchor: Optional[str] = None  # "north_of:<node_id>", "center", etc.
    anchor_offset_x: int = 0  # desplazamiento adicional desde el ancla
    anchor_offset_y: int = 0

    # Metadatos adicionales
    theme_biome: str = "default"
    corridor_width: int = 2  # 1-2 caballeros, 4+ AoE/Kiting
    monster_density: float = 0.0
    motif_query: str = "open_area"
    custom_properties: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Valida que el nodo tenga al menos una forma de posicionamiento."""
        if self.x is None and self.y is None and self.anchor is None:
            raise ValueError(
                f"Nodo '{self.node_id}' debe tener coordenadas (x, y) o un anchor"
            )
        if self.anchor is not None:
            self._validate_anchor()

    def _validate_anchor(self) -> None:
        """Valida que el anchor tenga un formato válido."""
        if self.anchor == "center":
            return
        parts = self.anchor.split("_of:", 1)
        if len(parts) != 2:
            raise ValueError(
                f"Anchor inválido '{self.anchor}': usa 'center' o 'direccion_of:<node_id>'"
            )
        direction, target_id = parts
        valid_dirs = {
            "north", "south", "east", "west",
            "north_east", "north_west", "south_east", "south_west",
        }
        if direction not in valid_dirs:
            raise ValueError(
                f"Dirección de anchor inválida '{direction}': {sorted(valid_dirs)}"
            )
        if not target_id:
            raise ValueError(f"Anchor '{self.anchor}' no especifica nodo objetivo")

    def is_relative(self) -> bool:
        """Devuelve True si el nodo usa posicionamiento relativo."""
        return self.x is None or self.y is None

    def resolve_position(
        self,
        resolved_nodes: Dict[str, Tuple[int, int, int]],
        map_width: int = 256,
        map_height: int = 256,
    ) -> Tuple[int, int, int]:
        """Resuelve la posición final (x, y, z) del nodo.

        Si el nodo tiene coordenadas absolutas, las devuelve directamente.
        Si usa anchor, calcula la posición relativa al nodo ancla.
        """
        if self.x is not None and self.y is not None:
            return (self.x, self.y, self.z)

        if self.anchor is None:
            raise ValueError(
                f"Nodo '{self.node_id}' no tiene posición resoluble"
            )

        if self.anchor == "center":
            cx = map_width // 2 + self.anchor_offset_x
            cy = map_height // 2 + self.anchor_offset_y
            return (cx, cy, self.z)

        parts = self.anchor.split("_of:", 1)
        direction = parts[0]
        target_id = parts[1]

        if target_id not in resolved_nodes:
            raise ValueError(
                f"Nodo '{self.node_id}' referencia ancla '{target_id}' no resuelta aún"
            )

        tx, ty, tz = resolved_nodes[target_id]
        radius_sum = self.approx_radius  # separación mínima entre nodos

        if direction == "north":
            return (tx, ty - radius_sum - self.anchor_offset_y, self.z)
        if direction == "south":
            return (tx, ty + radius_sum + self.anchor_offset_y, self.z)
        if direction == "east":
            return (tx + radius_sum + self.anchor_offset_x, ty, self.z)
        if direction == "west":
            return (tx - radius_sum - self.anchor_offset_x, ty, self.z)
        if direction == "north_east":
            return (
                tx + radius_sum + self.anchor_offset_x,
                ty - radius_sum - self.anchor_offset_y,
                self.z,
            )
        if direction == "north_west":
            return (
                tx - radius_sum - self.anchor_offset_x,
                ty - radius_sum - self.anchor_offset_y,
                self.z,
            )
        if direction == "south_east":
            return (
                tx + radius_sum + self.anchor_offset_x,
                ty + radius_sum + self.anchor_offset_y,
                self.z,
            )
        if direction == "south_west":
            return (
                tx - radius_sum - self.anchor_offset_x,
                ty + radius_sum + self.anchor_offset_y,
                self.z,
            )

        raise ValueError(f"Dirección de anchor desconocida: {direction}")


@dataclass(frozen=True)
class DesignEdge:
    """Arista de diseño inmutable entre dos nodos."""

    from_node: str
    to_node: str
    connection_type: str = "path"  # path, bridge, stairs, door, sewer_grate
    is_shortcut: bool = False
    corridor_width: int = 2
    custom_properties: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        valid_types = {"path", "bridge", "stairs", "door", "sewer_grate"}
        if self.connection_type not in valid_types:
            raise ValueError(
                f"connection_type inválido '{self.connection_type}': {valid_types}"
            )


@dataclass(frozen=True)
class WorldDesignGraph:
    """Grafo de diseño mundial inmutable.

    Contiene nodos y aristas que describen la estructura lógica de un mapa
    antes de ser compilado a coordenadas físicas por EightLayerMapCompiler.
    """

    graph_id: str
    theme_biome: str = "default"
    nodes: Tuple[DesignNode, ...] = field(default_factory=tuple)
    edges: Tuple[DesignEdge, ...] = field(default_factory=tuple)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        """Valida que todas las aristas referencien nodos existentes."""
        node_ids = {n.node_id for n in self.nodes}
        for edge in self.edges:
            if edge.from_node not in node_ids:
                raise ValueError(
                    f"Arista '{edge.from_node}->{edge.to_node}' referencia "
                    f"nodo origen inexistente: {edge.from_node}"
                )
            if edge.to_node not in node_ids:
                raise ValueError(
                    f"Arista '{edge.from_node}->{edge.to_node}' referencia "
                    f"nodo destino inexistente: {edge.to_node}"
                )

    def get_node(self, node_id: str) -> Optional[DesignNode]:
        """Devuelve un nodo por su ID, o None si no existe."""
        for n in self.nodes:
            if n.node_id == node_id:
                return n
        return None

    def get_edges_from(self, node_id: str) -> Tuple[DesignEdge, ...]:
        """Devuelve todas las aristas que salen de un nodo."""
        return tuple(e for e in self.edges if e.from_node == node_id)

    def get_edges_to(self, node_id: str) -> Tuple[DesignEdge, ...]:
        """Devuelve todas las aristas que llegan a un nodo."""
        return tuple(e for e in self.edges if e.to_node == node_id)

    def has_cycle(self) -> bool:
        """Detecta si el grafo contiene al menos un ciclo dirigido."""
        adj: Dict[str, List[str]] = {n.node_id: [] for n in self.nodes}
        for e in self.edges:
            adj[e.from_node].append(e.to_node)

        WHITE, GRAY, BLACK = 0, 1, 2
        color = {nid: WHITE for nid in adj}

        def dfs(u: str) -> bool:
            color[u] = GRAY
            for v in adj.get(u, []):
                if color.get(v, WHITE) == GRAY:
                    return True
                if color.get(v, WHITE) == WHITE and dfs(v):
                    return True
            color[u] = BLACK
            return False

        for nid in adj:
            if color[nid] == WHITE:
                if dfs(nid):
                    return True
        return False

    def to_dict(self) -> Dict[str, Any]:
        """Serializa el grafo a diccionario JSON."""
        return {
            "graph_id": self.graph_id,
            "theme_biome": self.theme_biome,
            "nodes": [
                {
                    "node_id": n.node_id,
                    "role": n.role,
                    "approx_radius": n.approx_radius,
                    "x": n.x,
                    "y": n.y,
                    "z": n.z,
                    "anchor": n.anchor,
                    "anchor_offset_x": n.anchor_offset_x,
                    "anchor_offset_y": n.anchor_offset_y,
                    "theme_biome": n.theme_biome,
                    "corridor_width": n.corridor_width,
                    "monster_density": n.monster_density,
                    "motif_query": n.motif_query,
                    "custom_properties": n.custom_properties,
                }
                for n in self.nodes
            ],
            "edges": [
                {
                    "from_node": e.from_node,
                    "to_node": e.to_node,
                    "connection_type": e.connection_type,
                    "is_shortcut": e.is_shortcut,
                    "corridor_width": e.corridor_width,
                    "custom_properties": e.custom_properties,
                }
                for e in self.edges
            ],
            "metadata": self.metadata,
        }


__all__ = [
    "DesignNode",
    "DesignEdge",
    "WorldDesignGraph",
    "VALID_ANCHORS",
]
