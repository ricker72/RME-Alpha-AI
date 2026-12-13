#!/usr/bin/env python3
# generators/ecology_populator.py
#
# Motor de población ecológica y urbana para nodos del MacroBlueprint.
#
# Recibe el LayoutResult de TopologicalLayoutCompiler y genera:
#   - Centros de spawn y colocación de criaturas (hunt / dungeon_quest)
#   - Colocación de casas con puerta, cama, tamaño y coordenadas de entrada (city)

from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from generators.graph_to_layout import LayoutResult, LayoutNode, LayoutEdge
from schemas.macro_graph import MacroBlueprint


# ---------------------------------------------------------------------------
# Estructuras de datos de salida
# ---------------------------------------------------------------------------
@dataclass
class SpawnCenter:
    """Centro de spawn de criaturas en una zona del grafo."""

    id: str
    x: int
    y: int
    z: int
    radius: int  # en SQMs
    node_id: str  # nodo del grafo al que pertenece


@dataclass
class MonsterSpawn:
    """Una criatura individual dentro de un centro de spawn."""

    center_id: str
    name: str
    x: int
    y: int
    z: int
    spawntime: int  # segundos


@dataclass
class HousePlacement:
    """Colocación completa de una casa en el mapa."""

    house_id: int
    name: str
    town_id: int
    entry_x: int
    entry_y: int
    entry_z: int
    rent: int
    size: int  # SQMs interiores
    door_x: int
    door_y: int
    door_z: int
    bed_x: int
    bed_y: int
    bed_z: int
    interior_tiles: list[tuple[int, int, int]] = field(default_factory=list)
    node_id: str = ""


@dataclass
class EcologyResult:
    """Resultado completo de la población ecológica."""

    spawn_centers: list[SpawnCenter] = field(default_factory=list)
    monster_spawns: list[MonsterSpawn] = field(default_factory=list)
    house_placements: list[HousePlacement] = field(default_factory=list)
    statistics: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# Populador ecológico
# ---------------------------------------------------------------------------
class MacroEcologyPopulator:
    """Puebla nodos del grafo topológico con criaturas y casas estilo CipSoft."""

    # Monstruos recomendados por rol de nodo (estilo CipSoft)
    DEFAULT_MONSTERS_BY_ROLE: dict[str, list[dict[str, Any]]] = {
        "corridor_chokepoint": [
            {"name": "Orc Warrior", "weight": 0.6, "spawntime": 60},
            {"name": "Orc Berserker", "weight": 0.4, "spawntime": 90},
        ],
        "aoe_arena": [
            {"name": "Dragon", "weight": 0.5, "spawntime": 120},
            {"name": "Dragon Hatchling", "weight": 0.5, "spawntime": 60},
        ],
        "treasure_pocket": [
            {"name": "Demon", "weight": 0.7, "spawntime": 180},
            {"name": "Demon Skeleton", "weight": 0.3, "spawntime": 90},
        ],
    }

    def __init__(
        self,
        layout: LayoutResult,
        blueprint: Optional[MacroBlueprint] = None,
        default_town_id: int = 1,
        layout_nodes: Optional[list] = None,
    ):
        self.layout = layout
        self.blueprint = blueprint
        self.default_town_id = default_town_id
        self._house_counter = 1
        self._spawn_counter = 1
        # layout_nodes permite usar nodos de CompilationResult (que tiene node_positions
        # en lugar de lista de LayoutNode)
        self._layout_nodes = layout_nodes

    # ------------------------------------------------------------------
    # API principal
    # ------------------------------------------------------------------
    def populate(self) -> EcologyResult:
        """Ejecuta la población ecológica sobre todos los nodos del layout."""
        result = EcologyResult()

        # Índice de nodos por id para acceso rápido
        # Usar layout_nodes si se proporcionó (CompilationResult), sino usar layout.nodes
        if self._layout_nodes is not None:
            layout_nodes = self._layout_nodes
        else:
            layout_nodes = self.layout.nodes

        node_by_id: dict[str, Any] = {n.id: n for n in layout_nodes}

        # 1. Poblar nodos de caza
        hunt_roles = {"aoe_arena", "corridor_chokepoint", "treasure_pocket"}
        for node in layout_nodes:
            if node.role in hunt_roles:
                self._populate_hunt_node(node, result)

        # 2. Poblar nodos urbanos
        urban_roles = {"residential", "market"}
        for node in layout_nodes:
            if node.role in urban_roles:
                self._populate_urban_node(node, node_by_id, result)

        # 3. Estadísticas
        result.statistics = {
            "spawn_centers": len(result.spawn_centers),
            "monster_spawns": len(result.monster_spawns),
            "houses": len(result.house_placements),
            "nodes_populated": len(result.spawn_centers) + len(result.house_placements),
        }

        return result

    # ------------------------------------------------------------------
    # Nodos de caza (spawns de criaturas)
    # ------------------------------------------------------------------
    def _populate_hunt_node(self, node: LayoutNode, result: EcologyResult) -> None:
        """Coloca centros de spawn y criaturas en un nodo de caza."""
        # Obtener spawn_profile del nodo o usar valores por defecto según rol
        spawn_profile = self._get_spawn_profile(node)
        if not spawn_profile:
            return

        monsters = spawn_profile.get("monsters", [])
        if not monsters:
            monsters = self.DEFAULT_MONSTERS_BY_ROLE.get(node.role, [])

        pack_size = spawn_profile.get("pack_size", 3)
        spawn_radius = spawn_profile.get("spawn_radius", node.approx_radius)

        # Calcular área caminable desde el patch_compact_json del nodo
        walkable_tiles = self._extract_walkable_tiles(node)

        # Si no hay datos de patch, generar posiciones sintéticas dentro del radio
        if not walkable_tiles:
            walkable_tiles = self._generate_synthetic_walkable(node, spawn_radius)

        # Filtrar: solo tiles caminables (walkable == 1) y sin transición Z.
        # Se mantienen como tuplas de 4 (x, y, walkable, has_fc) para uso posterior.
        valid_spawn_tiles_4 = [
            (tx, ty, walkable, has_fc)
            for tx, ty, walkable, has_fc in walkable_tiles
            if walkable and not has_fc
        ]

        if not valid_spawn_tiles_4:
            return

        # Determinar número de centros de spawn según el radio y densidad
        num_centers = max(1, min(pack_size, len(valid_spawn_tiles_4) // 2 + 1))
        # Extraer solo coordenadas (x, y) para distribución de centros
        center_candidates = [(tx, ty) for tx, ty, _, _ in valid_spawn_tiles_4]
        # Distribuir centros de forma orgánica (no todos en el mismo punto)
        center_tiles = self._distribute_centers(center_candidates, num_centers, spawn_radius)

        # Determinar si usamos datos sintéticos (patch_compact_json == "{}")
        # o datos de FTS (coordenadas relativas al origen del motivo)
        using_synthetic = (node.patch_compact_json == "{}")

        # Crear conjunto de tiles caminables para validación de monstruos
        # Solo filtrar por walkable_tiles cuando usamos datos sintéticos
        # (los datos de FTS tienen coordenadas relativas al motivo, no absolutas)
        walkable_set = None
        if using_synthetic:
            walkable_set = {(tx, ty) for tx, ty, _, _ in valid_spawn_tiles_4}

        # Crear centros de spawn y asignar criaturas
        for i, (cx, cy) in enumerate(center_tiles):
            center_id = f"sc_{node.id}_{i}"
            center = SpawnCenter(
                id=center_id,
                x=cx,
                y=cy,
                z=node.z,
                radius=spawn_radius,
                node_id=node.id,
            )
            result.spawn_centers.append(center)

            # Asignar criaturas al centro según pesos
            # (solo filtrar por walkable_tiles con datos sintéticos)
            self._assign_monsters_to_center(
                center, monsters, pack_size, result, walkable_tiles=walkable_set
            )

    def _get_spawn_profile(self, node: LayoutNode) -> Optional[dict[str, Any]]:
        """Obtiene el spawn_profile del nodo o construye uno por defecto según el rol."""
        # Intentar leer del blueprint si está disponible
        if self.blueprint is not None:
            for bn in self.blueprint.nodes:
                bn_id = getattr(bn, 'node_id', getattr(bn, 'id', None))
                node_id = getattr(node, 'node_id', getattr(node, 'id', None))
                bn_spawn = getattr(bn, 'spawn_profile', None)
                if bn_id == node_id and bn_spawn is not None:
                    return bn_spawn

        # Construir perfil por defecto basado en el rol del nodo
        default_monsters = self.DEFAULT_MONSTERS_BY_ROLE.get(node.role, [])
        if default_monsters:
            return {
                "monsters": default_monsters,
                "pack_size": 3,
                "spawn_radius": max(node.approx_radius, 3),
            }

        return None

    def _extract_walkable_tiles(
        self, node: LayoutNode
    ) -> list[tuple[int, int, bool, bool]]:
        """Extrae tiles caminables del patch_compact_json del nodo.

        Returns: lista de (x, y, walkable, has_floorchange)
        Soporta tanto lista plana de celdas como lista de filas (matriz).
        """
        tiles: list[tuple[int, int, bool, bool]] = []
        patch_raw = node.patch_compact_json
        if not patch_raw or patch_raw == "{}":
            return tiles

        try:
            patch = json.loads(patch_raw)
        except (json.JSONDecodeError, TypeError):
            return tiles

        # Normalizar: aceptar lista plana de celdas o lista de filas (matriz)
        cells: list[dict] = []
        if isinstance(patch, list):
            for item in patch:
                if isinstance(item, dict):
                    cells.append(item)  # lista plana de celdas
                elif isinstance(item, list):
                    for cell in item:
                        if isinstance(cell, dict):
                            cells.append(cell)  # lista de filas (matriz)

        for cell in cells:
            if not isinstance(cell, dict):
                continue
            cx = cell.get("x")
            cy = cell.get("y")
            walkable = cell.get("walkable", True)
            role = cell.get("role", "ground")
            has_fc = role in ("transition",) or walkable is False
            if cx is not None and cy is not None:
                tiles.append((int(cx), int(cy), bool(walkable), has_fc))

        return tiles

    def _generate_synthetic_walkable(
        self, node: LayoutNode, radius: int
    ) -> list[tuple[int, int, bool, bool]]:
        """Genera tiles caminables sintéticos dentro del radio del nodo."""
        tiles: list[tuple[int, int, bool, bool]] = []
        cx, cy = int(node.x), int(node.y)

        # Generar un cuadrado caminable centrado en el nodo
        half = max(radius, 2)
        for dy in range(-half, half + 1):
            for dx in range(-half, half + 1):
                # Forma circular aproximada
                if dx * dx + dy * dy <= half * half:
                    tiles.append((cx + dx, cy + dy, True, False))

        return tiles

    def _distribute_centers(
        self,
        tiles: list[tuple[int, int]],
        num_centers: int,
        radius: int,
    ) -> list[tuple[int, int]]:
        """Distribuye centros de spawn de forma orgánica sobre los tiles disponibles."""
        if not tiles or num_centers <= 0:
            return []

        if num_centers >= len(tiles):
            return tiles[:num_centers]

        # Selección determinista: distribuir en una rejilla orgánica
        centers: list[tuple[int, int]] = []
        step = max(1, len(tiles) // num_centers)

        for i in range(num_centers):
            idx = (i * step + step // 2) % len(tiles)
            centers.append(tiles[idx])

        return centers

    def _assign_monsters_to_center(
        self,
        center: SpawnCenter,
        monsters: list[dict[str, Any]],
        pack_size: int,
        result: EcologyResult,
        walkable_tiles: Optional[set[tuple[int, int]]] = None,
    ) -> None:
        """Asigna criaturas a un centro de spawn respetando pesos y estilo CipSoft.

        Si se proveen walkable_tiles, solo se colocan monstruos en posiciones
        que sean caminables (evita paredes, agua, escaleras).
        """
        if not monsters:
            return

        # Normalizar pesos
        total_weight = sum(m.get("weight", 1.0) for m in monsters)
        if total_weight <= 0:
            total_weight = len(monsters)

        # Determinar cuántas criaturas por tipo según pack_size y pesos
        remaining = pack_size
        for m in monsters:
            weight = m.get("weight", 1.0)
            count = max(1, int(round(weight / total_weight * pack_size)))
            count = min(count, remaining)
            if count <= 0:
                continue

            # Distribuir las criaturas de este tipo alrededor del centro
            placed = 0
            j = 0
            max_attempts = pack_size * 4  # evitar bucle infinito
            while placed < count and j < max_attempts:
                angle = (j * 2.399963229728653) % (2 * math.pi)  # ángulo áureo
                dist = 1 + (j % 3)  # 1-2 SQMs del centro
                mx = center.x + int(round(math.cos(angle) * dist))
                my = center.y + int(round(math.sin(angle) * dist))

                # Si hay restricción de tiles caminables, verificar posición
                if walkable_tiles is not None and (mx, my) not in walkable_tiles:
                    j += 1
                    continue

                result.monster_spawns.append(
                    MonsterSpawn(
                        center_id=center.id,
                        name=m["name"],
                        x=mx,
                        y=my,
                        z=center.z,
                        spawntime=int(m.get("spawntime", 60)),
                    )
                )
                placed += 1
                j += 1

            remaining -= count
            if remaining <= 0:
                break

    # ------------------------------------------------------------------
    # Nodos urbanos (casas)
    # ------------------------------------------------------------------
    def _populate_urban_node(
        self,
        node: LayoutNode,
        node_by_id: dict[str, LayoutNode],
        result: EcologyResult,
    ) -> None:
        """Coloca una casa en un nodo residencial o de mercado."""
        house_profile = self._get_house_profile(node)
        if not house_profile:
            return

        house_name = house_profile.get("house_name", f"Casa {node.id}")
        town_id = house_profile.get("town_id", self.default_town_id)
        rent_per_sqm = house_profile.get("rent_per_sqm", 50)

        # Extraer interior del nodo desde patch_compact_json
        interior_tiles = self._extract_interior_tiles(node)

        if not interior_tiles:
            # Generar interior sintético basado en el radio
            interior_tiles = self._generate_synthetic_interior(node)

        if not interior_tiles:
            return

        size = len(interior_tiles)
        rent = size * rent_per_sqm

        # Encontrar una puerta válida (tile en el borde del interior con acceso al exterior)
        door_pos = self._find_door_position(node, interior_tiles, node_by_id)
        if door_pos is None:
            return

        door_x, door_y, door_z = door_pos

        # La entrada está justo fuera de la puerta (tile caminable adyacente)
        entry_x, entry_y, entry_z = self._find_entry_position(
            node, door_x, door_y, door_z, interior_tiles
        )

        # Colocar cama dentro del interior (tile más alejado de la puerta)
        bed_pos = self._find_bed_position(interior_tiles, door_x, door_y)

        house = HousePlacement(
            house_id=self._house_counter,
            name=house_name,
            town_id=town_id,
            entry_x=entry_x,
            entry_y=entry_y,
            entry_z=entry_z,
            rent=rent,
            size=size,
            door_x=door_x,
            door_y=door_y,
            door_z=door_z,
            bed_x=bed_pos[0],
            bed_y=bed_pos[1],
            bed_z=bed_pos[2],
            interior_tiles=interior_tiles,
            node_id=node.id,
        )
        result.house_placements.append(house)
        self._house_counter += 1

    def _get_house_profile(self, node: LayoutNode) -> Optional[dict[str, Any]]:
        """Obtiene el house_profile del nodo o construye uno por defecto."""
        if self.blueprint is not None:
            for bn in self.blueprint.nodes:
                bn_id = getattr(bn, 'node_id', getattr(bn, 'id', None))
                node_id = getattr(node, 'node_id', getattr(node, 'id', None))
                bn_house = getattr(bn, 'house_profile', None)
                if bn_id == node_id and bn_house is not None:
                    return bn_house
        return None

    def _extract_interior_tiles(self, node: LayoutNode) -> list[tuple[int, int, int]]:
        """Extrae tiles interiores del nodo desde patch_compact_json.

        Returns: lista de (x, y, z) que son interiores (ground, no borde)
        Soporta tanto lista plana de celdas como lista de filas (matriz).
        """
        tiles: list[tuple[int, int, int]] = []
        patch_raw = node.patch_compact_json
        if not patch_raw or patch_raw == "{}":
            return tiles

        try:
            patch = json.loads(patch_raw)
        except (json.JSONDecodeError, TypeError):
            return tiles

        # Normalizar: aceptar lista plana de celdas o lista de filas (matriz)
        cells: list[dict] = []
        if isinstance(patch, list):
            for item in patch:
                if isinstance(item, dict):
                    cells.append(item)
                elif isinstance(item, list):
                    for cell in item:
                        if isinstance(cell, dict):
                            cells.append(cell)

        for cell in cells:
            if not isinstance(cell, dict):
                continue
            cx = cell.get("x")
            cy = cell.get("y")
            role = cell.get("role", "ground")
            walkable = cell.get("walkable", True)
            if cx is not None and cy is not None and walkable:
                # Interior: ground o detail (no borde ni estructura de pared)
                if role in ("ground", "detail"):
                    tiles.append((int(cx), int(cy), node.z))

        return tiles

    def _generate_synthetic_interior(self, node: LayoutNode) -> list[tuple[int, int, int]]:
        """Genera un interior sintético para la casa."""
        tiles: list[tuple[int, int, int]] = []
        cx, cy = int(node.x), int(node.y)
        half = max(node.approx_radius - 1, 2)

        for dy in range(-half, half + 1):
            for dx in range(-half, half + 1):
                if dx * dx + dy * dy <= half * half:
                    tiles.append((cx + dx, cy + dy, node.z))

        return tiles

    def _find_door_position(
        self,
        node: LayoutNode,
        interior_tiles: list[tuple[int, int, int]],
        node_by_id: dict[str, LayoutNode],
    ) -> Optional[tuple[int, int, int]]:
        """Encuentra una posición válida para la puerta en el borde del interior."""
        if not interior_tiles:
            return None

        interior_set = {(tx, ty) for tx, ty, _ in interior_tiles}
        z = interior_tiles[0][2]

        # Buscar un tile interior que tenga al menos un vecino exterior (para la puerta)
        for tx, ty, _ in interior_tiles:
            # Verificar los 4 vecinos cardinales
            neighbors = [(tx + 1, ty), (tx - 1, ty), (tx, ty + 1), (tx, ty - 1)]
            for nx, ny in neighbors:
                if (nx, ny) not in interior_set:
                    # Este tile está en el borde - candidato para puerta
                    return (tx, ty, z)

        # Si no hay borde claro, usar el primer tile interior
        return (interior_tiles[0][0], interior_tiles[0][1], z)

    def _find_entry_position(
        self,
        node: LayoutNode,
        door_x: int,
        door_y: int,
        door_z: int,
        interior_tiles: list[tuple[int, int, int]],
    ) -> tuple[int, int, int]:
        """Encuentra la posición de entrada justo fuera de la puerta.

        Standard RME: entry está en el tile exterior caminable adyacente a la puerta.
        """
        interior_set = {(tx, ty) for tx, ty, _ in interior_tiles}

        # Intentar los 4 vecinos cardinales de la puerta
        for dx, dy in [(1, 0), (-1, 0), (0, 1), (0, -1)]:
            ex, ey = door_x + dx, door_y + dy
            if (ex, ey) not in interior_set:
                return (ex, ey, door_z)

        # Fallback: entrada en la propia puerta
        return (door_x, door_y, door_z)

    def _find_bed_position(
        self,
        interior_tiles: list[tuple[int, int, int]],
        door_x: int,
        door_y: int,
    ) -> tuple[int, int, int]:
        """Encuentra una posición para la cama dentro del interior.

        Coloca la cama lo más alejada posible de la puerta (estilo CipSoft).
        """
        if not interior_tiles:
            return (door_x, door_y, interior_tiles[0][2] if interior_tiles else 0)

        # Encontrar el tile interior más alejado de la puerta
        best_tile = interior_tiles[0]
        best_dist = -1.0
        for tx, ty, tz in interior_tiles:
            dist = math.hypot(tx - door_x, ty - door_y)
            if dist > best_dist:
                best_dist = dist
                best_tile = (tx, ty, tz)

        return best_tile


__all__ = [
    "SpawnCenter",
    "MonsterSpawn",
    "HousePlacement",
    "EcologyResult",
    "MacroEcologyPopulator",
]
