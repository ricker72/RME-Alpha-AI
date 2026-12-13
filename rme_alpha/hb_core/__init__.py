# rme_alpha/hb_core/__init__.py
# Paquete de código core de House Builder integrado en RME Alpha AI.
# Permite usar el modelo de mundo, catálogo de materiales y detección de
# carpeta de clientes de House Builder directamente desde RME, sin necesidad
# de lanzar House Builder como proceso externo.

from .config import TILE_SIZE, SHEET_PIXELS, SHEET_GRID, SPRITES_PER_SHEET
from .config import FLOOR_MIN_Z, FLOOR_MAX_Z, GROUND_FLOOR_Z
from .config import ASSET_CATALOG_NAME, LZMA_DATA_OFFSET, LZMA_DICT_SIZE
from .config import detect_assets_candidates, default_assets_dir, is_assets_dir

from .model.world import World, Tile
from .model.house import HouseProject, FORMAT_VERSION
from .model.house_meta import HouseRecord, TownRecord
from .model.creature import Creature
from .model.light import Light, MAX_LIGHT_INTENSITY

from .assets.catalog import AssetCatalog, SpriteSheet, SPRITE_TYPE_SIZES
from .assets.materials import *

from .client_folder import client_folder_assets_dir, read_saved_client_folder, save_client_folder

__all__ = [
    'TILE_SIZE', 'SHEET_PIXELS', 'SHEET_GRID', 'SPRITES_PER_SHEET',
    'FLOOR_MIN_Z', 'FLOOR_MAX_Z', 'GROUND_FLOOR_Z',
    'ASSET_CATALOG_NAME', 'LZMA_DATA_OFFSET', 'LZMA_DICT_SIZE',
    'detect_assets_candidates', 'default_assets_dir', 'is_assets_dir',
    'World', 'Tile', 'HouseProject', 'FORMAT_VERSION',
    'HouseRecord', 'TownRecord', 'Creature', 'Light', 'MAX_LIGHT_INTENSITY',
    'AssetCatalog', 'SpriteSheet', 'SPRITE_TYPE_SIZES',
    'client_folder_assets_dir', 'read_saved_client_folder', 'save_client_folder',
];
