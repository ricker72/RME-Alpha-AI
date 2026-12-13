from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RenderContext:
    floor: int = 7
    zoom: float = 1.0
    show_grid: bool = False
    show_selection: bool = False
    show_validation_overlay: bool = False
    show_walkability_overlay: bool = False
    elapsed_ms: int = 0
    transparent_floors: bool = False
    floor_fade: float = 1.0
    transparent_items: bool = False
    show_shade: bool = True
    show_ingame_box: bool = False
    show_lights: bool = True
    show_light_strength: bool = False
    show_items: bool = True
    show_ground: bool = True
    show_monsters: bool = True
    show_npcs: bool = True
    show_monster_spawns: bool = True
    show_npc_spawns: bool = True
    show_npc_names: bool = True
    show_houses: bool = True
    show_special: bool = True
    highlight_items: bool = False
    show_only_colors: bool = False
    show_only_modified: bool = False
    show_tooltips: bool = True
    show_hooks: bool = False
    show_pickupables: bool = False
    show_moveables: bool = False
    show_avoidables: bool = False
