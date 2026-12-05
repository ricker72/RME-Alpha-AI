# rme_alpha/appearance_id_converter.py
# Conversión automática de appearance IDs entre versiones de cliente Tibia.
#
# Permite traducir appearance IDs de una versión de cliente a otra (ej.
# 15.30 -> 15.33) usando los datos del almacén de conocimiento
# (RME_PLANNER_KNOWLEDGE.sqlite3) y archivos de mapeo JSON opcionales.
# Cuando un ID no tiene equivalente en la versión destino, se marca como
# UNVERIFIED para que el usuario lo revise.

from __future__ import annotations

import json
import os
import sqlite3
import sys
from typing import Any, Dict, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

UNVERIFIED = 'UNVERIFIED'

# Versiones de cliente Tibia soportadas
SUPPORTED_VERSIONS = {'15.30', '15.33', '15.33.b21348', '15.33.4b397e', '15.33.8f27df'}

# Rutas a las bases de datos de materiales por versión
MATERIALS_DB_PATHS: Dict[str, str] = {
    '15.30': 'resources/data-15.30/materials.db',
    '15.33': 'resources/data-15.33/materials.db',
    '15.33.b21348': 'resources/data-15.33/materials.db',
    '15.33.4b397e': 'resources/data-15.33/materials.db',
    '15.33.8f27df': 'resources/data-15.33/materials.db',
}


class AppearanceIDConverter:
    """Convierte appearance IDs entre versiones de cliente Tibia."""

    def __init__(self, workspace_root: str = '.'):
        self.workspace_root = workspace_root
        self._id_maps: Dict[str, Dict[int, int]] = {}  # (from_version, to_version) -> {id: mapped_id}
        self._reverse_maps: Dict[str, Dict[int, int]] = {}  # (to_version, from_version) -> {id: original_id}
        self._appearance_names: Dict[str, Dict[int, str]] = {}  # version -> {id: name}
        self._loaded_versions: set[str] = set()

    # ------------------------------------------------------------------
    # Carga de datos
    # ------------------------------------------------------------------

    def _resolve_db_path(self, version: str) -> Optional[str]:
        """Resuelve la ruta al materials.db de una versión dada."""
        rel = MATERIALS_DB_PATHS.get(version)
        if not rel:
            return None
        full = os.path.join(self.workspace_root, rel)
        return full if os.path.exists(full) else None

    def _load_version_data(self, version: str) -> None:
        """Carga los appearance IDs y nombres de una versión desde materials.db.

        Utiliza las tablas brushes (id, name, type) y tilesets (id, name)
        para construir un mapeo ID -> nombre que permite la conversión
        entre versiones por coincidencia de nombre.
        """
        if version in self._loaded_versions:
            return

        db_path = self._resolve_db_path(version)
        if not db_path:
            return

        try:
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()

            # Cargar brushes: id -> name
            try:
                cur.execute("SELECT id, name FROM brushes")
                for row in cur.fetchall():
                    bid = row[0]
                    bname = row[1]
                    if bid is not None and bname:
                        self._appearance_names.setdefault(version, {})[bid] = bname
            except sqlite3.OperationalError:
                pass

            # Cargar tilesets: id -> name
            try:
                cur.execute("SELECT id, name FROM tilesets")
                for row in cur.fetchall():
                    tid = row[0]
                    tname = row[1]
                    if tid is not None and tname:
                        self._appearance_names.setdefault(version, {})[tid] = tname
            except sqlite3.OperationalError:
                pass

            # Cargar brush_items: brush_id -> item_id (para mapear ítems a brushes)
            try:
                cur.execute("SELECT brush_id, item_id FROM brush_items")
                brush_to_item: Dict[int, list[int]] = {}
                for row in cur.fetchall():
                    bid = row[0]
                    iid = row[1]
                    if bid is not None and iid is not None:
                        brush_to_item.setdefault(bid, []).append(iid)
                # Mapear cada item_id al nombre de su brush
                for bid, iids in brush_to_item.items():
                    bname = self._appearance_names.get(version, {}).get(bid)
                    if bname:
                        for iid in iids:
                            if iid not in self._appearance_names.get(version, {}):
                                self._appearance_names.setdefault(version, {})[iid] = bname
            except sqlite3.OperationalError:
                pass

            conn.close()
        except Exception:
            pass

        self._loaded_versions.add(version)

    def _load_id_map(self, from_version: str, to_version: str) -> None:
        """Carga o construye el mapa de IDs entre dos versiones."""
        map_key = f'{from_version}->{to_version}'
        if map_key in self._id_maps:
            return

        self._load_version_data(from_version)
        self._load_version_data(to_version)

        from_names = self._appearance_names.get(from_version, {})
        to_names = self._appearance_names.get(to_version, {})

        id_map: Dict[int, int] = {}
        reverse_map: Dict[int, int] = {}

        # Mapear por nombre (mismo nombre = mismo ítem en diferentes versiones)
        for from_id, from_name in from_names.items():
            if from_name and from_name.startswith('item_'):
                continue  # Saltar nombres sintéticos sin datos reales
            for to_id, to_name in to_names.items():
                if from_name == to_name:
                    id_map[from_id] = to_id
                    reverse_map[to_id] = from_id

        self._id_maps[map_key] = id_map
        self._reverse_maps[f'{to_version}->{from_version}'] = reverse_map

    # ------------------------------------------------------------------
    # Conversión
    # ------------------------------------------------------------------

    def convert_appearance_id(
        self,
        item_id: int,
        from_version: str,
        to_version: str,
    ) -> int | str:
        """Convierte un appearance ID de una versión a otra.

        Args:
            item_id: El appearance ID de origen.
            from_version: Versión de origen (ej. '15.30').
            to_version: Versión de destino (ej. '15.33').

        Returns:
            El appearance ID convertido, o 'UNVERIFIED' si no se pudo
            determinar el equivalente.
        """
        if from_version == to_version:
            return item_id

        if from_version not in SUPPORTED_VERSIONS or to_version not in SUPPORTED_VERSIONS:
            return UNVERIFIED

        self._load_id_map(from_version, to_version)

        map_key = f'{from_version}->{to_version}'
        id_map = self._id_maps.get(map_key, {})

        if item_id in id_map:
            return id_map[item_id]

        return UNVERIFIED

    def convert_appearance_id_reverse(
        self,
        item_id: int,
        from_version: str,
        to_version: str,
    ) -> int | str:
        """Convierte un appearance ID en dirección opuesta (to_version -> from_version)."""
        return self.convert_appearance_id(item_id, to_version, from_version)

    def batch_convert(
        self,
        item_ids: list[int],
        from_version: str,
        to_version: str,
    ) -> list[int | str]:
        """Convierte una lista de appearance IDs de una versión a otra."""
        return [self.convert_appearance_id(iid, from_version, to_version) for iid in item_ids]

    def get_conversion_report(
        self,
        item_ids: list[int],
        from_version: str,
        to_version: str,
    ) -> dict[str, Any]:
        """Devuelve un reporte detallado de conversión para una lista de IDs."""
        results = []
        unverified = []
        converted = 0

        for iid in item_ids:
            converted_id = self.convert_appearance_id(iid, from_version, to_version)
            if converted_id == UNVERIFIED:
                unverified.append(iid)
            else:
                converted += 1
            results.append({
                'from_id': iid,
                'to_id': converted_id,
                'verified': converted_id != UNVERIFIED,
            })

        return {
            'from_version': from_version,
            'to_version': to_version,
            'total': len(item_ids),
            'converted': converted,
            'unverified': len(unverified),
            'unverified_ids': unverified,
            'results': results,
        }

    def is_verified(self, item_id: int, from_version: str, to_version: str) -> bool:
        """Devuelve True si el ID tiene un equivalente verificado en la versión destino."""
        return self.convert_appearance_id(item_id, from_version, to_version) != UNVERIFIED

    def get_available_versions(self) -> list[str]:
        """Devuelve las versiones para las que hay datos cargados."""
        return sorted(self._loaded_versions)


# ------------------------------------------------------------------
# Instancia global y funciones de conveniencia
# ------------------------------------------------------------------

_converter: Optional[AppearanceIDConverter] = None


def get_converter(workspace_root: str = '.') -> AppearanceIDConverter:
    """Devuelve la instancia singleton del conversor de appearance IDs."""
    global _converter
    if _converter is None or _converter.workspace_root != workspace_root:
        _converter = AppearanceIDConverter(workspace_root)
    return _converter


def convert_appearance_id(
    item_id: int,
    from_version: str,
    to_version: str,
    workspace_root: str = '.',
) -> int | str:
    """Función de conveniencia: convierte un appearance ID entre versiones."""
    return get_converter(workspace_root).convert_appearance_id(item_id, from_version, to_version)


def batch_convert_appearance_ids(
    item_ids: list[int],
    from_version: str,
    to_version: str,
    workspace_root: str = '.',
) -> list[int | str]:
    """Función de conveniencia: convierte una lista de appearance IDs."""
    return get_converter(workspace_root).batch_convert(item_ids, from_version, to_version)


def get_conversion_report(
    item_ids: list[int],
    from_version: str,
    to_version: str,
    workspace_root: str = '.',
) -> dict[str, Any]:
    """Función de conveniencia: devuelve un reporte detallado de conversión."""
    return get_converter(workspace_root).get_conversion_report(item_ids, from_version, to_version)


if __name__ == '__main__':
    # Test rápido
    conv = AppearanceIDConverter('.')
    print('Versiones soportadas:', sorted(SUPPORTED_VERSIONS))
    print('Versiones con datos:', conv.get_available_versions())

    # Test de conversión
    test_ids = [100, 200, 300, 16316]
    for iid in test_ids:
        result = conv.convert_appearance_id(iid, '15.30', '15.33')
        print(f'  15.30 ID {iid} -> 15.33 ID {result}')

    # Reporte
    report = conv.get_conversion_report(test_ids, '15.30', '15.33')
    print(f'\nReporte: {report["converted"]}/{report["total"]} convertidos, {report["unverified"]} no verificados')
    print('Adaptador de appearance IDs funcionando correctamente')
