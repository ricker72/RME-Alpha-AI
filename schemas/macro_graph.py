#!/usr/bin/env python3
# schemas/macro_graph.py
#
# Esquema del contrato JSON que Nemotron 3.5 Super VL emite como plano maestro
# (MacroBlueprint) para el Motor de Planificación Macro por Grafos Topológicos
# estilo CipSoft.
#
# Define la estructura de datos (dataclasses) y el diccionario JSON Schema
# correspondiente para validación estructural previa a la compilación espacial.

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Literal, Optional

# ---------------------------------------------------------------------------
# Tipos literales
# ---------------------------------------------------------------------------
BlueprintType = Literal["hunt", "city", "dungeon_quest"]

NodeRole = Literal[
    "entrance",
    "corridor_chokepoint",
    "aoe_arena",
    "treasure_pocket",
    "plaza",
    "market",
    "residential",
    "temple_castle",
    "vertical_transition",
]

ConnectionType = Literal["path", "bridge", "stairs", "sewer_grate", "door"]


# ---------------------------------------------------------------------------
# Nodo de zona
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MacroNode:
    """Una zona del plano macro."""

    id: str
    role: NodeRole
    z: int
    approx_radius: int  # en SQMs
    corridor_width: int  # 1-2 (bloqueo Knights) | 4+ (AoE/Kiting)
    monster_density: float  # 0.0 .. 1.0
    motif_query: str  # consulta para spatial_motifs_fts
    # --- Perfiles opcionales para generación de ecosistema y urbanismo ---
    spawn_profile: Optional[dict[str, Any]] = None  # para hunt / dungeon_quest
    house_profile: Optional[dict[str, Any]] = None  # para residential / market en city


# ---------------------------------------------------------------------------
# Arista de conexión dirigida
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MacroEdge:
    """Conexión dirigida entre dos nodos del plano macro."""

    from_node: str
    to_node: str
    connection_type: ConnectionType
    is_shortcut: bool = False


# ---------------------------------------------------------------------------
# Plano maestro (MacroBlueprint)
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class MacroBlueprint:
    """Contrato JSON del plano maestro emitido por Nemotron 3.5 Super VL."""

    blueprint_type: BlueprintType
    theme_biome: str
    nodes: tuple[MacroNode, ...] = ()
    edges: tuple[MacroEdge, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Convierte el plano a diccionario serializable a JSON."""
        return {
            "blueprint_type": self.blueprint_type,
            "theme_biome": self.theme_biome,
            "nodes": [asdict(n) for n in self.nodes],
            "edges": [asdict(e) for e in self.edges],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MacroBlueprint":
        """Reconstruye un MacroBlueprint desde un diccionario (ej. JSON parseado)."""
        nodes = tuple(
            MacroNode(
                id=n["id"],
                role=n["role"],
                z=n["z"],
                approx_radius=n["approx_radius"],
                corridor_width=n["corridor_width"],
                monster_density=n["monster_density"],
                motif_query=n["motif_query"],
                spawn_profile=n.get("spawn_profile"),
                house_profile=n.get("house_profile"),
            )
            for n in data.get("nodes", [])
        )
        edges = tuple(
            MacroEdge(
                from_node=e["from_node"],
                to_node=e["to_node"],
                connection_type=e["connection_type"],
                is_shortcut=e.get("is_shortcut", False),
            )
            for e in data.get("edges", [])
        )
        return cls(
            blueprint_type=data["blueprint_type"],
            theme_biome=data["theme_biome"],
            nodes=nodes,
            edges=edges,
        )


# ---------------------------------------------------------------------------
# JSON Schema estructural (para validación previa por jsonschema o similar)
# ---------------------------------------------------------------------------
MACRO_GRAPH_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "$id": "https://rme-alpha.ai/schemas/macro_graph.schema.json",
    "title": "MacroBlueprint",
    "description": "Plano maestro por grafos topológicos estilo CipSoft (hunt / city / dungeon_quest)",
    "type": "object",
    "required": ["blueprint_type", "theme_biome", "nodes", "edges"],
    "additionalProperties": False,
    "properties": {
        "blueprint_type": {
            "type": "string",
            "enum": ["hunt", "city", "dungeon_quest"],
            "description": "Tipo de plano maestro",
        },
        "theme_biome": {
            "type": "string",
            "description": "Bioma/temática (ej. dragon_lair, medieval_port_city, underground_sewers)",
        },
        "nodes": {
            "type": "array",
            "items": {
                "type": "object",
                "required": [
                    "id",
                    "role",
                    "z",
                    "approx_radius",
                    "corridor_width",
                    "monster_density",
                    "motif_query",
                ],
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string", "description": "Identificador único del nodo"},
                    "role": {
                        "type": "string",
                        "enum": [
                            "entrance",
                            "corridor_chokepoint",
                            "aoe_arena",
                            "treasure_pocket",
                            "plaza",
                            "market",
                            "residential",
                            "temple_castle",
                            "vertical_transition",
                        ],
                    },
                    "z": {"type": "integer", "minimum": 0, "description": "Piso (nivel z)"},
                    "approx_radius": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Radio aproximado de la zona en SQMs",
                    },
                    "corridor_width": {
                        "type": "integer",
                        "minimum": 1,
                        "description": "Ancho del pasillo: 1-2 (bloqueo Knights), 4+ (AoE/Kiting)",
                    },
                    "monster_density": {
                        "type": "number",
                        "minimum": 0.0,
                        "maximum": 1.0,
                        "description": "Densidad de monstruos (0.0 .. 1.0)",
                    },
                    "motif_query": {
                        "type": "string",
                        "description": "Consulta para spatial_motifs_fts (ej. 'open_area', 'corridor')",
                    },
                    "spawn_profile": {
                        "type": "object",
                        "description": "Perfil de generación de criaturas para nodos de caza (hunt / dungeon_quest)",
                        "properties": {
                            "monsters": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "required": ["name", "weight", "spawntime"],
                                    "properties": {
                                        "name": {"type": "string", "description": "Nombre del monstruo (debe existir en monsters.xml)"},
                                        "weight": {"type": "number", "minimum": 0.0, "maximum": 1.0, "description": "Peso relativo de aparición (0.0 .. 1.0)"},
                                        "spawntime": {"type": "integer", "minimum": 1, "description": "Tiempo de respawn en segundos"},
                                    },
                                },
                            },
                            "pack_size": {
                                "type": "integer",
                                "minimum": 1,
                                "description": "Número de criaturas por grupo de spawn",
                            },
                            "spawn_radius": {
                                "type": "integer",
                                "minimum": 1,
                                "description": "Radio del área de spawn en SQMs",
                            },
                        },
                    },
                    "house_profile": {
                        "type": "object",
                        "description": "Perfil de casa para nodos urbanos (residential / market en city)",
                        "properties": {
                            "house_name": {"type": "string", "description": "Nombre de la casa"},
                            "town_id": {"type": "integer", "minimum": 1, "description": "ID de la ciudad asociada"},
                            "rent_per_sqm": {
                                "type": "integer",
                                "minimum": 0,
                                "description": "Alquiler por SQM interior",
                            },
                        },
                    },
                },
            },
        },
        "edges": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["from_node", "to_node", "connection_type"],
                "additionalProperties": False,
                "properties": {
                    "from_node": {"type": "string", "description": "Nodo origen"},
                    "to_node": {"type": "string", "description": "Nodo destino"},
                    "connection_type": {
                        "type": "string",
                        "enum": ["path", "bridge", "stairs", "sewer_grate", "door"],
                    },
                    "is_shortcut": {
                        "type": "boolean",
                        "default": False,
                        "description": "Si es un atajo alternativo",
                    },
                },
            },
        },
    },
}


__all__ = [
    "BlueprintType",
    "NodeRole",
    "ConnectionType",
    "MacroNode",
    "MacroEdge",
    "MacroBlueprint",
    "MACRO_GRAPH_JSON_SCHEMA",
]
