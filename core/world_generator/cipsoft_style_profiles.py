"""
core/world_generator/cipsoft_style_profiles.py
==============================================
CipSoft Style Profiles - Design DNA for real Tibia areas.

This module captures the "design language" of canonical CipSoft areas
(Krailos, Roshamuul, Issavi, Cobra Bastion, War Zone, etc.) as
structured profiles that the AI can use to generate maps with
human-mapper quality and playability.

Each profile defines:
- Ground brush families and transition grammar
- Wall/architecture styles and neighbor rules
- Decoration density and placement patterns
- Route/road design patterns
- Water/coast handling
- Vertical connectivity (stairs, holes, ramps)
- Spawn/ecology patterns
- Layout proportions and topology

These are NOT copied tile chunks - they are abstract design rules
that the certified brush engine materializes into playable maps.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class BiomeArchetype(str, Enum):
    """High-level biome categories matching Tibia's world design."""
    SWAMP_CITY = "swamp_city"           # Venore, Port Hope style
    DESERT_CITY = "desert_city"         # Darashia, Ankrahmun style
    MOUNTAIN_CITY = "mountain_city"     # Kazordoon, Thais style
    COASTAL_CITY = "coastal_city"       # Carlin, Liberty Bay, Edron style
    JUNGLE_RUINS = "jungle_ruins"       # Krailos, Zao steppe
    VOLCANIC_UNDERWORLD = "volcanic_underworld"  # Roshamuul, Hellgate
    ICE_WASTES = "ice_wastes"           # Svargrond area, Ice islands
    FOREST_NATURE = "forest_nature"     # Generic nature/hunt areas
    DUNGEON_CAVERN = "dungeon_cavern"   # Generic dungeons
    BOSS_ARENA = "boss_arena"           # Boss rooms
    WAR_ZONE = "war_zone"               # PvP/war areas


@dataclass(frozen=True)
class BrushFamilyRule:
    """Defines how a brush family is used in this style."""
    family: str                    # e.g., "ground/swamp", "wall/stone"
    primary_brush: str             # Main brush key from certified catalog
    secondary_brushes: tuple[str, ...] = ()  # Variation brushes
    density: float = 0.5           # 0.0-1.0 placement density
    transition_priority: int = 0   # Higher = applied earlier in autoborder
    tags: tuple[str, ...] = ()     # e.g., ("coastal", "transition")


@dataclass(frozen=True)
class TransitionRule:
    """Defines valid ground-to-ground transitions for this style."""
    from_family: str
    to_family: str
    border_brushes: tuple[str, ...]  # Required border brushes
    probability: float = 1.0
    direction_bias: dict[str, float] = field(default_factory=dict)  # n/s/e/w bias


@dataclass(frozen=True)
class ArchitectureRule:
    """Defines building/structure style for this area."""
    wall_family: str
    wall_brush: str
    corner_brush: str
    pole_brush: str
    door_brush: str
    window_brush: str = ""
    roof_brush: str = ""
    floor_brush: str = ""
    max_height: int = 3
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class RouteRule:
    """Defines path/road design for this style."""
    name: str
    ground_brush: str
    border_brush: str
    width_range: tuple[int, int] = (2, 4)
    curvature: float = 0.3          # 0=straight, 1=organic
    tags: tuple[str, ...] = ()


@dataclass(frozen=True)
class WaterRule:
    """Defines water/coast handling for this style."""
    water_ground: str
    shallow_brush: str
    deep_brush: str
    coast_border: str
    beach_brush: str = ""
    dock_brush: str = ""
    tide_variation: bool = False


@dataclass(frozen=True)
class VerticalRule:
    """Defines vertical connectivity (stairs, holes, ramps)."""
    up_brush: str
    down_brush: str
    hole_brush: str = ""
    ramp_brush: str = ""
    frequency: float = 0.15  # Per 16x16 chunk


@dataclass(frozen=True)
class DecorationRule:
    """Defines nature/doodad placement patterns."""
    doodad_families: tuple[str, ...]
    carpet_families: tuple[str, ...] = ()
    table_families: tuple[str, ...] = ()
    density_per_tile: float = 0.08
    cluster_radius: int = 2
    avoid_routes: bool = True
    avoid_structures: bool = True


@dataclass(frozen=True)
class SpawnRule:
    """Defines creature spawn patterns for this style."""
    creature_families: tuple[str, ...]
    density: float = 0.02
    level_range: tuple[int, int] = (50, 150)
    group_size: tuple[int, int] = (1, 3)
    patrol_routes: bool = False


@dataclass(frozen=True)
class LayoutProportions:
    """High-level layout proportions for this style."""
    city_ratio: float = 0.25
    hunt_ratio: float = 0.45
    water_ratio: float = 0.15
    nature_ratio: float = 0.15
    routes_ratio: float = 0.10
    vertical_layers: int = 3  # Number of floors with content
    min_map_size: tuple[int, int] = (128, 128)
    max_map_size: tuple[int, int] = (512, 512)


@dataclass(frozen=True)
class CipsoftStyleProfile:
    """Complete design DNA for a CipSoft-style area."""
    name: str
    archetype: BiomeArchetype
    display_name: str
    description: str
    canonical_coords: tuple[int, int, int]  # Reference position in world.otbm (x, y, z)
    level_range: tuple[int, int] = (100, 300)

    # Brush families
    ground_families: tuple[BrushFamilyRule, ...] = ()
    wall_families: tuple[ArchitectureRule, ...] = ()
    transitions: tuple[TransitionRule, ...] = ()
    routes: tuple[RouteRule, ...] = ()
    water: WaterRule | None = None
    vertical: VerticalRule | None = None
    decoration: DecorationRule | None = None
    spawns: tuple[SpawnRule, ...] = ()
    layout: LayoutProportions = field(default_factory=LayoutProportions)

    # Style constraints for the AI
    style_constraints: tuple[str, ...] = ()
    forbidden_patterns: tuple[str, ...] = ()
    required_landmarks: tuple[str, ...] = ()

    def to_ai_context(self) -> dict[str, Any]:
        """Convert to context dict for AI model consumption."""
        return {
            "style_name": self.name,
            "display_name": self.display_name,
            "archetype": self.archetype.value,
            "description": self.description,
            "ground_families": [
                {
                    "family": bf.family,
                    "primary": bf.primary_brush,
                    "secondary": list(bf.secondary_brushes),
                    "density": bf.density,
                    "tags": list(bf.tags),
                }
                for bf in self.ground_families
            ],
            "architecture": [
                {
                    "wall_family": ar.wall_family,
                    "wall": ar.wall_brush,
                    "corner": ar.corner_brush,
                    "pole": ar.pole_brush,
                    "door": ar.door_brush,
                    "window": ar.window_brush,
                    "roof": ar.roof_brush,
                    "floor": ar.floor_brush,
                    "max_height": ar.max_height,
                    "tags": list(ar.tags),
                }
                for ar in self.wall_families
            ],
            "transitions": [
                {
                    "from": tr.from_family,
                    "to": tr.to_family,
                    "borders": list(tr.border_brushes),
                    "probability": tr.probability,
                    "direction_bias": tr.direction_bias,
                }
                for tr in self.transitions
            ],
            "routes": [
                {
                    "name": rr.name,
                    "ground": rr.ground_brush,
                    "border": rr.border_brush,
                    "width_range": list(rr.width_range),
                    "curvature": rr.curvature,
                    "tags": list(rr.tags),
                }
                for rr in self.routes
            ],
            "water": {
                "water": self.water.water_ground,
                "shallow": self.water.shallow_brush,
                "deep": self.water.deep_brush,
                "coast": self.water.coast_border,
                "beach": self.water.beach_brush,
                "dock": self.water.dock_brush,
            } if self.water else None,
            "vertical": {
                "up": self.vertical.up_brush,
                "down": self.vertical.down_brush,
                "hole": self.vertical.hole_brush,
                "ramp": self.vertical.ramp_brush,
                "frequency": self.vertical.frequency,
            } if self.vertical else None,
            "decoration": {
                "doodads": list(self.decoration.doodad_families),
                "carpets": list(self.decoration.carpet_families),
                "tables": list(self.decoration.table_families),
                "density": self.decoration.density_per_tile,
                "cluster_radius": self.decoration.cluster_radius,
            } if self.decoration else None,
            "spawns": [
                {
                    "families": list(sr.creature_families),
                    "density": sr.density,
                    "level_range": list(sr.level_range),
                    "group_size": list(sr.group_size),
                    "patrol": sr.patrol_routes,
                }
                for sr in self.spawns
            ],
            "layout": {
                "city_ratio": self.layout.city_ratio,
                "hunt_ratio": self.layout.hunt_ratio,
                "water_ratio": self.layout.water_ratio,
                "nature_ratio": self.layout.nature_ratio,
                "vertical_layers": self.layout.vertical_layers,
                "min_size": list(self.layout.min_map_size),
                "max_size": list(self.layout.max_map_size),
            },
            "constraints": list(self.style_constraints),
            "forbidden": list(self.forbidden_patterns),
            "landmarks": list(self.required_landmarks),
        }


# =============================================================================
# CANONICAL CIPSTYLE PROFILES
# =============================================================================

# KRAILOS - Jungle ruins, dry plateau, hunt grounds
KRAILOS_PROFILE = CipsoftStyleProfile(
    name="krailos",
    archetype=BiomeArchetype.JUNGLE_RUINS,
    display_name="Krailos / Ikaro",
    description="Ancient lizard ruins on a dry plateau. Cracked earth, scattered oases, "
                "rocky plateaus with hunt corridors. Dry climate with sparse vegetation.",
    canonical_coords=(33657, 31665, 8),  # Real Krailos from world.otbm
    level_range=(250, 400),
    ground_families=(
        BrushFamilyRule("ground/krailos_dirt", "ground/krailos_dirt", ("ground/krailos_cracked", "ground/krailos_rocky"), 0.6, 10, ("hunt", "transition")),
        BrushFamilyRule("ground/krailos_grass", "ground/krailos_grass", ("ground/krailos_dry_grass",), 0.25, 5, ("nature", "oasis")),
        BrushFamilyRule("ground/sand", "ground/sand", ("ground/sand_dark",), 0.15, 3, ("desert", "transition")),
        BrushFamilyRule("ground/stone", "ground/stone", ("ground/stone_rough",), 0.1, 8, ("ruins", "structure")),
    ),
    wall_families=(
        ArchitectureRule("wall/ruins", "wall/ruins_stone", "wall/ruins_corner", "wall/ruins_pole", "wall/ruins_door", "wall/ruins_window", "wall/ruins_roof", "ground/ruins_floor", 2, ("ancient", "lizard")),
    ),
    transitions=(
        TransitionRule("ground/krailos_dirt", "ground/krailos_grass", ("border/krailos_dirt_grass",), 0.8),
        TransitionRule("ground/krailos_dirt", "ground/sand", ("border/krailos_dirt_sand", "border/sand_transition",), 0.6),
        TransitionRule("ground/krailos_grass", "ground/sand", ("border/grass_sand",), 0.5),
        TransitionRule("ground/krailos_dirt", "ground/stone", ("border/krailos_dirt_stone", "border/stone_ruins",), 0.7),
        TransitionRule("ground/krailos_grass", "ground/stone", ("border/grass_stone",), 0.4),
    ),
    routes=(
        RouteRule("kite_corridor", "ground/krailos_dirt", "border/krailos_dirt_border", (3, 5), 0.4, ("hunt", "kite", "danger")),
        RouteRule("safe_return", "ground/krailos_grass", "border/krailos_grass_border", (2, 3), 0.2, ("safe", "escape")),
        RouteRule("mountain_access", "ground/stone", "border/stone_border", (2, 3), 0.3, ("mountain", "vertical")),
    ),
    water=WaterRule("ground/water", "ground/shallow_water", "ground/deep_water", "border/krailos_water_border", "ground/krailos_beach"),
    vertical=VerticalRule("ground/hole_up", "ground/hole_down", "ground/hole", "ground/ramp", 0.12),
    decoration=DecorationRule(
        doodad_families=("doodad/krailos_ruins", "doodad/krailos_rocks", "doodad/krailos_bones", "doodad/dry_plants"),
        carpet_families=("carpet/krailos",),
        table_families=("table/stone",),
        density_per_tile=0.06,
        cluster_radius=3,
        avoid_routes=True,
    ),
    spawns=(
        SpawnRule(("krailos_lizard", "krailos_walker", "krailos_hatcher"), 0.025, (250, 400), (2, 4), True),
        SpawnRule(("cobra_bastion_snake", "scarab"), 0.015, (200, 300), (1, 3), False),
    ),
    layout=LayoutProportions(
        city_ratio=0.08,
        hunt_ratio=0.65,
        water_ratio=0.05,
        nature_ratio=0.22,
        routes_ratio=0.15,
        vertical_layers=4,
        min_map_size=(128, 128),
        max_map_size=(384, 384),
    ),
    style_constraints=(
        "Dry cracked earth dominates - grass only in oasis pockets",
        "Hunt corridors must form kite-friendly loops with alternate routes",
        "Ancient ruins integrated into terrain, not placed on top",
        "Vertical connectivity via holes/ramps between plateau levels",
        "Sparse decoration - bones, ruins, dry plants only",
        "No lush vegetation - this is a dry plateau",
    ),
    forbidden_patterns=(
        "lush_grass_dominance",
        "dense_forest",
        "modern_city_grid",
        "teleport_networks",
    ),
    required_landmarks=("temple_entrance", "oasis", "mountain_path", "ruins_center"),
)


# ROSHAMUUL - Volcanic underworld, dark caverns, demonic
ROSHAMUUL_PROFILE = CipsoftStyleProfile(
    name="roshamuul",
    archetype=BiomeArchetype.VOLCANIC_UNDERWORLD,
    display_name="Roshamuul / Demon Fortress",
    description="Deep volcanic underworld. Dark basalt caverns, lava rivers, "
                "demonic architecture, oppressive atmosphere. Multi-level hunt grounds.",
    canonical_coords=(33513, 32363, 6),  # Real Roshamuul from world.otbm
    level_range=(350, 600),
    ground_families=(
        BrushFamilyRule("ground/basalt", "ground/basalt_dark", ("ground/basalt_cracked", "ground/basalt_rough"), 0.55, 10, ("cavern", "volcanic")),
        BrushFamilyRule("ground/lava", "ground/lava", ("ground/lava_cooling", "ground/lava_crust"), 0.2, 8, ("lava", "hazard")),
        BrushFamilyRule("ground/demon_flesh", "ground/demon_flesh", ("ground/demon_flesh_bleeding",), 0.1, 5, ("corruption", "boss_area")),
        BrushFamilyRule("ground/obsidian", "ground/obsidian", ("ground/obsidian_polished",), 0.15, 7, ("structure", "fortress")),
    ),
    wall_families=(
        ArchitectureRule("wall/demon_fortress", "wall/demon_brick", "wall/demon_corner", "wall/demon_pole", "wall/demon_door", "wall/demon_window", "wall/demon_roof", "ground/demon_floor", 4, ("demonic", "fortress", "vertical")),
        ArchitectureRule("wall/basalt", "wall/basalt_brick", "wall/basalt_corner", "wall/basalt_pole", "wall/basalt_door", "", "", "", 3, ("cavern", "natural")),
    ),
    transitions=(
        TransitionRule("ground/basalt", "ground/lava", ("border/basalt_lava", "border/lava_shore"), 0.9),
        TransitionRule("ground/basalt", "ground/demon_flesh", ("border/basalt_flesh", "border/corruption"), 0.6),
        TransitionRule("ground/obsidian", "ground/basalt", ("border/obsidian_basalt",), 0.7),
        TransitionRule("ground/demon_flesh", "ground/lava", ("border/flesh_lava",), 0.5),
    ),
    routes=(
        RouteRule("kite_loop", "ground/basalt", "border/basalt_border", (3, 5), 0.5, ("hunt", "kite", "danger")),
        RouteRule("lava_bridge", "ground/obsidian", "border/obsidian_border", (2, 3), 0.1, ("lava_crossing", "skill")),
        RouteRule("fortress_corridor", "ground/demon_flesh", "border/demon_border", (2, 4), 0.2, ("structure", "boss_access")),
    ),
    water=WaterRule("ground/lava", "ground/lava_shallow", "ground/lava_deep", "border/lava_border"),
    vertical=VerticalRule("ground/hole_up_demon", "ground/hole_down_demon", "ground/demon_hole", "ground/demon_ramp", 0.2),
    decoration=DecorationRule(
        doodad_families=("doodad/demon_pillars", "doodad/demon_statues", "doodad/lava_falls", "doodad/skulls", "doodad/chains"),
        carpet_families=("carpet/demon", "carpet/blood"),
        table_families=("table/demon_altar", "table/sacrificial"),
        density_per_tile=0.08,
        cluster_radius=2,
        avoid_routes=True,
    ),
    spawns=(
        SpawnRule(("demon", "grim_reaper", "hellhound", "plaguesmith"), 0.03, (350, 600), (2, 5), True),
        SpawnRule(("ferumbras", "boss_demon"), 0.005, (500, 800), (1, 1), False),
    ),
    layout=LayoutProportions(
        city_ratio=0.15,
        hunt_ratio=0.55,
        water_ratio=0.20,  # Lava counts as water
        nature_ratio=0.10,
        routes_ratio=0.15,
        vertical_layers=5,
        min_map_size=(160, 160),
        max_map_size=(512, 512),
    ),
    style_constraints=(
        "Basalt dominates - dark, oppressive palette",
        "Lava rivers act as barriers and hazards, not decoration",
        "Demon fortress architecture: tall, vertical, multi-level",
        "Corruption (demon flesh) spreads from fortress outward",
        "Verticality is key - holes, ramps, multi-floor hunt loops",
        "Boss chambers at deepest points, heavily guarded",
    ),
    forbidden_patterns=(
        "bright_colors",
        "lush_vegetation",
        "peaceful_town",
        "open_sky",
    ),
    required_landmarks=("fortress_gate", "lava_river", "boss_chamber", "sacrificial_altar", "demon_throne"),
)


# ISSAVI / IZANARI - Jungle temple city, ancient civilization
ISSAVI_PROFILE = CipsoftStyleProfile(
    name="issavi",
    archetype=BiomeArchetype.JUNGLE_RUINS,
    display_name="Issavi / Izanari Temple City",
    description="Ancient jungle temple city. Overgrown stone architecture, "
                "moss-covered ruins, sacred pools, dense vegetation. "
                "Vertical temples with inner sanctums.",
    canonical_coords=(33921, 31477, 5),  # Real Issavi from world.otbm
    level_range=(200, 350),
    ground_families=(
        BrushFamilyRule("ground/jungle_earth", "ground/jungle_earth", ("ground/jungle_earth_mossy", "ground/jungle_earth_rooted"), 0.45, 8, ("jungle", "nature")),
        BrushFamilyRule("ground/temple_stone", "ground/temple_stone", ("ground/temple_stone_mossy", "ground/temple_stone_cracked"), 0.3, 10, ("temple", "structure")),
        BrushFamilyRule("ground/jungle_grass", "ground/jungle_grass", ("ground/jungle_grass_dense", "ground/jungle_ferns"), 0.15, 5, ("nature", "overgrowth")),
        BrushFamilyRule("ground/sacred_water", "ground/sacred_pool", ("ground/sacred_pool_shallow",), 0.1, 5, ("water", "sacred")),
    ),
    wall_families=(
        ArchitectureRule("wall/temple", "wall/temple_stone", "wall/temple_corner", "wall/temple_pole", "wall/temple_door", "wall/temple_window", "wall/temple_roof", "ground/temple_floor", 5, ("temple", "ancient", "vertical")),
        ArchitectureRule("wall/jungle_ruins", "wall/jungle_brick", "wall/jungle_corner", "wall/jungle_pole", "wall/jungle_door", "", "", "", 2, ("ruins", "overgrown")),
    ),
    transitions=(
        TransitionRule("ground/jungle_earth", "ground/temple_stone", ("border/earth_temple", "border/temple_steps"), 0.8),
        TransitionRule("ground/jungle_earth", "ground/jungle_grass", ("border/earth_grass", "border/moss_transition"), 0.7),
        TransitionRule("ground/temple_stone", "ground/sacred_water", ("border/temple_pool",), 0.6),
        TransitionRule("ground/jungle_grass", "ground/sacred_water", ("border/grass_pool",), 0.4),
    ),
    routes=(
        RouteRule("pilgrim_path", "ground/temple_stone", "border/temple_border", (2, 4), 0.2, ("temple", "procession")),
        RouteRule("jungle_trail", "ground/jungle_earth", "border/jungle_border", (2, 3), 0.5, ("hunt", "exploration")),
        RouteRule("canopy_walk", "ground/temple_stone", "border/temple_railing", (1, 2), 0.1, ("vertical", "canopy")),
    ),
    water=WaterRule("ground/water", "ground/sacred_pool_shallow", "ground/sacred_pool_deep", "border/pool_border", "ground/pool_edge"),
    vertical=VerticalRule("ground/temple_stairs_up", "ground/temple_stairs_down", "ground/temple_hole", "ground/temple_ramp", 0.18),
    decoration=DecorationRule(
        doodad_families=("doodad/temple_statues", "doodad/temple_altars", "doodad/jungle_vines", "doodad/sacred_trees", "doodad/incense"),
        carpet_families=("carpet/temple", "carpet/moss"),
        table_families=("table/stone_altar", "table/offering"),
        density_per_tile=0.1,
        cluster_radius=3,
        avoid_routes=True,
    ),
    spawns=(
        SpawnRule(("temple_guardian", "jungle_beast", "ancient_spirit"), 0.02, (200, 350), (1, 3), False),
        SpawnRule(("boss_temple",), 0.003, (300, 500), (1, 1), False),
    ),
    layout=LayoutProportions(
        city_ratio=0.20,
        hunt_ratio=0.40,
        water_ratio=0.15,
        nature_ratio=0.25,
        routes_ratio=0.10,
        vertical_layers=5,
        min_map_size=(128, 128),
        max_map_size=(384, 384),
    ),
    style_constraints=(
        "Temple stone and jungle earth intermix - ruins reclaimed by nature",
        "Sacred pools are focal points, not random water patches",
        "Vertical temple complexes: multiple floors connected by stairs",
        "Dense overgrowth on ground, structured architecture on walls",
        "Procession paths connect key sacred sites",
        "Moss and vines as primary decoration on structures",
    ),
    forbidden_patterns=(
        "modern_grid",
        "industrial",
        "desert",
        "snow",
    ),
    required_landmarks=("main_temple", "sacred_pool", "inner_sanctum", "guardian_statue", "ancient_library"),
)


# COBRA BASTION - Desert fortress, snake-themed, sandy
COBRA_BASTION_PROFILE = CipsoftStyleProfile(
    name="cobra_bastion",
    archetype=BiomeArchetype.DESERT_CITY,
    display_name="Cobra Bastion",
    description="Desert snake-cult fortress. Sandstone architecture, "
                "underground tunnels, venom-themed traps, "
                "scarab and snake spawns. Hierarchical fortress layout.",
    canonical_coords=(33397, 32651, 7),  # Real Cobra Bastion from world.otbm
    level_range=(200, 400),
    ground_families=(
        BrushFamilyRule("ground/sandstone", "ground/sandstone", ("ground/sandstone_cracked", "ground/sandstone_polished"), 0.5, 10, ("desert", "fortress")),
        BrushFamilyRule("ground/sand", "ground/sand", ("ground/sand_dark", "ground/sand_compacted"), 0.3, 5, ("desert", "floor")),
        BrushFamilyRule("ground/cobra_scale", "ground/cobra_scale", ("ground/cobra_scale_dark",), 0.1, 5, ("cult", "boss_area")),
        BrushFamilyRule("ground/venom", "ground/venom_pool", ("ground/venom_shallow",), 0.1, 3, ("hazard", "trap")),
    ),
    wall_families=(
        ArchitectureRule("wall/bastion", "wall/bastion_sandstone", "wall/bastion_corner", "wall/bastion_pole", "wall/bastion_door", "wall/bastion_window", "wall/bastion_roof", "ground/bastion_floor", 4, ("fortress", "sandstone", "vertical")),
        ArchitectureRule("wall/tunnel", "wall/tunnel_brick", "wall/tunnel_corner", "wall/tunnel_pole", "wall/tunnel_door", "", "", "", 2, ("underground", "tunnel")),
    ),
    transitions=(
        TransitionRule("ground/sandstone", "ground/sand", ("border/sandstone_sand", "border/dune_edge"), 0.8),
        TransitionRule("ground/sandstone", "ground/cobra_scale", ("border/sandstone_scale",), 0.5),
        TransitionRule("ground/sand", "ground/venom", ("border/sand_venom",), 0.4),
        TransitionRule("ground/cobra_scale", "ground/venom", ("border/scale_venom",), 0.6),
    ),
    routes=(
        RouteRule("patrol_path", "ground/sandstone", "border/sandstone_border", (2, 3), 0.2, ("patrol", "guard")),
        RouteRule("tunnel_corridor", "ground/sand", "border/tunnel_border", (2, 4), 0.4, ("underground", "ambush")),
        RouteRule("ritual_procession", "ground/cobra_scale", "border/scale_border", (3, 4), 0.1, ("ritual", "boss_access")),
    ),
    water=WaterRule("ground/water", "ground/oasis_shallow", "ground/oasis_deep", "border/oasis_border", "ground/oasis_edge"),
    vertical=VerticalRule("ground/stairs_up", "ground/stairs_down", "ground/tunnel_hole", "ground/sand_ramp", 0.15),
    decoration=DecorationRule(
        doodad_families=("doodad/cobra_statues", "doodad/scarab_pillars", "doodad/sandstone_banners", "doodad/venom_fountains"),
        carpet_families=("carpet/sandstone", "carpet/venom"),
        table_families=("table/ritual", "table/offering_snake"),
        density_per_tile=0.07,
        cluster_radius=2,
        avoid_routes=True,
    ),
    spawns=(
        SpawnRule(("cobra", "cobra_venom", "scarab", "scarab_golden"), 0.025, (200, 350), (2, 4), True),
        SpawnRule(("boss_cobra_sultan",), 0.003, (350, 500), (1, 1), False),
    ),
    layout=LayoutProportions(
        city_ratio=0.30,
        hunt_ratio=0.45,
        water_ratio=0.05,
        nature_ratio=0.20,
        routes_ratio=0.15,
        vertical_layers=4,
        min_map_size=(128, 128),
        max_map_size=(384, 384),
    ),
    style_constraints=(
        "Sandstone fortress above, tunnels below - clear vertical hierarchy",
        "Cobra/venom themes only in cult/boss areas, not everywhere",
        "Oasis as central landmark, not scattered water",
        "Patrol routes form readable guard patterns",
        "Traps (venom pools) telegraphed by visual cues",
    ),
    forbidden_patterns=(
        "lush_green",
        "snow",
        "modern",
        "teleporter_maze",
    ),
    required_landmarks=("main_gate", "oasis", "throne_room", "venom_chamber", "scarab_hall"),
)


# WAR ZONE - PvP area, tactical layout, symmetrical
WAR_ZONE_PROFILE = CipsoftStyleProfile(
    name="war_zone",
    archetype=BiomeArchetype.WAR_ZONE,
    display_name="War Zone / Battlefield",
    description="Tactical PvP battlefield. Symmetrical layout, "
                "multiple capture points, cover positions, "
                "clear sightlines, balanced routes. Competitive design.",
    canonical_coords=(32800, 32200, 7),
    level_range=(100, 600),
    ground_families=(
        BrushFamilyRule("ground/battlefield", "ground/battlefield_stone", ("ground/battlefield_grass", "ground/battlefield_dirt"), 0.5, 8, ("pvp", "open")),
        BrushFamilyRule("ground/cover", "ground/cover_ruins", ("ground/cover_debris", "ground/cover_walls"), 0.25, 10, ("cover", "tactical")),
        BrushFamilyRule("ground/capture", "ground/capture_point", ("ground/capture_alt",), 0.1, 5, ("objective", "flag")),
        BrushFamilyRule("ground/spawn", "ground/spawn_platform", ("ground/spawn_alt",), 0.15, 5, ("spawn", "safe")),
    ),
    wall_families=(
        ArchitectureRule("wall/bunker", "wall/bunker_concrete", "wall/bunker_corner", "wall/bunker_pole", "wall/bunker_door", "wall/bunker_window", "", "", 2, ("cover", "defense")),
        ArchitectureRule("wall/ruins_low", "wall/ruins_low", "wall/ruins_low_corner", "wall/ruins_low_pole", "", "", "", "", 1, ("cover", "low")),
    ),
    transitions=(
        TransitionRule("ground/battlefield", "ground/cover", ("border/battlefield_cover",), 0.7),
        TransitionRule("ground/battlefield", "ground/capture", ("border/capture_zone",), 0.5),
        TransitionRule("ground/spawn", "ground/battlefield", ("border/spawn_exit",), 0.8),
    ),
    routes=(
        RouteRule("main_lane", "ground/battlefield_stone", "border/lane_border", (4, 6), 0.1, ("lane", "push")),
        RouteRule("flank_route", "ground/battlefield_dirt", "border/flank_border", (2, 3), 0.3, ("flank", "stealth")),
        RouteRule("sniper_perch_access", "ground/cover_ruins", "border/perch_border", (1, 2), 0.1, ("vertical", "sniper")),
    ),
    water=WaterRule("ground/water", "ground/shallow_water", "ground/deep_water", "border/water_border"),
    vertical=VerticalRule("ground/stairs_up", "ground/stairs_down", "ground/jump_pad", "ground/ramp", 0.1),
    decoration=DecorationRule(
        doodad_families=("doodad/barricades", "doodad/flags", "doodad/scoreboards", "doodad/ammo_crates"),
        carpet_families=(),
        table_families=(),
        density_per_tile=0.03,
        cluster_radius=1,
        avoid_routes=True,
    ),
    spawns=(
        SpawnRule(("war_guard", "war_scout", "war_medic"), 0.02, (100, 600), (2, 3), True),
    ),
    layout=LayoutProportions(
        city_ratio=0.10,
        hunt_ratio=0.0,
        water_ratio=0.05,
        nature_ratio=0.15,
        routes_ratio=0.40,
        vertical_layers=3,
        min_map_size=(128, 128),
        max_map_size=(256, 256),
    ),
    style_constraints=(
        "Perfect symmetry - both sides identical",
        "Clear sightlines - no visual clutter in lanes",
        "Capture points equidistant from spawns",
        "Cover positions create tactical depth",
        "No random decoration - every object has tactical purpose",
        "Vertical perches accessible but exposed",
    ),
    forbidden_patterns=(
        "asymmetry",
        "maze_layout",
        "dense_vegetation",
        "boss_rooms",
        "quest_areas",
    ),
    required_landmarks=("spawn_red", "spawn_blue", "capture_center", "capture_side_a", "capture_side_b"),
)


# =============================================================================
# PROFILE REGISTRY
# =============================================================================

CIPSTYLE_PROFILES: dict[str, CipsoftStyleProfile] = {
    "krailos": KRAILOS_PROFILE,
    "roshamuul": ROSHAMUUL_PROFILE,
    "issavi": ISSAVI_PROFILE,
    "cobra_bastion": COBRA_BASTION_PROFILE,
    "war_zone": WAR_ZONE_PROFILE,
}


def get_profile(name: str) -> CipsoftStyleProfile | None:
    """Get a profile by name (case-insensitive)."""
    return CIPSTYLE_PROFILES.get(name.lower())


def list_profiles() -> list[dict[str, Any]]:
    """List all available profiles with metadata."""
    return [
        {
            "name": p.name,
            "display_name": p.display_name,
            "archetype": p.archetype.value,
            "level_range": p.level_range,
            "description": p.description,
        }
        for p in CIPSTYLE_PROFILES.values()
    ]


def get_profiles_by_archetype(archetype: BiomeArchetype) -> list[CipsoftStyleProfile]:
    """Get all profiles matching an archetype."""
    return [p for p in CIPSTYLE_PROFILES.values() if p.archetype == archetype]


def get_profile_for_level(level: int) -> list[CipsoftStyleProfile]:
    """Get profiles suitable for a player level."""
    return [p for p in CIPSTYLE_PROFILES.values() if p.level_range[0] <= level <= p.level_range[1]]


# =============================================================================
# AI PROMPT GENERATION HELPERS
# =============================================================================

def build_style_prompt(profile: CipsoftStyleProfile, objective: str = "") -> str:
    """Build a detailed prompt for the AI model incorporating the style profile."""
    ctx = profile.to_ai_context()

    lines = [
        f"=== CIPSTYLE PROFILE: {ctx['display_name'].upper()} ===",
        f"Archetype: {ctx['archetype']}",
        f"Level Range: {profile.level_range[0]}-{profile.level_range[1]}",
        f"",
        f"DESIGN INTENT:",
        f"  {profile.description}",
        f"",
        f"GROUND BRUSH FAMILIES (use ONLY these):",
    ]

    for gf in ctx["ground_families"]:
        lines.append(f"  - {gf['family']}: primary={gf['primary']}, secondary={gf['secondary']}, density={gf['density']:.0%}, tags={gf['tags']}")

    lines.append(f"")
    lines.append(f"ARCHITECTURE STYLES:")
    for ar in ctx["architecture"]:
        lines.append(f"  - {ar['wall_family']}: wall={ar['wall']}, corner={ar['corner']}, pole={ar['pole']}, door={ar['door']}, max_height={ar['max_height']}, tags={ar['tags']}")

    lines.append(f"")
    lines.append(f"TRANSITION RULES (MANDATORY - autoborder must follow):")
    for tr in ctx["transitions"]:
        lines.append(f"  - {tr['from']} -> {tr['to']}: borders={tr['borders']}, prob={tr['probability']:.0%}")

    lines.append(f"")
    lines.append(f"ROUTE/ROAD PATTERNS:")
    for rr in ctx["routes"]:
        lines.append(f"  - {rr['name']}: ground={rr['ground']}, border={rr['border']}, width={rr['width_range']}, curvature={rr['curvature']:.1f}, tags={rr['tags']}")

    if ctx["water"]:
        w = ctx["water"]
        lines.append(f"")
        lines.append(f"WATER SYSTEM:")
        lines.append(f"  deep={w['deep']}, shallow={w['shallow']}, coast={w['coast']}, beach={w['beach']}, dock={w['dock']}")

    if ctx["vertical"]:
        v = ctx["vertical"]
        lines.append(f"")
        lines.append(f"VERTICAL CONNECTIVITY:")
        lines.append(f"  up={v['up']}, down={v['down']}, hole={v['hole']}, ramp={v['ramp']}, frequency={v['frequency']:.0%}")

    if ctx["decoration"]:
        d = ctx["decoration"]
        lines.append(f"")
        lines.append(f"DECORATION:")
        lines.append(f"  doodads={d['doodads']}, carpets={d['carpets']}, tables={d['tables']}")
        lines.append(f"  density={d['density']:.0%}, cluster_radius={d['cluster_radius']}")

    if ctx["spawns"]:
        lines.append(f"")
        lines.append(f"SPAWN PATTERNS:")
        for s in ctx["spawns"]:
            lines.append(f"  - {s['families']}: density={s['density']:.0%}, levels={s['level_range']}, group={s['group_size']}, patrol={s['patrol']}")

    l = ctx["layout"]
    lines.append(f"")
    lines.append(f"LAYOUT PROPORTIONS:")
    lines.append(f"  city={l['city_ratio']:.0%}, hunt={l['hunt_ratio']:.0%}, water={l['water_ratio']:.0%}, nature={l['nature_ratio']:.0%}")
    lines.append(f"  vertical_layers={l['vertical_layers']}, size={l['min_size']}-{l['max_size']}")

    lines.append(f"")
    lines.append(f"STYLE CONSTRAINTS (MUST FOLLOW):")
    for c in ctx["constraints"]:
        lines.append(f"  - {c}")

    lines.append(f"")
    lines.append(f"FORBIDDEN PATTERNS:")
    for f in ctx["forbidden"]:
        lines.append(f"  - {f}")

    lines.append(f"")
    lines.append(f"REQUIRED LANDMARKS:")
    for lm in ctx["landmarks"]:
        lines.append(f"  - {lm}")

    if objective:
        lines.append(f"")
        lines.append(f"USER OBJECTIVE: {objective}")
        lines.append(f"")
        lines.append(f"GENERATE a map following the {profile.display_name} design language.")
        lines.append(f"Use ONLY the brush families, transitions, and patterns defined above.")
        lines.append(f"The certified RME Brush Engine will materialize your semantic plan.")
        lines.append(f"Return valid semantic_ai_guidance JSON only.")

    return "\n".join(lines)


def build_multi_style_prompt(profiles: list[CipsoftStyleProfile], objective: str = "") -> str:
    """Build a prompt that blends multiple style profiles."""
    lines = [
        "=== MULTI-STYLE CIPSTYLE PROMPT ===",
        f"Blend the following design languages into a cohesive original map:",
        "",
    ]
    for p in profiles:
        lines.append(f"--- {p.display_name} ({p.archetype.value}) ---")
        lines.append(build_style_prompt(p))
        lines.append("")

    if objective:
        lines.append(f"USER OBJECTIVE: {objective}")
        lines.append("")
        lines.append("Create a seamless transition between styles. Use transition rules")
        lines.append("defined in each profile. The result must be playable and cohesive.")

    return "\n".join(lines)


__all__ = [
    "BiomeArchetype",
    "BrushFamilyRule",
    "TransitionRule",
    "ArchitectureRule",
    "RouteRule",
    "WaterRule",
    "VerticalRule",
    "DecorationRule",
    "SpawnRule",
    "LayoutProportions",
    "CipsoftStyleProfile",
    "CIPSTYLE_PROFILES",
    "get_profile",
    "list_profiles",
    "get_profiles_by_archetype",
    "get_profile_for_level",
    "build_style_prompt",
    "build_multi_style_prompt",
]