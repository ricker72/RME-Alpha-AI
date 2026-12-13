#!/usr/bin/env python3
# Genera APPEARANCE_ITEM_CATALOG.json a partir de resources/items/items.xml
# Streaming con iterparse para no cargar el XML completo en memoria.
# Campos de salida por item_id:
#   name, article, primarytype, type, blocking, walkable, floorchange,
#   containerSize, weight, role

from __future__ import annotations

import json
import os
import sys
from xml.etree.ElementTree import iterparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ITEMS_XML = os.path.join(WORKSPACE_ROOT, 'resources', 'items', 'items.xml')
# The flat catalog is a build artifact for the offline pipeline.  It must never
# replace the rich ``APPEARANCE_ITEM_CATALOG.json`` that ships with the
# workspace, which includes appearances, brushes and tilesets.
OUT_CATALOG = os.path.join(WORKSPACE_ROOT, 'APPEARANCE_ITEM_CATALOG.flat.json')

# Tipos/bloqueo que implican estructura u obstaculo
STRUCTURE_TYPES = {'wall', 'magicfield', 'door', 'gate'}
GROUND_NAMES = {'void', 'earth', 'dirt', 'sand', 'grass', 'mud', 'slime', 'ice', 'snow', 'lava', 'water'}
GROUND_PRIMARYTYPES = {'natural tiles', 'grounds', 'grounds_nature', 'grounds_mountains'}

GROUND_KEYWORDS = ('ground', 'floor', 'grass', 'dirt', 'sand', 'earth', 'mud', 'ice', 'snow', 'lava', 'water', 'void')
LIGHT_KEYWORDS = ('torch', 'lamp', 'candle', 'light', 'lantern')
CONTAINER_KEYWORDS = ('container', 'chest', 'depot', 'locker', 'crate', 'barrel', 'sack', 'bag', 'box', 'cupboard', 'wardrobe')
DETAIL_KEYWORDS = ('flower', 'plant', 'bush', 'tree', 'vine', 'mushroom', 'coral', 'seaweed', 'rock', 'stone', 'pebble', 'shell', 'bone', 'skull', 'candle', 'lantern')


def infer_role(item):
    """Infere el rol de un item a partir de sus campos."""
    name = (item.get('name') or '').lower()
    primarytype = (item.get('primarytype') or '').lower()
    itype = (item.get('type') or '').lower()
    blocking = item.get('blocking') == '1'
    floorchange = bool(item.get('floorchange'))
    containersize = bool(item.get('containerSize'))

    # Transition: escaleras, agujas, rampas (cambian de piso)
    if floorchange:
        return 'transition'

    # Ground: losas de suelo
    if primarytype in GROUND_PRIMARYTYPES or any(k in name for k in GROUND_KEYWORDS):
        return 'ground'

    # Container: contenedores
    if containersize or any(k in name for k in CONTAINER_KEYWORDS):
        return 'container'

    # Light source
    if any(k in name for k in LIGHT_KEYWORDS):
        return 'light_source'

    # Structure / obstacle: bloques de movimiento
    if blocking or itype in STRUCTURE_TYPES or 'wall' in name:
        return 'structure_or_obstacle'

    # Border
    if 'border' in primarytype or 'border' in name:
        return 'border'

    # Detail: decoracion menor
    if any(k in name for k in DETAIL_KEYWORDS):
        return 'detail'

    return 'detail'


def build_catalog(xml_path):
    catalog = {}
    # Iterparse streaming: solo mantenemos el elemento actual en memoria
    for event, elem in iterparse(xml_path, events=('end',)):
        if elem.tag != 'item':
            continue

        item_id = elem.get('id')
        if item_id is None:
            # Rangos fromid/toid: los expandimos uno por uno para tener entrada por id
            from_id = elem.get('fromid')
            to_id = elem.get('toid')
            name = elem.get('name')
            attrs = {}
            for child in elem:
                if child.tag == 'attribute':
                    attrs[child.get('key')] = child.get('value')
            if from_id and to_id and name:
                for iid in range(int(from_id), int(to_id) + 1):
                    entry = {
                        'name': name,
                        'article': elem.get('article'),
                        'primarytype': attrs.get('primarytype'),
                        'type': attrs.get('type'),
                        'blocking': attrs.get('blocking'),
                        'walkable': attrs.get('walkable', '1' if attrs.get('blocking') != '1' else '0'),
                        'floorchange': attrs.get('floorchange'),
                        'containerSize': attrs.get('containerSize'),
                        'weight': attrs.get('weight'),
                        'role': infer_role({**attrs, 'name': name, 'id': str(iid)}),
                    }
                    catalog[str(iid)] = entry
            elem.clear()
            continue

        attrs = {}
        for child in elem:
            if child.tag == 'attribute':
                attrs[child.get('key')] = child.get('value')

        blocking = attrs.get('blocking', '0')
        entry = {
            'name': elem.get('name'),
            'article': elem.get('article'),
            'primarytype': attrs.get('primarytype'),
            'type': attrs.get('type'),
            'blocking': blocking,
            'walkable': attrs.get('walkable', '1' if blocking != '1' else '0'),
            'floorchange': attrs.get('floorchange'),
            'containerSize': attrs.get('containerSize'),
            'weight': attrs.get('weight'),
            'role': infer_role({**attrs, 'name': elem.get('name'), 'id': item_id}),
        }
        catalog[item_id] = entry
        elem.clear()

    return catalog


def main(argv=None):
    import argparse

    parser = argparse.ArgumentParser(
        description='Build a flat item catalog from resources/items/items.xml.'
    )
    parser.add_argument('--items', default=ITEMS_XML, help='Path to items.xml')
    parser.add_argument('--out', default=OUT_CATALOG, help='Destination JSON file')
    parser.add_argument(
        '--force', action='store_true',
        help='Allow overwriting the rich APPEARANCE_ITEM_CATALOG.json',
    )
    args = parser.parse_args(argv)

    if not os.path.exists(args.items):
        print('ERROR: no se encontro', args.items)
        sys.exit(1)

    destination = os.path.abspath(args.out)
    if os.path.basename(destination).lower() == 'appearance_item_catalog.json' and not args.force:
        print(
            'ERROR: refusing to overwrite the rich APPEARANCE_ITEM_CATALOG.json; '
            'use --out APPEARANCE_ITEM_CATALOG.flat.json or pass --force',
            file=sys.stderr,
        )
        sys.exit(2)

    print('Construyendo catalogo desde', args.items)
    catalog = build_catalog(args.items)
    print('Items indexados:', len(catalog))

    with open(destination, 'w', encoding='utf-8') as f:
        json.dump(catalog, f, ensure_ascii=False, indent=1)

    print('Catalogo escrito en', destination)

    # Muestra las primeras 5 claves (orden numerico) para verificacion
    first_five = sorted(catalog.keys(), key=lambda k: int(k))[:5]
    print('Primeras 5 claves:')
    for k in first_five:
        print('  ', k, '->', catalog[k])


if __name__ == '__main__':
    main()
