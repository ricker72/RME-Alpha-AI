"""Configuracion global, rutas de assets y constantes del motor de tiles."""

from __future__ import annotations

import os
from pathlib import Path

# --- Geometria del mundo Tibia -------------------------------------------------
TILE_SIZE = 32          # pixel de cada tile
SHEET_PIXELS = 384      # lado de cada hoja de sprites (.bmp.lzma)
SHEET_GRID = 12         # OBSOLETO: solo hojas spritetype 0; ver catalog.SPRITE_TYPE_SIZES
SPRITES_PER_SHEET = SHEET_GRID * SHEET_GRID  # 144 (solo spritetype 0)

FLOOR_MIN_Z = 0
FLOOR_MAX_Z = 15
GROUND_FLOOR_Z = 7      # "nivel del suelo" tipico de Tibia

# --- Formato .bmp.lzma ---------------------------------------------------------
# Cada hoja = 32 bytes de preambulo + 13 bytes de cabecera LZMA-alone + stream
# LZMA1 "crudo". Los datos crudos empiezan en el byte 45.
LZMA_DATA_OFFSET = 45
LZMA_DICT_SIZE = 1 << 24

ASSET_CATALOG_NAME = "catalog-content.json"


def detect_assets_candidates() -> list[Path]:
    """Devuelve los candidatos a carpeta de assets del cliente, sin validar.

    El orden es el mismo que en ``default_assets_dir``: primero la variable
    de entorno, luego las carpetas clasicas donde instala el cliente Tibia (o
    un emulador como OTClient/Canary). Devuelve rutas aunque no existan, para
    poder elegir la mejor opcion en el dialogo de primera ejecucion.
    """

    env = os.environ.get("TIBIA_ASSETS_DIR")
    if env:
        return [Path(env)]

    candidates: list[Path] = []
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(
            Path(local) / "Tibia" / "packages" / "Tibia" / "assets"
        )
    candidates.append(
        Path.home() / "AppData" / "Local" / "Tibia" / "packages" / "Tibia" / "assets"
    )
    return candidates


def default_assets_dir() -> Path:
    """Devuelve el directorio de assets del cliente Tibia por defecto.

    Busca entre los candidatos de ``detect_assets_candidates`` y devuelve el
    primero que contenga catalog-content.json. Si ninguno existe, devuelve
    el primero de ellos (o la carpeta ``assets`` relativa) para que la
    aplicacion falle con un mensaje amigable en lugar de usar una ruta
    aleatoria.
    """

    for cand in detect_assets_candidates():
        if is_assets_dir(cand):
            return cand
    return detect_assets_candidates()[0] if detect_assets_candidates() else Path("assets")


def is_assets_dir(path: str | os.PathLike[str]) -> bool:
    """True si ``path`` parece un directorio de assets valido."""
    try:
        return (Path(path) / ASSET_CATALOG_NAME).exists()
    except OSError:
        return False
