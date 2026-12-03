from __future__ import annotations

from typing import Any

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QDockWidget,
    QGraphicsPixmapItem,
    QGraphicsRectItem,
    QGraphicsScene,
    QGraphicsView,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from workspace_core.editor.palette_models import PaletteEntry
from workspace_core.interfaces import ICoreEngine, SpriteEntry, TilesetEntry
from widgets.brush_state import BrushState
from widgets.sprite_pixmap import pixmap_from_sprite_ref

from i18n import tr

CELL_SIZE = 48
ICON_SIZE = 32
CELL_MARGIN = 4
COLUMNS = 5


class _SpriteCell(QGraphicsRectItem):
    def __init__(
        self,
        entry: PaletteEntry,
        rect: QRectF,
        brush_state: BrushState,
        null_mode: bool,
        palette_manager: Any | None = None,
    ) -> None:
        super().__init__(rect)
        self.entry = entry
        self.sprite = entry.sprite or SpriteEntry(entry.id, entry.name, entry.tileset, entry.icon_ref)
        self._brush_state = brush_state
        self._palette_manager = palette_manager
        self._selected = False

        self.setBrush(QBrush(QColor("#242923")) if null_mode else QBrush(QColor("#1d211f")))
        self.setPen(QPen(QColor("#2b2b2b"), 1))
        self.setAcceptHoverEvents(True)
        tooltip = entry.tooltip or entry.name
        if entry.diagnostics:
            tooltip = f"{tooltip}\nDiagnostics: {'; '.join(entry.diagnostics)}"
        self.setToolTip(tooltip)

        pixmap = pixmap_from_sprite_ref(entry.icon_ref)
        self._image: QGraphicsPixmapItem | None = None
        self._frames: tuple[QPixmap, ...] = ()
        if pixmap and not pixmap.isNull():
            scaled = pixmap.scaled(ICON_SIZE, ICON_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self._image = QGraphicsPixmapItem(scaled, self)
            self._image.setPos(
                rect.x() + (rect.width() - scaled.width()) / 2,
                rect.y() + (rect.height() - scaled.height()) / 2,
            )
        elif not null_mode:
            self.setToolTip(f"{self.toolTip()}\nIcon unavailable from official assets")

    def set_anim_frames(self, frames: tuple[QPixmap, ...]) -> None:
        """Frames del icono animado (paridad RME); vacío = estático."""
        self._frames = tuple(frames)

    def show_anim_frame(self, index: int) -> None:
        if not self._frames or self._image is None:
            return
        frame = self._frames[index % len(self._frames)]
        if frame is None or frame.isNull():
            return
        scaled = frame.scaled(ICON_SIZE, ICON_SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        rect = self.rect()
        self._image.setPixmap(scaled)
        self._image.setPos(
            rect.x() + (rect.width() - scaled.width()) / 2,
            rect.y() + (rect.height() - scaled.height()) / 2,
        )

    def mousePressEvent(self, event) -> None:
        self.select_entry()
        super().mousePressEvent(event)

    def select_entry(self) -> None:
        if self._palette_manager is not None:
            self._palette_manager.select_brush(self.entry.id, self.entry)
        self._brush_state.set_palette_entry(self.entry)
        self._selected = True
        self.setPen(QPen(QColor("#ffcc00"), 2))

    def hoverEnterEvent(self, event) -> None:
        self.setPen(QPen(QColor("#ffcc00"), 2))
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        if not self._selected:
            self.setPen(QPen(QColor("#2b2b2b"), 1))
        super().hoverLeaveEvent(event)


class SpriteGridDock(QDockWidget):
    def __init__(
        self,
        engine: ICoreEngine,
        brush_state: BrushState,
        parent: QWidget | None = None,
        palette_manager: Any | None = None,
    ) -> None:
        super().__init__("Sprite Grid", parent)
        self.setObjectName("dock_sprite_grid")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setMinimumWidth(240)
        self.setMaximumWidth(380)

        self._engine = engine
        self._brush_state = brush_state
        self._palette_manager = palette_manager

        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        self._title_label = QLabel(tr("select_tileset_prompt"))
        layout.addWidget(self._title_label)

        self.scene = QGraphicsScene(self)
        self.view = QGraphicsView(self.scene, container)
        self.view.setRenderHint(QPainter.Antialiasing)
        self.view.setDragMode(QGraphicsView.NoDrag)
        self.view.setMinimumHeight(260)
        layout.addWidget(self.view)

        self.setWidget(container)

        self._brush_state.tileset_changed.connect(self._on_tileset_changed)
        # Previews animados (paridad RME): un solo timer por dock.
        self._cells: list[_SpriteCell] = []
        self._anim_cycle = 0
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(150)
        self._anim_timer.timeout.connect(self._advance_cell_animation)

    def _on_tileset_changed(self, tileset: TilesetEntry | None) -> None:
        self.scene.clear()
        self._cells.clear()
        self._anim_timer.stop()
        if tileset is None:
            self._title_label.setText(tr("select_tileset_prompt"))
            return

        self._title_label.setText(tileset.label)
        if not self.isVisible():
            return
        entries = self._entries_for_tileset(tileset)

        for index, entry in enumerate(entries):
            col = index % COLUMNS
            row = index // COLUMNS
            x = col * (CELL_SIZE + CELL_MARGIN)
            y = row * (CELL_SIZE + CELL_MARGIN)
            rect = QRectF(x, y, CELL_SIZE, CELL_SIZE)
            cell = _SpriteCell(
                entry,
                rect,
                self._brush_state,
                self._engine.get_status().mode == "Null",
                self._palette_manager,
            )
            self.scene.addItem(cell)
            self._cells.append(cell)
            self._register_cell_animation(cell, entry)

        rows = (len(entries) + COLUMNS - 1) // COLUMNS
        self.scene.setSceneRect(
            0,
            0,
            COLUMNS * (CELL_SIZE + CELL_MARGIN),
            max(1, rows) * (CELL_SIZE + CELL_MARGIN),
        )
        if any(cell._frames for cell in self._cells):
            self._anim_cycle = 0
            self._anim_timer.start()

    def _register_cell_animation(self, cell: _SpriteCell, entry: Any) -> None:
        """Cachea los frames del icono si la appearance anima (>1 frame)."""
        try:
            item_id = entry.item_id
            key = int(item_id) if item_id is not None else None
        except (TypeError, ValueError):
            key = None
        if key is None:
            return
        try:
            scene = getattr(self.parent(), "_scene", None)
            frames = tuple(scene.preview_icon_frames(key)) if scene is not None else ()
        except Exception:
            frames = ()
        if len(frames) > 1:
            cell.set_anim_frames(frames)

    def _advance_cell_animation(self) -> None:
        if not self.isVisible():
            return
        self._anim_cycle += 1
        advanced = False
        for cell in self._cells:
            if cell._frames:
                cell.show_anim_frame(self._anim_cycle)
                advanced = True
        if not advanced:
            self._anim_timer.stop()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._on_tileset_changed(self._brush_state.tileset)

    def _entries_for_tileset(self, tileset: TilesetEntry) -> list[PaletteEntry]:
        if self._palette_manager is not None:
            return self._palette_manager.sprite_grid()
        return [
            PaletteEntry(
                id=f"legacy:{sprite.tileset_id}:{sprite.id}",
                name=sprite.label,
                category="terrain",
                tileset=sprite.tileset_id,
                item_id=int(sprite.id) if str(sprite.id).isdigit() else None,
                icon_ref=sprite.sprite_ref,
                tooltip=sprite.label,
                sprite=sprite,
            )
            for sprite in self._engine.ep.get_sprites(tileset.id)
        ]
