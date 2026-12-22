"""
viewport/map_view.py
=======================
Viewport central dominante — equivalente conceptual a MapCanvas en RME
original. Es el widget central del QMainWindow (no un dock), tal como en
RME el canvas del mapa siempre domina el layout y los docks se organizan
alrededor de él.

Comportamiento replicado de RME:
  - Rueda del mouse -> zoom (Ctrl+rueda para zoom más fino, igual a RME)
  - Arrastrar con botón medio -> pan
  - Click izquierdo -> pintar con la brocha activa (delega en MapScene)
  - Ctrl+click izquierdo -> borrar con la brocha activa (igual a RME;
    la brocha sigue armada). Ctrl+click derecho tambien borra pero
    desarma la brocha al soltar, como el click derecho simple.
  - Mueve el mouse -> emite mouse_moved_on_tile para la StatusBar
  - Cambiar de piso (PageUp/PageDown) -> igual que RME (Floor +/-)
"""

from __future__ import annotations

import math
import os
from typing import Any

from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QGraphicsView,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QToolTip,
    QVBoxLayout,
    QSpinBox,
    QTextEdit,
    QComboBox,
)
from PySide6.QtGui import QPainter, QWheelEvent, QMouseEvent, QKeyEvent, QKeySequence
from PySide6.QtCore import Qt, Signal, QRectF, QSize, QTimer

from viewport.map_scene import MapScene, TILE_SIZE
from workspace_core.rendering.render_engine import CameraController
from workspace_core.interfaces import TileCoord
from app_theme import apply_popup_shadow

MIN_ZOOM = 0.25
MAX_ZOOM = 4.0
MIN_FLOOR = 0
MAX_FLOOR = 15


class MapView(QGraphicsView):
    mouse_moved_on_tile = Signal(int, int, int)  # x, y, floor
    zoom_changed = Signal(float)
    floor_changed = Signal(int)
    selection_count_changed = Signal(int)
    visible_bounds_changed = Signal(object)
    input_state_changed = Signal(object)

    def __init__(self, scene: MapScene, parent=None) -> None:
        super().__init__(scene, parent)
        self._map_scene = scene
        self._zoom = 1.0
        self._floor = scene.current_floor
        self._semantic_selector_enabled = False
        self._semantic_drag_start: tuple[int, int] | None = None
        self._semantic_selection: tuple[TileCoord, ...] = ()
        self.camera = CameraController(TILE_SIZE)
        self.camera.reset(self._floor, self._zoom)

        # Tibia sprites are pixel art. Antialiasing makes scaled tiles look
        # soft/flattened and costs substantially more on large OTBM maps.
        self.setRenderHints(QPainter.RenderHints())
        self.setOptimizationFlags(
            QGraphicsView.DontSavePainterState
            | QGraphicsView.DontAdjustForAntialiasing
        )
        self.setDragMode(QGraphicsView.NoDrag)
        self.setMouseTracking(True)
        self._gl_viewport_active = self._maybe_enable_gl_viewport()
        # QGraphicsView calcula los rects "sucios" de Smart/MinimalViewportUpdate
        # en coordenadas de vista antes de la transformacion del viewport; con un
        # QOpenGLWidget eso no esta garantizado a sobrevivir zoom/scroll sin perder
        # alineacion de subpixel (limitacion documentada de Qt). Eso es lo que
        # rompia las animaciones densas (mar, fields) y dejaba lineas negras al
        # navegar. FullViewportUpdate redibuja toda la pantalla visible en cada
        # paint -- sigue sin tocar nada fuera del viewport, solo deja de intentar
        # adivinar el rect parcial. Es el modo que Qt recomienda para viewports
        # OpenGL, y es tambien como redibuja RME su renderer GL nativo.
        self.setViewportUpdateMode(
            QGraphicsView.FullViewportUpdate
            if self._gl_viewport_active
            else QGraphicsView.SmartViewportUpdate
        )
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setFocusPolicy(Qt.StrongFocus)

        self._panning = False
        self._shift_selection_enabled = False
        self._pan_start = None
        self._selecting = False
        self._polygon_vertices: list[TileCoord] = []
        self._moving = False
        self._pasting = False
        self._painting = False
        self._batched_painting = False
        self._erasing = False
        self._clear_brush_after_erase = False
        self._has_document = False
        self._last_painted_tile: tuple[int, int] | None = None
        self._last_hover_tile: tuple[int, int, int] | None = None
        self._visible_refresh_suspended = False
        self._visible_refresh_timer = QTimer(self)
        self._visible_refresh_timer.setSingleShot(True)
        self._visible_refresh_timer.setInterval(16)
        self._visible_refresh_timer.timeout.connect(self._refresh_visible_region)

    @staticmethod
    def _gl_viewport_requested() -> bool:
        """GL viewport opt-out: active unless explicitly disabled.

        The GL build of the app ("RME Alpha GL") enables the GPU-backed
        viewport by default; RME_WORKSPACE_GL_VIEWPORT=0 restores raster.
        Any failure still falls back to raster untouched (see below).
        """
        raw = os.environ.get("RME_WORKSPACE_GL_VIEWPORT", "").strip().lower()
        # Raster is the stable default for laptops/integrated GPUs.  The
        # OpenGL path remains available as an explicit opt-in for machines
        # where it benchmarks better; FullViewportUpdate otherwise makes a
        # single animated tile repaint the complete visible scene.
        return raw in {"1", "true", "yes", "on"}

    def _maybe_enable_gl_viewport(self) -> bool:
        """Opt-in GPU-backed viewport experiment (RME_WORKSPACE_GL_VIEWPORT=1).

        Same scene, same items, same interactions — Qt moves pixmap
        compositing to the GPU. Any failure (missing driver, offscreen
        platform) falls back to the default raster viewport untouched.
        """
        if not self._gl_viewport_requested():
            return False
        try:
            from PySide6.QtOpenGLWidgets import QOpenGLWidget

            self.setViewport(QOpenGLWidget(self))
            return True
        except Exception:
            return False

    @property
    def gl_viewport_active(self) -> bool:
        return bool(getattr(self, "_gl_viewport_active", False))

    # -- zoom -------------------------------------------------------------
    def wheelEvent(self, event: QWheelEvent) -> None:
        angle = event.angleDelta().y()
        factor = 1.15 if angle > 0 else 1 / 1.15
        self.set_zoom(self._zoom * factor)

    def set_zoom(self, zoom: float) -> float:
        zoom = max(MIN_ZOOM, min(MAX_ZOOM, zoom))
        # Snap so a tile always spans a whole number of device pixels. A
        # fractional device width per tile (e.g. 31.7px or 32.15px, which
        # is exactly what an arbitrary float zoom or fitInView produces)
        # makes adjacent QGraphicsPixmapItems round to non-touching device
        # pixels along their shared edge -- a hairline black seam between
        # every tile row/column, independent of viewport update mode.
        pixels_per_tile = max(1, round(TILE_SIZE * zoom))
        zoom = pixels_per_tile / TILE_SIZE
        if zoom == self._zoom:
            return self._zoom
        self.resetTransform()
        self.scale(zoom, zoom)
        self._zoom = zoom
        self.camera.set_zoom(zoom)
        self.zoom_changed.emit(self._zoom)
        self._snap_view_to_pixels()
        self._refresh_visible_region()
        return self._zoom

    def _snap_view_to_pixels(self) -> None:
        """Keep tile edges on whole device pixels (paridad RME: sin costuras).

        set_zoom snaps the SCALE so a tile spans whole pixels, but pan /
        center / resize can still leave a fractional view TRANSLATION, which
        rounds adjacent tiles to non-touching pixels -- 1px black seams at
        any zoom, even back at 1.0. Nudging the scrollbars (whose units are
        viewport pixels) by the subpixel residue restores alignment; it is a
        no-op when already aligned, so re-entry from scrollContentsBy ends.
        """
        try:
            zoom = self.transform().m11()
            if not zoom:
                return
            top_left = self.mapToScene(self.viewport().rect().topLeft())
            fx, fy = top_left.x() * zoom, top_left.y() * zoom
            dx = math.floor(fx + 0.5) - fx
            dy = math.floor(fy + 0.5) - fy
            if abs(dx) < 1e-9 and abs(dy) < 1e-9:
                return
            horizontal = self.horizontalScrollBar()
            vertical = self.verticalScrollBar()
            # Scrollbar +1 moves content 1px left/up on screen, so the view
            # must move by the negative residue to land on whole pixels.
            horizontal.setValue(horizontal.value() - int(round(dx)))
            vertical.setValue(vertical.value() - int(round(dy)))
        except Exception:
            pass

    def reset_zoom(self) -> float:
        return self.set_zoom(1.0)

    def zoom_in(self) -> float:
        return self.set_zoom(self._zoom * 1.15)

    def zoom_out(self) -> float:
        return self.set_zoom(self._zoom / 1.15)

    # -- pintado / pan ------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MiddleButton:
            self._panning = True
            self._pan_start = event.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if event.button() == Qt.LeftButton:
            if self._map_scene.active_tool() == "export_selection":
                self._add_polygon_vertex(event.position())
                return
            # A new left gesture always terminates a previous secondary-button
            # erase gesture and removes its transient preview state.
            if self._erasing:
                self._erasing = False
                self._last_painted_tile = None
                self._map_scene.clear_brush_preview()
            if self._map_scene.active_tool() == "move":
                self._begin_move_at_view_pos(event.position())
            elif self._map_scene.active_tool() == "paste":
                self._begin_paste_at_view_pos(event.position())
            elif self._semantic_selector_enabled:
                self._begin_semantic_selection(event.position())
            elif (
                self._map_scene.active_tool() == "selection"
                or event.modifiers() & Qt.ShiftModifier
            ):
                # RME reserves Shift+left-drag for rectangular selection,
                # regardless of the currently selected brush.  Do this before
                # the normal paint path so Shift never paints a tile.
                self._begin_selection_at_view_pos(event.position(), self._event_modifiers(event))
            elif event.modifiers() & Qt.ControlModifier:
                # RME parity: Ctrl+left-click erases with the active brush
                # footprint. Momentary modifier: the brush stays armed
                # (unlike Ctrl+right-click, which disarms it on release).
                self._erasing = True
                self._clear_brush_after_erase = False
                self._last_painted_tile = None
                self._clear_selection_if_outside(event.position())
                self._erase_at_view_pos(event.position())
            else:
                # RME paints with plain left click.
                self._set_momentary_modifiers(self._event_modifiers(event))
                self._erasing = False
                self._painting = True
                self._batched_painting = self._map_scene.begin_paint_stroke()
                self._last_painted_tile = None
                self._clear_selection_if_outside(event.position())
                self._paint_at_view_pos(event.position())
            return
        if event.button() == Qt.RightButton:
            # RME parity: plain right-click opens the field context menu
            # (Cut/Copy/Paste/Delete/Copy Item Id/.../Properties/Browse
            # Field). QMenu closes itself on left-click or focus loss, so
            # no extra dismiss handling is needed. Ctrl+right keeps the
            # erase gesture for existing users.
            if self._painting:
                if self._batched_painting:
                    self._map_scene.commit_paint_stroke()
                self._painting = False
                self._batched_painting = False
                self._set_momentary_modifiers({})
            self._map_scene.clear_brush_preview()
            if event.modifiers() & Qt.ControlModifier:
                self._erasing = True
                self._clear_brush_after_erase = True
                self._last_painted_tile = None
                self._erase_at_view_pos(event.position())
                return
            # RME parity: right-click disarms the active brush, so the next
            # left click paints nothing until the user picks a brush again.
            self._map_scene.clear_active_brush()
            if self._semantic_selection:
                self._show_semantic_hud(event)
                return
            self._show_tile_context_menu(event)
            return
        super().mousePressEvent(event)

    def set_semantic_selector_enabled(self, enabled: bool) -> None:
        self._semantic_selector_enabled = bool(enabled)
        if not enabled:
            self._semantic_selection = ()
            self._map_scene.clear_semantic_selection_overlay()
        self.setCursor(Qt.CrossCursor if enabled else Qt.ArrowCursor)

    def _begin_semantic_selection(self, view_pos) -> None:
        scene_pos = self.mapToScene(view_pos.toPoint())
        self._semantic_drag_start = (int(scene_pos.x() // TILE_SIZE), int(scene_pos.y() // TILE_SIZE))
        self._semantic_selection = ()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._semantic_selector_enabled and self._semantic_drag_start is not None and event.buttons() & Qt.LeftButton:
            scene_pos = self.mapToScene(event.position().toPoint())
            x2, y2 = int(scene_pos.x() // TILE_SIZE), int(scene_pos.y() // TILE_SIZE)
            x1, y1 = self._semantic_drag_start
            self._semantic_selection = tuple(TileCoord(x, y, self._floor)
                                             for y in range(min(y1, y2), max(y1, y2) + 1)
                                             for x in range(min(x1, x2), max(x1, x2) + 1))
            self._map_scene.set_semantic_selection_overlay(self._semantic_selection)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self._semantic_drag_start is not None:
            self._semantic_drag_start = None
            return
        super().mouseReleaseEvent(event)

    def _show_semantic_hud(self, event: QMouseEvent) -> None:
        hud = QDialog(self, Qt.Popup | Qt.WindowTitleHint)
        hud.setWindowTitle("Área semántica · spawns")
        layout = QVBoxLayout(hud)
        layout.addWidget(QLabel(f"Área seleccionada: {len(self._semantic_selection)} tiles"))
        layout.addWidget(QLabel("Nivel objetivo:"))
        level = QSpinBox(hud)
        level.setRange(1, 5000)
        level.setValue(250)
        layout.addWidget(level)
        layout.addWidget(QLabel("Perfil de dificultad:"))
        preset = QComboBox(hud)
        preset.addItems(("easy", "balanced", "hard", "raid"))
        preset.setCurrentText("balanced")
        layout.addWidget(preset)
        analyze = QPushButton("Analizar monstruos y densidad", hud)
        layout.addWidget(analyze)
        preview_button = QPushButton("Generar preview visual", hud)
        layout.addWidget(preview_button)
        apply_button = QPushButton("Aplicar transacción", hud)
        apply_button.setEnabled(False)
        layout.addWidget(apply_button)
        output = QTextEdit(hud)
        output.setReadOnly(True)
        output.setPlainText("Indica un nivel y analiza el área. La colocación quedará bloqueada hasta pasar validación de accesibilidad.")
        layout.addWidget(output)
        def run_analysis() -> None:
            result = self._map_scene._services.analyze_spawn_area(
                self._semantic_selection, level.value(), preset.currentText()
            )
            if not result.ok:
                output.setPlainText(f"BLOQUEADO: {result.message}")
                return
            data = result.payload
            output.setPlainText(
                f"Nivel objetivo: {data['level']}\nPerfil: {data['preset']}\n"
                f"Tiles: {data['tiles']} · Transitables: {data['walkable']}\n"
                f"Bloqueados: {data['blocked']} · Ocupados: {data['occupied']}\n"
                f"Spawns sugeridos: {data['suggested_spawn_count']}\n"
                f"Accesibilidad: {data['accessibility']}\n\n"
                "La colocación permanece en preview hasta la validación final del Core."
            )
        analyze.clicked.connect(run_analysis)
        def run_preview() -> None:
            result = self._map_scene._services.suggest_monster_spawns(
                self._semantic_selection, level.value(), preset.currentText()
            )
            if not result.ok:
                output.setPlainText(f"PREVIEW BLOQUEADO: {result.message}")
                self._map_scene.clear_spawn_preview()
                return
            data = result.payload
            apply_button.setProperty("spawn_preview", tuple(data["preview"]))
            apply_button.setEnabled(bool(data["preview"]))
            self._map_scene.set_spawn_preview(tuple(data["preview"]))
            candidates = ", ".join(data["candidates"][:8])
            output.setPlainText(
                f"Candidatos del catálogo oficial:\n{candidates}\n\n"
                f"Posiciones preview: {len(data['preview'])}\n"
                f"Radio/respawn: según perfil {data['preset']}\n\n"
                "Preview activo. No se ha modificado el mapa."
            )
        preview_button.clicked.connect(run_preview)
        def apply_preview() -> None:
            preview = apply_button.property("spawn_preview") or ()
            result = self._map_scene._services.apply_monster_spawn_preview(preview)
            if result.ok:
                output.setPlainText(f"{result.message}. La transacción fue validada, aplicada y auditada.")
                self._map_scene.clear_spawn_preview()
                apply_button.setEnabled(False)
            else:
                output.setPlainText(f"APLICACIÓN BLOQUEADA: {result.message}")
        apply_button.clicked.connect(apply_preview)
        hud.adjustSize()
        hud.move(event.globalPosition().toPoint())
        hud.exec()

    def _show_tile_context_menu(self, event: QMouseEvent) -> None:
        scene_pos = self.mapToScene(event.position().toPoint())
        gx, gy = int(scene_pos.x() // TILE_SIZE), int(scene_pos.y() // TILE_SIZE)
        stack = self._map_scene.tile_stack_at(gx, gy)
        # RME parity: right-click acts on the tile under the cursor WITHOUT
        # changing the selection. Auto-selecting here painted a leftover
        # blue selection square after the menu closed.
        menu = self._build_tile_context_menu(gx, gy, stack)
        apply_popup_shadow(menu)
        menu.exec(event.globalPosition().toPoint())

    def set_has_document(self, has_document: bool) -> None:
        """RME parity: Cut/Copy work with a map open, no selection needed."""
        self._has_document = bool(has_document)

    def _run_tile_action(self, result) -> None:
        """Surface door/rotate failures; successes repaint via the scene."""
        try:
            ok = bool(getattr(result, "ok", False))
        except Exception:
            return
        if not ok:
            from PySide6.QtWidgets import QMessageBox

            QMessageBox.warning(
                self, "Tile action", str(getattr(result, "message", "Action failed"))
            )

    def _build_tile_context_menu(self, gx: int, gy: int, stack) -> QMenu:
        """Build the RME field menu for the tile under the cursor.

        Cut/Copy need an open document (RME menubar parity); Delete still
        needs a selection; item actions use the top item of the stack.
        """
        menu = QMenu(self)
        selection = self._map_scene.selection_state()
        has_selection = bool(getattr(selection, "selected_tiles", ()))
        has_clipboard = self._map_scene.clipboard_has_data()
        standard_actions = (
            ("Cut", "Ctrl+X", self.cut_selection),
            ("Copy", "Ctrl+C", self.copy_selection_to_clipboard),
            ("Copy Position", "", lambda: QApplication.clipboard().setText(
                f"{{x = {gx}, y = {gy}, z = {self._floor}}}"
            )),
            ("Paste", "Ctrl+V", lambda: self._paste_at_tile(gx, gy)),
            ("Delete", "Delete", lambda: (self.preview_delete(), self.commit_delete())),
        )
        for label, shortcut, callback in standard_actions:
            action = menu.addAction(label)
            if shortcut:
                action.setShortcut(QKeySequence(shortcut))
            action.triggered.connect(callback)
            if label in {"Cut", "Copy"}:
                action.setEnabled(self._has_document)
            elif label == "Delete":
                action.setEnabled(has_selection)
            elif label == "Paste":
                action.setEnabled(has_clipboard)
        menu.addSeparator()
        item_id = self._map_scene.top_item_id(stack)
        copy_id = menu.addAction("Copy Item Id")
        copy_id.setEnabled(item_id is not None)
        copy_id.triggered.connect(lambda: QApplication.clipboard().setText(str(item_id)))
        copy_name = menu.addAction("Copy Item Name")
        copy_name.setEnabled(item_id is not None)
        copy_name.triggered.connect(lambda: QApplication.clipboard().setText(self._map_scene.item_name(item_id)))
        menu.addSeparator()
        # RME MapPopupMenu::Update parity: Rotate (roteable only), then
        # Open/Close door, then the Select *brush family.
        rotate_fn = getattr(self._map_scene, "can_rotate_item", None)
        do_rotate = getattr(self._map_scene, "rotate_item_at", None)
        try:
            roteable = bool(callable(rotate_fn) and rotate_fn(item_id))
        except Exception:
            roteable = False
        if roteable and callable(do_rotate):
            rotate_action = menu.addAction("Rotate item")
            rotate_action.triggered.connect(
                lambda _checked=False: self._run_tile_action(do_rotate(gx, gy))
            )
        is_door_fn = getattr(self._map_scene, "is_door_item", None)
        door_open_fn = getattr(self._map_scene, "door_is_open", None)
        do_switch = getattr(self._map_scene, "switch_door_at", None)
        try:
            door = bool(callable(is_door_fn) and is_door_fn(item_id))
        except Exception:
            door = False
        if door and callable(do_switch):
            try:
                opened = callable(door_open_fn) and door_open_fn(item_id)
            except Exception:
                opened = False
            door_action = menu.addAction("Close door" if opened else "Open door")
            door_action.triggered.connect(
                lambda _checked=False: self._run_tile_action(do_switch(gx, gy))
            )
        if self._map_scene.can_select_raw_item(item_id):
            raw = menu.addAction("Select RAW")
            raw.triggered.connect(lambda: self._map_scene.select_raw_item(item_id))
        ground_id = getattr(stack, "ground_id", None)
        if self._map_scene.can_select_ground_brush(ground_id):
            ground = menu.addAction("Select Groundbrush")
            ground.triggered.connect(lambda: self._map_scene.select_ground_brush(ground_id))
        contextual_brushes = (
            ("Select Doodadbrush", ("doodad",)),
            ("Select Doorbrush", ("door",)),
            ("Select Wallbrush", ("wall", "wall decoration")),
            ("Select Carpetbrush", ("carpet",)),
            ("Select Tablebrush", ("table",)),
        )
        for label, brush_types in contextual_brushes:
            if self._map_scene.can_select_material_brush(item_id, brush_types):
                action = menu.addAction(label)
                action.triggered.connect(
                    lambda _checked=False, types=brush_types: self._map_scene.select_material_brush(item_id, types)
                )
        # RME parity: Select House arms the house tool when the tile
        # belongs to a house (MapCanvas::OnSelectHouseBrush).
        can_house = getattr(self._map_scene, "can_select_house", None)
        do_house = getattr(self._map_scene, "select_house", None)
        try:
            house_ok = bool(callable(can_house) and can_house(stack))
        except Exception:
            house_ok = False
        if house_ok and callable(do_house):
            house_action = menu.addAction("Select House")
            house_action.triggered.connect(
                lambda _checked=False: do_house(stack)
            )
        # RME parity: right-click on a placed creature offers Select Npc /
        # Select Monster (arms the entity brush with that creature's name).
        creature = None
        creature_of = getattr(self._map_scene, "creature_of", None)
        if callable(creature_of):
            try:
                creature = creature_of(stack)
            except Exception:
                creature = None
        if creature is not None:
            kind = str(creature.get("kind", "monster")).casefold()
            select_label = "Select Npc" if kind == "npc" else "Select Monster"
            can_select = getattr(self._map_scene, "can_select_creature_brush", None)
            select = getattr(self._map_scene, "select_creature_brush", None)
            if callable(can_select) and callable(select):
                try:
                    selectable = bool(can_select(creature))
                except Exception:
                    selectable = False
                if selectable:
                    select_action = menu.addAction(select_label)
                    select_action.triggered.connect(
                        lambda _checked=False, c=creature: select(c)
                    )
        menu.addSeparator()
        properties = menu.addAction("Properties", lambda: self._open_properties(gx, gy, stack, creature))
        properties.setEnabled(self._map_scene.stack_has_properties(stack))
        menu.addAction("Browse Field", lambda: self._browse_field(gx, gy, stack))
        return menu

    def _open_properties(self, gx: int, gy: int, stack, creature=None) -> None:
        """Route Properties to the creature dialog for NPC/monster tiles.

        Mirrors Remere's per-kind properties UI (Npc Properties: name, spawn
        interval, direction); plain tiles keep the existing tile-properties
        flow through request_properties_at.
        """
        if creature is None:
            creature_of = getattr(self._map_scene, "creature_of", None)
            if callable(creature_of):
                try:
                    creature = creature_of(stack)
                except Exception:
                    creature = None
        if creature is not None:
            self._creature_properties_dialog(gx, gy, stack, creature)
            return
        self._map_scene.request_properties_at(gx, gy)

    def _creature_properties_dialog(self, gx: int, gy: int, stack, creature) -> None:
        from PySide6.QtWidgets import QFormLayout, QLineEdit, QMessageBox

        kind = str(creature.get("kind", "monster")).casefold()
        is_npc = kind == "npc"
        title = "Npc Properties" if is_npc else "Monster Properties"
        name = str(creature.get("name") or "").strip()
        spawn = getattr(stack, "spawn", None)
        spawn = spawn if isinstance(spawn, dict) else None
        try:
            current_time = int(
                (spawn or {}).get("spawntime", creature.get("spawntime", 60)) or 60
            )
        except (TypeError, ValueError):
            current_time = 60
        current_time = min(3600, max(1, current_time))
        try:
            current_dir = int(creature.get("direction", creature.get("dir", 2)) or 0) % 4
        except (TypeError, ValueError):
            current_dir = 2

        dialog = QDialog(self)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        name_label = "Npc name" if is_npc else "Monster name"
        name_edit = QLineEdit(f'"{name}"' if name else "")
        name_edit.setReadOnly(True)
        form.addRow(name_label, name_edit)
        time_spin = QSpinBox(dialog)
        time_spin.setRange(1, 3600)
        time_spin.setValue(current_time)
        form.addRow("Spawn interval" if is_npc else "Spawn time", time_spin)
        direction_combo = QComboBox(dialog)
        direction_combo.addItems(["North", "East", "South", "West"])
        direction_combo.setCurrentIndex(current_dir)
        form.addRow("Direction", direction_combo)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dialog)
        layout.addWidget(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec() != QDialog.Accepted:
            return
        update = getattr(self._map_scene, "update_creature_properties", None)
        if not callable(update):
            return
        try:
            result = update(
                gx, gy,
                spawntime=int(time_spin.value()),
                direction=int(direction_combo.currentIndex()),
            )
        except Exception as exc:
            QMessageBox.warning(self, title, f"Could not update properties: {exc}")
            return
        if not getattr(result, "ok", False):
            QMessageBox.warning(self, title, str(getattr(result, "message", "Update failed")))

    def _paste_at_tile(self, x: int, y: int) -> None:
        preview = self._map_scene.begin_paste_preview_at(x, y)
        if getattr(preview, "valid", False):
            self._map_scene.commit_paste()

    def _browse_field(self, x: int, y: int, stack) -> None:
        # RME parity (browse_tile_window.cpp): rows top-first with the
        # item sprite drawn at 32px next to "id - name", ground last.
        from PySide6.QtGui import QIcon

        dialog = QDialog(self)
        dialog.setWindowTitle("Browse Field")
        dialog.resize(460, 380)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel(f"Position: x={x}, y={y}, z={self._floor}"))
        count_label = QLabel("", dialog)
        layout.addWidget(count_label)
        items = QListWidget(dialog)
        items.setIconSize(QSize(32, 32))
        renderer = getattr(self._map_scene, "_tile_renderer", None)
        rows: list[tuple[int, bool]] = []  # (item_id, is_ground) parallel to rows

        def _coerce_id(value: Any) -> int | None:
            if isinstance(value, int):
                raw = value
            elif isinstance(value, dict):
                raw = value.get("id") or value.get("item_id") or value.get("itemid")
            else:
                raw = (getattr(value, "id", None) or getattr(value, "item_id", None)
                       or getattr(value, "itemid", None) or value)
            try:
                return int(raw)
            except (TypeError, ValueError):
                return None

        def _refresh() -> None:
            rows.clear()
            items.clear()
            stack_now = self._map_scene.tile_stack_at(x, y)
            values = list(tuple(getattr(stack_now, "items", ()) or ()))
            ground_now = getattr(stack_now, "ground_id", None)
            # Top of the stack first (RME iterates items rbegin->rend).
            ordered: list[tuple[Any, bool]] = [(value, False) for value in reversed(values)]
            if ground_now is not None:
                ordered.append((ground_now, True))
            for value, is_ground in ordered:
                item_id = _coerce_id(value)
                if item_id is None:
                    continue
                label = f"{item_id} - {self._map_scene.item_name(item_id)}"
                if is_ground:
                    label += " [ground]"
                list_item = QListWidgetItem(label, items)
                pixmap = self._browse_field_icon(renderer, item_id)
                if pixmap is not None and not pixmap.isNull():
                    list_item.setIcon(QIcon(pixmap.scaled(
                        32, 32, Qt.KeepAspectRatio, Qt.SmoothTransformation,
                    )))
                rows.append((item_id, is_ground))
            count_label.setText(f"Item count: {len(rows)}")

        _refresh()
        layout.addWidget(items)
        buttons = QDialogButtonBox(QDialogButtonBox.Close, parent=dialog)
        buttons.rejected.connect(dialog.reject)
        remove_btn = QPushButton("Remove", dialog)
        remove_btn.setToolTip("Remove the selected item from this tile")
        remove_btn.setEnabled(False)
        buttons.addButton(remove_btn, QDialogButtonBox.ActionRole)

        def _update_remove_enabled(row: int) -> None:
            remove_btn.setEnabled(
                0 <= row < len(rows) and not rows[row][1]
            )

        items.currentRowChanged.connect(_update_remove_enabled)

        def _remove_selected() -> None:
            row = items.currentRow()
            if not (0 <= row < len(rows)) or rows[row][1]:
                return
            result = self._map_scene.remove_item_from_tile(x, y, rows[row][0])
            if not getattr(result, "ok", False):
                QToolTip.showText(
                    remove_btn.mapToGlobal(remove_btn.rect().center()),
                    str(getattr(result, "message", "Remove failed")),
                    dialog,
                )
                return
            _refresh()

        remove_btn.clicked.connect(_remove_selected)
        layout.addWidget(buttons)
        dialog.exec()

    @staticmethod
    def _browse_field_icon(renderer, item_id: int):
        """First-frame sprite pixmap for one appearance, or None."""
        if renderer is None:
            return None
        try:
            resolver = getattr(renderer, "appearance_resolver", None)
            sprites = getattr(renderer, "sprite_resolver", None)
            if resolver is None or sprites is None:
                return None
            appearance = resolver.resolve(item_id)
            if appearance is None:
                return None
            sprite_ids = sprites.sprite_ids_for_appearance(appearance, 0, 0, 0, 0, 0)
            if not sprite_ids:
                return None
            return sprites.resolve_pixmap(sprite_ids[0])
        except Exception:
            return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        scene_pos = self.mapToScene(event.position().toPoint())
        gx = int(scene_pos.x() // TILE_SIZE)
        gy = int(scene_pos.y() // TILE_SIZE)
        # Paridad RME map_update (source/map_display.cpp:467-479): solo
        # recalcular tooltip/ghost al entrar en un tile distinto.
        hover_tile = (gx, gy, self._floor)
        map_update = hover_tile != self._last_hover_tile
        self._last_hover_tile = hover_tile
        self.mouse_moved_on_tile.emit(gx, gy, self._floor)
        # During a middle-button pan do not query the Core, show tooltips, or
        # rebuild brush previews on every mouse event. Scroll the already
        # rendered scene first and refresh visible chunks after the gesture.
        if self._panning and self._pan_start is not None:
            delta = event.position() - self._pan_start
            self._pan_start = event.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(delta.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(delta.y()))
            self._snap_view_to_pixels()
            self._schedule_visible_refresh()
            return
        if map_update and self._map_scene.render_option("show_tooltips"):
            stack = self._map_scene.tile_stack_at(gx, gy)
            ground_id = getattr(stack, "ground_id", None)
            item_ids = []
            for value in tuple(getattr(stack, "items", ()) or ()):
                if isinstance(value, dict):
                    item_ids.append(value.get("id") or value.get("item_id") or value.get("itemid"))
                else:
                    item_ids.append(getattr(value, "id", getattr(value, "item_id", getattr(value, "itemid", value))))
            if ground_id is not None or item_ids:
                parts = [f"Tile: {gx}, {gy}, {self._floor}"]
                if ground_id is not None:
                    parts.append(f"Ground: {ground_id} ({self._map_scene.item_name(ground_id)})")
                if item_ids:
                    parts.append("Items: " + ", ".join(str(item_id) for item_id in item_ids))
                QToolTip.showText(event.globalPosition().toPoint(), "\n".join(parts), self)
            else:
                QToolTip.hideText()
        if self._selecting:
            self._map_scene.update_selection_at(gx, gy)
        elif self._moving:
            self._map_scene.update_move_preview_at(gx, gy)
        elif self._pasting:
            self._map_scene.update_paste_preview_at(gx, gy)
        elif self._painting and event.buttons() & Qt.LeftButton:
            self._paint_at_tile(gx, gy)
        elif self._erasing and event.buttons() & (Qt.LeftButton | Qt.RightButton):
            self._erase_at_tile(gx, gy)
        elif map_update and self._map_scene.active_tool() not in ("selection", "move", "paste"):
            self._map_scene.update_brush_preview_at(gx, gy)

        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MiddleButton:
            self._panning = False
            self.setCursor(Qt.ArrowCursor)
            return
        if event.button() == Qt.LeftButton and self._selecting:
            state = self._map_scene.commit_selection()
            self._selecting = False
            self.selection_count_changed.emit(state.tile_count)
            return
        if event.button() == Qt.LeftButton and self._moving:
            self._map_scene.commit_move()
            self._moving = False
            return
        if event.button() == Qt.LeftButton and self._pasting:
            self._map_scene.commit_paste()
            self._pasting = False
            return
        if event.button() == Qt.LeftButton and self._painting:
            if self._batched_painting:
                self._map_scene.commit_paint_stroke()
            self._painting = False
            self._batched_painting = False
            self._last_painted_tile = None
            self._set_momentary_modifiers({})
            return
        if event.button() in (Qt.LeftButton, Qt.RightButton) and self._erasing:
            self._erasing = False
            self._last_painted_tile = None
            self._map_scene.clear_brush_preview()
            if event.button() == Qt.RightButton and self._clear_brush_after_erase:
                self._map_scene.clear_active_brush()
            self._clear_brush_after_erase = False
            return
        super().mouseReleaseEvent(event)

    def _cancel_transient_input(self) -> None:
        """Release editor gesture state when Qt loses the keyboard focus.

        Windows can deliver the mouse/key release to the window receiving
        focus after Alt-Tab.  Without this reset the editor believes Shift,
        Ctrl, or a mouse button is still held and the next application can
        appear to be affected by the previous gesture.
        """
        if self._painting and self._batched_painting:
            self._map_scene.commit_paint_stroke()
        self._painting = False
        self._batched_painting = False
        self._erasing = False
        self._selecting = False
        self._moving = False
        self._pasting = False
        self._panning = False
        self._clear_brush_after_erase = False
        self._last_painted_tile = None
        self._set_momentary_modifiers({})
        self._pan_start = None
        self._polygon_vertices.clear()
        self._map_scene.clear_brush_preview()
        # Some lightweight scene doubles (and external integrations) expose
        # brush preview cleanup but not the optional selection overlay.
        clear_selection_overlay = getattr(self._map_scene, "clear_selection_overlay", None)
        if callable(clear_selection_overlay):
            clear_selection_overlay()
        self.setCursor(Qt.ArrowCursor)
        self.input_state_changed.emit(self.input_state())

    def input_state(self) -> dict[str, object]:
        """Expose transient input state for the diagnostics HUD/status bar."""
        return {
            "focus": self.hasFocus(),
            "painting": self._painting,
            "erasing": self._erasing,
            "selecting": self._selecting,
            "moving": self._moving,
            "pasting": self._pasting,
            "panning": self._panning,
            "active_tool": self._map_scene.active_tool(),
        }

    def focusOutEvent(self, event) -> None:
        self._cancel_transient_input()
        super().focusOutEvent(event)

    def leaveEvent(self, event) -> None:
        # Do not leave a tile tooltip active while the pointer is moving from
        # the map toward a menu or dock; the native tooltip can otherwise
        # momentarily cover and delay menu hover transitions.
        QToolTip.hideText()
        self._last_hover_tile = None
        try:
            self._map_scene.clear_brush_preview()
        except Exception:
            pass
        super().leaveEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.LeftButton and self._map_scene.active_tool() == "export_selection":
            self._finish_polygon()
            return
        if event.button() == Qt.LeftButton and not (
            self._painting or self._erasing or self._selecting
            or self._moving or self._pasting or self._panning
        ):
            # Paridad RME: doble clic abre propiedades del tile (puertas con
            # action/unique/house id, niveles por action, texto). Falla cerrado
            # en vacio: sin stack con propiedades no se abre nada.
            request = getattr(self._map_scene, "request_properties_at", None)
            stack_fn = getattr(self._map_scene, "tile_stack_at", None)
            has_props = getattr(self._map_scene, "stack_has_properties", None)
            if callable(request) and callable(stack_fn):
                scene_pos = self.mapToScene(event.position().toPoint())
                gx = int(scene_pos.x() // TILE_SIZE)
                gy = int(scene_pos.y() // TILE_SIZE)
                stack = None
                try:
                    stack = stack_fn(gx, gy)
                except Exception:
                    stack = None
                if callable(has_props):
                    if has_props(stack):
                        request(gx, gy)
                else:
                    request(gx, gy)
                super().mouseDoubleClickEvent(event)
                return
        super().mouseDoubleClickEvent(event)

    def _add_polygon_vertex(self, view_pos) -> None:
        scene_pos = self.mapToScene(view_pos.toPoint())
        coord = TileCoord(int(scene_pos.x() // TILE_SIZE), int(scene_pos.y() // TILE_SIZE), self._floor)
        if not self._polygon_vertices or self._polygon_vertices[-1] != coord:
            self._polygon_vertices.append(coord)
        if len(self._polygon_vertices) >= 3:
            state = self._map_scene._selection_controller().select_polygon(tuple(self._polygon_vertices), self._floor)
            self._map_scene.set_selection_overlay(state.selected_tiles)
            self.selection_count_changed.emit(state.tile_count)

    def _finish_polygon(self) -> None:
        if len(self._polygon_vertices) >= 3:
            self._map_scene.commit_selection()
        else:
            self._map_scene.clear_selection()
        self._polygon_vertices.clear()

    def _clear_selection_if_outside(self, view_pos) -> None:
        """RME parity: a paint/erase click outside the selection drops it.

        Clicks inside the selection keep it (so Cut/Copy/Delete still apply
        right after painting). Selection gestures never reach here.
        """
        try:
            scene_pos = self.mapToScene(view_pos.toPoint())
            gx = int(scene_pos.x() // TILE_SIZE)
            gy = int(scene_pos.y() // TILE_SIZE)
            tiles = getattr(self._map_scene.selection_state(), "selected_tiles", ())
            if tiles and all(
                (tile.x, tile.y, tile.z) != (gx, gy, self._floor) for tile in tiles
            ):
                self.clear_selection()
        except Exception:
            pass

    def _paint_at_view_pos(self, view_pos) -> None:
        scene_pos = self.mapToScene(view_pos.toPoint())
        gx = int(scene_pos.x() // TILE_SIZE)
        gy = int(scene_pos.y() // TILE_SIZE)
        self._paint_at_tile(gx, gy)

    def _paint_at_tile(self, gx: int, gy: int) -> None:
        key = (gx, gy)
        if key == self._last_painted_tile:
            return
        if self._map_scene.paint_at(gx, gy):
            self._last_painted_tile = key

    def _erase_at_view_pos(self, view_pos) -> None:
        scene_pos = self.mapToScene(view_pos.toPoint())
        self._erase_at_tile(int(scene_pos.x() // TILE_SIZE), int(scene_pos.y() // TILE_SIZE))

    def _erase_at_tile(self, gx: int, gy: int) -> None:
        key = (gx, gy)
        if key == self._last_painted_tile:
            return
        if self._map_scene.erase_at(gx, gy):
            self._last_painted_tile = key

    def _begin_selection_at_view_pos(self, view_pos, modifiers: dict[str, bool] | None = None) -> None:
        scene_pos = self.mapToScene(view_pos.toPoint())
        self.begin_selection_at_tile(
            int(scene_pos.x() // TILE_SIZE),
            int(scene_pos.y() // TILE_SIZE),
            modifiers,
        )

    def _begin_move_at_view_pos(self, view_pos) -> None:
        scene_pos = self.mapToScene(view_pos.toPoint())
        self.begin_move_at_tile(
            int(scene_pos.x() // TILE_SIZE),
            int(scene_pos.y() // TILE_SIZE),
        )

    def _begin_paste_at_view_pos(self, view_pos) -> None:
        scene_pos = self.mapToScene(view_pos.toPoint())
        self.begin_paste_at_tile(
            int(scene_pos.x() // TILE_SIZE),
            int(scene_pos.y() // TILE_SIZE),
        )

    # -- pisos (igual comportamiento que RME: PageUp/PageDown) -------------
    @staticmethod
    def navigation_step_tiles(zoom: float, control_down: bool = False) -> int:
        """Return RME's keyboard pan step without coupling it to Qt events."""
        if control_down:
            return 10
        return 1 if math.isclose(float(zoom), 1.0, rel_tol=0.0, abs_tol=0.01) else 3

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key_Backspace:
            # Backspace is the global RME selection erase shortcut. It applies
            # only to a committed selection, never to an unfinished polygon.
            if self._map_scene.active_tool() == "export_selection" and self._polygon_vertices:
                self._polygon_vertices.clear()
                self.clear_selection()
                return
            state = self._map_scene.selection_state()
            if getattr(state, "selected_tiles", ()):
                self.preview_delete()
                self.commit_delete()
            return
        if event.key() in (Qt.Key_PageUp, Qt.Key_Plus):
            self.set_floor(self._floor - 1)
            return
        if event.key() in (Qt.Key_PageDown, Qt.Key_Minus):
            self.set_floor(self._floor + 1)
            return
        if event.matches(QKeySequence.Copy):
            self.copy_selection_to_clipboard()
            return
        if event.matches(QKeySequence.Cut):
            self.cut_selection()
            return
        if event.matches(QKeySequence.Paste):
            self._map_scene.set_active_tool("paste")
            return
        if event.key() == Qt.Key_Escape and self._map_scene.active_tool() == "move":
            self.cancel_move()
            return
        if event.key() == Qt.Key_Delete:
            self.preview_delete()
            self.commit_delete()
            return
        if event.key() == Qt.Key_Escape and self._map_scene.active_tool() == "paste":
            self.cancel_paste()
            return
        if event.key() == Qt.Key_Escape and self._map_scene.active_tool() == "export_selection":
            self._polygon_vertices.clear()
            self.clear_selection()
            return
        if event.key() == Qt.Key_Escape and self._map_scene.active_tool() == "selection":
            self.clear_selection()
            return
        if event.key() == Qt.Key_D and event.modifiers() & Qt.ControlModifier:
            # Deselect (plain D switches to the Doodad palette, as in RME).
            self.clear_selection()
            return
        if event.key() in (Qt.Key_Up, Qt.Key_Down, Qt.Key_Left, Qt.Key_Right):
            tiles = self.navigation_step_tiles(
                self._zoom,
                bool(event.modifiers() & Qt.ControlModifier),
            )
            distance = int(TILE_SIZE * tiles * self._zoom)
            horizontal = self.horizontalScrollBar()
            vertical = self.verticalScrollBar()
            if event.key() == Qt.Key_Up:
                vertical.setValue(vertical.value() - distance)
            elif event.key() == Qt.Key_Down:
                vertical.setValue(vertical.value() + distance)
            elif event.key() == Qt.Key_Left:
                horizontal.setValue(horizontal.value() - distance)
            else:
                horizontal.setValue(horizontal.value() + distance)
            self._snap_view_to_pixels()
            self._schedule_visible_refresh()
            return
        super().keyPressEvent(event)

    def set_floor(self, floor: int) -> None:
        floor = max(MIN_FLOOR, min(MAX_FLOOR, floor))
        if floor == self._floor:
            return
        self._floor = floor
        self._last_hover_tile = None
        self.camera.state.floor = floor
        self._map_scene.set_floor(floor)
        self._refresh_visible_region()
        self.floor_changed.emit(floor)

    def set_grid_visible(self, visible: bool) -> None:
        self._map_scene.set_grid_visible(visible)

    def fit_initial_region(self, bounds: tuple[int, int, int, int] | None = None) -> None:
        min_x, min_y, max_x, max_y = bounds or (0, 0, 64, 64)
        rect = QRectF(
            min_x * TILE_SIZE,
            min_y * TILE_SIZE,
            max(1, max_x - min_x) * TILE_SIZE,
            max(1, max_y - min_y) * TILE_SIZE,
        )
        self.fitInView(rect, Qt.KeepAspectRatio)
        fitted_zoom = self.transform().m11()
        # fitInView lands on an arbitrary fractional scale to fit the
        # aspect ratio exactly -- almost never a whole number of device
        # pixels per tile. Route it through set_zoom so the same
        # pixel-grid snap applies here too instead of leaving the raw
        # fitInView transform (and its seams) on the view.
        self.set_zoom(fitted_zoom)

    def visible_bounds(self) -> tuple[int, int, int, int]:
        viewport_rect = self.viewport().rect()
        top_left = self.mapToScene(viewport_rect.topLeft())
        bottom_right = self.mapToScene(viewport_rect.bottomRight())
        min_x = int(top_left.x() // TILE_SIZE)
        min_y = int(top_left.y() // TILE_SIZE)
        max_x = int(bottom_right.x() // TILE_SIZE) + 1
        max_y = int(bottom_right.y() // TILE_SIZE) + 1
        bounds = (min(min_x, max_x), min(min_y, max_y), max(min_x, max_x), max(min_y, max_y))
        self.camera.set_viewport_size(max(1, viewport_rect.width()), max(1, viewport_rect.height()))
        self.camera.center_on_tile((bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2, self._floor)
        return bounds

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        super().scrollContentsBy(dx, dy)
        self._snap_view_to_pixels()
        self._schedule_visible_refresh()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._snap_view_to_pixels()
        self._schedule_visible_refresh()

    def _schedule_visible_refresh(self) -> None:
        if not self._visible_refresh_suspended:
            self._visible_refresh_timer.start()

    def _refresh_visible_region(self) -> None:
        if self.scene() is self._map_scene and not self._visible_refresh_suspended:
            bounds = self.visible_bounds()
            self._map_scene.refresh_visible_bounds(bounds)
            self.visible_bounds_changed.emit(bounds)

    def suspend_visible_refresh(self, suspended: bool) -> None:
        self._visible_refresh_suspended = bool(suspended)
        if suspended:
            self._visible_refresh_timer.stop()
        else:
            self._schedule_visible_refresh()

    def set_brush_preview(self, coords) -> None:
        self._map_scene.set_brush_preview(tuple(coords))

    def clear_brush_preview(self) -> None:
        self._map_scene.clear_brush_preview()

    def update_brush_preview_at_tile(self, x: int, y: int) -> None:
        self._map_scene.update_brush_preview_at(x, y)

    def set_selection_overlay(self, coords) -> None:
        coords = tuple(coords)
        self._map_scene.set_selection_overlay(coords)
        self.selection_count_changed.emit(len(coords))

    def set_shift_selection_enabled(self, enabled: bool) -> None:
        self._shift_selection_enabled = bool(enabled)
        self._map_scene.set_shift_selection_export(self._shift_selection_enabled)

    def clear_selection_overlay(self) -> None:
        self._map_scene.clear_selection_overlay()
        self.selection_count_changed.emit(0)

    def begin_selection_at_tile(self, x: int, y: int, modifiers: dict[str, bool] | None = None):
        self._selecting = True
        state = self._map_scene.begin_selection_at(x, y, modifiers)
        self.selection_count_changed.emit(state.tile_count)
        return state

    def update_selection_at_tile(self, x: int, y: int):
        state = self._map_scene.update_selection_at(x, y)
        self.selection_count_changed.emit(state.tile_count)
        return state

    def commit_selection(self):
        state = self._map_scene.commit_selection()
        self._selecting = False
        self.selection_count_changed.emit(state.tile_count)
        return state

    def clear_selection(self):
        state = self._map_scene.clear_selection()
        self._selecting = False
        self.selection_count_changed.emit(0)
        return state

    def begin_move_at_tile(self, x: int, y: int):
        self._moving = True
        return self._map_scene.begin_move_at(x, y)

    def update_move_preview_at_tile(self, x: int, y: int):
        return self._map_scene.update_move_preview_at(x, y)

    def commit_move(self):
        result = self._map_scene.commit_move()
        self._moving = False
        return result

    def cancel_move(self):
        state = self._map_scene.cancel_move()
        self._moving = False
        return state

    def copy_selection_to_clipboard(self):
        return self._map_scene.copy_selection_to_clipboard()

    def cut_selection(self):
        result = self._map_scene.cut_selection()
        if result.ok:
            self.selection_count_changed.emit(0)
        return result

    def select_all_current_floor(self):
        state = self._map_scene.select_all_current_floor()
        self.selection_count_changed.emit(state.tile_count)
        return state

    def center_on_tile(self, x: int, y: int, floor: int | None = None) -> None:
        if floor is not None:
            self.set_floor(floor)
        # Keep the renderer camera synchronized with programmatic navigation,
        # not only with a subsequent visible-bounds refresh.
        self.camera.center_on_tile(x, y, self._floor)
        self.centerOn(x * TILE_SIZE + TILE_SIZE / 2, y * TILE_SIZE + TILE_SIZE / 2)
        self._snap_view_to_pixels()
        self._refresh_visible_region()

    def begin_paste_at_tile(self, x: int, y: int):
        self._pasting = True
        return self._map_scene.begin_paste_preview_at(x, y)

    def update_paste_preview_at_tile(self, x: int, y: int):
        return self._map_scene.update_paste_preview_at(x, y)

    def commit_paste(self):
        result = self._map_scene.commit_paste()
        self._pasting = False
        return result

    def cancel_paste(self):
        state = self._map_scene.cancel_paste()
        self._pasting = False
        return state

    def preview_transform(self, mode: str):
        return self._map_scene.preview_transform(mode)

    def commit_transform(self):
        return self._map_scene.commit_transform()

    def cancel_transform(self):
        return self._map_scene.cancel_transform()

    def preview_delete(self, mode: str | None = None):
        return self._map_scene.preview_delete(mode)

    def commit_delete(self):
        return self._map_scene.commit_delete()

    def cancel_delete(self):
        return self._map_scene.cancel_delete()

    def _set_momentary_modifiers(self, modifiers: dict[str, bool]) -> None:
        """Forward transient modifiers when the scene supports brush flags."""
        setter = getattr(self._map_scene, "set_momentary_modifiers", None)
        if callable(setter):
            setter(modifiers)

    @staticmethod
    def _event_modifiers(event: QMouseEvent) -> dict[str, bool]:
        modifiers = event.modifiers()
        return {
            "shift": bool(modifiers & Qt.ShiftModifier),
            "ctrl": bool(modifiers & Qt.ControlModifier),
            "alt": bool(modifiers & Qt.AltModifier),
        }

    @property
    def zoom(self) -> float:
        return self._zoom

    @property
    def floor(self) -> int:
        return self._floor
