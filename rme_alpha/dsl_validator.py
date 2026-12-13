# rme_alpha/dsl_validator.py
# Validador DSL para RME-DSL-1.0
#
# Valida documentos DSL contra el schema y el catalogo de brushes/tilesets
# del pack activo (materials.db schema v6).

from __future__ import annotations

import json
import os
import sys
from typing import Optional, Dict, Any, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rme_alpha.brushes_catalog import BrushesCatalog, UNVERIFIED


VALID_SPAWN_PROFILES = {'easy', 'balanced', 'hard', 'raid'}
VALID_STRUCTURE_TYPES = {'house', 'wall', 'door', 'stair', 'teleport'}
VALID_PATTERNS = {'diagonal_crossing', 'perimeter', 'random', 'straight', 'none'}


class DSLValidationError(Exception):
    """Error de validacion de documento DSL."""
    pass


class DSLValidator:
    """Valida documentos RME-DSL-1.0."""

    def __init__(self, catalog: Optional[BrushesCatalog] = None):
        self.catalog = catalog

    def validate(self, dsl_obj: Dict[str, Any]) -> Tuple[bool, List[str]]:
        """Valida un documento DSL completo.

        Devuelve (valido, lista_de_errores).
        """
        errors: List[str] = []

        # 1. Campo dsl
        if dsl_obj.get('dsl') != 'RME-DSL-1.0':
            errors.append('Campo dsl debe ser exactamente "RME-DSL-1.0"')

        # 2. Campo meta
        meta = dsl_obj.get('meta')
        if not isinstance(meta, dict):
            errors.append('Campo meta debe ser un objeto')
        else:
            for req in ('biome', 'style_profile', 'chunk_size'):
                if req not in meta:
                    errors.append(f'meta.{req} es requerido')
            if 'chunk_size' in meta:
                cs = meta['chunk_size']
                if not (isinstance(cs, list) and len(cs) == 2 and
                        all(isinstance(x, int) and x > 0 for x in cs)):
                    errors.append('meta.chunk_size debe ser [int, int] con valores positivos')

        # 3. Campo layers
        layers = dsl_obj.get('layers')
        if not isinstance(layers, dict):
            errors.append('Campo layers debe ser un objeto')
        else:
            if 'ground' not in layers:
                errors.append('layers.ground es requerido')

            # 3a. ground
            ground = layers.get('ground')
            if isinstance(ground, dict):
                if not ground.get('primary_brush'):
                    errors.append('layers.ground.primary_brush es requerido')
                else:
                    self._validate_brush(ground['primary_brush'], 'ground.primary_brush', errors)
                for sb in ground.get('secondary_brushes', []):
                    if not sb.get('brush'):
                        errors.append('ground.secondary_brushes[].brush es requerido')
                    else:
                        self._validate_brush(sb['brush'], 'ground.secondary_brushes[].brush', errors)
                    cov = sb.get('coverage')
                    if cov is not None and not (0.0 <= cov <= 1.0):
                        errors.append('ground.secondary_brushes[].coverage debe estar en [0.0, 1.0]')

            # 3b. borders_and_paths
            for i, bp in enumerate(layers.get('borders_and_paths', [])):
                if not bp.get('brush'):
                    errors.append(f'layers.borders_and_paths[{i}].brush es requerido')
                else:
                    self._validate_brush(bp['brush'], f'borders_and_paths[{i}].brush', errors)
                pat = bp.get('pattern')
                if pat is not None and pat not in VALID_PATTERNS:
                    errors.append(f'borders_and_paths[{i}].pattern invalido: {pat}')

            # 3c. structures
            for i, st in enumerate(layers.get('structures', [])):
                stype = st.get('type')
                if stype not in VALID_STRUCTURE_TYPES:
                    errors.append(f'structures[{i}].type invalido: {stype}')
                if stype == 'house':
                    house = st.get('house')
                    if not isinstance(house, dict) or not house.get('name'):
                        errors.append(f'structures[{i}].house.name es requerido para type=house')
                wb = st.get('wall_brush')
                if wb:
                    self._validate_brush(wb, f'structures[{i}].wall_brush', errors)
                fb = st.get('floor_brush')
                if fb:
                    self._validate_brush(fb, f'structures[{i}].floor_brush', errors, expected_type='Ground')

            # 3d. nature_and_doodads
            for i, nd in enumerate(layers.get('nature_and_doodads', [])):
                if not nd.get('brush'):
                    errors.append(f'nature_and_doodads[{i}].brush es requerido')
                else:
                    self._validate_brush(nd['brush'], f'nature_and_doodads[{i}].brush', errors)
                density = nd.get('density')
                if density is not None and not (0.0 <= density <= 1.0):
                    errors.append(f'nature_and_doodads[{i}].density debe estar en [0.0, 1.0]')

            # 3e. raw_accents
            for i, ra in enumerate(layers.get('raw_accents', [])):
                if not ra.get('tileset'):
                    errors.append(f'raw_accents[{i}].tileset es requerido')
                if not ra.get('item_name'):
                    errors.append(f'raw_accents[{i}].item_name es requerido')
                if not isinstance(ra.get('count'), int) or ra['count'] < 1:
                    errors.append(f'raw_accents[{i}].count debe ser int >= 1')

            # 3f. spawns
            spawns = layers.get('spawns')
            if spawns is not None:
                if spawns.get('profile') not in VALID_SPAWN_PROFILES:
                    errors.append(f"spawns.profile invalido: {spawns.get('profile')}")
                lr = spawns.get('level_range')
                if not (isinstance(lr, list) and len(lr) == 2 and
                        all(isinstance(x, int) and x > 0 for x in lr)):
                    errors.append('spawns.level_range debe ser [int, int] positivos')
                elif lr[0] > lr[1]:
                    errors.append('spawns.level_range[0] debe ser <= level_range[1]')
                if not isinstance(spawns.get('creatures'), list):
                    errors.append('spawns.creatures debe ser una lista')

        return (len(errors) == 0, errors)

    def _validate_brush(self, brush_name: str, field_path: str, errors: List[str],
                        expected_type: Optional[str] = None) -> None:
        """Valida que un brush exista en el catalogo."""
        if self.catalog is None:
            return
        if not self.catalog._loaded:
            self.catalog.load()
        if brush_name not in self.catalog.get_all_brushes():
            errors.append(f'{field_path}: brush "{brush_name}" no encontrado en el catalogo')
            return
        if expected_type:
            actual_type = self.catalog.get_brush_type(brush_name)
            if actual_type.lower() != expected_type.lower():
                errors.append(
                    f'{field_path}: brush "{brush_name}" es tipo "{actual_type}", se esperaba "{expected_type}"'
                )


def validate_dsl_file(json_path: str,
                      catalog: Optional[BrushesCatalog] = None) -> Tuple[bool, List[str]]:
    """Valida un archivo JSON DSL desde disco."""
    with open(json_path, 'r', encoding='utf-8') as f:
        dsl_obj = json.load(f)
    validator = DSLValidator(catalog)
    return validator.validate(dsl_obj)


def validate_dsl_json(json_str: str,
                      catalog: Optional[BrushesCatalog] = None) -> Tuple[bool, List[str]]:
    """Valida un string JSON DSL."""
    dsl_obj = json.loads(json_str)
    validator = DSLValidator(catalog)
    return validator.validate(dsl_obj)


if __name__ == '__main__':
    cat = BrushesCatalog()
    cat.load()

    valido = {
        'dsl': 'RME-DSL-1.0',
        'meta': {'biome': 'swamp_dark', 'style_profile': 'classic_tibia', 'chunk_size': [16, 16]},
        'layers': {
            'ground': {'primary_brush': 'void', 'secondary_brushes': []},
            'spawns': {'profile': 'balanced', 'level_range': [1, 10], 'creatures': ['Swamp Troll']},
        },
    }
    ok, errs = DSLValidator(cat).validate(valido)
    print('Valido:', ok, 'Errores:', errs)

    invalido = {
        'dsl': 'WRONG',
        'meta': {'biome': 'swamp_dark'},
        'layers': {},
    }
    ok, errs = DSLValidator(cat).validate(invalido)
    print('Invalido:', ok, 'Errores:', errs)
