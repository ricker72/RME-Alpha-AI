#!/usr/bin/env python3
# validators/topology_validator.py
#
# Validador de planos maestros MacroBlueprint estilo CipSoft.
#
# Garantiza matemáticamente la jugabilidad de un grafo topológico antes de
# construir tiles físicos:
#   1. Conectividad total (BFS/DFS): 100% de nodos alcanzables desde "entrance".
#   2. Regla de Loops de Caza: si blueprint_type == "hunt" y >= 5 nodos,
#      debe existir al menos un ciclo (evita backtracking aburrido).
#   3. Regla de Jerarquía Urbana: si blueprint_type == "city", zonas públicas
#      conectadas por calles >= 3 SQM y transiciones claras hacia áreas
#      periféricas o subterráneas.

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass
from typing import Any, Optional

# Imports solo para TYPE_CHECKING (evitan import circular con generators.*)
from typing import TYPE_CHECKING
if TYPE_CHECKING:
    from generators.ecology_populator import EcologyResult, HousePlacement, MonsterSpawn
    from generators.graph_to_layout import LayoutResult, LayoutNode

from schemas.macro_graph import (
    BlueprintType,
    MacroBlueprint,
    MacroEdge,
    MacroNode,
    NodeRole,
)

# ---------------------------------------------------------------------------
# Resultado de validación
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class TopologyValidationResult:
    ok: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        return self.ok and len(self.errors) == 0


# ---------------------------------------------------------------------------
# Validador
# ---------------------------------------------------------------------------
class TopologyValidator:
    """Valida la topología y jugabilidad de un MacroBlueprint."""

    def validate(
        self,
        blueprint: MacroBlueprint,
        layout: Optional[LayoutResult] = None,
        ecology: Optional[EcologyResult] = None,
    ) -> TopologyValidationResult:
        """Ejecuta todas las reglas de validación sobre el plano maestro.

        Args:
            blueprint: Plano maestro a validar.
            layout: Layout compilado opcional (para validar posiciones de
                    monstruos y casas).
            ecology: Resultado de población ecológica opcional (para validar
                     reglas de spawn e integridad de casas).
        """
        errors: list[str] = []
        warnings: list[str] = []

        # Validación estructural básica
        struct_errors, struct_warnings = self._validate_structure(blueprint)
        errors.extend(struct_errors)
        warnings.extend(struct_warnings)

        # Regla 1: Conectividad total desde "entrance"
        conn_errors, conn_warnings = self._validate_connectivity(blueprint)
        errors.extend(conn_errors)
        warnings.extend(conn_warnings)

        # Regla 2: Loops de cazar (solo hunt con >= 5 nodos)
        if blueprint.blueprint_type == "hunt":
            loop_errors, loop_warnings = self._validate_hunt_loop(blueprint)
            errors.extend(loop_errors)
            warnings.extend(loop_warnings)

        # Regla 2.5: Composición de caza / mazmorra (solo hunt y dungeon_quest)
        if blueprint.blueprint_type in ("hunt", "dungeon_quest"):
            comp_errors, comp_warnings = self._validate_hunt_composition(blueprint)
            errors.extend(comp_errors)
            warnings.extend(comp_warnings)

        # Regla 3: Jerarquía urbana (solo city)
        if blueprint.blueprint_type == "city":
            city_errors, city_warnings = self._validate_city_hierarchy(blueprint)
            errors.extend(city_errors)
            warnings.extend(city_warnings)

        # Regla 4: Anti-Spawnkill en Entrada (solo hunt)
        if layout is not None and ecology is not None:
            spawnkill_errors, spawnkill_warnings = self._validate_no_spawnkill_at_entrance(
                blueprint, layout, ecology
            )
            errors.extend(spawnkill_errors)
            warnings.extend(spawnkill_warnings)

            # Regla 5: Integridad de Casas
            house_errors, house_warnings = self._validate_house_integrity(ecology)
            errors.extend(house_errors)
            warnings.extend(house_warnings)

        return TopologyValidationResult(
            ok=len(errors) == 0,
            errors=tuple(errors),
            warnings=tuple(warnings),
        )

    # ------------------------------------------------------------------
    # Estructura básica
    # ------------------------------------------------------------------
    def _validate_structure(self, blueprint: MacroBlueprint) -> tuple[list[str], list[str]]:
        errors: list[str] = []

        if not blueprint.nodes:
            errors.append("MacroBlueprint debe tener al menos un nodo")
            return errors, []

        # El nodo entrance es obligatorio para conectividad
        node_ids = {n.id for n in blueprint.nodes}
        entrance_ids = [n.id for n in blueprint.nodes if n.role == "entrance"]
        if not entrance_ids:
            errors.append("MacroBlueprint debe contener exactamente un nodo con role='entrance'")
        elif len(entrance_ids) > 1:
            errors.append(f"MacroBlueprint tiene {len(entrance_ids)} nodos 'entrance', se espera exactamente uno")

        # Todas las aristas deben referenciar nodos existentes
        for edge in blueprint.edges:
            if edge.from_node not in node_ids:
                errors.append(f"Arista referencia nodo origen inexistente: {edge.from_node}")
            if edge.to_node not in node_ids:
                errors.append(f"Arista referencia nodo destino inexistente: {edge.to_node}")

        # corridor_width válido (1-2 para caballeros, 4+ para AoE)
        for node in blueprint.nodes:
            if node.corridor_width < 1:
                errors.append(f"Nodo {node.id}: corridor_width debe ser >= 1")
            if 2 < node.corridor_width < 4:
                warnings.append(
                    f"Nodo {node.id}: corridor_width={node.corridor_width} es ancho intermedio "
                    "(recomendado 1-2 para caballeros o 4+ para AoE/Kiting)"
                )

        return errors, []

    # ------------------------------------------------------------------
    # Regla 1: Conectividad total (BFS/DFS desde "entrance")
    # ------------------------------------------------------------------
    def _validate_connectivity(
        self, blueprint: MacroBlueprint
    ) -> tuple[list[str], list[str]]:
        errors: list[str] = []
        warnings: list[str] = []

        node_ids = {n.id for n in blueprint.nodes}
        entrance_ids = [n.id for n in blueprint.nodes if n.role == "entrance"]
        if not entrance_ids:
            # Ya reportado en _validate_structure
            return errors, warnings

        start = entrance_ids[0]

        # Construir lista de adyacencia (direccionada, pero para conectividad
        # tratamos las aristas como bidireccionales: un nodo debe ser alcanzable
        # desde la entrada y la entrada debe poder llegar a todos)
        adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
        for edge in blueprint.edges:
            if edge.from_node in adj and edge.to_node in adj:
                adj[edge.from_node].append(edge.to_node)
                adj[edge.to_node].append(edge.from_node)

        # BFS desde entrance
        visited: set[str] = set()
        queue: deque[str] = deque([start])
        visited.add(start)

        while queue:
            current = queue.popleft()
            for neighbor in adj.get(current, []):
                if neighbor not in visited:
                    visited.add(neighbor)
                    queue.append(neighbor)

        unreachable = sorted(node_ids - visited)
        if unreachable:
            errors.append(
                f"Nodos no alcanzables desde la entrada '{start}': {', '.join(unreachable)}"
            )

        # Nodos aislados (sin aristas) que no son la entrada
        for node in blueprint.nodes:
            if node.id != start and len(adj.get(node.id, [])) == 0:
                warnings.append(f"Nodo aislado sin conexiones: {node.id}")

        return errors, warnings

    # ------------------------------------------------------------------
    # Regla 2: Loops de cazar (hunt con >= 5 nodos debe tener al menos un ciclo)
    # ------------------------------------------------------------------
    def _validate_hunt_loop(
        self, blueprint: MacroBlueprint
    ) -> tuple[list[str], list[str]]:
        errors: list[str] = []
        warnings: list[str] = []

        if len(blueprint.nodes) < 5:
            return errors, warnings

        # Detectar ciclo en grafo dirigido usando DFS con estados de color
        node_ids = {n.id for n in blueprint.nodes}
        adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
        for edge in blueprint.edges:
            if edge.from_node in adj and edge.to_node in adj:
                adj[edge.from_node].append(edge.to_node)

        WHITE, GRAY, BLACK = 0, 1, 2
        color: dict[str, int] = {nid: WHITE for nid in node_ids}
        has_cycle = False

        def dfs(u: str) -> None:
            nonlocal has_cycle
            color[u] = GRAY
            for v in adj.get(u, []):
                if color.get(v, WHITE) == GRAY:
                    has_cycle = True
                    return
                if color.get(v, WHITE) == WHITE:
                    dfs(v)
                    if has_cycle:
                        return
            color[u] = BLACK

        for nid in node_ids:
            if color[nid] == WHITE:
                dfs(nid)
                if has_cycle:
                    break

        if not has_cycle:
            errors.append(
                "Hunt con >= 5 nodos no tiene ciclo (loop de caza). "
                "Agregue al menos una arista de retorno para evitar backtracking aburrido."
            )
        else:
            # Sugerir arista de retorno si no hay shortcuts
            shortcuts = [e for e in blueprint.edges if e.is_shortcut]
            if not shortcuts:
                warnings.append(
                    "Se detectó un loop de caza, pero no hay aristas marcadas como atajo (is_shortcut=true). "
                    "Considere agregar un atajo para rutas alternativas."
                )

        return errors, warnings

    # ------------------------------------------------------------------
    # Regla 2.5: Composición de caza / mazmorra (hunt y dungeon_quest)
    # ------------------------------------------------------------------
    def _validate_hunt_composition(
        self, blueprint: MacroBlueprint
    ) -> tuple[list[str], list[str]]:
        errors: list[str] = []
        warnings: list[str] = []

        roles = {n.role for n in blueprint.nodes}

        # Presencia obligatoria de entrada
        if "entrance" not in roles:
            errors.append(
                "Hunt/DungeonQuest debe contener un nodo con role='entrance'"
            )

        # Al menos una zona de combate (AoE o pasillo de estrangulamiento)
        combat_roles = {"aoe_arena", "corridor_chokepoint"}
        combat_nodes = [n for n in blueprint.nodes if n.role in combat_roles]
        if not combat_nodes:
            errors.append(
                "Hunt/DungeonQuest debe contener al menos una zona de combate "
                "(role='aoe_arena' o role='corridor_chokepoint')"
            )

        return errors, warnings

    # ------------------------------------------------------------------
    # Regla 3: Jerarquía urbana (city)
    # ------------------------------------------------------------------
    def _validate_city_hierarchy(
        self, blueprint: MacroBlueprint
    ) -> tuple[list[str], list[str]]:
        errors: list[str] = []
        warnings: list[str] = []

        node_ids = {n.id for n in blueprint.nodes}

        # Zonas públicas: plaza, market, temple_castle
        public_roles = {"plaza", "market", "temple_castle"}
        public_nodes = [n for n in blueprint.nodes if n.role in public_roles]
        residential_nodes = [n for n in blueprint.nodes if n.role == "residential"]

        if not public_nodes:
            warnings.append(
                "Ciudad sin zonas públicas (plaza, market o temple_castle). "
                "La jerarquía urbana recomienda al menos una zona pública central."
            )

        # Calles: aristas de tipo "path" o "bridge" con corridor_width >= 3
        public_streets = [
            e
            for e in blueprint.edges
            if e.connection_type in ("path", "bridge")
            and e.from_node in node_ids
            and e.to_node in node_ids
        ]
        wide_streets = [
            e
            for e in public_streets
            if self._node_corridor_width(blueprint, e.from_node) >= 3
            or self._node_corridor_width(blueprint, e.to_node) >= 3
        ]

        if public_nodes and not wide_streets:
            warnings.append(
                "Ciudad con zonas públicas pero sin calles anchas (corridor_width >= 3 SQM). "
                "Las plazas y mercados deben conectarse por calles de al menos 3 SQM."
            )

        # Transiciones hacia áreas periféricas o subterráneas:
        # nodos con connection_type "stairs" o "sewer_grate", o nodos en z diferente
        has_vertical = any(
            e.connection_type in ("stairs", "sewer_grate") for e in blueprint.edges
        )
        has_multi_level = len({n.z for n in blueprint.nodes}) > 1

        if not has_vertical and not has_multi_level:
            warnings.append(
                "Ciudad sin transiciones claras hacia áreas periféricas o subterráneas "
                "(stairs / sewer_grate o nodos en z diferente). "
                "Se recomienda al menos una conexión vertical o de desagüe."
            )

        # Residencial debe estar conectado a zona pública
        if residential_nodes and public_nodes:
            adj: dict[str, list[str]] = {nid: [] for nid in node_ids}
            for edge in blueprint.edges:
                if edge.from_node in adj and edge.to_node in adj:
                    adj[edge.from_node].append(edge.to_node)
                    adj[edge.to_node].append(edge.from_node)

            public_ids = {n.id for n in public_nodes}
            for res in residential_nodes:
                visited: set[str] = set()
                queue: deque[str] = deque([res.id])
                visited.add(res.id)
                reaches_public = False
                while queue:
                    cur = queue.popleft()
                    if cur in public_ids:
                        reaches_public = True
                        break
                    for nb in adj.get(cur, []):
                        if nb not in visited:
                            visited.add(nb)
                            queue.append(nb)
                if not reaches_public:
                    warnings.append(
                        f"Área residencial '{res.id}' no conectada a ninguna zona pública."
                    )

        return errors, warnings

    # ------------------------------------------------------------------
    # Regla 4: Anti-Spawnkill en Entrada (solo hunt)
    # ------------------------------------------------------------------
    def _validate_no_spawnkill_at_entrance(
        self,
        blueprint: MacroBlueprint,
        layout: LayoutResult,
        ecology: EcologyResult,
    ) -> tuple[list[str], list[str]]:
        """Valida que no haya monstruos agresivos cerca del punto de entrada.

        Regla: El nodo "entrance" de una hunt no puede tener monstruos a
        menos de 8 SQMs del punto de aparición del jugador.
        """
        errors: list[str] = []
        warnings: list[str] = []

        if blueprint.blueprint_type != "hunt":
            return errors, warnings

        # Encontrar el nodo entrance y su posición en el layout
        entrance_node = None
        for n in layout.nodes:
            if n.role == "entrance":
                entrance_node = n
                break

        if entrance_node is None:
            return errors, warnings

        entrance_x, entrance_y, entrance_z = entrance_node.x, entrance_node.y, entrance_node.z
        min_distance = 8.0  # SQMs

        violations = []
        for spawn in ecology.monster_spawns:
            # Solo verificar monstruos en el mismo piso que la entrada
            if spawn.z != entrance_z:
                continue
            dist = math.hypot(spawn.x - entrance_x, spawn.y - entrance_y)
            if dist < min_distance:
                violations.append(
                    f"'{spawn.name}' en ({spawn.x},{spawn.y},{spawn.z}) a {dist:.1f} SQMs de la entrada "
                    f"(mínimo {min_distance} SQMs)"
                )

        if violations:
            errors.append(
                f"Anti-spawnkill en entrada: {len(violations)} monstruo(s) demasiado cerca de "
                f"'{entrance_node.id}': " + "; ".join(violations)
            )

        return errors, warnings

    # ------------------------------------------------------------------
    # Regla 5: Integridad de Casas
    # ------------------------------------------------------------------
    def _validate_house_integrity(
        self, ecology: EcologyResult
    ) -> tuple[list[str], list[str]]:
        """Valida integridad de casas: no solapamiento y entry válido."""
        errors: list[str] = []
        warnings: list[str] = []

        houses = ecology.house_placements
        if not houses:
            return errors, warnings

        # Verificar que cada casa tenga size > 0 y entry definido
        for house in houses:
            if house.size <= 0:
                errors.append(
                    f"Casa '{house.name}' (houseid={house.house_id}) tiene size={house.size} <= 0"
                )
            if house.entry_x is None or house.entry_y is None or house.entry_z is None:
                errors.append(
                    f"Casa '{house.name}' (houseid={house.house_id}) carece de coordenadas de entry"
                )

        # Verificar solapamiento entre casas (tiles interiores compartidos)
        house_interiors: dict[int, set[tuple[int, int]]] = {}
        for house in houses:
            interior_set = {(tx, ty) for tx, ty, _ in house.interior_tiles}
            house_interiors[house.house_id] = interior_set

        house_ids = list(house_interiors.keys())
        for i in range(len(house_ids)):
            for j in range(i + 1, len(house_ids)):
                id1, id2 = house_ids[i], house_ids[j]
                overlap = house_interiors[id1] & house_interiors[id2]
                if overlap:
                    house1 = next(h for h in houses if h.house_id == id1)
                    house2 = next(h for h in houses if h.house_id == id2)
                    errors.append(
                        f"Casas '{house1.name}' (houseid={id1}) y '{house2.name}' "
                        f"(houseid={id2}) solapan {len(overlap)} tile(s) interiores"
                    )

        return errors, warnings

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _node_corridor_width(blueprint: MacroBlueprint, node_id: str) -> int:
        for n in blueprint.nodes:
            if n.id == node_id:
                return n.corridor_width
        return 0


# ---------------------------------------------------------------------------
# Función de conveniencia
# ---------------------------------------------------------------------------
def validate_macro_blueprint(
    blueprint: MacroBlueprint,
    layout: Optional[LayoutResult] = None,
    ecology: Optional[EcologyResult] = None,
) -> TopologyValidationResult:
    """Valida un MacroBlueprint y devuelve el resultado."""
    return TopologyValidator().validate(blueprint, layout=layout, ecology=ecology)


__all__ = [
    "TopologyValidator",
    "TopologyValidationResult",
    "validate_macro_blueprint",
]
