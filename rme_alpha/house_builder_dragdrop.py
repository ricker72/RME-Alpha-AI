# rme_alpha/house_builder_dragdrop.py
# Drag-and-drop desde House Builder al viewport de RME Alpha AI.
#
# Permite arrastrar archivos .json o .otbm generados por House Builder
# directamente sobre el viewport de RME para importar la casa/pueblo/ciudad.
# También soporta copiar/pegar mediante el portapapeles de Windows.

from __future__ import annotations

import json
import os
import sys
import tempfile
from typing import Any, Optional

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# PySide6 imports opcionales (requeridos en entorno de producción de RME)
try:
    from PySide6.QtCore import Qt, QMimeData, QUrl
    from PySide6.QtWidgets import QApplication
    _PYSIDE6_AVAILABLE = True
except ImportError:
    _PYSIDE6_AVAILABLE = False
    Qt = None
    QMimeData = None
    QUrl = None
    QApplication = None

from rme_alpha.house_builder_adapter import HouseBuilderAdapter
from workspace_core.interfaces import TileCoord, TileState
from workspace_core.editor.clipboard_engine import (
    ClipboardBuffer,
    ClipboardEntry,
    ClipboardSnapshot,
    TileStateSnapshot,
)


# Extensiones de archivo soportadas
SUPPORTED_EXTENSIONS = {'.json', '.otbm'}


class HouseBuilderDragDropHandler:
    """Maneja drag-and-drop de archivos de House Builder al viewport de RME."""

    def __init__(self, map_view: Any, engine: Any):
        self.map_view = map_view
        self.engine = engine
        self._adapter = HouseBuilderAdapter()
        self._clipboard_buffer = ClipboardBuffer()
        self._enabled = True

    def is_enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled

    # ------------------------------------------------------------------
    # Detección de archivos arrastrados
    # ------------------------------------------------------------------

    def can_handle_mime_data(self, mime_data: QMimeData) -> bool:
        """Devuelve True si el MIME data contiene archivos de House Builder válidos."""
        if not self._enabled or mime_data is None:
            return False

        # Verificar URLs (archivos arrastrados desde el explorador)
        if mime_data.hasUrls():
            for url in mime_data.urls():
                if url.isLocalFile():
                    local_path = url.toLocalFile()
                    ext = os.path.splitext(local_path)[1].lower()
                    if ext in SUPPORTED_EXTENSIONS:
                        return True

        # Verificar texto plano (posiblemente JSON pegado)
        if mime_data.hasText():
            text = mime_data.text().strip()
            if text:
                try:
                    json.loads(text)
                    return True
                except json.JSONDecodeError:
                    pass

        return False

    # ------------------------------------------------------------------
    # Procesamiento de drop
    # ------------------------------------------------------------------

    def handle_drop(self, mime_data: QMimeData, target_x: int = 0, target_y: int = 0, target_z: int = 7) -> dict[str, Any]:
        """Procesa un evento de drop y pega el contenido en el viewport.

        Args:
            mime_data: Los datos MIME del evento de drop.
            target_x, target_y, target_z: Coordenadas objetivo en el viewport.

        Returns:
            Dict con resultado de la operación.
        """
        if not self.can_handle_mime_data(mime_data):
            return {'ok': False, 'error': 'No se pudo manejar los datos del drop'}

        try:
            # Intentar procesar URLs (archivos)
            if mime_data.hasUrls():
                for url in mime_data.urls():
                    if url.isLocalFile():
                        local_path = url.toLocalFile()
                        ext = os.path.splitext(local_path)[1].lower()
                        if ext in SUPPORTED_EXTENSIONS:
                            result = self._process_file_drop(local_path, target_x, target_y, target_z)
                            if result.get('ok'):
                                return result

            # Intentar procesar texto plano (JSON)
            if mime_data.hasText():
                text = mime_data.text().strip()
                if text:
                    try:
                        data = json.loads(text)
                        result = self._process_json_data(data, target_x, target_y, target_z)
                        if result.get('ok'):
                            return result
                    except json.JSONDecodeError:
                        pass

            return {'ok': False, 'error': 'No se pudo procesar el contenido del drop'}

        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def _process_file_drop(self, file_path: str, target_x: int, target_y: int, target_z: int) -> dict[str, Any]:
        """Procesa un archivo .json o .otbm soltado en el viewport."""
        try:
            if file_path.lower().endswith('.json'):
                return self._process_json_file(file_path, target_x, target_y, target_z)
            elif file_path.lower().endswith('.otbm'):
                return self._process_otbm_file(file_path, target_x, target_y, target_z)
            else:
                return {'ok': False, 'error': f'Extensión no soportada: {file_path}'}
        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    def _process_json_file(self, file_path: str, target_x: int, target_y: int, target_z: int) -> dict[str, Any]:
        """Procesa un archivo JSON de House Builder."""
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            return {'ok': False, 'error': f'No se pudo leer el archivo JSON: {exc}'}

        return self._process_json_data(data, target_x, target_y, target_z)

    def _process_otbm_file(self, file_path: str, target_x: int, target_y: int, target_z: int) -> dict[str, Any]:
        """Procesa un archivo .otbm (formato de mapa de Tibia)."""
        # Los archivos .otbm requieren parseo especializado.
        # Por ahora, devolvemos un error informativo.
        return {
            'ok': False,
            'error': 'Archivos .otbm requieren conversión previa mediante House Builder. '
                     'Exporta como .json desde House Builder y vuelve a intentar.',
        }

    def _process_json_data(self, data: dict[str, Any], target_x: int, target_y: int, target_z: int) -> dict[str, Any]:
        """Procesa datos JSON de House Builder y los pega en el viewport."""
        fmt = data.get('format', '')

        # Convertir según el formato
        if fmt == 'house-builder-exchange':
            world = HouseBuilderAdapter.json_to_world(
                json.dumps(data), target_x, target_y, target_z
            )
        elif fmt == 'house-builder-clipboard':
            world = HouseBuilderAdapter.clipboard_snapshot_to_world(
                data, target_x, target_y, target_z
            )
        else:
            # Intentar como mundo directo de House Builder
            world = data

        # Convertir a TileState lista para pegar
        tile_states = HouseBuilderAdapter.world_to_tile_states(
            world, target_x, target_y, target_z
        )

        if not tile_states:
            return {'ok': False, 'error': 'No se encontraron tiles en el mundo'}

        # Crear ClipboardSnapshot y almacenar en el buffer
        entries = []
        for ts in tile_states:
            ce = ClipboardEntry(
                source_coord=TileCoord(0, 0, 0),
                relative_x=ts.coord.x - target_x,
                relative_y=ts.coord.y - target_y,
                relative_z=ts.coord.z - target_z,
                snapshot=TileStateSnapshot.from_tile_state(ts),
            )
            entries.append(ce)

        from time import time as _time
        metadata = None
        from workspace_core.editor.clipboard_engine import ClipboardMetadata
        metadata = ClipboardMetadata(
            created_at=_time(),
            origin=TileCoord(target_x, target_y, target_z),
            tile_count=len(entries),
            bounds=(target_x, target_y, target_z, target_x, target_y, target_z),
        )

        snapshot = ClipboardSnapshot(entries=tuple(entries), metadata=metadata)
        self._clipboard_buffer.store(snapshot)

        # Pegar en el motor certificado
        try:
            result = self.engine.paste_tile_states(
                snapshot.tile_states_for_target(TileCoord(target_x, target_y, target_z)),
            )

            if result.ok:
                return {
                    'ok': True,
                    'tiles_affected': getattr(result, 'tiles_affected', len(tile_states)),
                    'source': file_path if hasattr(self, '_current_file_path') else 'drop',
                }
            else:
                return {
                    'ok': False,
                    'error': getattr(result, 'blocker', 'Error desconocido al pegar'),
                }
        except Exception as exc:
            return {'ok': False, 'error': f'Error al pegar en el motor: {exc}'}

    # ------------------------------------------------------------------
    # Integración con el portapapeles de Windows
    # ------------------------------------------------------------------

    def copy_to_clipboard_from_hb_data(self, world_data: dict[str, Any]) -> bool:
        """Copia datos de House Builder al portapapeles de Windows."""
        if not _PYSIDE6_AVAILABLE:
            self._log('PySide6 no disponible - no se puede copiar al portapapeles de Windows')
            return False
        try:
            if not QApplication.instance():
                return False

            clipboard = QApplication.clipboard()
            if clipboard is None:
                return False

            mime_data = QMimeData()

            # Agregar como JSON
            json_text = json.dumps(world_data, ensure_ascii=False)
            mime_data.setText(json_text)

            # Agregar como aplicación/x-rme-house-builder para identificación
            mime_data.setData('application/x-rme-house-builder', json_text.encode('utf-8'))

            clipboard.setMimeData(mime_data)
            self._log('Datos de House Builder copiados al portapapeles de Windows')
            return True
        except Exception:
            return False

    def paste_from_clipboard_to_viewport(self, target_x: int = 0, target_y: int = 0, target_z: int = 7) -> dict[str, Any]:
        """Pega desde el portapapeles de Windows al viewport."""
        if not _PYSIDE6_AVAILABLE:
            return {'ok': False, 'error': 'PySide6 no disponible - no se puede pegar desde el portapapeles de Windows'}
        try:
            if not QApplication.instance():
                return {'ok': False, 'error': 'No hay aplicación Qt activa'}

            clipboard = QApplication.clipboard()
            if clipboard is None:
                return {'ok': False, 'error': 'No hay portapapeles disponible'}

            mime_data = clipboard.mimeData()
            return self.handle_drop(mime_data, target_x, target_y, target_z)

        except Exception as exc:
            return {'ok': False, 'error': str(exc)}

    # ------------------------------------------------------------------
    # Utilidades
    # ------------------------------------------------------------------

    def _log(self, text: str) -> None:
        print(f'[HouseBuilderDragDrop] {text}')

    def get_supported_extensions(self) -> set[str]:
        return set(SUPPORTED_EXTENSIONS)


# ------------------------------------------------------------------
# Funciones de conveniencia
# ------------------------------------------------------------------

_converter_handler: Optional[HouseBuilderDragDropHandler] = None


def get_drag_drop_handler(map_view: Any, engine: Any) -> HouseBuilderDragDropHandler:
    """Devuelve el manejador de drag-and-drop (singleton)."""
    global _converter_handler
    if _converter_handler is None:
        _converter_handler = HouseBuilderDragDropHandler(map_view, engine)
    return _converter_handler


def enable_drag_drop_on_viewport(map_view: Any, engine: Any) -> HouseBuilderDragDropHandler | None:
    """Habilita drag-and-drop en un MapView de RME.

    Conecta los eventos dragEnterEvent, dragMoveEvent, dropEvent del MapView
    con el manejador de House Builder.
    Requiere PySide6 disponible.
    """
    if not _PYSIDE6_AVAILABLE:
        print('[HouseBuilderDragDrop] PySide6 no disponible - drag-and-drop deshabilitado')
        return None

    handler = get_drag_drop_handler(map_view, engine)

    # Guardar los manejadores originales si existen
    original_drag_enter = map_view.dragEnterEvent
    original_drag_move = map_view.dragMoveEvent
    original_drop = map_view.dropEvent

    def drag_enter_event(event):
        if handler.can_handle_mime_data(event.mimeData()):
            event.acceptProposedAction()
        else:
            original_drag_enter(event)

    def drag_move_event(event):
        if handler.can_handle_mime_data(event.mimeData()):
            event.acceptProposedAction()
        else:
            original_drag_move(event)

    def drop_event(event):
        if handler.can_handle_mime_data(event.mimeData()):
            pos = event.position()
            result = handler.handle_drop(
                event.mimeData(),
                int(pos.x()) // 32,  # tile_x
                int(pos.y()) // 32,  # tile_y
                7,  # floor por defecto
            )
            if result.get('ok'):
                event.acceptProposedAction()
            else:
                event.ignore()
        else:
            original_drop(event)

    map_view.dragEnterEvent = drag_enter_event
    map_view.dragMoveEvent = drag_move_event
    map_view.dropEvent = drop_event

    return handler


if __name__ == '__main__':
    # Test básico sin Qt (solo verificar lógica de conversión)
    from rme_alpha.house_builder_adapter import HouseBuilderAdapter

    world = {
        'tiles': {
            (0, 0, 7): {'ground': 100, 'items': [200]},
            (1, 0, 7): {'ground': 100},
        }
    }

    snap = HouseBuilderAdapter.world_to_clipboard_snapshot(world, 10, 20, 7, 'Test')
    print('DragDrop handler creado correctamente')
    print(f'  Extensiones soportadas: {SUPPORTED_EXTENSIONS}')
    print(f'  Snapshot: {snap["tile_count"]} tiles')
    print('Módulo house_builder_dragdrop listo')
