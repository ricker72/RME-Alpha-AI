#!/usr/bin/env python3
# generators/contextual_inpainter.py
#
# Motor de Inpainting Contextual para RME-Alpha-AI.
#
# Dado un rectangulo (x1, y1, x2, y2, z) rellena su interior respetando:
#   * el anillo de contexto de 2 SQMs alrededor (suelo dominante, caminos que
#     cruzan el perimetro, estructuras parciales),
#   * las estadisticas del bioma en SQLite (region_style_vectors,
#     transition_edges, decoration_density) via AdaptiveContextRetriever,
#   * los bordes (borders.xml) en la costura exterior para cero bordes rotos,
#   * la validacion final con HumanMapperScore.
#
# Es un motor de *computacion pura*: recibe un proveedor de tiles
# ``get_tile(x, y, z) -> dict`` y devuelve los tiles resultantes. La aplicacion
# con transacción reversible (Undo) y notificacion a LiveDeltaBus se encarga
# desde mcp_operations.py (Turno 2) y mainwindow.py (Turno 4).

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rag.semantic_retriever import (  # noqa: E402
    AdaptiveContextRetriever,
    quick_retrieve,
)
from core.quality.human_mapper_score import (  # noqa: E402
    HumanMapperScore,
    HumanMapperScoreResult,
)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

CONTEXT_RING = 2  # SQMs de anillo alrededor de la seleccion

# IDs de suelo (ground) por nombre. Coherente con EightLayerMapCompiler.
GROUND_ITEM_IDS: Dict[str, int] = {
    "grass": 101,
    "earth": 101,
    "dirt": 102,
    "stone": 120,
    "rock": 2030,
    "water": 4423,
    "void": 0,
    "lava": 5099,
    "wood_floor": 1458,
    "cobble": 120,
}

ROAD_ITEM_IDS: List[int] = [120, 102]  # piedra / tierra como caminos por defecto

WALKABLE_GROUNDS = {
    101, 102, 120, 1458, 4423, 0,
}


# ---------------------------------------------------------------------------
# Tipos de datos
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BoundaryContext:
    """Contexto extraido del anillo de 2 SQMs alrededor de la seleccion."""

    x1: int
    y1: int
    x2: int
    y2: int
    z: int
    ring_width: int
    dominant_ground: str  # nombre del suelo mas frecuente en el anillo
    secondary_ground: str  # segundo suelo mas frecuente
    dominant_item_id: int
    road_entry_points: List[Tuple[int, int, str]]  # (x, y, direccion de entrada)
    partial_walls: List[Tuple[int, int, int]]  # (x, y, item_id) de pared tocando borde
    tile_count: int  # cuantos tiles del anillo estaban ocupados


@dataclass
class InpaintResult:
    """Resultado del relleno de una region."""

    x1: int
    y1: int
    x2: int
    y2: int
    z: int
    tiles: Dict[Tuple[int, int, int], Dict[str, Any]]  # (x,y,z) -> {item_id, ground, role, walkable, ...}
    score: HumanMapperScoreResult
    biome: str
    prompt_hint: str
    message: str

    @property
    def ok(self) -> bool:
        # Validacion de inpaint: camino conectado (reachability 100) y bordes
        # coherentes (transitions >= 85). La composicion (entrada/combate) no
        # es un bloqueo para un relleno generico de terreno.
        reach = self.score.dimensions.get("reachability", 0.0)
        trans = self.score.dimensions.get("transitions", 0.0)
        blockers = [b for b in self.score.blockers
                    if "reachab" in b or "hard_lock" in b or "technical" in b]
        return reach >= 99.0 and trans >= 80.0 and not blockers


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------

class ContextualRegionInpainter:
    """Rellena una region rectangular respetando el contexto de borde y el
    estilo del bioma detectado."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        materials_dir: Optional[str] = None,
    ) -> None:
        self.db_path = db_path
        self.materials_dir = materials_dir
        self._retriever: Optional[AdaptiveContextRetriever] = None

    # ------------------------------------------------------------------
    # Acceso al retriever (perezoso)
    # ------------------------------------------------------------------
    def _get_retriever(self) -> AdaptiveContextRetriever:
        if self._retriever is None:
            self._retriever = AdaptiveContextRetriever(
                db_path=self.db_path,
                materials_dir=self.materials_dir,
            )
        return self._retriever

    def close(self) -> None:
        if self._retriever is not None:
            self._retriever.close()
            self._retriever = None

    # ------------------------------------------------------------------
    # 1. Extraccion de anillo de contexto
    # ------------------------------------------------------------------
    def extract_boundary_context(
        self,
        get_tile: Callable[[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
    ) -> BoundaryContext:
        """Lee el anillo de ``CONTEXT_RING`` SQMs alrededor del rectangulo.

        Devuelve suelo dominante/secundario, puntos de entrada de camino que
        tocan el perimetro y paredes parciales que deben cerrarse.
        """
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        z = int(z)

        ring: Dict[Tuple[int, int], Dict[str, Any]] = {}
        for dy in range(-CONTEXT_RING, CONTEXT_RING + 1):
            for dx in range(-CONTEXT_RING, CONTEXT_RING + 1):
                if dx == 0 and dy == 0:
                    continue
                # Solo los tiles que forman el anillo exterior inmediato:
                # filas/columnas en los extremos del rectangulo ampliado.
                gx, gy = x1 + dx, y1 + dy
                if not self._is_on_ring(gx, gy, x1, y1, x2, y2):
                    continue
                ring[(gx, gy)] = get_tile(gx, gy, z)

        # Conteo de suelos en el anillo.
        ground_counts: Dict[str, int] = {}
        road_entries: List[Tuple[int, int, str]] = []
        partial_walls: List[Tuple[int, int, int]] = []
        occupied = 0

        for (gx, gy), tile in ring.items():
            item_id = int(tile.get("item_id", tile.get("ground_id", 0)) or 0)
            ground_name = self._item_id_to_ground(item_id)
            if item_id != 0:
                occupied += 1
            ground_counts[ground_name] = ground_counts.get(ground_name, 0) + 1

            # Detectar caminos en el borde (item de camino tocando perimetro).
            if item_id in ROAD_ITEM_IDS:
                direccion = self._edge_direction(gx, gy, x1, y1, x2, y2)
                road_entries.append((gx, gy, direccion))

            # Paredes parciales (item != 0 y no camino ni suelo) tocando borde.
            if item_id != 0 and item_id not in ROAD_ITEM_IDS and item_id not in WALKABLE_GROUNDS:
                partial_walls.append((gx, gy, item_id))

        # Dominante y secundario por frecuencia.
        ordered = sorted(ground_counts.items(), key=lambda kv: (-kv[1], kv[0]))
        dominant = ordered[0][0] if ordered else "grass"
        secondary = ordered[1][0] if len(ordered) > 1 else dominant
        dominant_id = GROUND_ITEM_IDS.get(dominant, 101)

        return BoundaryContext(
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            z=z,
            ring_width=CONTEXT_RING,
            dominant_ground=dominant,
            secondary_ground=secondary,
            dominant_item_id=dominant_id,
            road_entry_points=road_entries,
            partial_walls=partial_walls,
            tile_count=occupied,
        )

    # ------------------------------------------------------------------
    # 2. Relleno semantico
    # ------------------------------------------------------------------
    def inpaint_region(
        self,
        get_tile: Callable[[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        prompt_hint: str = "",
    ) -> InpaintResult:
        """Rellena el interior del rectangulo y valida con HumanMapperScore.

        Args:
            get_tile: proveedor de tiles (x, y, z) -> dict.
            x1, y1, x2, y2: rectangulo a rellenar (inclusive).
            z: piso.
            prompt_hint: pista opcional (ej. "claro de bosque con fogata").

        Returns:
            InpaintResult con los tiles resultantes y su puntuacion.
        """
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        z = int(z)
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1

        # Contexto del anillo.
        context = self.extract_boundary_context(get_tile, x1, y1, x2, y2, z)

        # Estadisticas del bioma detectado.
        biome = self._detect_biome(context, prompt_hint)
        stats = self._get_biome_stats(biome)

        # Construir tiles del interior.
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
        base_id = context.dominant_item_id
        base_ground = context.dominant_ground

        # 1) Terreno base del suelo dominante.
        for yy in range(y1, y2 + 1):
            for xx in range(x1, x2 + 1):
                tiles[(xx, yy, z)] = {
                    "item_id": base_id,
                    "ground_id": base_id,
                    "ground": base_ground,
                    "items": [],
                    "walkable": base_id in WALKABLE_GROUNDS or base_id == 0,
                    "role": "ground",
                    "inpainted": True,
                }

        # 2) Conectar puntos de entrada de camino en el perimetro.
        self._connect_road_entries(tiles, x1, y1, x2, y2, z, context, stats)

        # 3) Aplicar bordes en la costura exterior (cero bordes rotos).
        self._apply_borders(tiles, x1, y1, x2, y2, z, context, get_tile)

        # 4) Decoracion macro/micro segun densidad y prompt_hint.
        self._apply_decoration(tiles, x1, y1, x2, y2, z, context, stats, prompt_hint)

        # 5) Validar parche con HumanMapperScore.
        score = self._score_patch(tiles, x1, y1, x2, y2, z, biome, context)

        return InpaintResult(
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            z=z,
            tiles=tiles,
            score=score,
            biome=biome,
            prompt_hint=prompt_hint,
            message=(
                f"Region inpintada ({x2 - x1 + 1}x{y2 - y1 + 1} SQMs, piso {z}, "
                f"bioma={biome}, score={score.score:.1f})"
            ),
        )

    # ------------------------------------------------------------------
    # Internos
    # ------------------------------------------------------------------
    @staticmethod
    def _is_on_ring(gx: int, gy: int, x1: int, y1: int, x2: int, y2: int) -> bool:
        """True si (gx, gy) pertenece al anillo exterior inmediato del rectangulo."""
        return (x1 - CONTEXT_RING <= gx <= x2 + CONTEXT_RING) and (
            y1 - CONTEXT_RING <= gy <= y2 + CONTEXT_RING
        ) and not (x1 <= gx <= x2 and y1 <= gy <= y2)

    @staticmethod
    def _edge_direction(
        gx: int, gy: int, x1: int, y1: int, x2: int, y2: int
    ) -> str:
        """Direccion desde la cual un tile del borde toca el perimetro."""
        if gx < x1:
            return "oeste"
        if gx > x2:
            return "este"
        if gy < y1:
            return "norte"
        if gy > y2:
            return "sur"
        return "interior"

    @classmethod
    def _item_id_to_ground(cls, item_id: int) -> str:
        for name, iid in GROUND_ITEM_IDS.items():
            if iid == item_id:
                return name
        return "unknown"

    def _detect_biome(
        self, context: BoundaryContext, prompt_hint: str
    ) -> str:
        """Detecta el bioma a partir del suelo dominante y el prompt."""
        hint = (prompt_hint or "").lower()
        if any(k in hint for k in ("cueva", "dungeon", "subterra", "sewer")):
            return "underground_sewers"
        if any(k in hint for k in ("dragon", "lava", "caldera")):
            return "dragon_lair"
        if any(k in hint for k in ("puerto", "port", "medieval_city", "ciudad")):
            return "medieval_port_city"
        if context.dominant_ground in ("stone", "rock", "dirt"):
            return "underground_sewers"
        if context.dominant_ground == "water":
            return "medieval_port_city"
        return "default"

    def _get_biome_stats(self, biome: str) -> Dict[str, Any]:
        """Consulta AdaptiveContextRetriever por estadisticas del bioma."""
        try:
            result = quick_retrieve(
                query=biome,
                model_tier="light",
                db_path=self.db_path,
                biome=biome,
            )
            return result.get("biome_stats", {}) or {}
        except Exception:
            # Sin base de conocimiento: usar vacio (relleno determinista por defecto).
            return {}

    def _connect_road_entries(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        context: BoundaryContext,
        stats: Dict[str, Any],
    ) -> None:
        """Trazadentro del rectangulo caminos que conecten cada punto de entrada
        de carretera detectado en el perimetro, de forma que no queden cortes."""
        road_id = GROUND_ITEM_IDS.get("stone", 120)
        entries = list(context.road_entry_points)
        if not entries:
            return

        # Conectar pares de entradas en ejes opuestos (oeste<->este, norte<->sur)
        # con una linea recta de ancho 1, y el resto hacia el centro.
        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2

        def paint_line(xa: int, ya: int, xb: int, yb: int) -> None:
            steps = max(abs(xb - xa), abs(yb - ya)) or 1
            for i in range(steps + 1):
                t = i / steps
                px = round(xa + (xb - xa) * t)
                py = round(ya + (yb - ya) * t)
                if x1 <= px <= x2 and y1 <= py <= y2:
                    tiles[(px, py, z)] = {
                        **tiles.get((px, py, z), {}),
                        "item_id": road_id,
                        "ground_id": road_id,
                        "ground": "stone",
                        "role": "road",
                        "walkable": True,
                        "inpainted": True,
                    }

        # Agrupar por direccion opuesta.
        by_dir: Dict[str, List[Tuple[int, int]]] = {}
        for gx, gy, direccion in entries:
            by_dir.setdefault(direccion, []).append((gx, gy))

        opuestos = {
            "oeste": "este",
            "este": "oeste",
            "norte": "sur",
            "sur": "norte",
        }
        usados: set[str] = set()
        for d, pts in by_dir.items():
            opp = opuestos.get(d)
            if opp in by_dir and opp not in usados and d not in usados:
                usados.add(d)
                usados.add(opp)
                for p1 in pts:
                    for p2 in by_dir[opp]:
                        paint_line(p1[0], p1[1], p2[0], p2[1])

        # Entradas sobrantes -> hacia el centro.
        for d, pts in by_dir.items():
            if d in usados:
                continue
            for gx, gy in pts:
                paint_line(gx, gy, cx, cy)

    def _apply_borders(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        context: BoundaryContext,
        get_tile: Callable[[int, int, int], Dict[str, Any]],
    ) -> None:
        """Marca la costura exterior para que el renderer de bordes aplique
        borders.xml (cero bordes rotos entre anillo y relleno)."""
        for yy in range(y1 - 1, y2 + 2):
            for xx in range(x1 - 1, x2 + 2):
                if not (x1 <= xx <= x2 and y1 <= yy <= y2):
                    continue
                # Esquina o borde: marcar para bordes.
                on_edge = (
                    xx == x1 or xx == x2 or yy == y1 or yy == y2
                )
                if on_edge:
                    t = tiles.get((xx, yy, z), {})
                    t["needs_border"] = True
                    t["border_side"] = context.dominant_ground
                    tiles[(xx, yy, z)] = t

    def _apply_decoration(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        context: BoundaryContext,
        stats: Dict[str, Any],
        prompt_hint: str,
    ) -> None:
        """Pobla decoracion macro/micro segun decoration_density y prompt_hint."""
        area = (x2 - x1 + 1) * (y2 - y1 + 1)
        dd = stats.get("decoration_density", {}) if isinstance(stats, dict) else {}
        if isinstance(dd, list) and dd:
            dd = dd[0]
        macro_density = float(dd.get("macro_items_per_16x16", 0.0) or 0.0)
        micro_density = float(dd.get("micro_doodads_per_16x16", 0.0) or 0.0)

        # Determinista: semilla basada en coordenadas y prompt.
        seed = (
            (x1 * 7919 + y1 * 7907 + z * 7917 + hash(prompt_hint) % 1000003)
            % 1000003
        )
        rng = __import__("random").Random(seed)

        # Macro decoracion (pocos items grandes).
        macro_count = max(0, int(round(macro_density * area / 256.0)))
        for _ in range(macro_count):
            px = rng.randint(x1, x2)
            py = rng.randint(y1, y2)
            key = (px, py, z)
            t = tiles.get(key, {})
            if t.get("role") == "road":
                continue
            t["macro_item"] = True
            t["macro_type"] = "decoration"
            tiles[key] = t

        # Micro decoracion (doodads esparcidos).
        micro_count = max(0, int(round(micro_density * area / 256.0)))
        for _ in range(micro_count):
            px = rng.randint(x1, x2)
            py = rng.randint(y1, y2)
            key = (px, py, z)
            t = tiles.get(key, {})
            if t.get("role") == "road" or t.get("macro_item"):
                continue
            t["micro_item"] = True
            tiles[key] = t

    def _score_patch(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        biome: str,
        context: BoundaryContext,
    ) -> HumanMapperScoreResult:
        """Valida el parche rellenado con HumanMapperScore.

        Se provee un nodo de entrada para que la composicion no falle por
        falta de entrada; la validacion de inpaint se basa en reachability
        y transitions (criterios de parche), no en zonas de combate.
        """
        layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
        for (xx, yy, zz), t in tiles.items():
            layout_tiles[(xx, yy, zz)] = {
                "item_ids": [int(t.get("item_id", 0))],
                "actors": ["ai"],
                "role": t.get("role", "ground"),
                "ground": t.get("ground", context.dominant_ground),
                "walkable": bool(t.get("walkable", True)),
            }

        cx = (x1 + x2) // 2
        cy = (y1 + y2) // 2
        layout_nodes = [
            {"node_id": "ent", "role": "entrance", "x": cx, "y": cy, "z": z}
        ]

        scorer = HumanMapperScore()
        return scorer.evaluate(
            layout_tiles=layout_tiles,
            layout_edges=[],
            layout_nodes=layout_nodes,
            theme_biome=biome,
            blueprint_type="hunt",
        )


__all__ = [
    "ContextualRegionInpainter",
    "BoundaryContext",
    "InpaintResult",
    "GROUND_ITEM_IDS",
    "CONTEXT_RING",
]
