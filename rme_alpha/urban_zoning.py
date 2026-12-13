# rme_alpha/urban_zoning.py
# Plantillas de zonificación urbana para RME-DSL-1.0
#
# Define zonas de ciudad con características específicas:
# ground_brush, wall_brush, doodad_families, structure_types,
# building_density, street_pattern. Usado para generar ciudades
# al estilo CipSoft con zonas funcionales (templo, mercado, muelles, etc.).

from __future__ import annotations

from typing import Optional, Dict, Any, List


# ---------------------------------------------------------------------------
# Definiciones de zonas urbanas
# ---------------------------------------------------------------------------

URBAN_ZONES: Dict[str, Dict[str, Any]] = {
    'residential': {
        'zone_id': 'residential',
        'name': 'Residential',
        'ground_brush': 'cobblestone',
        'wall_brush': 'wooden_wall',
        'doodad_families': ['flowers', 'benches', 'lamps', 'small_trees'],
        'structure_types': ['house'],
        'building_density': 0.6,
        'street_pattern': 'grid',
        'house_style': 'tibian_house',
        'max_height': 1,
    },
    'commercial': {
        'zone_id': 'commercial',
        'name': 'Commercial',
        'ground_brush': 'cobblestone',
        'wall_brush': 'stone_wall',
        'doodad_families': ['market_stalls', 'signs', 'lamps'],
        'structure_types': ['shop', 'house'],
        'building_density': 0.8,
        'street_pattern': 'grid',
        'house_style': 'tibian_shop',
        'max_height': 2,
    },
    'temple_zone': {
        'zone_id': 'temple_zone',
        'name': 'Temple Zone',
        'ground_brush': 'marble',
        'wall_brush': 'marble_wall',
        'doodad_families': ['altar', 'candles', 'statues'],
        'structure_types': ['temple'],
        'building_density': 0.4,
        'street_pattern': 'radial',
        'house_style': 'temple',
        'max_height': 2,
    },
    'docks': {
        'zone_id': 'docks',
        'name': 'Docks',
        'ground_brush': 'wooden_planks',
        'wall_brush': 'stone_wall',
        'doodad_families': ['crates', 'barrels', 'lamps', 'ropes'],
        'structure_types': ['warehouse', 'dock'],
        'building_density': 0.5,
        'street_pattern': 'linear',
        'house_style': 'warehouse',
        'max_height': 1,
    },
    'slums': {
        'zone_id': 'slums',
        'name': 'Slums',
        'ground_brush': 'dirt',
        'wall_brush': 'wooden_wall',
        'doodad_families': ['crates', 'barrels', 'trash'],
        'structure_types': ['shack'],
        'building_density': 0.9,
        'street_pattern': 'organic',
        'house_style': 'shack',
        'max_height': 1,
    },
    'castle_keep': {
        'zone_id': 'castle_keep',
        'name': 'Castle Keep',
        'ground_brush': 'stone_floor',
        'wall_brush': 'stone_wall',
        'doodad_families': ['torches', 'banners', 'thrones'],
        'structure_types': ['castle', 'tower'],
        'building_density': 0.7,
        'street_pattern': 'radial',
        'house_style': 'castle',
        'max_height': 3,
    },
    'market': {
        'zone_id': 'market',
        'name': 'Market',
        'ground_brush': 'cobblestone',
        'wall_brush': 'stone_wall',
        'doodad_families': ['market_stalls', 'signs', 'fountains'],
        'structure_types': ['shop', 'stall'],
        'building_density': 0.7,
        'street_pattern': 'grid',
        'house_style': 'market_stall',
        'max_height': 1,
    },
    'residential_rich': {
        'zone_id': 'residential_rich',
        'name': 'Residential Rich',
        'ground_brush': 'marble',
        'wall_brush': 'marble_wall',
        'doodad_families': ['flowers', 'statues', 'fountains'],
        'structure_types': ['mansion'],
        'building_density': 0.4,
        'street_pattern': 'curved',
        'house_style': 'mansion',
        'max_height': 2,
    },
    'residential_poor': {
        'zone_id': 'residential_poor',
        'name': 'Residential Poor',
        'ground_brush': 'dirt',
        'wall_brush': 'wooden_wall',
        'doodad_families': ['trash', 'crates'],
        'structure_types': ['shack', 'house'],
        'building_density': 0.8,
        'street_pattern': 'organic',
        'house_style': 'poor_house',
        'max_height': 1,
    },
}


# ---------------------------------------------------------------------------
# Ciudad completa con zonas
# ---------------------------------------------------------------------------

class CityZone:
    """Una zona dentro de una ciudad con posición y dimensiones."""

    def __init__(self, zone_id: str, x: int, y: int, width: int, height: int,
                 zone_def: Optional[Dict[str, Any]] = None):
        self.zone_id = zone_id
        self.x = x
        self.y = y
        self.width = width
        self.height = height
        self.zone_def = zone_def or URBAN_ZONES.get(zone_id, {})

    def get_ground_brush(self) -> str:
        return self.zone_def.get('ground_brush', 'cobblestone')

    def get_wall_brush(self) -> str:
        return self.zone_def.get('wall_brush', 'stone_wall')

    def get_doodad_families(self) -> List[str]:
        return self.zone_def.get('doodad_families', [])

    def get_structure_types(self) -> List[str]:
        return self.zone_def.get('structure_types', ['house'])

    def get_building_density(self) -> float:
        return self.zone_def.get('building_density', 0.5)

    def get_street_pattern(self) -> str:
        return self.zone_def.get('street_pattern', 'grid')

    def to_dict(self) -> Dict[str, Any]:
        return {
            'zone_id': self.zone_id,
            'x': self.x,
            'y': self.y,
            'width': self.width,
            'height': self.height,
            'ground_brush': self.get_ground_brush(),
            'wall_brush': self.get_wall_brush(),
            'doodad_families': self.get_doodad_families(),
            'structure_types': self.get_structure_types(),
            'building_density': self.get_building_density(),
            'street_pattern': self.get_street_pattern(),
        }


class CityLayout:
    """Una ciudad completa compuesta por múltiples zonas."""

    def __init__(self, city_name: str, width: int, height: int):
        self.city_name = city_name
        self.width = width
        self.height = height
        self.zones: List[CityZone] = []
        self.streets: List[Dict[str, Any]] = []
        self.landmarks: List[Dict[str, Any]] = []

    def add_zone(self, zone: CityZone) -> None:
        self.zones.append(zone)

    def add_street(self, start_x: int, start_y: int, end_x: int, end_y: int,
                   street_type: str = 'main') -> None:
        self.streets.append({
            'start_x': start_x,
            'start_y': start_y,
            'end_x': end_x,
            'end_y': end_y,
            'street_type': street_type,
        })

    def add_landmark(self, name: str, x: int, y: int, landmark_type: str) -> None:
        self.landmarks.append({
            'name': name,
            'x': x,
            'y': y,
            'landmark_type': landmark_type,
        })

    def to_dsl_layers(self) -> Dict[str, Any]:
        """Convierte el layout de ciudad en layers de DSL RME-DSL-1.0."""
        layers: Dict[str, Any] = {
            'ground': {
                'primary_brush': 'cobblestone',
                'secondary_brushes': [],
            },
            'borders_and_paths': [],
            'structures': [],
            'nature_and_doodads': [],
        }

        # Ground por zona (simplificado: usar el brush de la primera zona)
        if self.zones:
            layers['ground']['primary_brush'] = self.zones[0].get_ground_brush()

        # Calles como borders_and_paths
        for street in self.streets:
            layers['borders_and_paths'].append({
                'brush': 'dirt_trail',
                'pattern': 'straight',
                'start_x': street['start_x'],
                'start_y': street['start_y'],
                'end_x': street['end_x'],
                'end_y': street['end_y'],
            })

        # Estructuras por zona
        for zone in self.zones:
            for stype in zone.get_structure_types():
                layers['structures'].append({
                    'type': stype,
                    'x': zone.x,
                    'y': zone.y,
                    'width': zone.width,
                    'height': zone.height,
                    'wall_brush': zone.get_wall_brush(),
                    'floor_brush': zone.get_ground_brush(),
                })

        # Doodads por zona
        for zone in self.zones:
            for family in zone.get_doodad_families():
                layers['nature_and_doodads'].append({
                    'brush': family,
                    'density': zone.get_building_density(),
                    'x': zone.x,
                    'y': zone.y,
                    'width': zone.width,
                    'height': zone.height,
                })

        return layers

    def to_dict(self) -> Dict[str, Any]:
        return {
            'city_name': self.city_name,
            'width': self.width,
            'height': self.height,
            'zones': [z.to_dict() for z in self.zones],
            'streets': self.streets,
            'landmarks': self.landmarks,
        }


# ---------------------------------------------------------------------------
# Generadores de ciudades predefinidas
# ---------------------------------------------------------------------------

def generate_tibian_city(city_name: str = 'Default City',
                         width: int = 64,
                         height: int = 64) -> CityLayout:
    """Genera una ciudad típica de Tibia con zonas funcionales."""
    layout = CityLayout(city_name, width, height)

    # Zona central: templo
    temple = CityZone('temple_zone', width // 2 - 8, height // 2 - 8, 16, 16)
    layout.add_zone(temple)
    layout.add_landmark('Temple', width // 2, height // 2, 'temple')

    # Zona residencial alrededor del templo
    res1 = CityZone('residential', width // 4, height // 4, width // 4, height // 4)
    layout.add_zone(res1)
    res2 = CityZone('residential', width * 3 // 4 - width // 4, height * 3 // 4 - height // 4,
                    width // 4, height // 4)
    layout.add_zone(res2)

    # Zona comercial
    commercial = CityZone('commercial', width // 4, height * 3 // 4 - height // 4,
                          width // 4, height // 4)
    layout.add_zone(commercial)
    layout.add_landmark('Market', width // 2, height * 3 // 4, 'market')

    # Zona de muelles (si hay agua al sur)
    docks = CityZone('docks', width // 4, height - 10, width // 2, 10)
    layout.add_zone(docks)
    layout.add_landmark('Docks', width // 2, height - 5, 'docks')

    # Calles principales conectando puntos clave
    layout.add_street(width // 2, 0, width // 2, height // 2 - 8, 'main')  # al templo
    layout.add_street(width // 2, height // 2 + 8, width // 2, height - 10, 'main')  # a muelles
    layout.add_street(0, height // 2, width // 2 - 8, height // 2, 'main')  # al templo desde oeste
    layout.add_street(width // 2 + 8, height // 2, width, height // 2, 'main')  # al templo desde este

    return layout


def generate_venore_style_city(city_name: str = 'Venore',
                               width: int = 80,
                               height: int = 60) -> CityLayout:
    """Genera una ciudad al estilo Venore (pantanosa, con muelles)."""
    layout = CityLayout(city_name, width, height)

    # Templo central
    temple = CityZone('temple_zone', width // 2 - 10, height // 2 - 10, 20, 20)
    layout.add_zone(temple)
    layout.add_landmark('Temple', width // 2, height // 2, 'temple')

    # Zona residencial pobre (barrios bajos)
    slums = CityZone('slums', width // 8, height // 8, width // 4, height // 4)
    layout.add_zone(slums)

    # Zona residencial rica
    rich = CityZone('residential_rich', width * 3 // 4 - width // 4, height * 3 // 4 - height // 4,
                    width // 4, height // 4)
    layout.add_zone(rich)

    # Zona comercial
    commercial = CityZone('commercial', width // 2 - width // 6, height // 8,
                          width // 3, height // 4)
    layout.add_zone(commercial)
    layout.add_landmark('Market', width // 2, height // 4, 'market')

    # Muelles (Venore es ciudad portuaria)
    docks = CityZone('docks', 0, height - 12, width, 12)
    layout.add_zone(docks)
    layout.add_landmark('Docks', width // 2, height - 6, 'docks')

    # Castillo/fortaleza
    castle = CityZone('castle_keep', width - 15, height - 15, 15, 15)
    layout.add_zone(castle)
    layout.add_landmark('Castle', width - 7, height - 7, 'castle')

    # Calles
    layout.add_street(width // 2, 0, width // 2, height // 2 - 10, 'main')
    layout.add_street(width // 2, height // 2 + 10, width // 2, height - 12, 'main')
    layout.add_street(0, height // 2, width // 2 - 10, height // 2, 'main')
    layout.add_street(width // 2 + 10, height // 2, width, height // 2, 'main')

    return layout


def city_layout_to_dsl_meta(city_name: str,
                            biome: str = 'city',
                            layout: Optional[CityLayout] = None) -> Dict[str, Any]:
    """Genera el objeto meta completo de DSL para una ciudad."""
    if layout is None:
        layout = generate_tibian_city(city_name)

    return {
        'biome': biome,
        'style_profile': 'classic_tibia',
        'chunk_size': [layout.width, layout.height],
        'town': city_name,
        'archetype': 'ciudad',
        'city_layout': layout.to_dict(),
    }


if __name__ == '__main__':
    # Test: ciudad estilo Tibia
    city = generate_tibian_city('Thais', 64, 64)
    print(f"Ciudad: {city.city_name} ({city.width}x{city.height})")
    print(f"Zonas: {len(city.zones)}")
    for z in city.zones:
        print(f"  - {z.zone_id}: ({z.x},{z.y}) {z.width}x{z.height}, ground={z.get_ground_brush()}")
    print(f"Calles: {len(city.streets)}")
    print(f"Landmarks: {len(city.landmarks)}")

    layers = city.to_dsl_layers()
    print(f"Layers generadas: {list(layers.keys())}")
    print(f"Ground primary: {layers['ground']['primary_brush']}")
    print(f"Borders: {len(layers['borders_and_paths'])}")
    print(f"Structures: {len(layers['structures'])}")
    print(f"Doodads: {len(layers['nature_and_doodads'])}")

    # Test: ciudad estilo Venore
    venore = generate_venore_style_city('Venore', 80, 60)
    print(f"Ciudad Venore: {venore.city_name} ({venore.width}x{venore.height})")
    print(f"Zonas: {len(venore.zones)}")
    print(f"Landmarks: {[l['name'] for l in venore.landmarks]}")

    meta = city_layout_to_dsl_meta('Thais', 'city', city)
    print(f"DSL meta: biome={meta['biome']}, town={meta['town']}, archetype={meta['archetype']}")
