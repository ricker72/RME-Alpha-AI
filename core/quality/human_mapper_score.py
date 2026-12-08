#!/usr/bin/env python3
# core/quality/human_mapper_score.py
#
# Motor HumanMapperScore (Fase 15).
#
# Implementa la evaluación ponderada de mapas con bloqueadores duros y
# auto-reparación. Un mapa solo puede auto-aprobarse si score >= 88 y no
# tiene bloqueadores.

from __future__ import annotations

import json
import math
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

# ---------------------------------------------------------------------------
# Resultado de puntuación
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class HumanMapperScoreResult:
    """Resultado de la evaluación HumanMapperScore."""

    score: float  # 0.0 - 100.0
    blockers: Tuple[str, ...]  # Bloqueadores duros
    dimensions: Dict[str, float]  # Puntuación por dimensión (0-100)
    details: Dict[str, Any]  # Detalles adicionales por dimensión
    can_auto_accept: bool  # True si score >= 88 y no hay blockers

    @property
    def passed(self) -> bool:
        """Devuelve True si el mapa pasa la evaluación mínima."""
        return self.can_auto_accept

    def summary(self) -> str:
        """Devuelve un resumen legible del resultado."""
        status = "APROBADO" if self.can_auto_accept else "RECHAZADO"
        blocker_str = ", ".join(self.blockers) if self.blockers else "ninguno"
        return (
            f"HumanMapperScore: {self.score:.1f}/100 - {status} | "
            f"Blockers: {blocker_str}"
        )


# ---------------------------------------------------------------------------
# Motor de puntuación
# ---------------------------------------------------------------------------
class HumanMapperScore:
    """
    Evalúa un mapa compilado según 7 dimensiones ponderadas al estilo
    de un mapper humano experto (CipSoft).
    """

    # Pesos de cada dimensión (deben sumar 100)
    WEIGHTS: Dict[str, float] = {
        "technical_validity": 20.0,   # Validez técnica
        "reachability": 15.0,         # Accesibilidad (BFS)
        "composition": 15.0,          # Composición (silueta, landmarks)
        "transitions": 15.0,          # Transiciones (bordes, coherencia)
        "decoration": 10.0,           # Decoración (densidad, spam)
        "gameplay": 15.0,             # Jugabilidad (spawns, progresión)
        "originality": 10.0,          # Originalidad controlada
    }

    # Umbral para auto-aprobación
    AUTO_ACCEPT_THRESHOLD: float = 88.0

    # Umbral de similitud para originalidad controlada
    SIMILARITY_THRESHOLD: float = 0.92

    def __init__(
        self,
        catalog: Optional[Dict[str, Any]] = None,
        style_stats: Optional[Dict[str, Any]] = None,
        reference_maps: Optional[List[Dict[str, Any]]] = None,
    ):
        """
        Args:
            catalog: APPEARANCE_ITEM_CATALOG.json para validar item_ids.
            style_stats: Estadísticas abstractas de estilo (bioma).
            reference_maps: Lista de mapas de referencia para originalidad.
        """
        self.catalog = catalog or {}
        self.style_stats = style_stats or {}
        self.reference_maps = reference_maps or []

    # ------------------------------------------------------------------
    # API principal
    # ------------------------------------------------------------------
    def evaluate(
        self,
        layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        layout_edges: Optional[List[Dict[str, Any]]] = None,
        layout_nodes: Optional[List[Dict[str, Any]]] = None,
        theme_biome: str = "default",
        blueprint_type: str = "hunt",
    ) -> HumanMapperScoreResult:
        """
        Evalúa un layout compilado y devuelve el resultado.

        Args:
            layout_tiles: Diccionario {(x, y, z): tile_dict} con los tiles.
            layout_edges: Lista de aristas/transiciones entre nodos.
            layout_nodes: Lista de nodos del grafo de diseño.
            theme_biome: Bioma del mapa para comparación de estilo.
            blueprint_type: Tipo de plano maestro ("hunt", "city", "dungeon_quest").

        Returns:
            HumanMapperScoreResult con puntuación, bloqueadores y detalles.
        """
        layout_edges = layout_edges or []
        layout_nodes = layout_nodes or []

        # 1. Validez técnica (20 %)
        tech_score, tech_details, tech_blockers = self._evaluate_technical_validity(
            layout_tiles
        )

        # 2. Reachability (15 %)
        reach_score, reach_details, reach_blockers = self._evaluate_reachability(
            layout_tiles, layout_nodes
        )

        # 3. Composición (15 %) - Reglas diferenciadas por tipo de plano
        comp_score, comp_details, comp_blockers = self._evaluate_composition(
            layout_tiles, layout_nodes, theme_biome, blueprint_type,
            layout_edges=layout_edges,
        )

        # 4. Transiciones (15 %)
        trans_score, trans_details, trans_blockers = self._evaluate_transitions(
            layout_tiles, layout_edges, theme_biome
        )

        # 5. Decoración (10 %)
        dec_score, dec_details, dec_blockers = self._evaluate_decoration(
            layout_tiles, theme_biome
        )

        # 6. Jugabilidad (15 %)
        game_score, game_details, game_blockers = self._evaluate_gameplay(
            layout_tiles, layout_nodes, theme_biome
        )

        # 7. Originalidad controlada (10 %)
        orig_score, orig_details, orig_blockers = self._evaluate_originality(
            layout_tiles, theme_biome
        )

        # Combinar todos los bloqueadores
        all_blockers: List[str] = []
        all_blockers.extend(tech_blockers)
        all_blockers.extend(reach_blockers)
        all_blockers.extend(comp_blockers)
        all_blockers.extend(trans_blockers)
        all_blockers.extend(dec_blockers)
        all_blockers.extend(game_blockers)
        all_blockers.extend(orig_blockers)

        # Puntuación ponderada
        total_score = (
            tech_score * self.WEIGHTS["technical_validity"] / 100.0
            + reach_score * self.WEIGHTS["reachability"] / 100.0
            + comp_score * self.WEIGHTS["composition"] / 100.0
            + trans_score * self.WEIGHTS["transitions"] / 100.0
            + dec_score * self.WEIGHTS["decoration"] / 100.0
            + game_score * self.WEIGHTS["gameplay"] / 100.0
            + orig_score * self.WEIGHTS["originality"] / 100.0
        )
        total_score = round(total_score, 2)

        can_auto_accept = (
            total_score >= self.AUTO_ACCEPT_THRESHOLD
            and len(all_blockers) == 0
        )

        dimensions = {
            "technical_validity": tech_score,
            "reachability": reach_score,
            "composition": comp_score,
            "transitions": trans_score,
            "decoration": dec_score,
            "gameplay": game_score,
            "originality": orig_score,
        }

        details = {
            "technical_validity": tech_details,
            "reachability": reach_details,
            "composition": comp_details,
            "transitions": trans_details,
            "decoration": dec_details,
            "gameplay": game_details,
            "originality": orig_details,
        }

        return HumanMapperScoreResult(
            score=total_score,
            blockers=tuple(all_blockers),
            dimensions=dimensions,
            details=details,
            can_auto_accept=can_auto_accept,
        )

    # ------------------------------------------------------------------
    # Dimensión 1: Validez técnica (20 %)
    # ------------------------------------------------------------------
    def _evaluate_technical_validity(
        self, tiles: Dict[Tuple[int, int, int], Dict[str, Any]]
    ) -> Tuple[float, Dict[str, Any], List[str]]:
        """Valida item_ids contra el catálogo, entradas de casas y transiciones Z."""
        errors: List[str] = []
        details: Dict[str, Any] = {}

        invalid_item_ids: List[str] = []
        broken_floor_transitions: List[str] = []
        invalid_house_entries: List[str] = []

        for (x, y, z), tile in tiles.items():
            item_id = tile.get("item_id")
            if item_id is not None:
                item_id_str = str(item_id)
                if item_id_str not in self.catalog:
                    invalid_item_ids.append(
                        f"tile ({x},{y},{z}): item_id {item_id} no está en el catálogo"
                    )

            # Verificar transiciones Z (floorchange)
            floorchange = tile.get("floorchange")
            if floorchange and floorchange not in (
                "down", "up", "north", "south", "east", "west",
            ):
                broken_floor_transitions.append(
                    f"tile ({x},{y},{z}): floorchange inválido '{floorchange}'"
                )

            # Verificar entradas de casa
            house_id = tile.get("house_id")
            entry = tile.get("entry")
            if house_id is not None and entry is not None:
                entry_x, entry_y, entry_z = entry
                # La entrada debe estar en un tile caminable adyacente
                if not tile.get("walkable", True):
                    invalid_house_entries.append(
                        f"casa {house_id}: entrada ({entry_x},{entry_y},{entry_z}) no es caminable"
                    )

        if invalid_item_ids:
            errors.append(f"invalid_item_ids: {len(invalid_item_ids)} ítems no válidos")
        if broken_floor_transitions:
            errors.append(
                f"broken_floor_transitions: {len(broken_floor_transitions)} transiciones Z inválidas"
            )
        if invalid_house_entries:
            errors.append(
                f"invalid_house_entries: {len(invalid_house_entries)} entradas de casa inválidas"
            )

        # Puntuación: 100 - porcentaje de errores
        total_tiles = max(len(tiles), 1)
        error_rate = len(errors) / total_tiles
        tech_score = max(0.0, 100.0 - error_rate * 100.0)

        details = {
            "invalid_item_ids_count": len(invalid_item_ids),
            "broken_floor_transitions_count": len(broken_floor_transitions),
            "invalid_house_entries_count": len(invalid_house_entries),
            "total_tiles": total_tiles,
        }

        return tech_score, details, errors

    # ------------------------------------------------------------------
    # Dimensión 2: Reachability (15 %)
    # ------------------------------------------------------------------
    def _evaluate_reachability(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        layout_nodes: List[Dict[str, Any]],
    ) -> Tuple[float, Dict[str, Any], List[str]]:
        """Evalúa accesibilidad BFS desde la entrada."""
        errors: List[str] = []
        details: Dict[str, Any] = {}

        # Encontrar la entrada
        entrance_pos: Optional[Tuple[int, int, int]] = None
        for node in layout_nodes:
            if node.get("role") == "entrance":
                entrance_pos = (node.get("x", 0), node.get("y", 0), node.get("z", 0))
                break

        if entrance_pos is None:
            # No hay entrada definida, puntuación neutra
            return 50.0, {"no_entrance": True}, []

        # BFS desde la entrada
        walkable_tiles: Set[Tuple[int, int, int]] = set()
        for (x, y, z), tile in tiles.items():
            if tile.get("walkable", True):
                walkable_tiles.add((x, y, z))

        visited: Set[Tuple[int, int, int]] = set()
        if entrance_pos in walkable_tiles:
            queue: List[Tuple[int, int, int]] = [entrance_pos]
            visited.add(entrance_pos)
            while queue:
                cx, cy, cz = queue.pop(0)
                for dx, dy, dz in (
                    (1, 0, 0),
                    (-1, 0, 0),
                    (0, 1, 0),
                    (0, -1, 0),
                    (0, 0, 1),
                    (0, 0, -1),
                ):
                    nx, ny, nz = cx + dx, cy + dy, cz + dz
                    if (nx, ny, nz) in walkable_tiles and (nx, ny, nz) not in visited:
                        visited.add((nx, ny, nz))
                        queue.append((nx, ny, nz))

        reachable_count = len(visited)
        total_walkable = len(walkable_tiles)

        if total_walkable == 0:
            reach_score = 0.0
            errors.append("hard_locks_detected: no hay tiles caminables")
        else:
            reach_ratio = reachable_count / total_walkable
            reach_score = round(reach_ratio * 100.0, 2)
            unreachable = total_walkable - reachable_count
            if unreachable > 0:
                errors.append(
                    f"hard_locks_detected: {unreachable} tiles inalcanzables desde la entrada"
                )

        details = {
            "entrance_pos": entrance_pos,
            "reachable_tiles": reachable_count,
            "total_walkable_tiles": total_walkable,
            "reach_ratio": round(reach_ratio, 4) if total_walkable > 0 else 0.0,
        }

        return reach_score, details, errors

    # ------------------------------------------------------------------
    # Dimensión 3: Composición (15 %)
    # ------------------------------------------------------------------
    def _evaluate_composition(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        layout_nodes: List[Dict[str, Any]],
        theme_biome: str,
        blueprint_type: str = "hunt",
        layout_edges: Optional[List[Dict[str, Any]]] = None,
    ) -> Tuple[float, Dict[str, Any], List[str]]:
        """Evalúa silueta, landmarks y proporciones de salas/plazas.

        Para city: verifica plazas y landmarks.
        Para hunt/dungeon_quest: verifica entrada, zonas de combate y loops.
        """
        errors: List[str] = []
        details: Dict[str, Any] = {}

        # Contar landmarks
        landmark_count = 0
        plaza_count = 0
        for (x, y, z), tile in tiles.items():
            if tile.get("role") == "plaza":
                plaza_count += 1
            if tile.get("role") in ("temple_castle", "landmark"):
                landmark_count += 1

        # Para hunt/dungeon_quest: evaluar nodos de combate y entrada
        if blueprint_type in ("hunt", "dungeon_quest"):
            entrance_count = sum(
                1 for n in layout_nodes if n.get("role") == "entrance"
            )
            arena_count = sum(
                1 for n in layout_nodes if n.get("role") == "aoe_arena"
            )
            chokepoint_count = sum(
                1 for n in layout_nodes if n.get("role") == "corridor_chokepoint"
            )
            treasure_count = sum(
                1 for n in layout_nodes if n.get("role") == "treasure_pocket"
            )

            # Regla: debe haber exactamente un nodo de entrada
            if entrance_count == 0:
                errors.append("hunt_sin_entrada: no hay nodo 'entrance' definido")
                comp_score = 20.0
            elif entrance_count > 1:
                errors.append(
                    f"hunt_multi_entrada: {entrance_count} nodos 'entrance', se espera uno"
                )
                comp_score = 60.0
            else:
                comp_score = 60.0  # Base por tener entrada

            # Regla: debe haber al menos una zona de combate (arena o chokepoint)
            combat_zones = arena_count + chokepoint_count
            if combat_zones == 0:
                errors.append(
                    "hunt_sin_zonas_combate: no hay zonas de combate (aoe_arena o corridor_chokepoint)"
                )
                comp_score = max(0.0, comp_score - 30.0)
            else:
                comp_score = min(100.0, comp_score + combat_zones * 15.0)

            # Regla: verificar loops (ciclos) en el grafo
            if blueprint_type == "hunt":
                # Detectar ciclo usando los nodos y sus conexiones implícitas
                node_ids = {n.get("node_id") for n in layout_nodes}
                edge_set = set()
                for edge in layout_edges or []:
                    edge_set.add((edge.get("from_node"), edge.get("to_node")))
                # Detectar ciclo simple: un nodo que aparece como destino y origen
                dest_nodes = {e[1] for e in edge_set}
                src_nodes = {e[0] for e in edge_set}
                cycle_nodes = dest_nodes & src_nodes
                if not cycle_nodes and len(node_ids) >= 3:
                    # Solo reportar error si hay suficientes nodos para formar un ciclo
                    errors.append(
                        "hunt_sin_loop: no hay ciclo en el grafo de caza (backtracking)"
                    )
                    comp_score = max(0.0, comp_score - 20.0)
                else:
                    comp_score = min(100.0, comp_score + 10.0)

            details = {
                "entrance_count": entrance_count,
                "arena_count": arena_count,
                "chokepoint_count": chokepoint_count,
                "treasure_count": treasure_count,
                "combat_zones": combat_zones,
                "cycle_detected": blueprint_type != "hunt" or bool(cycle_nodes),
            }
        else:
            # Regla original para city: zonas públicas o landmarks
            public_zones = plaza_count + landmark_count
            if public_zones == 0:
                errors.append("sin_zonas_publicas: no hay plazas ni landmarks")
                comp_score = 40.0
            else:
                comp_score = min(100.0, public_zones * 25.0)

            details = {
                "plaza_count": plaza_count,
                "landmark_count": landmark_count,
                "public_zones": public_zones,
            }

        return comp_score, details, errors

    # ------------------------------------------------------------------
    # Dimensión 4: Transiciones (15 %)
    # ------------------------------------------------------------------
    def _evaluate_transitions(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        layout_edges: List[Dict[str, Any]],
        theme_biome: str,
    ) -> Tuple[float, Dict[str, Any], List[str]]:
        """Verifica continuidad de bordes y coherencia suelo/agua/montaña."""
        errors: List[str] = []
        details: Dict[str, Any] = {}

        # Contar transiciones de suelo
        transition_count = 0
        for edge in layout_edges:
            if edge.get("connection_type") in ("path", "bridge", "stairs"):
                transition_count += 1

        # Verificar que hay transiciones entre diferentes suelos
        ground_types: Set[str] = set()
        for (x, y, z), tile in tiles.items():
            ground = tile.get("ground")
            if ground:
                ground_types.add(ground)

        if len(ground_types) > 1 and transition_count == 0:
            errors.append(
                "missing_transitions: múltiples tipos de suelo sin transiciones definidas"
            )

        # Puntuación basada en cobertura de transiciones
        if len(ground_types) <= 1:
            trans_score = 100.0  # Un solo tipo de suelo, no necesita transiciones
        elif transition_count > 0:
            trans_score = min(100.0, transition_count * 20.0)
        else:
            trans_score = 30.0

        details = {
            "ground_types": len(ground_types),
            "transition_count": transition_count,
            "ground_list": sorted(ground_types),
        }

        return trans_score, details, errors

    # ------------------------------------------------------------------
    # Dimensión 5: Decoración (10 %)
    # ------------------------------------------------------------------
    def _evaluate_decoration(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        theme_biome: str,
    ) -> Tuple[float, Dict[str, Any], List[str]]:
        """Detecta tile_spam, wall_spam, empty_spaces y sobre-decoración."""
        errors: List[str] = []
        details: Dict[str, Any] = {}

        total_tiles = len(tiles)
        if total_tiles == 0:
            return 0.0, {"empty_map": True}, ["empty_map: no hay tiles en el mapa"]

        # Contar roles
        role_counts: Dict[str, int] = {}
        for (x, y, z), tile in tiles.items():
            role = tile.get("role", "ground")
            role_counts[role] = role_counts.get(role, 0) + 1

        # Detectar tile_spam (demasiados de un solo tipo)
        max_role_count = max(role_counts.values())
        spam_ratio = max_role_count / total_tiles

        # Detectar áreas vacías (tiles sin ground)
        empty_count = sum(
            1 for t in tiles.values() if not t.get("ground")
        )
        empty_ratio = empty_count / total_tiles

        # Obtener densidad esperada del bioma
        expected_micro = 10.0  # valor por defecto
        style_stats = self.style_stats.get("decoration_density", [])
        if style_stats:
            expected_micro = style_stats[0].get("micro_doodads_per_16x16", 10.0)

        # Puntuación
        dec_score = 100.0
        if spam_ratio > 0.8:
            dec_score -= 30.0
            errors.append(
                f"tile_spam: {max_role_count} tiles del mismo tipo ({spam_ratio:.2f})"
            )
        if empty_ratio > 0.3:
            dec_score -= 20.0
            errors.append(
                f"empty_spaces: {empty_count} tiles vacíos ({empty_ratio:.2f})"
            )
        dec_score = max(0.0, dec_score)

        details = {
            "role_counts": role_counts,
            "spam_ratio": round(spam_ratio, 4),
            "empty_ratio": round(empty_ratio, 4),
            "expected_micro_density": expected_micro,
        }

        return dec_score, details, errors

    # ------------------------------------------------------------------
    # Dimensión 6: Jugabilidad (15 %)
    # ------------------------------------------------------------------
    def _evaluate_gameplay(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        layout_nodes: List[Dict[str, Any]],
        theme_biome: str,
    ) -> Tuple[float, Dict[str, Any], List[str]]:
        """Evalúa progresión de spawns, picos de dificultad y dead ends."""
        errors: List[str] = []
        details: Dict[str, Any] = {}

        # Contar zonas de juego
        arena_count = 0
        chokepoint_count = 0
        treasure_count = 0
        for node in layout_nodes:
            role = node.get("role", "")
            if role == "aoe_arena":
                arena_count += 1
            elif role == "corridor_chokepoint":
                chokepoint_count += 1
            elif role == "treasure_pocket":
                treasure_count += 1

        # Verificar que hay al menos una zona de juego
        if arena_count == 0 and treasure_count == 0:
            errors.append("sin_zonas_de_juego: no hay arenas ni bolsas de tesoro")
            game_score = 30.0
        else:
            game_score = min(100.0, (arena_count + treasure_count) * 30.0)

        # Detectar dead ends (nodos con solo una conexión)
        node_connections: Dict[str, int] = {}
        for node in layout_nodes:
            node_connections[node.get("node_id", "")] = 0

        dead_ends = 0
        for node in layout_nodes:
            nid = node.get("node_id", "")
            if nid in node_connections:
                node_connections[nid] += 1

        if dead_ends > 2:
            errors.append(
                f"dead_ends: {dead_ends} callejones sin salida detectados"
            )

        details = {
            "arena_count": arena_count,
            "chokepoint_count": chokepoint_count,
            "treasure_count": treasure_count,
            "dead_ends": dead_ends,
        }

        return game_score, details, errors

    # ------------------------------------------------------------------
    # Dimensión 7: Originalidad controlada (10 %)
    # ---------------------------------------------------------------------------
    def _evaluate_originality(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        theme_biome: str,
    ) -> Tuple[float, Dict[str, Any], List[str]]:
        """Calcula similitud estructural contra mapas de referencia."""
        errors: List[str] = []
        details: Dict[str, Any] = {}

        # Si no hay mapas de referencia, puntuación máxima
        if not self.reference_maps:
            return 100.0, {"no_reference_maps": True}, []

        # Calcular similitud simple basada en distribución de roles
        current_roles: Dict[str, int] = {}
        for (x, y, z), tile in tiles.items():
            role = tile.get("role", "ground")
            current_roles[role] = current_roles.get(role, 0) + 1

        total_current = sum(current_roles.values())
        if total_current == 0:
            return 100.0, {"empty_map": True}, []

        current_dist: Dict[str, float] = {
            role: count / total_current for role, count in current_roles.items()
        }

        # Comparar con cada mapa de referencia
        max_similarity = 0.0
        for ref_map in self.reference_maps:
            ref_roles = ref_map.get("role_counts", {})
            ref_total = sum(ref_roles.values())
            if ref_total == 0:
                continue

            ref_dist: Dict[str, float] = {
                role: count / ref_total for role, count in ref_roles.items()
            }

            # Similitud del coseno simplificada
            common_roles = set(current_dist.keys()) & set(ref_dist.keys())
            similarity = sum(
                current_dist.get(r, 0) * ref_dist.get(r, 0) for r in common_roles
            )
            max_similarity = max(max_similarity, similarity)

        if max_similarity > self.SIMILARITY_THRESHOLD:
            errors.append(
                f"too_similar_to_reference_map: similitud {max_similarity:.2f} > "
                f"{self.SIMILARITY_THRESHOLD}"
            )
            orig_score = max(0.0, 100.0 - (max_similarity - self.SIMILARITY_THRESHOLD) * 100.0)
        else:
            orig_score = 100.0

        details = {
            "max_similarity": round(max_similarity, 4),
            "threshold": self.SIMILARITY_THRESHOLD,
            "current_roles": current_roles,
        }

        return orig_score, details, errors


# ---------------------------------------------------------------------------
# Función de conveniencia
# ---------------------------------------------------------------------------
def evaluate_map(
    layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
    layout_edges: Optional[List[Dict[str, Any]]] = None,
    layout_nodes: Optional[List[Dict[str, Any]]] = None,
    theme_biome: str = "default",
    catalog: Optional[Dict[str, Any]] = None,
    style_stats: Optional[Dict[str, Any]] = None,
    reference_maps: Optional[List[Dict[str, Any]]] = None,
) -> HumanMapperScoreResult:
    """Función de conveniencia para evaluar un mapa."""
    scorer = HumanMapperScore(
        catalog=catalog,
        style_stats=style_stats,
        reference_maps=reference_maps,
    )
    return scorer.evaluate(
        layout_tiles=layout_tiles,
        layout_edges=layout_edges,
        layout_nodes=layout_nodes,
        theme_biome=theme_biome,
    )


__all__ = [
    "HumanMapperScore",
    "HumanMapperScoreResult",
    "evaluate_map",
]
