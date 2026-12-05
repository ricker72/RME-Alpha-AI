"""Lectura de ``catalog-content.json``: rutas de assets y hojas de sprites."""

from __future__ import annotations

import bisect
import json
from dataclasses import dataclass
from pathlib import Path

from ..config import ASSET_CATALOG_NAME


# ``spritetype`` de catalog-content.json -> (ancho, alto) en pixeles de CADA
# sprite dentro de la hoja.  Todas las hojas miden 384x384, pero lo que cambia
# es el tamano del sprite: una hoja tipo 3 trae 6x6 sprites de 64x64 (36), no
# 12x12 de 32x32 (144).  En el cliente 15.33: 4625 hojas tipo 3, 59 tipo 1,
# 57 tipo 2 y solo 343 tipo 0.  Cortar todas como 32x32 destroza los muros,
# arboles y mobiliario grande (salen cunas y fragmentos).
SPRITE_TYPE_SIZES: dict[int, tuple[int, int]] = {
    0: (32, 32),
    1: (32, 64),
    2: (64, 32),
    3: (64, 64),
}


@dataclass(frozen=True)
class SpriteSheet:
    """Una hoja de sprites ``sprites-<hash>.bmp.lzma`` y su rango de ids."""

    path: Path
    first_sprite_id: int
    last_sprite_id: int
    spritetype: int = 0

    @property
    def count(self) -> int:
        return self.last_sprite_id - self.first_sprite_id + 1

    @property
    def sprite_size(self) -> tuple[int, int]:
        """``(ancho, alto)`` en pixeles de cada sprite de esta hoja."""
        return SPRITE_TYPE_SIZES.get(self.spritetype, SPRITE_TYPE_SIZES[0])

    def contains(self, sprite_id: int) -> bool:
        return self.first_sprite_id <= sprite_id <= self.last_sprite_id


class AssetCatalog:
    """Indice del directorio de assets del cliente Tibia."""

    def __init__(self, assets_dir: str | Path):
        self.directory = Path(assets_dir)
        catalog_path = self.directory / ASSET_CATALOG_NAME
        if not catalog_path.exists():
            raise FileNotFoundError(f"No se encontro {catalog_path}")

        entries = json.loads(catalog_path.read_text(encoding="utf-8"))

        self.appearances_path: Path | None = None
        self.map_path: Path | None = None
        self.staticmapdata_path: Path | None = None
        self.staticdata_path: Path | None = None
        # Imagen del mapa mundial (el "backdrop" del cliente): 1 px por tile.
        self.fullmap_path: Path | None = None
        self.sprite_sheets: list[SpriteSheet] = []

        for entry in entries:
            kind = entry.get("type")
            if kind == "appearances":
                self.appearances_path = self.directory / entry["file"]
            elif kind == "map":
                self.map_path = self.directory / entry["file"]
            elif kind == "staticmapdata":
                self.staticmapdata_path = self.directory / entry["file"]
            elif kind == "staticdata":
                self.staticdata_path = self.directory / entry["file"]
            elif kind == "fullmap":
                self.fullmap_path = self.directory / entry["file"]
            elif kind == "sprite":
                self.sprite_sheets.append(
                    SpriteSheet(
                        self.directory / entry["file"],
                        int(entry["firstspriteid"]),
                        int(entry["lastspriteid"]),
                        int(entry.get("spritetype", 0)),
                    )
                )

        self.sprite_sheets.sort(key=lambda s: s.first_sprite_id)
        self._sheet_starts = [s.first_sprite_id for s in self.sprite_sheets]

    # ------------------------------------------------------------------ helpers
    def sheet_for_sprite(self, sprite_id: int) -> SpriteSheet | None:
        """Hoja que contiene ``sprite_id`` (busqueda binaria) o ``None``."""
        if not self.sprite_sheets:
            return None
        pos = bisect.bisect_right(self._sheet_starts, sprite_id) - 1
        if pos < 0:
            return None
        sheet = self.sprite_sheets[pos]
        return sheet if sheet.contains(sprite_id) else None

    @property
    def sprite_id_range(self) -> tuple[int, int]:
        if not self.sprite_sheets:
            return (0, -1)
        return (self.sprite_sheets[0].first_sprite_id, self.sprite_sheets[-1].last_sprite_id)

    def __repr__(self) -> str:  # pragma: no cover - diagnostico
        return (
            f"<AssetCatalog {self.directory.name} sheets={len(self.sprite_sheets)} "
            f"sprites={self.sprite_id_range}>"
        )
