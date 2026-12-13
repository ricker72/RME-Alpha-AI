# rme_alpha/structural_templates.py
# Librería de plantillas estructurales para RME-DSL-1.0
#
# Define estructuras compuestas (puentes, varcos, templos, casas, torres,
# mazmorras) como piezas con coordenadas relativas y brushes asignados.
# Se instancian en una posición del chunk para crear estructuras
# intencionadas al estilo CipSoft, no elementos sueltos.

from __future__ import annotations

from typing import Optional, Dict, Any, List


# ---------------------------------------------------------------------------
# Plantilla estructural individual
# ---------------------------------------------------------------------------

class StructuralTemplate:
    """Una plantilla estructural con coordenadas relativas y brushes."""

    def __init__(self, template_id: str, name: str, template_type: str,
                 width: int, height: int, tiles: List[Dict[str, Any]],
                 brushes: Optional[Dict[str, str]] = None,
                 placement_rules: Optional[Dict[str, Any]] = None):
        self.template_id = template_id
        self.name = name
        self.template_type = template_type  # bridge, ship, temple, house, tower, dungeon_room
        self.width = width
        self.height = height
        self.tiles = tiles  # Lista de {dx, dy, brush, item_name, z_offset}
        self.brushes = brushes or {}
        self.placement_rules = placement_rules or {}

    def get_tile_at(self, dx: int, dy: int) -> Optional[Dict[str, Any]]:
        """Devuelve el tile en coordenadas relativas (dx, dy) o None."""
        for tile in self.tiles:
            if tile.get('dx') == dx and tile.get('dy') == dy:
                return tile
        return None

    def to_dict(self) -> Dict[str, Any]:
        return {
            'template_id': self.template_id,
            'name': self.name,
            'template_type': self.template_type,
            'width': self.width,
            'height': self.height,
            'tiles': self.tiles,
            'brushes': self.brushes,
            'placement_rules': self.placement_rules,
        }

    def instantiate(self, offset_x: int, offset_y: int,
                    z_offset: int = 0) -> List[Dict[str, Any]]:
        """Devuelve la lista de tiles instanciados con coordenadas absolutas."""
        result = []
        for tile in self.tiles:
            result.append({
                'x': tile['dx'] + offset_x,
                'y': tile['dy'] + offset_y,
                'z': tile.get('z_offset', 0) + z_offset,
                'brush': tile.get('brush'),
                'item_name': tile.get('item_name'),
            })
        return result


# ---------------------------------------------------------------------------
# Librería de plantillas predefinidas
# ---------------------------------------------------------------------------

class TemplateLibrary:
    """Catálogo de plantillas estructurales predefinidas."""

    def __init__(self):
        self._templates: Dict[str, StructuralTemplate] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        """Registra las plantillas por defecto."""

        # ---- PUENTE DE MADERA (10x3 tiles) ----
        bridge_tiles = []
        # Tablero del puente
        for dx in range(10):
            bridge_tiles.append({'dx': dx, 'dy': 0, 'brush': 'wooden_planks', 'z_offset': 0})
            bridge_tiles.append({'dx': dx, 'dy': 1, 'brush': 'wooden_planks', 'z_offset': 0})
        # Pilares de soporte (cada 3 tiles)
        for dx in range(0, 10, 3):
            bridge_tiles.append({'dx': dx, 'dy': -1, 'brush': 'stone_wall', 'z_offset': -1})
            bridge_tiles.append({'dx': dx, 'dy': 2, 'brush': 'stone_wall', 'z_offset': 0})
        # Barandillas
        for dx in range(10):
            bridge_tiles.append({'dx': dx, 'dy': -2, 'brush': 'wooden_wall', 'z_offset': 0})
            bridge_tiles.append({'dx': dx, 'dy': 3, 'brush': 'wooden_wall', 'z_offset': 0})

        self._templates['bridge_wood_10x3'] = StructuralTemplate(
            template_id='bridge_wood_10x3',
            name='Puente de Madera 10x3',
            template_type='bridge',
            width=10,
            height=3,
            tiles=bridge_tiles,
            brushes={'ground': 'wooden_planks', 'wall': 'stone_wall', 'railing': 'wooden_wall'},
            placement_rules={
                'requires_water': True,
                'connects_edges': ['west', 'east'],
                'min_water_width': 3,
            },
        )

        # ---- PUENTE DE PIEDRA (8x2 tiles) ----
        stone_bridge_tiles = []
        for dx in range(8):
            stone_bridge_tiles.append({'dx': dx, 'dy': 0, 'brush': 'stone_floor', 'z_offset': 0})
            stone_bridge_tiles.append({'dx': dx, 'dy': 1, 'brush': 'stone_floor', 'z_offset': 0})
        for dx in range(0, 8, 4):
            stone_bridge_tiles.append({'dx': dx, 'dy': -1, 'brush': 'stone_wall', 'z_offset': -1})
            stone_bridge_tiles.append({'dx': dx, 'dy': 2, 'brush': 'stone_wall', 'z_offset': 0})

        self._templates['bridge_stone_8x2'] = StructuralTemplate(
            template_id='bridge_stone_8x2',
            name='Puente de Piedra 8x2',
            template_type='bridge',
            width=8,
            height=2,
            tiles=stone_bridge_tiles,
            brushes={'ground': 'stone_floor', 'wall': 'stone_wall'},
            placement_rules={
                'requires_water': True,
                'connects_edges': ['west', 'east'],
                'min_water_width': 2,
            },
        )

        # ---- TEMPLO PEQUEÑO (12x12 tiles) ----
        temple_tiles = []
        # Piso de mármol
        for dx in range(12):
            for dy in range(12):
                temple_tiles.append({'dx': dx, 'dy': dy, 'brush': 'marble', 'z_offset': 0})
        # Paredes exteriores
        for dx in range(12):
            temple_tiles.append({'dx': dx, 'dy': 0, 'brush': 'marble_wall', 'z_offset': 1})
            temple_tiles.append({'dx': dx, 'dy': 11, 'brush': 'marble_wall', 'z_offset': 1})
        for dy in range(1, 11):
            temple_tiles.append({'dx': 0, 'dy': dy, 'brush': 'marble_wall', 'z_offset': 1})
            temple_tiles.append({'dx': 11, 'dy': dy, 'brush': 'marble_wall', 'z_offset': 1})
        # Altar en el centro
        temple_tiles.append({'dx': 6, 'dy': 6, 'brush': 'altar', 'z_offset': 0})
        temple_tiles.append({'dx': 6, 'dy': 5, 'brush': 'altar', 'z_offset': 0})
        # Velas
        for dx in [2, 4, 8, 10]:
            temple_tiles.append({'dx': dx, 'dy': 2, 'brush': 'candles', 'z_offset': 0})
            temple_tiles.append({'dx': dx, 'dy': 9, 'brush': 'candles', 'z_offset': 0})

        self._templates['temple_small_12x12'] = StructuralTemplate(
            template_id='temple_small_12x12',
            name='Templo Pequeño 12x12',
            template_type='temple',
            width=12,
            height=12,
            tiles=temple_tiles,
            brushes={'ground': 'marble', 'wall': 'marble_wall', 'altar': 'altar'},
            placement_rules={
                'requires_flat_ground': True,
                'orientation': 'symmetric',
                'landmark': True,
            },
        )

        # ---- VARCO/ BARCO (6x4 tiles) ----
        ship_tiles = []
        # Casco
        for dx in range(6):
            ship_tiles.append({'dx': dx, 'dy': 0, 'brush': 'wooden_planks', 'z_offset': 0})
            ship_tiles.append({'dx': dx, 'dy': 1, 'brush': 'wooden_planks', 'z_offset': 0})
        # Cubierta superior
        for dx in range(1, 5):
            ship_tiles.append({'dx': dx, 'dy': 2, 'brush': 'wooden_planks', 'z_offset': 1})
        # Mástil
        ship_tiles.append({'dx': 3, 'dy': 3, 'brush': 'wooden_wall', 'z_offset': 2})
        # Timón
        ship_tiles.append({'dx': 0, 'dy': 1, 'brush': 'wooden_wall', 'z_offset': 0})

        self._templates['ship_wood_6x4'] = StructuralTemplate(
            template_id='ship_wood_6x4',
            name='Varco de Madera 6x4',
            template_type='ship',
            width=6,
            height=4,
            tiles=ship_tiles,
            brushes={'ground': 'wooden_planks', 'wall': 'wooden_wall'},
            placement_rules={
                'requires_water': True,
                'water_depth': 'deep',
                'dock_nearby': True,
            },
        )

        # ---- TORRE DE CASTILLO (6x6 tiles, 3 pisos) ----
        tower_tiles = []
        for floor in range(3):
            for dx in range(6):
                for dy in range(6):
                    tower_tiles.append({
                        'dx': dx, 'dy': dy,
                        'brush': 'stone_wall',
                        'z_offset': floor,
                    })
            # Hueco en el centro del piso
            tower_tiles.append({
                'dx': 3, 'dy': 3, 'brush': 'void', 'z_offset': floor,
            })

        self._templates['castle_tower_6x6'] = StructuralTemplate(
            template_id='castle_tower_6x6',
            name='Torre de Castillo 6x6',
            template_type='tower',
            width=6,
            height=6,
            tiles=tower_tiles,
            brushes={'wall': 'stone_wall', 'floor': 'stone_floor'},
            placement_rules={
                'requires_flat_ground': True,
                'max_height': 3,
            },
        )

        # ---- SALA DE MAZMORRA (8x8 tiles) ----
        dungeon_tiles = []
        for dx in range(8):
            for dy in range(8):
                dungeon_tiles.append({'dx': dx, 'dy': dy, 'brush': 'stone_floor', 'z_offset': 0})
        # Paredes
        for dx in range(8):
            dungeon_tiles.append({'dx': dx, 'dy': 0, 'brush': 'dungeon_wall', 'z_offset': 1})
            dungeon_tiles.append({'dx': dx, 'dy': 7, 'brush': 'dungeon_wall', 'z_offset': 1})
        for dy in range(1, 7):
            dungeon_tiles.append({'dx': 0, 'dy': dy, 'brush': 'dungeon_wall', 'z_offset': 1})
            dungeon_tiles.append({'dx': 7, 'dy': dy, 'brush': 'dungeon_wall', 'z_offset': 1})
        # Huesos y cadenas
        dungeon_tiles.append({'dx': 2, 'dy': 2, 'brush': 'bones', 'z_offset': 0})
        dungeon_tiles.append({'dx': 5, 'dy': 5, 'brush': 'chains', 'z_offset': 0})

        self._templates['dungeon_room_8x8'] = StructuralTemplate(
            template_id='dungeon_room_8x8',
            name='Sala de Mazmorra 8x8',
            template_type='dungeon_room',
            width=8,
            height=8,
            tiles=dungeon_tiles,
            brushes={'ground': 'stone_floor', 'wall': 'dungeon_wall'},
            placement_rules={
                'underground': True,
                'max_height': 1,
            },
        )

        # ---- CASA TIBIANA ESTÁNDAR (10x6 tiles) ----
        house_tiles = []
        # Piso de madera
        for dx in range(10):
            for dy in range(6):
                house_tiles.append({'dx': dx, 'dy': dy, 'brush': 'wooden_floor', 'z_offset': 0})
        # Paredes
        for dx in range(10):
            house_tiles.append({'dx': dx, 'dy': 0, 'brush': 'wooden_wall', 'z_offset': 1})
            house_tiles.append({'dx': dx, 'dy': 5, 'brush': 'wooden_wall', 'z_offset': 1})
        for dy in range(1, 5):
            house_tiles.append({'dx': 0, 'dy': dy, 'brush': 'wooden_wall', 'z_offset': 1})
            house_tiles.append({'dx': 9, 'dy': dy, 'brush': 'wooden_wall', 'z_offset': 1})
        # Puerta en el centro del frente
        house_tiles.append({'dx': 5, 'dy': 0, 'brush': 'wooden_door', 'z_offset': 1})
        # Ventana
        house_tiles.append({'dx': 3, 'dy': 2, 'brush': 'wooden_window', 'z_offset': 1})
        house_tiles.append({'dx': 7, 'dy': 2, 'brush': 'wooden_window', 'z_offset': 1})

        self._templates['house_tibian_10x6'] = StructuralTemplate(
            template_id='house_tibian_10x6',
            name='Casa Tibiana 10x6',
            template_type='house',
            width=10,
            height=6,
            tiles=house_tiles,
            brushes={'ground': 'wooden_floor', 'wall': 'wooden_wall', 'door': 'wooden_door'},
            placement_rules={
                'requires_flat_ground': True,
                'entrance_faces': 'south',
                'max_height': 1,
            },
        )

    def get(self, template_id: str) -> Optional[StructuralTemplate]:
        return self._templates.get(template_id)

    def has(self, template_id: str) -> bool:
        return template_id in self._templates

    def list_ids(self) -> List[str]:
        return sorted(self._templates.keys())

    def list_by_type(self, template_type: str) -> List[str]:
        return sorted(tid for tid, t in self._templates.items()
                      if t.template_type == template_type)

    def register(self, template: StructuralTemplate) -> None:
        self._templates[template.template_id] = template


# ---------------------------------------------------------------------------
# Instanciación de plantillas en un layout DSL
# ---------------------------------------------------------------------------

def instantiate_template_in_layout(template: StructuralTemplate,
                                   offset_x: int,
                                   offset_y: int,
                                   layers: Optional[Dict[str, Any]] = None,
                                   z_offset: int = 0) -> Dict[str, Any]:
    """Instancia una plantilla estructural en las layers de DSL.

    Añade los tiles de la plantilla a las layers correspondientes:
    - ground → layers.ground.secondary_brushes o estructura
    - wall → layers.structures
    - door/window → layers.structures con tipo específico
    """
    if layers is None:
        layers = {
            'ground': {'primary_brush': 'void', 'secondary_brushes': []},
            'structures': [],
        }

    instantiated = template.instantiate(offset_x, offset_y, z_offset)

    for tile in instantiated:
        brush = tile.get('brush')
        item_name = tile.get('item_name')
        tx = tile['x']
        ty = tile['y']

        if brush in ('wooden_planks', 'stone_floor', 'marble', 'wooden_floor'):
            # Es suelo/ground
            layers['ground']['secondary_brushes'].append({
                'brush': brush,
                'coverage': 1.0,
                'x': tx,
                'y': ty,
            })
        elif brush in ('wooden_wall', 'stone_wall', 'marble_wall', 'dungeon_wall'):
            # Es pared/estructura
            layers['structures'].append({
                'type': 'wall',
                'x': tx,
                'y': ty,
                'wall_brush': brush,
            })
        elif brush in ('wooden_door', 'wooden_window'):
            # Es puerta/ventana
            layers['structures'].append({
                'type': 'door' if brush == 'wooden_door' else 'window',
                'x': tx,
                'y': ty,
                'brush': brush,
            })
        elif brush in ('altar', 'candles', 'bones', 'chains'):
            # Es elemento decorativo/especial
            layers['nature_and_doodads'].append({
                'brush': brush,
                'density': 1.0,
                'x': tx,
                'y': ty,
            })

    return layers


def place_structure(layout_layers: Dict[str, Any],
                    template_id: str,
                    offset_x: int,
                    offset_y: int,
                    library: Optional[TemplateLibrary] = None,
                    z_offset: int = 0) -> Dict[str, Any]:
    """Coloca una plantilla de la librería en las layers DSL.

    Devuelve las layers actualizadas.
    """
    lib = library or TemplateLibrary()
    template = lib.get(template_id)
    if template is None:
        raise ValueError(f'Plantilla no encontrada: {template_id}')

    return instantiate_template_in_layout(template, offset_x, offset_y,
                                           layout_layers, z_offset)


if __name__ == '__main__':
    lib = TemplateLibrary()
    print(f"Plantillas registradas: {len(lib.list_ids())}")
    print(f"IDs: {lib.list_ids()}")
    print(f"Puentes: {lib.list_by_type('bridge')}")
    print(f"Templos: {lib.list_by_type('temple')}")
    print(f"Varcos: {lib.list_by_type('ship')}")
    print(f"Torres: {lib.list_by_type('tower')}")
    print(f"Mazmorras: {lib.list_by_type('dungeon_room')}")
    print(f"Casas: {lib.list_by_type('house')}")

    # Test: instanciar puente de madera
    bridge = lib.get('bridge_wood_10x3')
    print(f"Puente: {bridge.name} ({bridge.width}x{bridge.height})")
    print(f"Tiles: {len(bridge.tiles)}")
    instantiated = bridge.instantiate(10, 20)
    print(f"Instanciado en (10,20): {len(instantiated)} tiles")
    print(f"Primer tile: x={instantiated[0]['x']}, y={instantiated[0]['y']}, brush={instantiated[0]['brush']}")

    # Test: colocar templo en layers DSL
    layers = {'ground': {'primary_brush': 'grass', 'secondary_brushes': []},
              'structures': [], 'nature_and_doodads': []}
    layers = place_structure(layers, 'temple_small_12x12', 30, 30, lib)
    print(f"Después de colocar templo:")
    print(f"Structures: {len(layers['structures'])}")
    print(f"Doodads: {len(layers['nature_and_doodads'])}")

    # Test: colocar varco
    layers2 = {'ground': {'primary_brush': 'sea', 'secondary_brushes': []},
               'structures': [], 'nature_and_doodads': []}
    layers2 = place_structure(layers2, 'ship_wood_6x4', 50, 40, lib)
    print(f"Después de colocar varco:")
    print(f"Structures: {len(layers2['structures'])}")
    print(f"Doodads: {len(layers2['nature_and_doodads'])}")
