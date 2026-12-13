#!/usr/bin/env python3
# tools/map_remaster_upgrader.py
#
# Modernizador de mapas clásicos (8.60 / 10.98) a la estética y riqueza visual
# de Tibia 15.33.
#
# Actualiza sectores o mapas completos preservando al 100 % las rutas, puertas,
# casas, escaleras y spawns existentes. Nunca bloquea un tile que era
# caminable ni altera ítems con action_id / unique_id / house_id / floorchange.

from __future__ import annotations

import hashlib
import os
import sys
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.quality.human_mapper_score import (  # noqa: E402
    HumanMapperScore,
    HumanMapperScoreResult,
)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

# Umbral de "flatness" legacy: fracción del sector con un único ground_id.
FLATNESS_THRESHOLD = 0.70

# Ground IDs variantes por familia (mantienen caminabilidad). Se usan para
# introducir variación natural sin cambiar el material base.
GROUND_VARIANTS: Dict[int, List[int]] = {
    4526: [101, 102],   # grass legacy -> grass / tierra suave
    101:  [102, 4526],  # grass -> tierra / grass legacy
    102:  [101, 120],   # tierra -> grass / piedra
    120:  [102, 4526],  # piedra -> tierra / grass legacy
    0:    [101],        # void -> grass (relleno seguro)
}

# Ítems de detalle NO bloqueantes (role="detail", blocking=False) para
# enriquecimiento micro-ambiental. IDs pequeños y seguros.
DETAIL_ITEMS: List[int] = [2090, 2091, 2092, 2093, 2094]  # hierba alta/piedras/musgo


@dataclass(frozen=True)
class RemasterAnalysis:
    """Resultado del análisis de flatness legacy de un sector."""

    x1: int
    y1: int
    x2: int
    y2: int
    z: int
    total_tiles: int
    dominant_ground: int
    dominant_ratio: float
    is_legacy_flat: bool
    protected_tiles: int  # tiles con house_id / action_id / unique_id / z-transición


@dataclass
class RemasterResult:
    """Resultado de la remasterización de una región."""

    x1: int
    y1: int
    x2: int
    y2: int
    z: int
    before_score: HumanMapperScoreResult
    after_score: HumanMapperScoreResult
    tiles_changed: List[Dict[str, Any]]
    analysis: RemasterAnalysis
    intensity: str
    message: str

    @property
    def score_improved(self) -> bool:
        return self.after_score.score > self.before_score.score

    @property
    def blockers_cleared(self) -> bool:
        return len(self.after_score.blockers) == 0


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------

class MapRemasterUpgrader:
    """Moderniza sectores de mapas clásicos a estética 15.33 preservando la
    estructura (rutas, puertas, casas, escaleras, spawns)."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        materials_dir: Optional[str] = None,
    ) -> None:
        self.db_path = db_path
        self.materials_dir = materials_dir

    def close(self) -> None:
        """Placeholder para consistencia con otros motores del pipeline."""
        return None

    # ------------------------------------------------------------------
    # 1. Detección de zonas planas ("Legacy Flatness")
    # ------------------------------------------------------------------
    def analyze_flatness(
        self,
        get_tile: Callable[[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
    ) -> RemasterAnalysis:
        """Analiza si el rectángulo es una zona plana legacy (>70 % un único
        ground_id) y cuenta los tiles protegidos (no modificables)."""
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        z = int(z)
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1

        ground_counts: Dict[int, int] = {}
        protected = 0
        total = 0

        for yy in range(y1, y2 + 1):
            for xx in range(x1, x2 + 1):
                tile = get_tile(xx, yy, z)
                ground_id = int(tile.get("ground_id", tile.get("item_id", 0)) or 0)
                ground_counts[ground_id] = ground_counts.get(ground_id, 0) + 1
                total += 1
                if self._is_protected(tile):
                    protected += 1

        dominant_ground, dominant_count = max(
            ground_counts.items(), key=lambda kv: kv[1]
        ) if ground_counts else (0, 0)
        dominant_ratio = dominant_count / total if total else 0.0

        return RemasterAnalysis(
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            z=z,
            total_tiles=total,
            dominant_ground=dominant_ground,
            dominant_ratio=dominant_ratio,
            is_legacy_flat=dominant_ratio >= FLATNESS_THRESHOLD,
            protected_tiles=protected,
        )

    # ------------------------------------------------------------------
    # 2. Remasterización en 3 pasadas
    # ------------------------------------------------------------------
    def remaster_region(
        self,
        get_tile: Callable[[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        intensity: str = "balanced",
    ) -> RemasterResult:
        """Ejecuta la remasterización de 3 pasadas sobre el rectángulo.

        Args:
            get_tile: proveedor de tiles (x, y, z) -> dict.
            x1, y1, x2, y2: rectángulo a modernizar (inclusive).
            z: piso.
            intensity: "subtle" | "balanced" | "rich".

        Returns:
            RemasterResult con puntuación antes/después y tiles cambiados.
        """
        x1, y1, x2, y2 = int(x1), int(y1), int(x2), int(y2)
        z = int(z)
        if x2 < x1:
            x1, x2 = x2, x1
        if y2 < y1:
            y1, y2 = y2, y1
        intensity = intensity.lower()
        if intensity not in ("subtle", "balanced", "rich"):
            intensity = "balanced"

        # Análisis inicial (antes).
        before_layout = self._build_layout(get_tile, x1, y1, x2, y2, z)
        before_score = self._score(before_layout, z)

        # Análisis de flatness.
        analysis = self.analyze_flatness(get_tile, x1, y1, x2, y2, z)

        # Pasada 1: variación de suelo.
        changes: List[Dict[str, Any]] = []
        new_tiles: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
        for yy in range(y1, y2 + 1):
            for xx in range(x1, x2 + 1):
                tile = dict(get_tile(xx, yy, z))
                key = (xx, yy, z)
                new_tiles[key] = tile

        self._pass_soil_variation(
            new_tiles, x1, y1, x2, y2, z, analysis, intensity, changes
        )
        self._pass_reborder(new_tiles, x1, y1, x2, y2, z, changes)
        self._pass_micro_enrichment(
            new_tiles, x1, y1, x2, y2, z, analysis, intensity, changes
        )

        # Puntuación después (convertir formato interno a layout para el scorer).
        after_layout = self._tiles_to_layout(new_tiles, z)
        after_score = self._score(after_layout, z)

        return RemasterResult(
            x1=x1,
            y1=y1,
            x2=x2,
            y2=y2,
            z=z,
            before_score=before_score,
            after_score=after_score,
            tiles_changed=changes,
            analysis=analysis,
            intensity=intensity,
            message=(
                f"Región remasterizada ({x2 - x1 + 1}x{y2 - y1 + 1} SQMs, piso {z}, "
                f"intensidad={intensity}, tiles cambiados={len(changes)}, "
                f"score {before_score.score:.1f} -> {after_score.score:.1f})"
            ),
        )

    # ------------------------------------------------------------------
    # Pasadas internas
    # ------------------------------------------------------------------
    def _pass_soil_variation(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        analysis: RemasterAnalysis,
        intensity: str,
        changes: List[Dict[str, Any]],
    ) -> None:
        """Introduce variantes naturales del mismo material manteniendo la
        caminabilidad y sin tocar tiles protegidos."""
        # Densidad de variación según intensidad.
        density = {"subtle": 0.15, "balanced": 0.35, "rich": 0.6}[intensity]
        # Si no es flat legacy, ser más conservador.
        if not analysis.is_legacy_flat:
            density *= 0.5

        seed = int(
            hashlib.sha1(f"soil:{x1}:{y1}:{x2}:{y2}:{z}".encode()).hexdigest()[:8],
            16,
        )
        import random

        rng = random.Random(seed)

        for yy in range(y1, y2 + 1):
            for xx in range(x1, x2 + 1):
                key = (xx, yy, z)
                tile = tiles[key]
                if self._is_protected(tile):
                    continue
                ground_id = int(tile.get("ground_id", tile.get("item_id", 0)) or 0)
                variants = GROUND_VARIANTS.get(ground_id, [])
                if not variants:
                    continue
                # Reparar siempre tiles vacíos (void): representan áreas dañadas
                # que el modernizador debe rellenar con suelo por defecto.
                if ground_id == 0:
                    variant = 101
                elif rng.random() > density:
                    continue
                else:
                    variant = variants[(xx + yy + z) % len(variants)]
                if variant == ground_id:
                    continue
                old = {
                    "item_id": tile.get("item_id"),
                    "ground_id": tile.get("ground_id"),
                    "ground": tile.get("ground"),
                }
                tile["item_id"] = variant
                tile["ground_id"] = variant
                tile["ground"] = self._ground_name(variant)
                # Mantener caminabilidad.
                tile["walkable"] = True
                changes.append(
                    {
                        "x": xx,
                        "y": yy,
                        "z": z,
                        "pass": "soil_variation",
                        "old": old,
                        "new": {
                            "item_id": variant,
                            "ground_id": variant,
                            "ground": tile["ground"],
                        },
                    }
                )

    def _pass_reborder(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        changes: List[Dict[str, Any]],
    ) -> None:
        """Marca la costura exterior para re-bordeado con borders.xml /
        transition_edges. No modifica ítems protegidos ni camina sobre ellos."""
        for yy in range(y1 - 1, y2 + 2):
            for xx in range(x1 - 1, x2 + 2):
                if not (x1 <= xx <= x2 and y1 <= yy <= y2):
                    continue  # solo borde interior del rectángulo
                tile = tiles.get((xx, yy, z))
                if tile is None:
                    continue
                if self._is_protected(tile):
                    continue
                # Marcar para que el renderer de bordes aplique borders.xml.
                tile["needs_border"] = True
                tile["border_pass"] = "reborder"

    def _pass_micro_enrichment(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        analysis: RemasterAnalysis,
        intensity: str,
        changes: List[Dict[str, Any]],
    ) -> None:
        """Añade detalles no bloqueantes (role="detail", blocking=False) como
        hierba alta, piedras pequeñas, grietas y musgo, ajustándose a
        decoration_density. Nunca toca tiles con house_id / action_id /
        unique_id / transiciones Z."""
        density_map = {"subtle": 0.10, "balanced": 0.25, "rich": 0.45}
        density = density_map[intensity]
        if not analysis.is_legacy_flat:
            density *= 0.5

        seed = int(
            hashlib.sha1(f"detail:{x1}:{y1}:{x2}:{y2}:{z}".encode()).hexdigest()[:8],
            16,
        )
        import random

        rng = random.Random(seed)
        detail_count = 0
        max_details = max(1, int(((x2 - x1 + 1) * (y2 - y1 + 1)) * density))

        for yy in range(y1, y2 + 1):
            for xx in range(x1, x2 + 1):
                if detail_count >= max_details:
                    break
                key = (xx, yy, z)
                tile = tiles[key]
                if self._is_protected(tile):
                    continue
                # Solo añadir detalle sobre suelo caminable vacío de ítems.
                ground_id = int(tile.get("ground_id", tile.get("item_id", 0)) or 0)
                if ground_id == 0:
                    continue
                if tile.get("items"):
                    continue
                if rng.random() > density:
                    continue
                detail_id = DETAIL_ITEMS[detail_count % len(DETAIL_ITEMS)]
                tile.setdefault("items", []).append(detail_id)
                tile["role"] = "detail"
                tile["blocking"] = False
                tile["needs_border"] = False
                detail_count += 1
                changes.append(
                    {
                        "x": xx,
                        "y": yy,
                        "z": z,
                        "pass": "micro_enrichment",
                        "old": None,
                        "new": {
                            "items": [detail_id],
                            "role": "detail",
                            "blocking": False,
                        },
                    }
                )

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------
    @staticmethod
    def _is_protected(tile: Dict[str, Any]) -> bool:
        """True si el tile no debe ser modificado (casa, ítem especial, z-transición)."""
        if int(tile.get("house_id", 0) or 0) != 0:
            return True
        if int(tile.get("action_id", 0) or 0) != 0:
            return True
        if int(tile.get("unique_id", 0) or 0) != 0:
            return True
        # Ítems con attributes de piso (floorchange) detectados por ground_id
        # especial o flags.
        if int(tile.get("flags", 0) or 0) & 0x1:
            return True
        return False

    @staticmethod
    def _ground_name(ground_id: int) -> str:
        names = {
            101: "grass",
            102: "dirt",
            120: "stone",
            4526: "grass_legacy",
            0: "void",
        }
        return names.get(ground_id, f"ground_{ground_id}")

    def _build_layout(
        self,
        get_tile: Callable[[int, int, int], Dict[str, Any]],
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
    ) -> Dict[Tuple[int, int, int], Dict[str, Any]]:
        layout: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
        for yy in range(y1, y2 + 1):
            for xx in range(x1, x2 + 1):
                t = get_tile(xx, yy, z)
                ground_id = int(t.get("ground_id", t.get("item_id", 0)) or 0)
                layout[(xx, yy, z)] = {
                    "item_ids": [ground_id],
                    "actors": ["ai"],
                    "role": t.get("role", "ground"),
                    "ground": t.get("ground", self._ground_name(ground_id)),
                    "walkable": bool(t.get("walkable", True)),
                    "house_id": int(t.get("house_id", 0) or 0),
                }
        return layout

    def _tiles_to_layout(
        self,
        tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        z: int,
    ) -> Dict[Tuple[int, int, int], Dict[str, Any]]:
        """Convierte el formato interno de tiles (item_id singular) al formato
        de layout esperado por HumanMapperScore (item_ids plural)."""
        layout: Dict[Tuple[int, int, int], Dict[str, Any]] = {}
        for (xx, yy, zz), t in tiles.items():
            if zz != z:
                continue
            ground_id = int(t.get("ground_id", t.get("item_id", 0)) or 0)
            layout[(xx, yy, zz)] = {
                "item_ids": [ground_id],
                "actors": ["ai"],
                "role": t.get("role", "ground"),
                "ground": t.get("ground", self._ground_name(ground_id)),
                "walkable": bool(t.get("walkable", True)),
                "house_id": int(t.get("house_id", 0) or 0),
            }
        return layout

    def _score(
        self,
        layout: Dict[Tuple[int, int, int], Dict[str, Any]],
        z: int,
    ) -> HumanMapperScoreResult:
        scorer = HumanMapperScore()
        return scorer.evaluate(
            layout_tiles=layout,
            layout_edges=[],
            layout_nodes=[{"node_id": "ent", "role": "entrance", "x": 0, "y": 0, "z": z}],
            theme_biome="default",
            blueprint_type="hunt",
        )


__all__ = [
    "MapRemasterUpgrader",
    "RemasterAnalysis",
    "RemasterResult",
    "FLATNESS_THRESHOLD",
    "GROUND_VARIANTS",
    "DETAIL_ITEMS",
]
