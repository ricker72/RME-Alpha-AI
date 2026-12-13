#!/usr/bin/env python3
# generators/sidecar_exporter.py
#
# Serializador de archivos sidecar XML sincronizados con el mapa OTBM.
#
# Genera:
#   - <map_name>-monster.xml: agrupación de criaturas en radios óptimos (3-6 SQMs)
#   - <map_name>-house.xml: casas con houseid autoincremental y coordenadas de entrada
#
# Los archivos siguen el estándar OTBM/OpenTibia:
#   - monsters:  EXT_SPAWN_MONSTER_FILE (atributo OTBM 11)
#   - houses:    EXT_HOUSE_FILE (atributo OTBM 13), HOUSEDOORID (atributo OTBM 14)

from __future__ import annotations

import json
import math
import os
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from generators.ecology_populator import EcologyResult, SpawnCenter, MonsterSpawn, HousePlacement


# ---------------------------------------------------------------------------
# Constantes OTBM (referencia a iomap_otbm.h)
# ---------------------------------------------------------------------------
OTBM_EXT_SPAWN_MONSTER_FILE = 11
OTBM_EXT_HOUSE_FILE = 13
OTBM_HOUSEDOORID = 14


# ---------------------------------------------------------------------------
# Resultado de exportación
# ---------------------------------------------------------------------------
@dataclass
class SidecarExportResult:
    """Resultado de la exportación de sidecars XML."""

    monster_xml_path: Optional[str] = None
    house_xml_path: Optional[str] = None
    monster_count: int = 0
    spawn_center_count: int = 0
    house_count: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


# ---------------------------------------------------------------------------
# Exportador de sidecars
# ---------------------------------------------------------------------------
class SidecarExporter:
    """Exporta archivos XML sidecar sincronizados con el mapa OTBM."""

    def __init__(
        self,
        map_name: str,
        output_dir: str = "exports/sidecars",
        default_town_id: int = 1,
    ):
        self.map_name = map_name
        self.output_dir = output_dir
        self.default_town_id = default_town_id
        os.makedirs(output_dir, exist_ok=True)

    # ------------------------------------------------------------------
    # API principal
    # ------------------------------------------------------------------
    def export(
        self,
        ecology: EcologyResult,
        house_placements: Optional[list[HousePlacement]] = None,
    ) -> SidecarExportResult:
        """Exporta ambos sidecars (monster.xml y house.xml).

        Args:
            ecology: Resultado de la población ecológica (spawns y casas).
            house_placements: Lista opcional de colocaciones de casas (si no se
                              provee, se usa ecology.house_placements).

        Returns:
            SidecarExportResult con rutas y conteos.
        """
        result = SidecarExportResult()

        houses = house_placements if house_placements is not None else ecology.house_placements

        # 1. Exportar monster.xml
        monster_path = self._export_monster_xml(ecology)
        result.monster_xml_path = monster_path
        result.spawn_center_count = len(ecology.spawn_centers)
        result.monster_count = len(ecology.monster_spawns)

        # 2. Exportar house.xml
        house_path = self._export_house_xml(houses)
        result.house_xml_path = house_path
        result.house_count = len(houses)

        # 3. Validaciones cruzadas
        self._validate_cross_references(ecology, houses, result)

        return result

    # ------------------------------------------------------------------
    # Exportar monster.xml
    # ------------------------------------------------------------------
    def _export_monster_xml(self, ecology: EcologyResult) -> Optional[str]:
        """Genera <map_name>-monster.xml agrupando criaturas en centros de spawn.

        Cada centro de spawn genera un bloque <monster centerx="..." centery="..."
        centerz="..." radius="..."> con los monstruos individuales dentro.

        El radio se agrupa óptimamente entre 3 y 6 SQMs para no saturar el
        motor del servidor.
        """
        if not ecology.spawn_centers and not ecology.monster_spawns:
            return None

        root = ET.Element("monsters")

        # Agrupar monstruos por centro de spawn
        monsters_by_center: dict[str, list[MonsterSpawn]] = {}
        for spawn in ecology.monster_spawns:
            monsters_by_center.setdefault(spawn.center_id, []).append(spawn)

        # Crear un bloque <monster> por centro de spawn
        for center in ecology.spawn_centers:
            center_monsters = monsters_by_center.get(center.id, [])
            if not center_monsters:
                continue

            # Calcular radio óptimo: entre 3 y 6 SQMs, basado en la dispersión
            # de los monstruos del centro
            radius = self._calculate_optimal_radius(center, center_monsters)

            monster_el = ET.SubElement(
                root,
                "monster",
                {
                    "centerx": str(center.x),
                    "centery": str(center.y),
                    "centerz": str(center.z),
                    "radius": str(radius),
                },
            )

            for m in center_monsters:
                ET.SubElement(
                    monster_el,
                    "monster",
                    {
                        "name": m.name,
                        "x": str(m.x),
                        "y": str(m.y),
                        "z": str(m.z),
                        "spawntime": str(m.spawntime),
                    },
                )

        # Si hay monstruos sueltos sin centro, crear un centro genérico
        ungrouped = [m for m in ecology.monster_spawns if m.center_id not in monsters_by_center]
        if ungrouped:
            # Agrupar todos en un centro genérico en el origen del primero
            first = ungrouped[0]
            monster_el = ET.SubElement(
                root,
                "monster",
                {
                    "centerx": str(first.x),
                    "centery": str(first.y),
                    "centerz": str(first.z),
                    "radius": "6",
                },
            )
            for m in ungrouped:
                ET.SubElement(
                    monster_el,
                    "monster",
                    {
                        "name": m.name,
                        "x": str(m.x),
                        "y": str(m.y),
                        "z": str(m.z),
                        "spawntime": str(m.spawntime),
                    },
                )

        # Serializar XML
        path = os.path.join(self.output_dir, f"{self.map_name}-monster.xml")
        tree = ET.ElementTree(root)
        ET.indent(tree, space="\t")  # formato legible
        tree.write(path, encoding="utf-8", xml_declaration=True)

        return path

    def _calculate_optimal_radius(
        self, center: SpawnCenter, monsters: list[MonsterSpawn]
    ) -> int:
        """Calcula el radio óptimo de un centro de spawn (3-6 SQMs).

        El radio se ajusta a la dispersión de las criaturas pero se clampea
        entre 3 y 6 para no saturar el motor del servidor.
        """
        if not monsters:
            return center.radius if 3 <= center.radius <= 6 else 4

        # Calcular distancia máxima del centro a cualquier monstruo
        max_dist = 0.0
        for m in monsters:
            dist = math.hypot(m.x - center.x, m.y - center.y)
            max_dist = max(max_dist, dist)

        # Radio = techo de la distancia máxima, clampeado a [3, 6]
        radius = max(3, min(6, int(math.ceil(max_dist))))
        return radius

    # ------------------------------------------------------------------
    # Exportar house.xml
    # ------------------------------------------------------------------
    def _export_house_xml(
        self, houses: list[HousePlacement]
    ) -> Optional[str]:
        """Genera <map_name>-house.xml con houseid autoincremental único."""
        if not houses:
            return None

        root = ET.Element("houses")

        for i, house in enumerate(houses):
            house_id = i + 1  # autoincremental desde 1

            ET.SubElement(
                root,
                "house",
                {
                    "name": house.name,
                    "houseid": str(house_id),
                    "entryx": str(house.entry_x),
                    "entryy": str(house.entry_y),
                    "entryz": str(house.entry_z),
                    "rent": str(house.rent),
                    "townid": str(house.town_id),
                    "size": str(house.size),
                },
            )

        # Serializar XML
        path = os.path.join(self.output_dir, f"{self.map_name}-house.xml")
        tree = ET.ElementTree(root)
        ET.indent(tree, space="\t")
        tree.write(path, encoding="utf-8", xml_declaration=True)

        return path

    # ------------------------------------------------------------------
    # Validaciones cruzadas
    # ------------------------------------------------------------------
    def _validate_cross_references(
        self,
        ecology: EcologyResult,
        houses: list[HousePlacement],
        result: SidecarExportResult,
    ) -> None:
        """Valida consistencia entre spawns, casas y blueprint."""
        # Verificar que no haya casas sin entry
        for house in houses:
            if house.size <= 0:
                result.errors.append(
                    f"Casa '{house.name}' (houseid={house.house_id}) tiene size={house.size} <= 0"
                )

        # Verificar que los centros de spawn tengan monstruos asignados
        center_ids_with_monsters = {m.center_id for m in ecology.monster_spawns}
        for center in ecology.spawn_centers:
            if center.id not in center_ids_with_monsters:
                result.warnings.append(
                    f"Centro de spawn '{center.id}' sin monstruos asignados"
                )

        # Verificar que no haya casas duplicadas por nombre
        house_names = [h.name for h in houses]
        if len(house_names) != len(set(house_names)):
            result.warnings.append("Hay nombres de casa duplicados en el sidecar house.xml")


# ---------------------------------------------------------------------------
# Función de conveniencia
# ---------------------------------------------------------------------------
def export_sidecars(
    ecology: EcologyResult,
    map_name: str,
    output_dir: str = "exports/sidecars",
    house_placements: Optional[list[HousePlacement]] = None,
) -> SidecarExportResult:
    """Exporta sidecars XML y devuelve el resultado."""
    exporter = SidecarExporter(map_name=map_name, output_dir=output_dir)
    return exporter.export(ecology=ecology, house_placements=house_placements)


__all__ = [
    "SidecarExporter",
    "SidecarExportResult",
    "OTBM_EXT_SPAWN_MONSTER_FILE",
    "OTBM_EXT_HOUSE_FILE",
    "OTBM_HOUSEDOORID",
    "export_sidecars",
]
