"""
widgets/status_bar.py
========================
StatusBar equivalente en comportamiento a la barra de estado de RME
original, que típicamente muestra (de izquierda a derecha):
  - Posición del tile bajo el cursor (x, y, z)
  - Piso actual
  - Nivel de zoom
  - Brocha / herramienta activa
  - Estado del Core certificado (a la derecha, como indicador permanente)

Se actualiza reactivamente vía señales de MapView y BrushState — nunca
contiene lógica de negocio propia.
"""

from __future__ import annotations
from PySide6.QtWidgets import QStatusBar, QLabel, QSizePolicy
from PySide6.QtCore import Qt

from workspace_core.interfaces import ICoreEngine
from widgets.brush_state import BrushState


class RmeStatusBar(QStatusBar):
    def __init__(self, engine: ICoreEngine, brush_state: BrushState, parent=None) -> None:
        super().__init__(parent)
        self._engine = engine
        self._brush_state = brush_state

        self.position_label = QLabel("x: -, y: -, z: -")
        self.floor_label = QLabel("Piso: 0")
        self.zoom_label = QLabel("Zoom: 100%")
        self.brush_label = QLabel("Brocha: Sin brocha")
        self.tool_label = QLabel("Tool: brush")
        self.preview_label = QLabel("Preview: -")
        self.dirty_label = QLabel("Dirty: 0")
        self.tileset_label = QLabel("Tileset: -")
        self.selection_label = QLabel("Sel: 0")
        self.asset_label = QLabel("Assets: -")
        self.chunk_label = QLabel("Chunks: 0")
        self.render_label = QLabel("Render: -")
        self.map_label = QLabel("Mapa: -")
        self.validation_label = QLabel("Validacion: -")
        self.ai_label = QLabel("AI: idle")
        self.export_label = QLabel("Export: idle")
        self.core_label = QLabel(self._engine.engine_info())

        for label in (self.position_label, self.floor_label,
                      self.zoom_label, self.tool_label, self.brush_label,
                      self.preview_label, self.dirty_label, self.tileset_label,
                      self.selection_label, self.asset_label, self.chunk_label,
                      self.render_label,
                      self.map_label, self.validation_label, self.ai_label,
                      self.export_label):
            label.setMinimumWidth(0)
            label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            self.addWidget(label)

        self.core_label.setAlignment(Qt.AlignRight)
        self.core_label.setMinimumWidth(0)
        self.core_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.addPermanentWidget(self.core_label)

        self._brush_state.sprite_changed.connect(self._on_brush_changed)
        self._brush_state.tileset_changed.connect(self._on_brush_changed)
        self._brush_state.category_changed.connect(self._on_brush_changed)
        self.refresh_adapter_state()

    # -- slots conectados desde MainWindow a las señales de MapView --------
    def on_mouse_moved(self, x: int, y: int, floor: int) -> None:
        self.position_label.setText(f"x: {x}, y: {y}, z: {floor}")

    def on_floor_changed(self, floor: int) -> None:
        self.floor_label.setText(f"Piso: {floor}")

    def on_zoom_changed(self, zoom: float) -> None:
        self.zoom_label.setText(f"Zoom: {int(zoom * 100)}%")

    def on_selection_count_changed(self, count: int) -> None:
        self.selection_label.setText(f"Sel: {count}")

    def on_selection_state_changed(self, state) -> None:
        bounds = getattr(state, "bounds", None)
        count = getattr(state, "tile_count", len(getattr(state, "selected_tiles", ())))
        if bounds is None:
            self.selection_label.setText(f"Sel: {count}")
            return
        self.selection_label.setText(
            f"Sel: {count} ({bounds.min_x},{bounds.min_y}-{bounds.max_x},{bounds.max_y},z{bounds.floor})"
        )

    def on_render_stats_changed(self, stats: dict) -> None:
        self.render_label.setText(
            f"Render: {stats.get('tiles_rendered', 0)}t/{stats.get('chunks_loaded', 0)}c"
        )

    def on_tool_changed(self, tool: str) -> None:
        self.tool_label.setText(f"Tool: {tool}")

    def on_preview_changed(self, valid: bool, visible: bool) -> None:
        state = "ok" if valid else "invalid"
        self.preview_label.setText(f"Preview: {state if visible else '-'}")

    def on_dirty_chunks_changed(self, count: int) -> None:
        self.dirty_label.setText(f"Dirty: {count}")

    def on_move_state_changed(self, state) -> None:
        if hasattr(state, "ok"):
            self.preview_label.setText(f"Move: {'ok' if state.ok else 'invalid'}")
            return
        dx = getattr(state, "dx", 0)
        dy = getattr(state, "dy", 0)
        dz = getattr(state, "dz", 0)
        valid = getattr(state, "valid", False)
        self.preview_label.setText(f"Move: {dx},{dy},{dz} {'ok' if valid else 'invalid'}")

    def on_clipboard_state_changed(self, state) -> None:
        if hasattr(state, "ok"):
            self.preview_label.setText(f"Clipboard: {'ready' if state.ok else 'invalid'}")
            return
        count = getattr(state, "tile_count", 0)
        dx = getattr(state, "dx", 0)
        dy = getattr(state, "dy", 0)
        dz = getattr(state, "dz", 0)
        valid = getattr(state, "valid", False)
        self.preview_label.setText(f"Paste: {count} {dx},{dy},{dz} {'ok' if valid else 'invalid'}")

    def on_transform_state_changed(self, state) -> None:
        if hasattr(state, "ok"):
            self.preview_label.setText(f"Transform: {'ok' if state.ok else 'invalid'}")
            return
        mode = getattr(getattr(state, "mode", None), "value", getattr(state, "mode", "-"))
        count = getattr(state, "tile_count", 0)
        valid = getattr(state, "valid", False)
        self.preview_label.setText(f"Transform: {mode} {count} {'ok' if valid else 'invalid'}")

    def on_delete_state_changed(self, state) -> None:
        if hasattr(state, "ok"):
            self.preview_label.setText(f"Delete: {'ok' if state.ok else 'invalid'}")
            return
        request = getattr(state, "request", None)
        mode = getattr(getattr(request, "mode", None), "value", "-")
        count = getattr(state, "tile_count", 0)
        skipped = len(getattr(state, "skipped_coords", ()))
        valid = getattr(state, "valid", False)
        self.preview_label.setText(f"Delete: {mode} {count}/{skipped} {'ok' if valid else 'invalid'}")

    def _on_brush_changed(self, _payload=None) -> None:
        self.brush_label.setText(f"Brocha: {self._brush_state.active_brush_label()}")
        tileset = self._brush_state.tileset
        self.tileset_label.setText(f"Tileset: {tileset.label if tileset else '-'}")
        self.refresh_adapter_state()

    def refresh_adapter_state(self) -> None:
        status = self._engine.get_status()
        assets = self._engine.get_assets()
        asset_mode = "official" if assets.get("official_appearances") else "fallback"
        self.asset_label.setText(f"Assets: {asset_mode}")
        self.chunk_label.setText(f"Chunks: {status.chunks_loaded}")
        self.map_label.setText(
            f"Mapa: {status.map_size[0]}x{status.map_size[1]}"
        )
        self.validation_label.setText(f"Validacion: {status.validation_state}")
        self.ai_label.setText(f"AI: {status.ai_state}")
        self.export_label.setText(f"Export: {status.export_state}")
        blocker = f" | {status.blocker}" if status.blocker else ""
        self.core_label.setText(f"Core mode: {status.mode}{blocker}")
