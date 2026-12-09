# rme_alpha/house_builder_dock.py
# Panel flotante (dock) para integracion de House Builder con RME Alpha AI.
#
# Permite:
#   - Lanzar House Builder como proceso externo
#   - Importar archivos JSON generados por House Builder
#   - Copiar casas al portapapeles de RME (formato TileState)
#   - Pegar casas del portapapeles al viewport de RME
#   - Ver estadisticas de la casa actual

from __future__ import annotations

import json
import os
import subprocess
import sys
from time import time as _time
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rme_alpha.house_builder_adapter import HouseBuilderAdapter
from workspace_core.interfaces import CoreOperationResult, TileCoord, TileState
from workspace_core.editor.clipboard_engine import ClipboardBuffer, ClipboardSnapshot, ClipboardEntry, TileStateSnapshot


HB_DEFAULT_PATHS = [
    os.path.join(os.path.expanduser('~'), 'Desktop', 'House Builder'),
    os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        'House Builder',
    ),
]


class HouseBuilderDock(QDialog):
    """Panel flotante para integrar House Builder con RME Alpha AI."""

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle('House Builder -> RME')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(500, 400)
        self.setStyleSheet(
            "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
            "QLabel#hb_title { color:#edcc7a; font-size:18px; font-weight:700; }"
            "QLabel#notice_ok { color:#9fe6a0; }"
            "QLabel#notice_error { color:#ff9d6b; }"
            "QPushButton { background:#302a1d; border:1px solid #d2ad58; padding:8px 14px; border-radius:6px; text-align: center; }"
            "QPushButton:hover { background:#3d3524; }"
            "QPushButton:disabled { color:#68645d; border-color:#47402f; }"
            "QTextEdit { background:#141310; border:1px solid #47402f; border-radius:8px; padding:10px; font-family: Consolas, monospace; font-size:12px; }"
            "QSpinBox { background:#141310; border:1px solid #47402f; padding:4px; }"
            "QLabel { color:#c9c2b2; }"
        )

        self._hb_path: Optional[str] = None
        self._current_world: Optional[dict] = None
        self._clipboard_buffer = ClipboardBuffer()

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 12)
        root.setSpacing(8)

        # Header
        header = QHBoxLayout()
        title = QLabel('House Builder', self)
        title.setObjectName('hb_title')
        header.addWidget(title)
        header.addStretch(1)
        self.notice_label = QLabel('', self)
        self.notice_label.setAlignment(Qt.AlignCenter)
        header.addWidget(self.notice_label, 1)
        root.addLayout(header)

        # Botones principales
        btn_grid = QGridLayout()
        btn_grid.setSpacing(6)

        self.btn_launch = QPushButton('Lanzar House Builder', self)
        self.btn_launch.setToolTip('Abrir House Builder como aplicacion externa')
        self.btn_launch.clicked.connect(self._launch_house_builder)
        btn_grid.addWidget(self.btn_launch, 0, 0)

        self.btn_import = QPushButton('Importar JSON', self)
        self.btn_import.setToolTip('Cargar un archivo .json generado por House Builder')
        self.btn_import.clicked.connect(self._import_json)
        btn_grid.addWidget(self.btn_import, 0, 1)

        self.btn_copy = QPushButton('Copiar al Portapapeles', self)
        self.btn_copy.setToolTip('Copiar la casa actual al portapapeles de RME')
        self.btn_copy.setEnabled(False)
        self.btn_copy.clicked.connect(self._copy_to_clipboard)
        btn_grid.addWidget(self.btn_copy, 1, 0)

        self.btn_paste = QPushButton('Pegar al Viewport', self)
        self.btn_paste.setToolTip('Pegar la casa del portapapeles en el mapa actual')
        self.btn_paste.clicked.connect(self._paste_to_viewport)
        self.btn_paste.setEnabled(False)
        btn_grid.addWidget(self.btn_paste, 1, 1)

        root.addLayout(btn_grid)

        # Ruta de House Builder
        path_row = QHBoxLayout()
        path_row.addWidget(QLabel('Ruta de HB:', self))
        self.hb_path_edit = QLineEdit(self)
        self.hb_path_edit.setPlaceholderText('Ruta a la carpeta de House Builder')
        self.hb_path_edit.textChanged.connect(self._on_path_changed)
        path_row.addWidget(self.hb_path_edit)
        self.btn_browse = QPushButton('Examinar...', self)
        self.btn_browse.clicked.connect(self._browse_hb_path)
        path_row.addWidget(self.btn_browse)
        root.addLayout(path_row)

        # Estadisticas
        root.addWidget(QLabel('Estadisticas de la casa:', self))
        self.stats_text = QTextEdit(self)
        self.stats_text.setReadOnly(True)
        self.stats_text.setMaximumHeight(120)
        self.stats_text.setPlainText('Ninguna casa cargada')
        root.addWidget(self.stats_text)

        # Log
        root.addWidget(QLabel('Log:', self))
        self.log_text = QTextEdit(self)
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(100)
        self.log_text.setPlainText('')
        root.addWidget(self.log_text)

        # Boton cerrar
        close_row = QHBoxLayout()
        close_row.addStretch(1)
        self.btn_close = QPushButton('Cerrar', self)
        self.btn_close.clicked.connect(self.close)
        close_row.addWidget(self.btn_close)
        root.addLayout(close_row)

        # Detectar ruta de House Builder
        self._detect_hb_path()

    # ------------------------------------------------------------------
    # Metodos internos
    # ------------------------------------------------------------------

    def _notice(self, text: str, ok: bool = True):
        self.notice_label.setText(text)
        self.notice_label.setObjectName('notice_ok' if ok else 'notice_error')
        self.notice_label.style().unpolish(self.notice_label)
        self.notice_label.style().polish(self.notice_label)

    def _log(self, text: str):
        self.log_text.append(text)

    def _detect_hb_path(self):
        for p in HB_DEFAULT_PATHS:
            if p and os.path.isdir(p):
                self._hb_path = p
                self.hb_path_edit.setText(p)
                self._log(f'House Builder detectado: {p}')
                return
        self._log('House Builder no detectado automaticamente')

    def _on_path_changed(self):
        self._hb_path = self.hb_path_edit.text().strip() or None

    def _browse_hb_path(self):
        chosen = QFileDialog.getExistingDirectory(
            self,
            'Seleccionar carpeta de House Builder',
            self.hb_path_edit.text() or '',
        )
        if chosen:
            self.hb_path_edit.setText(chosen)
            self._hb_path = chosen

    def _launch_house_builder(self):
        if not self._hb_path or not os.path.isdir(self._hb_path):
            self._notice('Ruta de House Builder no valida', ok=False)
            return
        main_py = os.path.join(self._hb_path, 'main.py')
        if not os.path.isfile(main_py):
            self._notice('main.py no encontrado en House Builder', ok=False)
            return
        try:
            subprocess.Popen(
                [sys.executable, main_py],
                cwd=self._hb_path,
            )
            self._log(f'Lanzando House Builder: {main_py}')
            self._notice('House Builder lanzado')
        except Exception as exc:
            self._notice(f'Error lanzando HB: {exc}', ok=False)

    def _import_json(self):
        fname, _ = QFileDialog.getOpenFileName(
            self,
            'Importar JSON de House Builder',
            '',
            'JSON files (*.json)',
        )
        if not fname:
            return
        try:
            with open(fname, 'r', encoding='utf-8') as f:
                data = json.load(f)

            # Detectar formato
            fmt = data.get('format', '')
            if fmt == 'house-builder-exchange':
                world = HouseBuilderAdapter.json_to_world(json.dumps(data))
            elif fmt == 'house-builder-clipboard':
                world = HouseBuilderAdapter.clipboard_snapshot_to_world(data)
            else:
                # Intentar como mundo directo
                world = data

            self._current_world = world
            stats = HouseBuilderAdapter.world_stats(world)
            self.stats_text.setPlainText(
                f"Tiles: {stats['tiles']}\n"
                f"Items: {stats['items']}\n"
                f"Pisos: {stats['floors']}\n"
                f"Bounds: {stats['bounds']}"
            )
            self.btn_copy.setEnabled(True)
            self._notice(f"Importado: {stats['tiles']} tiles")
            self._log(f"Importado {fname}: {stats['tiles']} tiles, {stats['items']} items")
        except Exception as exc:
            self._notice(f'Error importando: {exc}', ok=False)
            self._log(f'Error: {exc}')

    def _copy_to_clipboard(self):
        if not self._current_world:
            return
        try:
            snap = HouseBuilderAdapter.world_to_clipboard_snapshot(
                self._current_world,
                project_name=self._current_world.get('project_name', 'House Builder'),
            )

            # Convertir a ClipboardSnapshot de RME
            entries = []
            min_x, min_y, min_z = snap['bounds'][0], snap['bounds'][1], snap['bounds'][2]
            for entry in snap['entries']:
                ts = TileState(
                    coord=TileCoord(
                        entry['relative_x'] + min_x,
                        entry['relative_y'] + min_y,
                        entry['relative_z'] + min_z,
                    ),
                    ground_sprite=None,
                    item_count=len(entry['snapshot'].get('items', [])),
                    walkable=entry['snapshot'].get('ground_id') is not None,
                    ground_id=entry['snapshot'].get('ground_id'),
                    items=tuple(entry['snapshot'].get('items', [])),
                    flags=entry['snapshot'].get('flags', 0),
                )
                ce = ClipboardEntry(
                    source_coord=TileCoord(0, 0, 0),
                    relative_x=entry['relative_x'],
                    relative_y=entry['relative_y'],
                    relative_z=entry['relative_z'],
                    snapshot=TileStateSnapshot.from_tile_state(ts),
                )
                entries.append(ce)

            metadata = ClipboardMetadata(
                created_at=_time(),
                origin=TileCoord(min_x, min_y, min_z),
                tile_count=len(entries),
                bounds=tuple(snap['bounds']),
            )

            snapshot = ClipboardSnapshot(entries=tuple(entries), metadata=metadata)
            self._clipboard_buffer.store(snapshot)

            self.btn_paste.setEnabled(True)
            self._notice(f'Copiado al portapapeles: {len(entries)} tiles')
            self._log(f'Copiado {len(entries)} tiles al portapapeles')
        except Exception as exc:
            self._notice(f'Error copiando: {exc}', ok=False)

    def _paste_to_viewport(self):
        if self._clipboard_buffer.snapshot is None:
            self._notice('Portapapeles vacio', ok=False)
            return

        # Obtener el motor certificado y hacer paste en el mapa actual
        try:
            from workspace_core.services import WorkspaceServices
            from workspace_core.adapter import RMEAdapter

            # El paste se hace a traves del adapter certificado
            # Buscar el main window para acceder al motor
            mw = self.parent()
            while mw is not None and not hasattr(mw, '_engine'):
                mw = mw.parent()

            if mw is None or not hasattr(mw, '_engine'):
                self._notice('No se encontro el motor de RME', ok=False)
                return

            engine = mw._engine
            result = engine.paste_tile_states(
                self._clipboard_buffer.snapshot.tile_states_for_target(TileCoord(0, 0, 0)),
            )

            if result.ok:
                self._notice(f'Pegado en viewport: {result.tiles_affected} tiles')
                self._log(f'Pegado {result.tiles_affected} tiles en el viewport')
            else:
                self._notice(f'Error pegando: {result.blocker}', ok=False)
        except Exception as exc:
            self._notice(f'Error pegando: {exc}', ok=False)


if __name__ == '__main__':
    from PySide6.QtWidgets import QApplication
    app = QApplication(sys.argv)
    dlg = HouseBuilderDock()
    dlg.show()
    sys.exit(app.exec())
