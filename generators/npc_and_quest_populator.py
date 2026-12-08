#!/usr/bin/env python3
# generators/npc_and_quest_populator.py
#
# Poblador Semantico de NPCs (*-npc.xml) y Generador de Quests / Scripts Lua
# (compatible con Canary RevScriptSys y TFS 1.x).
#
# Recibe un layout compilado de WorldDesignGraph (EightLayerMapCompiler) y:
#   * Ubica NPCs coherentes sobre nodos urbanos (market, temple_center,
#     harbor, north_gate) serializando <map_name>-npc.xml.
#   * Coloca cofres de recompensa / palancas interactivas sobre nodos de
#     aventura (treasure_pocket, dungeon_quest) con action_id / unique_id
#     unicos y genera scripts .lua funcionales para Canary y TFS 1.x.

from __future__ import annotations

import json
import os
import sys
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.world_generator.design_graph import (  # noqa: E402
    DesignEdge,
    DesignNode,
    WorldDesignGraph,
)

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------

DEFAULT_QUEST_DIR = "exports/quests_lua"
DEFAULT_NPC_DIR = "exports/npcs"

# Mapeo de rol urbano -> (nombre NPC, tipo, spawntime por defecto).
URBAN_NPCS: Dict[str, List[Tuple[str, str, int]]] = {
    "market": [
        ("Merchant", "shopkeeper", 60),
        ("City Guard", "guard", 120),
    ],
    "temple_center": [
        ("Priest", "priest", 60),
        ("City Guard", "guard", 120),
    ],
    "harbor": [
        ("Captain", "captain", 90),
        ("City Guard", "guard", 120),
    ],
    "north_gate": [
        ("City Guard", "guard", 120),
        ("Gate Keeper", "gatekeeper", 60),
    ],
}

# IDs de cofre y palanca (ground/item_id) usados para los objetos interactivos.
CHEST_ITEM_ID = 1988  # cofre de recompensa generico
LEVER_ITEM_ID = 1945  # palanca interactiva generica

# Rango de action_id / unique_id reservados para evitar colisiones con IDs
# de objetos del mapa base.
RESERVED_ID_START = 90000


# ---------------------------------------------------------------------------
# Tipos de datos
# ---------------------------------------------------------------------------

@dataclass
class PlacedNpc:
    """NPC colocado en el mapa."""

    name: str
    npc_type: str
    x: int
    y: int
    z: int
    spawntime: int
    center_x: int
    center_y: int
    center_z: int
    radius: int


@dataclass
class PlacedQuestObject:
    """Objeto de quest colocado (cofre o palanca)."""

    obj_type: str  # "chest" | "lever"
    x: int
    y: int
    z: int
    action_id: int
    unique_id: int
    quest_name: str
    reward_item_ids: List[int] = field(default_factory=list)
    script_paths: List[str] = field(default_factory=list)


@dataclass
class PopulateResult:
    """Resultado completo de la poblacion de NPCs y quests."""

    map_name: str
    npcs: List[PlacedNpc] = field(default_factory=list)
    quest_objects: List[PlacedQuestObject] = field(default_factory=list)
    npc_xml_path: Optional[str] = None
    lua_script_paths: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return len(self.errors) == 0


# ---------------------------------------------------------------------------
# Motor
# ---------------------------------------------------------------------------

class NpcAndQuestPopulator:
    """Coloca NPCs y objetos de quest sobre un layout compilado y serializa
    los sidecars XML y scripts .lua correspondientes."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        npc_dir: str = DEFAULT_NPC_DIR,
        quest_dir: str = DEFAULT_QUEST_DIR,
    ) -> None:
        self.db_path = db_path
        self.npc_dir = npc_dir
        self.quest_dir = quest_dir
        self._used_action_ids: Set[int] = set()
        self._used_unique_ids: Set[int] = set()
        self._id_counter = RESERVED_ID_START
        os.makedirs(self.npc_dir, exist_ok=True)
        os.makedirs(self.quest_dir, exist_ok=True)

    def close(self) -> None:
        """Libera recursos del populator (placeholder para consistencia con
        otros motores del pipeline)."""
        self._used_action_ids.clear()
        self._used_unique_ids.clear()
        self._id_counter = RESERVED_ID_START

    # ------------------------------------------------------------------
    # API principal
    # ------------------------------------------------------------------
    def populate(
        self,
        graph: WorldDesignGraph,
        layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        map_name: str = "rme_map",
        include_npcs: bool = True,
        include_quests: bool = True,
        reward_item_ids: Optional[List[int]] = None,
        npc_names: Optional[List[str]] = None,
    ) -> PopulateResult:
        """Ejecuta la poblacion de NPCs y quests sobre el layout dado.

        Args:
            graph: WorldDesignGraph compilado (nodos + aristas).
            layout_tiles: {(x, y, z): tile_dict} con informacion de los tiles
                del layout (debe incluir walkable, ground, role).
            map_name: Nombre base para los archivos generados.
            include_npcs: Si True, genera y serializa <map_name>-npc.xml.
            include_quests: Si True, genera cofres/palancas y scripts .lua.
            reward_item_ids: IDs de items de recompensa para cofres.
            npc_names: Nombres de NPC opcionales para sobrescribir los por defecto.

        Returns:
            PopulateResult con los elementos colocados y rutas de archivos.
        """
        result = PopulateResult(map_name=map_name)

        if include_npcs:
            npc_result = self._populate_urban_npcs(
                graph, layout_tiles, map_name, npc_names
            )
            result.npcs.extend(npc_result.npcs)
            result.npc_xml_path = npc_result.npc_xml_path
            result.errors.extend(npc_result.errors)
            result.warnings.extend(npc_result.warnings)

        if include_quests:
            quest_result = self._populate_adventure_quests(
                graph, layout_tiles, map_name, reward_item_ids or []
            )
            result.quest_objects.extend(quest_result.quest_objects)
            result.lua_script_paths.extend(quest_result.lua_script_paths)
            result.errors.extend(quest_result.errors)
            result.warnings.extend(quest_result.warnings)

        return result

    # ------------------------------------------------------------------
    # NPCs urbanos
    # ------------------------------------------------------------------
    def _populate_urban_npcs(
        self,
        graph: WorldDesignGraph,
        layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        map_name: str,
        npc_names: Optional[List[str]],
    ) -> PopulateResult:
        result = PopulateResult(map_name=map_name)
        npc_entries: List[PlacedNpc] = []
        name_pool = list(npc_names or [])

        for node in graph.nodes:
            role = node.role
            if role not in URBAN_NPCS:
                continue
            pos = self._resolve_node_position(graph, node)
            if pos is None:
                result.warnings.append(
                    f"Nodo urbano '{node.node_id}' ({role}) sin posicion resoluble; se omite"
                )
                continue
            nx, ny, nz = pos

            # Buscar un tile caminable dentro del radio del nodo para colocar cada NPC.
            urban_defs = URBAN_NPCS[role]
            for idx, (npc_name, npc_type, spawntime) in enumerate(urban_defs):
                final_name = name_pool[idx] if idx < len(name_pool) else npc_name
                placed = self._find_walkable_tile_near(
                    layout_tiles, nx, ny, nz, node.approx_radius
                )
                if placed is None:
                    result.warnings.append(
                        f"No hay tile caminable cerca de '{node.node_id}' para NPC '{final_name}'"
                    )
                    continue
                px, py, pz = placed
                npc_entries.append(
                    PlacedNpc(
                        name=final_name,
                        npc_type=npc_type,
                        x=px,
                        y=py,
                        z=pz,
                        spawntime=spawntime,
                        center_x=nx,
                        center_y=ny,
                        center_z=nz,
                        radius=max(2, node.approx_radius),
                    )
                )

        result.npcs = npc_entries
        if npc_entries:
            result.npc_xml_path = self._write_npc_xml(map_name, npc_entries)
        return result

    # ------------------------------------------------------------------
    # Quests de aventura
    # ------------------------------------------------------------------
    def _populate_adventure_quests(
        self,
        graph: WorldDesignGraph,
        layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        map_name: str,
        reward_item_ids: List[int],
    ) -> PopulateResult:
        result = PopulateResult(map_name=map_name)
        quest_objects: List[PlacedQuestObject] = []

        for node in graph.nodes:
            role = node.role
            if role not in ("treasure_pocket", "dungeon_quest"):
                continue
            pos = self._resolve_node_position(graph, node)
            if pos is None:
                result.warnings.append(
                    f"Nodo de aventura '{node.node_id}' ({role}) sin posicion resoluble; se omite"
                )
                continue
            nx, ny, nz = pos

            placed = self._find_walkable_tile_near(
                layout_tiles, nx, ny, nz, node.approx_radius
            )
            if placed is None:
                result.warnings.append(
                    f"No hay tile caminable cerca de '{node.node_id}' para objeto de quest"
                )
                continue
            px, py, pz = placed

            # Alternar cofre / palanca para variedad.
            obj_type = "chest" if node.role == "treasure_pocket" else "lever"
            item_id = CHEST_ITEM_ID if obj_type == "chest" else LEVER_ITEM_ID
            action_id, unique_id = self._allocate_ids()
            quest_name = f"{map_name}_{node.node_id}"

            # Generar scripts .lua para Canary y TFS.
            script_paths = self._write_lua_scripts(
                map_name=map_name,
                quest_name=quest_name,
                obj_type=obj_type,
                x=px,
                y=py,
                z=pz,
                action_id=action_id,
                unique_id=unique_id,
                reward_item_ids=reward_item_ids,
            )

            quest_objects.append(
                PlacedQuestObject(
                    obj_type=obj_type,
                    x=px,
                    y=py,
                    z=pz,
                    action_id=action_id,
                    unique_id=unique_id,
                    quest_name=quest_name,
                    reward_item_ids=list(reward_item_ids),
                    script_paths=script_paths,
                )
            )

        result.quest_objects = quest_objects
        result.lua_script_paths = [
            p for qo in quest_objects for p in qo.script_paths
        ]
        return result

    # ------------------------------------------------------------------
    # Utilidades de colocacion y IDs
    # ------------------------------------------------------------------
    def _resolve_node_position(
        self, graph: WorldDesignGraph, node: DesignNode
    ) -> Optional[Tuple[int, int, int]]:
        """Devuelve (x, y, z) del nodo, resolviendo anchors relativos si es necesario."""
        if node.x is not None and node.y is not None:
            return (int(node.x), int(node.y), int(node.z))
        # Intentar resolver anchor relativo contra nodos ya posicionados.
        resolved: Dict[str, Tuple[int, int, int]] = {}
        for n in graph.nodes:
            if n.x is not None and n.y is not None:
                resolved[n.node_id] = (int(n.x), int(n.y), int(n.z))
        if node.anchor and node.anchor in resolved:
            tx, ty, tz = resolved[node.anchor]
            return (tx + node.anchor_offset_x, ty + node.anchor_offset_y, tz)
        if node.anchor and node.anchor.startswith("center"):
            # Posicion central aproximada del mapa (256x256 por defecto).
            return (128 + node.anchor_offset_x, 128 + node.anchor_offset_y, int(node.z))
        return None

    def _find_walkable_tile_near(
        self,
        layout_tiles: Dict[Tuple[int, int, int], Dict[str, Any]],
        cx: int,
        cy: int,
        cz: int,
        radius: int,
    ) -> Optional[Tuple[int, int, int]]:
        """Busca el tile caminable mas cercano a (cx, cy, cz) dentro de radius."""
        best: Optional[Tuple[int, int, int]] = None
        best_dist = float("inf")
        for (x, y, z), tile in layout_tiles.items():
            if z != cz:
                continue
            if not bool(tile.get("walkable", False)):
                continue
            # Evitar puertas y pasillos estrechos (role con corridor/door).
            role = str(tile.get("role", ""))
            if role in ("door", "corridor_chokepoint"):
                continue
            dist = abs(x - cx) + abs(y - cy)
            if dist <= radius and dist < best_dist:
                best_dist = dist
                best = (x, y, z)
        return best

    def _allocate_ids(self) -> Tuple[int, int]:
        """Devuelve (action_id, unique_id) unicos sin colisionar."""
        self._id_counter += 1
        aid = self._id_counter
        uid = self._id_counter + 1
        self._id_counter += 1
        self._used_action_ids.add(aid)
        self._used_unique_ids.add(uid)
        return aid, uid

    # ------------------------------------------------------------------
    # Serializacion de archivos
    # ------------------------------------------------------------------
    def _write_npc_xml(
        self, map_name: str, npcs: List[PlacedNpc]
    ) -> str:
        """Escribe <map_name>-npc.xml con el formato estandar de NPCs."""
        root = ET.Element("npcs")
        # Agrupar por centro para el formato anidado solicitado.
        by_center: Dict[Tuple[int, int, int], List[PlacedNpc]] = {}
        for npc in npcs:
            by_center.setdefault(
                (npc.center_x, npc.center_y, npc.center_z), []
            ).append(npc)

        for (cx, cy, cz), group in sorted(by_center.items()):
            center_el = ET.SubElement(
                root,
                "npc",
                {
                    "centerx": str(cx),
                    "centery": str(cy),
                    "centerz": str(cz),
                    "radius": str(group[0].radius),
                },
            )
            for npc in group:
                ET.SubElement(
                    center_el,
                    "npc",
                    {
                        "name": npc.name,
                        "x": str(npc.x),
                        "y": str(npc.y),
                        "z": str(npc.z),
                        "spawntime": str(npc.spawntime),
                    },
                )

        path = os.path.join(self.npc_dir, f"{map_name}-npc.xml")
        tree = ET.ElementTree(root)
        ET.indent(tree, space="  ")
        tree.write(path, encoding="utf-8", xml_declaration=True)
        return path

    def _write_lua_scripts(
        self,
        map_name: str,
        quest_name: str,
        obj_type: str,
        x: int,
        y: int,
        z: int,
        action_id: int,
        unique_id: int,
        reward_item_ids: List[int],
    ) -> List[str]:
        """Escribe scripts .lua para Canary (RevScriptSys) y TFS 1.x."""
        os.makedirs(self.quest_dir, exist_ok=True)
        reward_desc = ", ".join(str(i) for i in reward_item_ids) if reward_item_ids else "2160"  # crystal coin por defecto

        paths: List[str] = []

        # --- Canary (RevScriptSys) ---
        canary_name = f"{quest_name}_{obj_type}_canary.lua"
        canary_path = os.path.join(self.quest_dir, canary_name)
        canary_lua = f"""-- Canary / RevScriptSys quest script: {quest_name} ({obj_type})
-- Generado por RME-Alpha-AI NpcAndQuestPopulator
local {quest_name} = {{}}

function {quest_name}.onUse(player, item, fromPosition, target, toPosition)
    local storageKey = 54000 + {unique_id}
    if player:getStorageValue(storageKey) == 1 then
        player:sendTextMessage(MESSAGE_STATUS_SMALL, "Ya has reclamado esta recompensa.")
        return true
    end

    local rewardItems = {{{reward_desc}}}
    for _, itemId in ipairs(rewardItems) do
        player:addItem(itemId, 1)
    end

    player:setStorageValue(storageKey, 1)
    player:sendTextMessage(MESSAGE_EVENT_ADVANCE, "¡Has completado la quest '{quest_name}'!")
    return true
end

{quest_name}:action({action_id})
{quest_name}:uid({unique_id})
registerCreatureEvent({quest_name}, "onUse")
"""
        with open(canary_path, "w", encoding="utf-8") as f:
            f.write(canary_lua)
        paths.append(canary_path)

        # --- TFS 1.x ---
        tfs_name = f"{quest_name}_{obj_type}_tfs.lua"
        tfs_path = os.path.join(self.quest_dir, tfs_name)
        tfs_lua = f"""-- TFS 1.x quest script: {quest_name} ({obj_type})
-- Generado por RME-Alpha-AI NpcAndQuestPopulator
local {quest_name} = Action()

function {quest_name}.onUse(player, item, fromPosition, target, toPosition)
    local storageKey = 54000 + {unique_id}
    if player:getStorageValue(storageKey) == 1 then
        player:sendTextMessage(MESSAGE_STATUS_SMALL, "Ya has reclamado esta recompensa.")
        return true
    end

    local rewardItems = {{{reward_desc}}}
    for _, itemId in ipairs(rewardItems) do
        player:addItem(itemId, 1)
    end

    player:setStorageValue(storageKey, 1)
    player:sendTextMessage(MESSAGE_EVENT_ADVANCE, "¡Has completado la quest '{quest_name}'!")
    return true
end

{quest_name}:aid({action_id})
{quest_name}:uid({unique_id})
{quest_name}:register()
"""
        with open(tfs_path, "w", encoding="utf-8") as f:
            f.write(tfs_lua)
        paths.append(tfs_path)

        return paths


__all__ = [
    "NpcAndQuestPopulator",
    "PlacedNpc",
    "PlacedQuestObject",
    "PopulateResult",
    "URBAN_NPCS",
    "DEFAULT_QUEST_DIR",
    "DEFAULT_NPC_DIR",
]
