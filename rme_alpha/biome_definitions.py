# rme_alpha/biome_definitions.py
# Biome definitions jerárquica para RME-DSL-1.0
#
# Define biomas con herencia padre->hijo. Un bioma hijo hereda campos
# no especificados de su padre (ground_primary, doodad_families, etc.).
# Esto permite definir biomas base (swamp, forest, desert) y variantes
# (swamp_dark, swamp_venorean, forest_pine) sin duplicar datos.

from __future__ import annotations

import json
import os
import sys
from typing import Optional, Dict, Any, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Biomas base conocidos del almacén de conocimiento (RME_PLANNER_KNOWLEDGE.sqlite3)
# Estas definiciones se derivan de reference_maps.profile_json.biome_family_mixes
# y reference_floor_profiles.

DEFAULT_BIOMES: Dict[str, Dict[str, Any]] = {
    'swamp': {
        'biome_id': 'swamp',
        'name': 'Swamp',
        'parent_biome': None,
        'ground_primary': 'venore_swamp',
        'ground_secondary': ['dark_swamp', 'grass', 'sea'],
        'doodad_families': ['swamp plants', 'dead_trees', 'swamp bubbles'],
        'wall_types': ['bamboo_wall', 'wooden_wall'],
        'elevation_range': [0, 2],
        'water_level': 0.3,
        'lighting_profile': 'dark_moist',
        'archetype': 'pantano',
    },
    'swamp_dark': {
        'biome_id': 'swamp_dark',
        'name': 'Swamp Dark',
        'parent_biome': 'swamp',
        'ground_primary': 'dark_swamp',
        'ground_secondary': ['venore_swamp', 'mud'],
        'doodad_families': ['dead_trees', 'swamp plants', 'mossy_pillar'],
        'wall_types': ['bamboo_wall'],
        'elevation_range': [0, 1],
        'water_level': 0.5,
        'lighting_profile': 'very_dark',
        'archetype': 'pantano_oscuro',
    },
    'venore_swamp': {
        'biome_id': 'venore_swamp',
        'name': 'Venore Swamp',
        'parent_biome': 'swamp',
        'ground_primary': 'venore_swamp',
        'ground_secondary': ['grass', 'dirt'],
        'doodad_families': ['swamp plants', 'venorean spice'],
        'wall_types': ['bamboo_wall', 'wooden_wall'],
        'elevation_range': [0, 2],
        'water_level': 0.4,
        'lighting_profile': 'dark_moist',
        'archetype': 'pantano_venoreano',
    },
    'grass': {
        'biome_id': 'grass',
        'name': 'Grass',
        'parent_biome': None,
        'ground_primary': 'grass',
        'ground_secondary': ['dirt', 'flowers'],
        'doodad_families': ['grass tufts', 'flowers', 'small_trees'],
        'wall_types': ['wooden_wall', 'stone_wall'],
        'elevation_range': [0, 3],
        'water_level': 0.0,
        'lighting_profile': 'bright',
        'archetype': 'prado',
    },
    'forest': {
        'biome_id': 'forest',
        'name': 'Forest',
        'parent_biome': None,
        'ground_primary': 'grass',
        'ground_secondary': ['dirt', 'leaves'],
        'doodad_families': ['trees', 'bushes', 'flowers'],
        'wall_types': ['wooden_wall', 'stone_wall'],
        'elevation_range': [0, 4],
        'water_level': 0.1,
        'lighting_profile': 'dappled',
        'archetype': 'bosque',
    },
    'forest_pine': {
        'biome_id': 'forest_pine',
        'name': 'Forest Pine',
        'parent_biome': 'forest',
        'ground_primary': 'pine_needles',
        'ground_secondary': ['dirt', 'grass'],
        'doodad_families': ['pine_trees', 'bushes'],
        'wall_types': ['wooden_wall'],
        'elevation_range': [0, 5],
        'water_level': 0.0,
        'lighting_profile': 'shaded',
        'archetype': 'bosque_pino',
    },
    'desert': {
        'biome_id': 'desert',
        'name': 'Desert',
        'parent_biome': None,
        'ground_primary': 'sand',
        'ground_secondary': ['rock', 'dirt'],
        'doodad_families': ['cactus', 'dry_bush', 'skull'],
        'wall_types': ['stone_wall', 'sandstone_wall'],
        'elevation_range': [0, 3],
        'water_level': 0.0,
        'lighting_profile': 'bright_harsh',
        'archetype': 'desierto',
    },
    'city': {
        'biome_id': 'city',
        'name': 'City',
        'parent_biome': None,
        'ground_primary': 'cobblestone',
        'ground_secondary': ['dirt', 'grass'],
        'doodad_families': ['flowers', 'benches', 'lamps'],
        'wall_types': ['stone_wall', 'brick_wall'],
        'elevation_range': [0, 2],
        'water_level': 0.0,
        'lighting_profile': 'urban',
        'archetype': 'ciudad',
    },
    'dungeon': {
        'biome_id': 'dungeon',
        'name': 'Dungeon',
        'parent_biome': None,
        'ground_primary': 'stone_floor',
        'ground_secondary': ['dirt', 'water_puddle'],
        'doodad_families': ['bones', 'chains', 'torches'],
        'wall_types': ['stone_wall', 'dungeon_wall'],
        'elevation_range': [-2, 0],
        'water_level': 0.1,
        'lighting_profile': 'dim',
        'archetype': 'mazmorra',
    },
    'temple': {
        'biome_id': 'temple',
        'name': 'Temple',
        'parent_biome': None,
        'ground_primary': 'marble',
        'ground_secondary': ['stone_floor', 'carpet'],
        'doodad_families': ['altar', 'candles', 'statues'],
        'wall_types': ['marble_wall', 'stone_wall'],
        'elevation_range': [0, 2],
        'water_level': 0.0,
        'lighting_profile': 'sacred',
        'archetype': 'templo',
    },
}


class BiomeDefinition:
    """Una definición de bioma con resolución de herencia."""

    def __init__(self, data: Dict[str, Any], all_biomes: Dict[str, 'BiomeDefinition']):
        self._data = data
        self._all = all_biomes
        self._resolved: Optional[Dict[str, Any]] = None

    def _resolve(self) -> Dict[str, Any]:
        """Resuelve herencia: campos no especificados se toman del padre."""
        if self._resolved is not None:
            return self._resolved

        resolved: Dict[str, Any] = {}
        # Copiar campos propios primero
        for key, value in self._data.items():
            if value is not None:
                resolved[key] = value

        # Heredar del padre los campos faltantes
        parent_id = self._data.get('parent_biome')
        if parent_id and parent_id in self._all:
            parent = self._all[parent_id]
            parent_resolved = parent._resolve()
            for key, value in parent_resolved.items():
                if key not in resolved or resolved[key] is None:
                    resolved[key] = value

        self._resolved = resolved
        return resolved

    def get(self, key: str, default: Any = None) -> Any:
        return self._resolve().get(key, default)

    @property
    def name(self) -> str:
        return self._resolve().get('name', 'unknown')

    @property
    def ground_primary(self) -> str:
        return self._resolve().get('ground_primary', 'void')

    @property
    def ground_secondary(self) -> List[str]:
        return self._resolve().get('ground_secondary', [])

    @property
    def doodad_families(self) -> List[str]:
        return self._resolve().get('doodad_families', [])

    @property
    def wall_types(self) -> List[str]:
        return self._resolve().get('wall_types', [])

    @property
    def elevation_range(self) -> List[int]:
        return self._resolve().get('elevation_range', [0, 0])

    @property
    def water_level(self) -> float:
        return self._resolve().get('water_level', 0.0)

    @property
    def lighting_profile(self) -> str:
        return self._resolve().get('lighting_profile', 'bright')

    @property
    def archetype(self) -> Optional[str]:
        return self._resolve().get('archetype')

    @property
    def parent_biome(self) -> Optional[str]:
        return self._data.get('parent_biome')

    def to_dict(self) -> Dict[str, Any]:
        return self._resolve()


class BiomeDefinitions:
    """Catálogo de biomas con herencia jerárquica."""

    def __init__(self, custom_biomes: Optional[Dict[str, Dict[str, Any]]] = None):
        self._biomes: Dict[str, BiomeDefinition] = {}
        # Cargar biomas por defecto
        for biome_id, data in DEFAULT_BIOMES.items():
            self._biomes[biome_id] = BiomeDefinition(data, self._biomes)
        # Sobrescribir con personalizados si se proveen
        if custom_biomes:
            for biome_id, data in custom_biomes.items():
                self._biomes[biome_id] = BiomeDefinition(data, self._biomes)
        # Re-resolver todos después de añadir personalizados
        for bd in self._biomes.values():
            bd._resolved = None
        for bd in self._biomes.values():
            bd._resolve()

    def get(self, biome_id: str) -> Optional[BiomeDefinition]:
        return self._biomes.get(biome_id)

    def has(self, biome_id: str) -> bool:
        return biome_id in self._biomes

    def list_ids(self) -> List[str]:
        return sorted(self._biomes.keys())

    def add(self, biome_id: str, data: Dict[str, Any]) -> None:
        self._biomes[biome_id] = BiomeDefinition(data, self._biomes)
        # Re-resolver todos
        for bd in self._biomes.values():
            bd._resolved = None
        for bd in self._biomes.values():
            bd._resolve()


def normalize_biome(biome_input: Any,
                    catalog: Optional[BiomeDefinitions] = None) -> Dict[str, Any]:
    """Normaliza meta.biome a un diccionario completo.

    Acepta:
    - string plano: 'swamp_dark' -> busca en catálogo
    - dict: {'name': 'Swamp Dark', 'parent': 'swamp', ...} -> usa directamente
    - None -> devuelve bioma por defecto 'grass'

    Devuelve dict con: biome_id, name, parent_biome, ground_primary,
    ground_secondary, doodad_families, wall_types, elevation_range,
    water_level, lighting_profile, archetype
    """
    cat = catalog or BiomeDefinitions()

    if biome_input is None:
        biome_input = 'grass'

    if isinstance(biome_input, str):
        bd = cat.get(biome_input)
        if bd is None:
            # Bioma no conocido: crear definición mínima
            return {
                'biome_id': biome_input,
                'name': biome_input,
                'parent_biome': None,
                'ground_primary': 'void',
                'ground_secondary': [],
                'doodad_families': [],
                'wall_types': [],
                'elevation_range': [0, 0],
                'water_level': 0.0,
                'lighting_profile': 'bright',
                'archetype': None,
            }
        return bd.to_dict()

    if isinstance(biome_input, dict):
        # Combinar con catálogo si se especifica parent
        result = {
            'biome_id': biome_input.get('biome_id') or biome_input.get('name') or 'custom',
            'name': biome_input.get('name', 'custom'),
            'parent_biome': biome_input.get('parent_biome'),
            'ground_primary': biome_input.get('ground_primary', 'void'),
            'ground_secondary': biome_input.get('ground_secondary', []),
            'doodad_families': biome_input.get('doodad_families', []),
            'wall_types': biome_input.get('wall_types', []),
            'elevation_range': biome_input.get('elevation_range', [0, 0]),
            'water_level': biome_input.get('water_level', 0.0),
            'lighting_profile': biome_input.get('lighting_profile', 'bright'),
            'archetype': biome_input.get('archetype'),
        }
        return result

    raise ValueError(f'Formato de bioma no soportado: {type(biome_input)}')


if __name__ == '__main__':
    cat = BiomeDefinitions()

    # Test herencia: swamp_dark hereda de swamp
    swamp_dark = cat.get('swamp_dark')
    print(f"swamp_dark ground_primary: {swamp_dark.ground_primary}")
    print(f"swamp_dark ground_secondary: {swamp_dark.ground_secondary}")
    print(f"swamp_dark doodad_families: {swamp_dark.doodad_families}")
    print(f"swamp_dark lighting_profile: {swamp_dark.lighting_profile}")
    print(f"swamp_dark parent: {swamp_dark.parent_biome}")

    # Test normalización
    norm = normalize_biome('swamp_dark', cat)
    print("\nNormalizado: " + norm['name'] + " -> ground=" + norm['ground_primary'])

    norm2 = normalize_biome({'name': 'Custom Swamp', 'parent_biome': 'swamp', 'ground_primary': 'mud'}, cat)
    print(f"Custom: {norm2['name']} -> ground={norm2['ground_primary']}, parent={norm2['parent_biome']}")

    print(f"\nBiomas disponibles: {cat.list_ids()}")
