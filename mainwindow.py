"""
mainwindow.py
===============
PMX-08 Full Agent Workspace Connection.
Ventana principal with full menu actions connected to all PMX-08 systems.

Architecture rule:
    UI -> Workspace Services -> CertifiedCoreAdapter -> Certified Core

The Core certified engine is injected from main.py via
workspace_core/adapter.py and never instantiated here directly.
"""

from __future__ import annotations
import logging
import os
import threading
import json
import time
import zipfile
from dataclasses import asdict, dataclass, field, is_dataclass
from pathlib import Path
from typing import Any
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QInputDialog,
    QDockWidget,
    QMainWindow,
    QTabBar,
    QToolBar,
    QVBoxLayout,
    QWidget,
    QMenu,
    QMessageBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QComboBox,
    QGroupBox,
    QLineEdit,
    QLabel,
    QPushButton,
    QTextBrowser,
)
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QColor
# Register QtNetwork meta-types before standalone HUD/widget discovery.
from PySide6 import QtNetwork as _QtNetwork
from PySide6.QtCore import QObject, Qt, QSettings, QRect, QSize, QThread, QTimer, Signal, Slot, QBuffer, QIODevice
from PySide6.QtWidgets import QGraphicsOpacityEffect
from PySide6.QtCore import QPropertyAnimation

from workspace_core.interfaces import ICoreEngine, TileCoord
from workspace_core.services import WorkspaceServices
from workspace_core.human_feedback_tracker import (
    get_human_feedback_tracker,
    ACTION_MANUAL_EDIT,
    ACTION_AI_UNDO_REJECTION,
)
from widgets.brush_state import BrushState
from widgets.status_bar import RmeStatusBar
from panels.terrain_palette import TerrainPaletteDock
from panels.tileset_palette import TilesetPaletteDock
from panels.sprite_grid import SpriteGridDock
from panels.diagnostics_console import DiagnosticsConsoleDock
from panels.layer_panel import LayerPanelDock
from panels.properties_panel import PropertiesPanelDock, TilePropertiesDialog
from panels.ai_dock import AiDock
from panels.selection_export_dock import SelectionExportDock
from panels.map_properties_panel import MapPropertiesPanelDock
from panels.towns_panel import TownsPanelDock
from panels.houses_panel import HousesPanelDock
from panels.spawns_panel import SpawnsPanelDock
from panels.npcs_panel import NpcsPanelDock
from rme_alpha.house_builder_dock import HouseBuilderDock
from panels.waypoints_panel import WaypointsPanelDock
from panels.zones_panel import ZonesPanelDock
from panels.coordinates_panel import CoordinatesPanelDock
from panels.goto_coordinates_dialog import GoToCoordinatesDialog
from panels.rme_palette_dock import RME_PALETTE_NAMES, RmePaletteDock
from panels.minimap_panel import MinimapDock
from panels.action_history_panel import ActionHistoryDock
from panels.mcp_control_dock import McpControlDock
from panels.cli_control_panel import CliControlPanel
from panels.cli_chat_panel import CliChatPanel
from panels.style_profile_panel import StyleProfilePanel
from style_profile import StyleProfileStore
from panels.generation_review_panel import GenerationReviewPanel
from panels.image_reference_dialog import ImageReferenceDialog
from panels.map_observation_inspector import MapObservationInspector
from i18n import LANGUAGES, language, set_language, register_language_listener, tr, translate_action_text, translate_message
from workspace_ipc import LocalIpcBridge
from workspace_core.live_delta_bus import LiveDeltaBus
from mcp_operations import set_active_services, inpaint_map_region
from viewport.map_scene import MapScene
from viewport.map_view import MapView


logger = logging.getLogger("rme_workspace.mainwindow")

LAYOUT_SETTINGS_PREFIX = "layout10"


@dataclass
class _MapTabRecord:
    """Estado por pestaña de mapa (paridad RME: un tab = un mapa vivo).

    El engine certificado es multi-doc: cada tab posee un doc_id cuyo mundo
    + historial undo/redo aparca y restaura el propio engine. El clipboard
    es service-level e inmutable, así que sobrevive al cambio de tab y
    permite copiar/pegar entre mapas.
    """

    tab_id: int
    name: str
    path: str | None = None
    doc_id: str | None = None  # documento en el engine (mundo + undo propios)
    pristine: bool = False  # new-map limpio, nunca editado (auto-cierre RME)
    dirty: bool = False
    document: Any = None  # MapDocument de workspace_core.editor
    view_state: dict[str, float] = field(default_factory=dict)  # floor/zoom/cx/cy


class AboutHud(QDialog):
    """Floating, non-modal product HUD for the Alpha identity and mission."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(560, 470)
        self.setStyleSheet(
            "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
            "QLabel#about_title { color:#edcc7a; font-size:24px; font-weight:700; }"
            "QLabel#about_creator { color:#edcc7a; font-size:15px; font-weight:600; }"
            "QTextBrowser { background:#1a1916; border:1px solid #47402f; border-radius:8px; padding:12px; }"
            "QPushButton { background:#302a1d; border:1px solid #d2ad58; padding:8px 22px; border-radius:6px; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        title = QLabel("🚀  RME Agente AI 1.0.0 Alpha")
        title.setObjectName("about_title")
        root.addWidget(title)
        subtitle = QLabel("El editor OpenTibia donde RME se encuentra con la inteligencia artificial")
        root.addWidget(subtitle)
        body = QTextBrowser()
        body.setOpenExternalLinks(True)
        body.setHtml(
            "<p>Una <b>versi\u00f3n temprana</b> de un editor de mapas para OpenTibia que "
            "fusiona la potencia de RME con inteligencia artificial.</p>"
            "<p><b>El objetivo</b> es evolucionar el flujo cl\u00e1sico de mapeo:</p>"
            "<ul><li>🤖 Asistente IA para generar y validar estructuras.</li>"
            "<li>🧠 Planner sem\u00e1ntico para biomas, casas, spawns y quests.</li>"
            "<li>✅ Validaci\u00f3n autom\u00e1tica de mapas OTBM y errores visuales.</li>"
            "<li>🎨 Brushes inteligentes y auto-bordeado.</li></ul>"
            "<p>Esta alpha est\u00e1 dise\u00f1ada para pruebas, retroalimentaci\u00f3n y mejora continua, "
            "acercando cada actualizaci\u00f3n a la calidad de un mapper humano experto.</p>"
            "<p><b>🛠 Tecnolog\u00edas</b><br>Python 3.10+ \u00b7 PySide6/Qt \u00b7 SQLite \u00b7 XML/JSON \u00b7 PyInstaller</p>"
        )
        root.addWidget(body, 1)
        creator = QLabel('Creado por <a href="https://github.com/ricker72">@Ricker72 \u00b7 Ricker72</a>')
        creator.setObjectName("about_creator")
        creator.setOpenExternalLinks(True)
        root.addWidget(creator)
        close = QPushButton("Cerrar")
        close.clicked.connect(self.close)
        root.addWidget(close, 0, Qt.AlignRight)
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        self._fade = QPropertyAnimation(effect, b"opacity", self)
        self._fade.setDuration(220)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fade.start()


class PrivacyHud(QDialog):
    """Floating, non-modal privacy HUD: local-first guarantees that sell trust.

    🔒 Contenido verificado contra el repo: trabajo 100% local (sin
    cuentas ni registro de usuarios), cero terceros/telemetría, modelos
    IA sin memoria persistente, claves solo en memoria/entorno/secret
    store (scripts/secret_guard.py + windows_secret_store.py) y binarios
    solo por GitHub Releases (gate 95 MiB).
    """

    TICKER = (
        "🔒 100% local · 0 cuentas · 0 registro de usuarios",
        "🚫 0 terceros · 0 telemetría · 0 tracking",
        "🤖 0 prompts guardados · la IA no memoriza",
        "🔑 0 claves en disco · solo memoria / entorno",
        "🛡️ cada build se audita con secret_guard",
        "📦 releases verificables con SHA-256",
    )
    ACCENTS = ("#edcc7a", "#7ce7f4", "#a8f07c", "#f4a7d7")

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(600, 520)
        self.setStyleSheet(
            "QDialog { background:#0e1420; border:2px solid #edcc7a; border-radius:14px; }"
            "QLabel#privacy_title { color:#edcc7a; font-size:26px; font-weight:800; }"
            "QLabel#privacy_ticker { color:#7ce7f4; font-size:14px; font-weight:700; "
            "background:#16202f; border:1px solid #2b3b52; border-radius:8px; padding:6px; }"
            "QTextBrowser { background:#131a26; border:1px solid #2b3b52; border-radius:10px; "
            "padding:12px; color:#e8eef6; font-size:14px; }"
            "QPushButton { background:#1d5c46; color:#ffffff; border:1px solid #7ce7f4; "
            "padding:9px 26px; border-radius:8px; font-size:14px; font-weight:700; }"
            "QPushButton:hover { background:#27a37c; border:1px solid #ffffff; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        self._title = QLabel("🛡️ Privacidad · Tus datos son solo tuyos")
        self._title.setObjectName("privacy_title")
        self._title.setAlignment(Qt.AlignCenter)
        root.addWidget(self._title)
        self._ticker = QLabel(self.TICKER[0])
        self._ticker.setObjectName("privacy_ticker")
        self._ticker.setAlignment(Qt.AlignCenter)
        root.addWidget(self._ticker)
        body = QTextBrowser()
        body.setOpenExternalLinks(False)
        body.setHtml(
            "<p>✨ <b>La promesa es simple:</b> lo que pasa en tu editor "
            "<b>se queda en tu editor</b>. Sin letra pequeña.</p>"
            "<p>🔒 <b>Tus datos se quedan contigo</b><br>"
            "RME Alpha AI trabaja <b>100% en local</b>: tus mapas, tus "
            "preferencias y tu base de conocimiento viven en tu PC. "
            "No hay cuentas, no hay registro y <b>no guardamos datos de "
            "usuarios</b>. 🙅</p>"
            "<p>🚫 <b>Cero terceros</b><br>"
            "La aplicación <b>no comparte datos con terceros</b>: sin "
            "telemetría, sin tracking, sin analítica escondida. 📵</p>"
            "<p>🤖 <b>IA que no memoriza</b><br>"
            "Los modelos de IA asistentes <b>no guardan tus mapas, prompts "
            "ni claves</b>: cada consulta es efímera y nada de lo que "
            "escribes entrena ni alimenta a nadie. 🧠💨</p>"
            "<p>🔑 <b>Tus claves a salvo</b><br>"
            "Las API keys viven <b>solo en memoria, variables de entorno o "
            "el almacén secreto del sistema</b> — nunca en código, logs, "
            "bases de datos ni builds. Cada empaquetado se audita con "
            "<b>secret_guard</b> antes de salir. ✅</p>"
            "<p>📦 <b>Distribución limpia y verificable</b><br>"
            "Los binarios viajan solo por <b>GitHub Releases con hash "
            "SHA-256</b>; el repositorio jamás recibe builds ni datos "
            "(gate canónico de 95&nbsp;MiB). 🔐</p>"
            "<p align='center'>💚 <b>Mapea tranquilo.</b> Nosotros cuidamos "
            "el resto. 🗺️✨</p>"
        )
        root.addWidget(body, 1)
        close = QPushButton("💚 ¡Entendido!")
        close.clicked.connect(self.close)
        root.addWidget(close, 0, Qt.AlignCenter)
        effect = QGraphicsOpacityEffect(self)
        self.setGraphicsEffect(effect)
        self._fade = QPropertyAnimation(effect, b"opacity", self)
        self._fade.setDuration(280)
        self._fade.setStartValue(0.0)
        self._fade.setEndValue(1.0)
        self._tick_index = 0
        self._accent_index = 0
        self._pulse = QTimer(self)
        self._pulse.setInterval(1600)
        self._pulse.timeout.connect(self._rotate_spotlight)
        self._pulse.start()

    def _rotate_spotlight(self) -> None:
        """Rota el titular destacado y el acento de color (efecto vivo)."""
        self._tick_index = (self._tick_index + 1) % len(self.TICKER)
        self._ticker.setText(self.TICKER[self._tick_index])
        self._accent_index = (self._accent_index + 1) % len(self.ACCENTS)
        color = self.ACCENTS[self._accent_index]
        self._title.setStyleSheet(f"color:{color}; font-size:26px; font-weight:800;")

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._fade.start()


class _MapOpenWorker(QObject):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, opener, path: str) -> None:
        super().__init__()
        self._opener = opener
        self._path = path

    @Slot()
    def run(self) -> None:
        try:
            self.completed.emit(self._opener(self._path))
        except Exception as exc:  # noqa: BLE001 - keep Qt alive on importer failures
            logger.exception("MAP_OPEN_WORKER_EXCEPTION path=%s", self._path)
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _ReferenceLearningWorker(QObject):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, root: str, path: str) -> None:
        super().__init__()
        self._root = root
        self._path = path

    @Slot()
    def run(self) -> None:
        try:
            from core.world_generator.reference_learning_tool import ReferenceLearningTool
            report = ReferenceLearningTool(self._root).scan(self._path)
            profile = report.get("profile", {})
            self.completed.emit({"map": report.get("map", ""), "sha256": profile.get("source_sha256", ""), "floors": profile.get("dimensions", {}).get("floor_count", 0)})
        except Exception as exc:  # noqa: BLE001 - learning never blocks editor
            logger.exception("REFERENCE_LEARNING_WORKER_EXCEPTION path=%s", self._path)
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class _InpaintWorker(QObject):
    """Worker que ejecuta inpaint_map_region en un hilo separado (no bloquea Qt)."""

    completed = Signal(object)
    failed = Signal(str)

    def __init__(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        z: int,
        prompt_hint: str,
        preserve_existing_structures: bool,
    ) -> None:
        super().__init__()
        self._x1 = x1
        self._y1 = y1
        self._x2 = x2
        self._y2 = y2
        self._z = z
        self._prompt_hint = prompt_hint
        self._preserve = preserve_existing_structures

    @Slot()
    def run(self) -> None:
        try:
            self.completed.emit(
                inpaint_map_region(
                    self._x1,
                    self._y1,
                    self._x2,
                    self._y2,
                    self._z,
                    self._prompt_hint,
                    self._preserve,
                )
            )
        except Exception as exc:  # noqa: BLE001 - keep Qt alive
            logger.exception("INPAINT_WORKER_EXCEPTION")
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class RmeWorkspaceMainWindow(QMainWindow):
    """Main window for RME Alpha AI."""

    viewport_analysis_completed = Signal(object)

    def __init__(self, engine: ICoreEngine) -> None:
        super().__init__()
        self._engine = engine
        self._settings = QSettings("Agente RME", "RME Workspace")
        self._configure_creature_environment()
        self._services = WorkspaceServices(engine)
        self._brush_state = BrushState()
        # --- Human-in-the-Loop feedback tracker (Fase 10) ---
        self._feedback_tracker = get_human_feedback_tracker()
        self._live_bus = LiveDeltaBus()
        self._untitled_counter = 0
        # Lua subcore (RME lua/ parity): sandboxed scripts with full
        # editor knowledge (brushes, materials, palettes, viewport, map).
        # View binding happens once the viewport exists (see _bind_lua_view).
        from workspace_core.lua.manager import LuaManager

        self._lua_manager = LuaManager(self._services, self._brush_state)
        self._lua_hud = None
        # Multi-mapa por tabs (paridad RME): tab_id estable en tabData +
        # registro por tab; solo el tab live reside en el engine.
        self._map_tabs: dict[int, _MapTabRecord] = {}
        self._next_tab_id = 0
        self._live_tab_id: int | None = None
        self._loading_previous_live: int | None = None
        self._loading_doc_id: str | None = None
        self._switching_tabs = False

        self.setWindowTitle("")
        self.setDockNestingEnabled(True)

        # --- Viewport central dominante ------------------------------------
        self._scene = MapScene(
            engine,
            self._brush_state,
            self,
            services=self._services,
            viewport_controller=self._services.editor.viewport_controller,
        )
        self._view = MapView(self._scene, self)
        self._lua_manager.bind_view(self._view.center_on_tile)
        self._document_tabs = QTabBar(self)
        self._document_tabs.setObjectName("map_document_tabs")
        self._document_tabs.setTabsClosable(True)
        self._document_tabs.setMovable(True)
        # QTabBar.expanding defaults to True: una sola pestaña se estira a
        # todo el ancho (paridad RME: tabs compactos por mapa, no título).
        self._document_tabs.setExpanding(False)
        self._document_tabs.setElideMode(Qt.ElideMiddle)
        self._document_tabs.tabCloseRequested.connect(self._close_document_tab)
        self._document_tabs.tabBarDoubleClicked.connect(self._rename_document_tab)
        self._document_tabs.currentChanged.connect(self._on_document_tab_changed)
        central = QWidget(self)
        central_layout = QVBoxLayout(central)
        central_layout.setContentsMargins(0, 0, 0, 0)
        central_layout.setSpacing(0)
        central_layout.addWidget(self._document_tabs)
        central_layout.addWidget(self._view, 1)
        self.setCentralWidget(central)

        # --- StatusBar --------------------------------------------------
        self._status_bar = RmeStatusBar(engine, self._brush_state, self)
        self.setStatusBar(self._status_bar)
        self._view.mouse_moved_on_tile.connect(
            self._status_bar.on_mouse_moved
        )
        self._view.zoom_changed.connect(self._status_bar.on_zoom_changed)
        self._view.floor_changed.connect(self._status_bar.on_floor_changed)
        self._view.input_state_changed.connect(self._on_input_state_changed)
        self._view.selection_count_changed.connect(
            self._status_bar.on_selection_count_changed
        )
        self._view.mouse_moved_on_tile.connect(
            self._services.editor.viewport_controller.set_hover_tile
        )
        self._view.zoom_changed.connect(
            self._services.editor.viewport_controller.set_zoom
        )
        self._view.floor_changed.connect(
            lambda _floor: self._status_bar.refresh_adapter_state()
        )
        self._view.floor_changed.connect(self._brush_state.set_floor)
        self._view.floor_changed.connect(
            lambda floor: self._minimap_dock.schedule_refresh(floor, self._view.visible_bounds())
        )
        self._scene.tile_painted.connect(
            lambda coord: self._on_tile_painted_human(coord)
        )
        self._scene.tile_painted.connect(
            lambda _coord: self._status_bar.refresh_adapter_state()
        )
        self._scene.selection_changed.connect(self._on_selection_changed)
        self._scene.move_changed.connect(self._status_bar.on_move_state_changed)
        self._scene.clipboard_changed.connect(self._status_bar.on_clipboard_state_changed)
        self._scene.transform_changed.connect(self._status_bar.on_transform_state_changed)
        self._scene.delete_changed.connect(self._status_bar.on_delete_state_changed)
        self._scene.document_mutated.connect(self._on_document_mutated)
        self._status_bar.on_zoom_changed(self._view.zoom)
        self._status_bar.on_floor_changed(self._view.floor)

        self._map_open_thread: QThread | None = None
        self._map_open_worker: _MapOpenWorker | None = None
        self._reference_learning_threads: list[QThread] = []
        self._reference_learning_inflight: set[str] = set()
        self._reference_learning_pending: dict[str, str] = {}
        self._goto_dialog: GoToCoordinatesDialog | None = None
        self._menus: dict[str, QMenu] = {}
        self._toolbar_groups: dict[str, QToolBar] = {}
        self._unsupported_actions: list[QAction] = []
        self._status_bar_toggle_action: QAction | None = None
        self._palette_actions: dict[str, QAction] = {}
        self._secondary_views: list[QMainWindow] = []
        self._position_history: list[tuple[int, int, int]] = []

        self._viewport_report: dict | None = None
        self._viewport_analysis_running = False
        self.viewport_analysis_completed.connect(self._on_viewport_analysis_completed)
        self._viewport_observer_timer = QTimer(self)
        self._viewport_observer_timer.setSingleShot(True)
        self._viewport_observer_timer.setInterval(850)
        self._viewport_observer_timer.timeout.connect(self._run_viewport_observer)
        # RME no reconstruye los paneles por tile pintado: RefreshView() está
        # limitado a HARD_REFRESH_RATE=200ms (source/map_display.cpp:157-164).
        self._shell_refresh_timer = QTimer(self)
        self._shell_refresh_timer.setSingleShot(True)
        self._shell_refresh_timer.setInterval(180)
        self._shell_refresh_timer.timeout.connect(self._refresh_shell_state)

        self._core_warmup_timer = QTimer(self)
        self._core_warmup_timer.setInterval(250)
        self._core_warmup_timer.timeout.connect(self._poll_core_initialization)

        self._setup_rme_docks()
        register_language_listener(self._on_language_changed)
        self._setup_rme_menus()
        self._setup_rme_toolbars()
        self._apply_rme_layout_constraints()
        self._restore_layout_state()
        if self.layout() is not None:
            self.layout().activate()
        self._set_initial_available_geometry()
        # Los metadata panels (paleta + criaturas ≈6s) se llenan al
        # core-ready (_poll_core_initialization los refresca); aquí solo el
        # estado ligero para que la primera ventana aparezca antes.
        self._refresh_shell_state(include_metadata=False)
        # Activate palettes and refresh metadata after the first event-loop
        # turn. Doing it inside the constructor blocks the first window frame
        # even when the Core itself has already loaded.
        QTimer.singleShot(0, self._poll_core_initialization)

    # -----------------------------------------------------------------
    # RME shell construction
    # -----------------------------------------------------------------
    def _setup_rme_docks(self) -> None:
        self._terrain_dock = TerrainPaletteDock(
            self._engine,
            self._brush_state,
            self,
            self._services.editor.palette_manager,
        )
        self._tileset_dock = TilesetPaletteDock(
            self._engine,
            self._brush_state,
            self,
            self._services.editor.palette_manager,
        )
        self._sprite_dock = SpriteGridDock(
            self._engine,
            self._brush_state,
            self,
            self._services.editor.palette_manager,
        )
        self._layers_dock = LayerPanelDock(self._engine, self)
        self._layers_dock.layer_visibility_changed.connect(self._set_layer_from_dock)
        self._properties_dock = PropertiesPanelDock(self._services, self)
        self._console_dock = DiagnosticsConsoleDock(self._engine, self)
        self._ai_dock = AiDock(self._services.ai, self)
        self._selection_export_dock = SelectionExportDock(self._services, self)
        self._selection_export_dock.setWindowTitle("Exportar selección")
        self._selection_export_dock.export_requested.connect(self._export_selection)
        self._selection_export_dock.tool_requested.connect(
            lambda: (self._scene.set_active_tool("export_selection"), self._view.setFocus())
        )
        self._ai_dock.preview_changed.connect(self._scene.set_ai_diff_overlay)
        self._ai_dock.preview_changed.connect(self._on_generation_review_diff)
        self._ai_dock.proposal_applied.connect(self._on_ai_proposal_applied)
        # MCP approvals use the same WorkspaceServices instance but do not
        # emit the AI dock's Qt signal.  Subscribe at the facade boundary so
        # every certified mutation invalidates the live scene.
        self._services.add_map_mutation_listener(self._on_ai_proposal_applied)
        self._ai_dock.approval_busy_changed.connect(self._on_ai_approval_busy_changed)
        self._ai_dock.proposal_rejected.connect(self._scene.clear_ai_diff_overlay)
        self._ai_dock.viewport_inspect_requested.connect(self._run_viewport_observer)
        self._ai_dock.viewport_review_requested.connect(self._review_viewport_with_ai)
        self._ai_dock.viewport_repair_requested.connect(self._stage_viewport_repairs)
        self._ai_dock.viewport_review_completed.connect(self._on_viewport_review_completed)
        self._ai_dock.visual_feedback_blocked.connect(self._on_visual_feedback_blocked)
        self._rme_palette_dock = RmePaletteDock(self._services, self._brush_state, self)
        self._scene.raw_item_selected.connect(self._reveal_raw_entry)
        self._scene.ground_brush_selected.connect(self._rme_palette_dock.select_ground_entry)
        self._scene.material_brush_selected.connect(self._rme_palette_dock.select_material_entry)
        self._scene.properties_requested.connect(self._show_selected_tile_properties)
        self._minimap_dock = MinimapDock(self._services, self)
        self._minimap_dock.position_requested.connect(self._view.center_on_tile)
        self._minimap_dock.floor_requested.connect(self.change_floor)
        self._view.visible_bounds_changed.connect(
            lambda bounds: self._minimap_dock.schedule_refresh(self._view.floor, bounds)
        )
        self._action_history_dock = ActionHistoryDock(self._services, self)
        self._mcp_control_dock = McpControlDock(self)
        self._cli_control_panel = CliControlPanel(self)
        self._cli_chat_panel = CliChatPanel(self._services, self)
        self._style_profile_store = StyleProfileStore(self._settings)
        self._style_profile_panel = StyleProfilePanel(self._style_profile_store, lambda: self._services.project.project_path, self)
        self._generation_review_panel = GenerationReviewPanel(self)
        self._generation_review_panel.block_selected.connect(self._scene.set_ai_review_block)
        self._generation_review_panel.approve_block_requested.connect(self._approve_generation_block)
        self._cli_chat_panel.style_profile_getter = lambda: self._style_profile_store.load(self._services.project.project_path)
        self._ipc_bridge = LocalIpcBridge(self._services)
        self._ipc_bridge_started = self._ipc_bridge.start()
        set_active_services(self._services)
        self._mcp_control_dock.set_ipc_state(self._ipc_bridge_started)
        self._mcp_control_dock.set_ipc_token(self._ipc_bridge.token if self._ipc_bridge_started else "")
        self._mcp_control_dock.set_metrics_source(self._ipc_bridge._server)
        self._action_history_dock.history_navigated.connect(self._on_history_navigated)
        self._coordinates_dock = CoordinatesPanelDock(self._services, self)
        self._map_properties_dock = MapPropertiesPanelDock(self._services, self)
        self._towns_dock = TownsPanelDock(self._services, self)
        self._towns_dock.position_requested.connect(self._go_to_town_position)
        self._houses_dock = HousesPanelDock(self._services, self)
        self._spawns_dock = SpawnsPanelDock(self._services, self)
        self._npcs_dock = NpcsPanelDock(self._services, self)
        self._waypoints_dock = WaypointsPanelDock(self._services, self)
        self._zones_dock = ZonesPanelDock(self._services, self)
        self._house_builder_dock = HouseBuilderDock(self)
        self._properties_dock.metadata_changed.connect(self._on_tile_metadata_changed)
        for dock in (
            self._towns_dock, self._houses_dock, self._spawns_dock,
            self._npcs_dock, self._zones_dock,
        ):
            dock.metadata_changed.connect(self._on_record_metadata_changed)
        self.addDockWidget(Qt.LeftDockWidgetArea, self._terrain_dock)
        self.addDockWidget(Qt.LeftDockWidgetArea, self._tileset_dock)
        self.addDockWidget(Qt.LeftDockWidgetArea, self._sprite_dock)
        self.addDockWidget(Qt.LeftDockWidgetArea, self._rme_palette_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._ai_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._selection_export_dock)
        # Export is a utility HUD, never part of the fixed/tabified workspace.
        # Opt-in: hidden at construction so it never pops over the splash
        # before the main window is shown (reopen via View/Selection menu).
        self._selection_export_dock.setFloating(True)
        self._selection_export_dock.resize(380, 300)
        self._selection_export_dock.hide()
        self.addDockWidget(Qt.RightDockWidgetArea, self._minimap_dock)
        # RME parity: the minimap is a detached floating HUD, never docked.
        # Opt-in: hidden at construction for the same reason (Shift+E).
        self._minimap_dock.setFloating(True)
        self._minimap_dock.resize(240, 320)
        self._minimap_dock.hide()
        self.addDockWidget(Qt.RightDockWidgetArea, self._action_history_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._mcp_control_dock)
        self._mcp_control_dock.setFloating(True)
        self._mcp_control_dock.resize(420, 620)
        self.addDockWidget(Qt.RightDockWidgetArea, self._layers_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._properties_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._coordinates_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._map_properties_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._towns_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._houses_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._spawns_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._npcs_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._waypoints_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._zones_dock)
        # House Builder is a floating QDialog HUD (like NPC Maker), not a
        # QDockWidget: it must not be passed to addDockWidget. It stays
        # hidden until opened from its menu action.
        self._house_builder_dock.hide()
        self.addDockWidget(Qt.BottomDockWidgetArea, self._console_dock)
        self.tabifyDockWidget(self._rme_palette_dock, self._terrain_dock)
        self.tabifyDockWidget(self._terrain_dock, self._tileset_dock)
        self.tabifyDockWidget(self._tileset_dock, self._sprite_dock)
        for dock in (
            self._minimap_dock,
            self._action_history_dock,
            self._mcp_control_dock,
            self._layers_dock,
            self._properties_dock,
            self._coordinates_dock,
            self._map_properties_dock,
            self._towns_dock,
            self._houses_dock,
            self._spawns_dock,
            self._npcs_dock,
            self._waypoints_dock,
            self._zones_dock,
        ):
            self.tabifyDockWidget(self._ai_dock, dock)
        self._rme_palette_dock.raise_()
        self._ai_dock.raise_()
        self._mcp_control_dock.hide()
        self._terrain_dock.hide()
        self._tileset_dock.hide()
        self._sprite_dock.hide()

    # -----------------------------------------------------------------
    # Menu / Toolbar construction
    # -----------------------------------------------------------------
    def _setup_rme_menus(self) -> None:
        menu_bar = self.menuBar()
        menu_bar.clear()

        file_menu = QMenu("&File", self)
        self._menus["File"] = file_menu
        menu_bar.addMenu(file_menu)
        self._act_new_project = self._make_action(
            "&New", "Ctrl+N", self.new_project
        )
        self._act_open_otbm = self._make_action(
            "&Open Map...", "Ctrl+O", self.open_otbm_dialog
        )
        self._act_save = self._make_action("&Save", "Ctrl+S", self.save_map)
        self._act_save_as = self._make_action("Save &As...", "Ctrl+Shift+S", self.save_map_as_dialog)
        self._act_export_otbm = self._make_action("&Export OTBM...", None, self.export_otbm_dialog)
        self._act_export_lua = self._make_action("Export &Lua...", None, self.export_lua_dialog)
        self._act_locate_assets = self._make_action("Locate Tibia &Assets...", None, self.locate_assets)
        self._act_preferences = self._make_action("&Preferences...", None, self._show_preferences)
        file_menu.addAction(self._act_new_project)
        file_menu.addAction(self._act_open_otbm)
        file_menu.addSeparator()
        file_menu.addAction(self._act_save)
        file_menu.addAction(self._act_save_as)
        file_menu.addSeparator()
        file_menu.addAction(self._act_export_otbm)
        file_menu.addAction(self._act_export_lua)
        file_menu.addSeparator()
        self._recent_menu = QMenu("Open Recent", self)
        file_menu.addMenu(self._recent_menu)
        self._update_recent_menu()
        file_menu.addSeparator()
        file_menu.addAction(self._act_locate_assets)
        self._act_asset_profiles = self._make_action("Asset &Profiles...", None, self._show_asset_profiles)
        file_menu.addAction(self._act_asset_profiles)
        self._act_reload_data = self._make_action("Reload Data Files", "F5", self._reload_data_files)
        file_menu.addAction(self._act_reload_data)
        file_menu.addAction(self._act_preferences)
        file_menu.addSeparator()
        self._act_close_document = self._make_action("&Close", "Ctrl+Q", self._close_current_document)
        file_menu.addAction(self._act_close_document)
        file_menu.addAction(self._make_action("E&xit", None, self.close))

        edit_menu = QMenu("&Edit", self)
        self._menus["Edit"] = edit_menu
        menu_bar.addMenu(edit_menu)
        self._undo_action = self._make_action("&Undo", "Ctrl+Z", self.undo)
        self._redo_action = self._make_action("&Redo", "Ctrl+Y", self.redo)
        self._act_cut = self._make_action("Cu&t", "Ctrl+X", self._view.cut_selection)
        self._act_copy = self._make_action("&Copy", "Ctrl+C", self._view.copy_selection_to_clipboard)
        self._act_paste = self._make_action("&Paste", "Ctrl+V", lambda: self._scene.set_active_tool("paste"))
        self._act_delete = self._make_action("&Delete", "Del", self._view.commit_delete)
        edit_menu.addAction(self._undo_action)
        edit_menu.addAction(self._redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self._act_cut)
        edit_menu.addAction(self._act_copy)
        edit_menu.addAction(self._act_paste)
        edit_menu.addAction(self._act_delete)
        edit_menu.addSeparator()
        border_options_menu = QMenu("Border Options", self)
        self._act_border_automagic = self._make_action(
            "Border Automagic", "A", self._toggle_border_automagic
        )
        self._act_border_automagic.setCheckable(True)
        automagic = self._settings.value("editor/border_automagic", True, type=bool)
        self._act_border_automagic.setChecked(automagic)
        # Applying this preference can initialize the brush catalog. Do not
        # pay that cost while QMenus are being constructed; the editor shell
        # must become visible first.
        QTimer.singleShot(
            0,
            lambda value=automagic: self._services.editor.set_border_automagic(value),
        )
        self._act_borderize_selection = self._make_action(
            "Borderize Selection", "Ctrl+B", self._borderize_selection
        )
        self._act_borderize_map = self._make_action("Borderize Map", None, self._borderize_map)
        self._act_randomize_selection = self._make_action(
            "Randomize Selection", None, self._randomize_selection
        )
        self._act_randomize_map = self._make_action("Randomize Map", None, self._randomize_map)
        for action in (
            self._act_border_automagic,
            self._act_borderize_selection,
            self._act_borderize_map,
            self._act_randomize_selection,
            self._act_randomize_map,
        ):
            border_options_menu.addAction(action)
        edit_menu.addMenu(border_options_menu)

        view_menu = QMenu("&View", self)
        self._menus["View"] = view_menu
        menu_bar.addMenu(view_menu)
        self._toolbars_menu = QMenu("Toolbars", self)
        view_menu.addMenu(self._toolbars_menu)
        self._act_zoom_in = self._make_action("Zoom &In", "Ctrl++", self._view.zoom_in)
        self._act_zoom_out = self._make_action("Zoom &Out", "Ctrl+-", self._view.zoom_out)
        self._act_reset_zoom = self._make_action("&Reset Zoom", "Ctrl+0", self.reset_zoom)
        self._act_toggle_grid = self._make_action("Show &Grid", "Shift+G", self.toggle_grid)
        self._act_toggle_grid.setCheckable(True)
        self._act_toggle_grid.setChecked(False)
        self._act_show_all_floors = self._make_action(
            "Show all floors", "Ctrl+W", self._toggle_all_floors
        )
        self._act_show_all_floors.setCheckable(True)
        self._act_show_all_floors.setChecked(True)
        view_menu.addAction(self._act_zoom_in)
        view_menu.addAction(self._act_zoom_out)
        view_menu.addAction(self._act_reset_zoom)
        view_menu.addSeparator()
        view_menu.addAction(self._act_toggle_grid)
        view_menu.addAction(self._act_show_all_floors)
        self._act_reset_layout = self._make_action("Reset &Layout", None, self._reset_rme_layout)
        view_menu.addAction(self._act_reset_layout)

        map_menu = QMenu("&Map", self)
        self._menus["Map"] = map_menu
        menu_bar.addMenu(map_menu)
        self._act_go_to = self._make_action("&Go to Position...", "Ctrl+G", self.show_go_to_coordinates)
        self._act_edit_towns = self._make_action("Edit Towns...", "Ctrl+T", lambda: self._show_dock(self._towns_dock))
        # RME's Map menu switches to the corresponding editing palette.  The
        # palette dock is the certified Workspace entry point for these
        # operations; do not create a second item/monster editor here.
        self._act_edit_items = self._make_action(
            "Edit Items...", "Ctrl+I", lambda: self._show_palette("RAW Palette")
        )
        self._act_edit_monsters = self._make_action(
            "Edit Monsters...", None, lambda: self._show_palette("Monster Palette")
        )
        self._act_map_properties = self._make_action("Properties...", "Ctrl+P", self._open_map_properties)
        self._act_map_statistics = self._make_action("Statistics...", "F8", self._show_map_statistics)
        self._act_image_reference = self._make_action(
            "Diseñar mapa desde imagen…", None, self._open_image_reference_dialog
        )
        for action in (self._act_edit_towns, self._act_edit_items, self._act_edit_monsters):
            map_menu.addAction(action)
        map_menu.addSeparator()
        map_menu.addAction(self._act_map_properties)
        map_menu.addAction(self._act_map_statistics)
        map_menu.addSeparator()
        map_menu.addAction(self._act_image_reference)

        tools_menu = QMenu("&Tools", self)
        self._menus["Tools"] = tools_menu
        menu_bar.addMenu(tools_menu)
        self._act_tool_select = self._make_action("&Select", None, lambda: self._scene.set_active_tool("selection"))
        self._act_tool_brush = self._make_action("&Brush", None, lambda: self._scene.set_active_tool("brush"))
        self._act_tool_eraser = self._make_action("&Eraser", None, lambda: self._scene.set_active_tool("erase"))
        self._act_tool_move = self._make_action("&Move", None, lambda: self._scene.set_active_tool("move"))
        self._act_tool_fill = self._make_action("&Fill", None, lambda: self._scene.set_active_tool("fill"))
        self._act_tool_replace = self._make_action("&Replace", None, lambda: self._scene.set_active_tool("replace"))
        self._tool_action_group = QActionGroup(self)
        self._tool_action_group.setExclusive(True)
        self._tool_actions = (
            self._act_tool_select,
            self._act_tool_brush,
            self._act_tool_eraser,
            self._act_tool_move,
            self._act_tool_fill,
            self._act_tool_replace,
        )
        for action in self._tool_actions:
            action.setCheckable(True)
            self._tool_action_group.addAction(action)
            tools_menu.addAction(action)
        self._act_tool_brush.setChecked(True)

        selection_menu = QMenu("&Selection", self)
        self._menus["Selection"] = selection_menu
        menu_bar.addMenu(selection_menu)
        semantic_menu = selection_menu.addMenu("Semantic area selector")
        self._semantic_selector_menu = semantic_menu
        semantic_action = QAction("Enable area selector (spawns…)", self)
        self._semantic_selector_action = semantic_action
        semantic_action.setCheckable(True)
        semantic_action.setStatusTip(
            "Drag on the map to select an area, then right-click for the spawn HUD "
            "(analyze, preview, apply)"
        )
        semantic_action.toggled.connect(self._view.set_semantic_selector_enabled)
        semantic_menu.addAction(semantic_action)
        self._act_select_all = self._make_action("Select &All", "Ctrl+A", self._view.select_all_current_floor)
        self._act_clear_selection = self._make_action("&Clear Selection", "Esc", self._view.clear_selection)
        self._act_copy_selection = self._make_action("Copy Selection", None, self._view.copy_selection_to_clipboard)
        self._act_delete_selection = self._make_action("Delete Selection", None, self._view.commit_delete)
        self._act_shift_selection = self._make_action(
            "Extended Selection (Shift+click)", None,
            lambda checked=False: self._view.set_shift_selection_enabled(checked),
        )
        self._act_shift_selection.setCheckable(True)
        self._act_shift_selection.setStatusTip(
            "Enable Shift+left-click selection using the export-selection color"
        )
        selection_menu.addAction(self._act_select_all)
        selection_menu.addAction(self._act_clear_selection)
        selection_menu.addAction(self._act_copy_selection)
        selection_menu.addAction(self._act_delete_selection)
        selection_menu.addSeparator()
        selection_menu.addAction(self._act_shift_selection)

        brushes_menu = QMenu("&Brushes", self)
        self._menus["Brushes"] = brushes_menu
        menu_bar.addMenu(brushes_menu)
        for label in ("Terrain", "Doodad", "Item", "Raw"):
            action = self._make_action(label, None, None)
            self._disable_until_supported(action)
            brushes_menu.addAction(action)
        brushes_menu.addSeparator()
        self._act_reload_palettes = self._make_action("Reload Palettes", None, None)
        self._disable_until_supported(self._act_reload_palettes)
        brushes_menu.addAction(self._act_reload_palettes)

        creator_menu = QMenu("&Creator", self)
        self._menus["Creator"] = creator_menu
        menu_bar.addMenu(creator_menu)
        creator_menu.addAction(self._make_action("NPC Maker", None, self._open_npc_maker))
        creator_menu.addAction(self._make_action("House Builder", None, self._open_house_builder))
        creator_menu.addAction(self._make_action("Script Creator", None, self._open_script_creator))

        live_menu = QMenu("&Live", self)
        self._menus["Live"] = live_menu
        menu_bar.addMenu(live_menu)
        self._act_live_hud = self._make_action("Live HUD...", "Ctrl+Shift+L", self._show_live_hud)
        live_menu.addAction(self._act_live_hud)
        live_menu.addSeparator()
        self._act_live_connect = self._make_action("Connect to Host...", None, self._live_connect)
        live_menu.addAction(self._act_live_connect)
        self._act_live_disconnect = self._make_action("Disconnect", None, self._live_disconnect)
        live_menu.addAction(self._act_live_disconnect)
        self._act_live_share = self._make_action("Share Cursor", None, self._toggle_live_share)
        self._act_live_share.setCheckable(True)
        live_menu.addAction(self._act_live_share)
        self._act_live_web = self._make_action("Iniciar Live Web", None, self._live_web_start)
        live_menu.addAction(self._act_live_web)
        self._act_live_spectate = self._make_action("Conectar como Espectador...", None, self._live_spectate)
        live_menu.addAction(self._act_live_spectate)
        live_menu.addSeparator()
        self._act_live_status = self._disabled_action("Status: Offline")
        live_menu.addAction(self._act_live_status)
        live_menu.aboutToShow.connect(self._refresh_live_menu)

        window_menu = QMenu("&Window", self)
        self._menus["Window"] = window_menu
        menu_bar.addMenu(window_menu)
        self._act_new_palette = self._make_action("New Palette", None, self._open_extra_palette)
        self._extra_palettes: list = []
        for palette_name in RME_PALETTE_NAMES:
            action = self._make_action(
                palette_name,
                None,
                lambda _checked=False, name=palette_name: self._show_palette(name),
            )
            action.setCheckable(True)
            self._palette_actions[palette_name] = action
        self._diagnostics_toggle_action = self._console_dock.toggleViewAction()
        self._diagnostics_toggle_action.setText("Diagnostics")
        self._status_bar_toggle_action = self._make_action("Status Bar", None, self._toggle_status_bar)
        self._status_bar_toggle_action.setCheckable(True)
        self._status_bar_toggle_action.setChecked(self.statusBar().isVisible())

        help_menu = QMenu("&Help", self)
        self._menus["Help"] = help_menu
        menu_bar.addMenu(help_menu)
        help_menu.addAction(self._make_action("&About", None, self._show_about))
        privacy_menu = QMenu("🔒 Privacidad", self)
        privacy_menu.addAction(
            self._make_action("Política de Privacidad…", None, self._show_privacy)
        )
        help_menu.addMenu(privacy_menu)
        help_menu.addAction(self._make_action("&Diagnostics", None, self.show_diagnostics_dialog))
        help_menu.addAction(self._make_action("Matrix Render Audit...", None, self.show_matrix_audit_hud))
        help_menu.addAction(self._make_action("Open &Log Folder", None, self.open_log_folder))

        # Preserve the menu contract and shortcuts of Canary/RME. Functions
        # without a certified Workspace implementation remain discoverable but
        # disabled instead of being wired to unsafe placeholders.
        file_menu.insertAction(self._act_save, self._disabled_action("Generate Map"))
        import_menu = QMenu("Import", self)
        # Importing a map is the certified OTBM open/normalize path: the Core
        # importer validates the source, materializes it as the current
        # Workspace WorldModel, and Save/Save As writes the current format.
        self._act_import_map = self._make_action(
            "Import Map...", None, self.open_otbm_dialog
        )
        import_menu.addAction(self._act_import_map)
        # RME parity (importXMLFromOT): monster/npc TYPE definitions from
        # user-picked files into the session catalog + palettes. Map tiles
        # and spawns are never touched (unlike Import Map).
        self._act_import_monsters = self._make_action(
            "Import Monsters...", None, lambda: self._import_creatures("monster")
        )
        self._act_import_npcs = self._make_action(
            "Import NPCs...", None, lambda: self._import_creatures("npc")
        )
        import_menu.addAction(self._act_import_monsters)
        import_menu.addAction(self._act_import_npcs)
        export_menu = QMenu("Export", self)
        export_menu.addAction(self._act_export_otbm)
        export_menu.addAction(self._act_export_lua)
        self._act_export_minimap = self._make_action(
            "Export Minimap...", None, self._export_minimap_dialog
        )
        self._act_export_tilesets = self._make_action(
            "Export Tilesets...", None, self._export_tilesets_dialog
        )
        export_menu.addAction(self._act_export_minimap)
        export_menu.addAction(self._act_export_tilesets)
        file_menu.insertMenu(self._act_export_otbm, import_menu)
        file_menu.insertMenu(self._act_export_otbm, export_menu)
        file_menu.removeAction(self._act_export_otbm)
        file_menu.removeAction(self._act_export_lua)

        self._act_find_item = self._make_action("Find Item...", "Ctrl+F", self._find_item_dialog)
        self._act_find_monster = self._make_action("Find Monster...", None, self._find_monster_dialog)
        self._act_replace_items = self._make_action("Replace Items...", "Ctrl+Shift+F", self._replace_items_dialog)
        find_map_menu = self._build_find_special_menu("Find on Map", False)

        selection_menu.clear()
        selection_menu.setTitle("&Select")
        # The parity rebuild clears actions; restore the semantic selector.
        selection_menu.addMenu(self._semantic_selector_menu)
        selection_menu.addSeparator()
        self._selection_dependent_actions = []
        selection_operations = (
            ("Replace Items on Selection", lambda: self._replace_items_dialog(True)),
            ("Find Item on Selection", lambda: self._find_item_dialog(True)),
            ("Remove Item on Selection", self._remove_item_on_selection),
            ("Remove Monsters on Selection", self._remove_monsters_on_selection),
            ("Count Monsters on Selection", self._count_monsters_on_selection),
            ("Remove Duplicated Items on Selection", self._remove_duplicates_on_selection),
        )
        for label, slot in selection_operations:
            action = self._make_action(label, None, slot)
            selection_menu.addAction(action)
            self._selection_dependent_actions.append(action)
        self._act_update_monster_spawntime = self._make_action(
            "Update Monster Spawntime on Selection",
            None,
            self._update_monster_spawntime_on_selection,
        )
        selection_menu.addAction(self._act_update_monster_spawntime)
        self._selection_dependent_actions.append(self._act_update_monster_spawntime)

        selection_menu.addSeparator()
        selection_menu.addMenu(self._build_find_special_menu("Find on Selection", True))
        selection_menu.addSeparator()
        selection_mode_menu = QMenu("Selection Mode", self)
        self._selection_floor_group = QActionGroup(self)
        self._selection_floor_group.setExclusive(True)
        self._selection_mode_actions = {}
        for label, mode in (
            ("Compensate Selection", "compensate"),
            ("Lower Floors", "lower"),
            ("Current Floor", "current"),
            ("Visible Floors", "visible"),
        ):
            action = self._make_action(
                label,
                None,
                lambda checked=False, selected_mode=mode: self._set_selection_mode(selected_mode, checked),
            )
            action.setCheckable(True)
            if mode != "compensate":
                self._selection_floor_group.addAction(action)
            self._selection_mode_actions[mode] = action
            selection_mode_menu.addAction(action)
        self._selection_mode_actions["current"].setChecked(True)
        selection_menu.addMenu(selection_mode_menu)
        selection_menu.addSeparator()
        selection_menu.addAction(self._act_borderize_selection)
        selection_menu.addAction(self._act_randomize_selection)
        selection_menu.addSeparator()
        self._act_inpaint_selection = self._make_action(
            "Completar Seleccion con IA (Inpaint)", None, self._inpaint_selection
        )
        selection_menu.addAction(self._act_inpaint_selection)

        cleanup_tools_menu = QMenu("Tools", self)
        cleanup_tools_menu.addAction(self._make_action(
            "Remove Items by ID...",
            None,
            lambda: self._remove_item_from_map_dialog(),
        ))
        cleanup_tools_menu.addAction(self._make_action(
            "Remove all corpses...", None, self._remove_corpses_on_map
        ))
        cleanup_tools_menu.addAction(self._make_action(
            "Remove all unreachable tiles...", None, self._remove_unreachable_tiles_on_map
        ))
        cleanup_tools_menu.addAction(self._make_action("Remove all duplicated items...", None, self._remove_duplicates_on_map))
        cleanup_tools_menu.addAction(self._make_action(
            "Remove Empty Monster Spawns",
            None,
            lambda: self._remove_empty_spawns("monster"),
        ))
        cleanup_tools_menu.addAction(self._make_action(
            "Remove Empty NPC Spawns",
            None,
            lambda: self._remove_empty_spawns("npc"),
        ))
        cleanup_tools_menu.addAction(self._make_action(
            "Clear Invalid Houses", None, self._clear_invalid_houses
        ))
        cleanup_tools_menu.addAction(self._make_action(
            "Clear Modified State", None, self._clear_modified_state
        ))
        self._cleanup_tools_menu = cleanup_tools_menu

        edit_menu.clear()
        edit_menu.addAction(self._undo_action)
        edit_menu.addAction(self._redo_action)
        edit_menu.addSeparator()
        edit_menu.addAction(self._act_find_item)
        edit_menu.addAction(self._act_find_monster)
        edit_menu.addAction(self._act_replace_items)
        edit_menu.addMenu(find_map_menu)
        edit_menu.addSeparator()
        edit_menu.addMenu(border_options_menu)
        edit_menu.addMenu(cleanup_tools_menu)
        edit_menu.addSeparator()
        edit_menu.addAction(self._make_action("Go To Previous Position", "P", self._go_to_previous_position))
        edit_menu.addAction(self._act_go_to)
        self._act_jump_brush = self._make_action("Jump to Brush...", "J", self._jump_to_brush)
        self._act_jump_item = self._make_action("Jump to Item...", "Ctrl+J", self._jump_to_item)
        edit_menu.addAction(self._act_jump_brush)
        edit_menu.addAction(self._act_jump_item)
        edit_menu.addSeparator()
        edit_menu.addAction(self._act_cut)
        edit_menu.addAction(self._act_copy)
        edit_menu.addAction(self._act_paste)

        map_menu.clear()
        map_menu.addAction(self._act_edit_towns)
        map_menu.addAction(self._act_edit_items)
        map_menu.addAction(self._act_edit_monsters)
        map_menu.addSeparator()
        # Keep the same cleanup actions available from both Edit and Map,
        # matching RME's menu organization without duplicating service logic.
        map_menu.addAction(self._cleanup_tools_menu.menuAction())
        self._act_map_cleanup = self._make_action(
            "Cleanup...", None, self._clean_map
        )
        map_menu.addAction(self._act_map_cleanup)
        map_menu.addAction(self._act_map_properties)
        map_menu.addAction(self._act_map_statistics)

        self._act_new_view = self._make_action("New View", "Ctrl+Shift+N", self._open_secondary_view)
        self._act_screenshot = self._make_action("Screenshot...", "F10", self._save_viewport_screenshot)
        fullscreen = self._make_action("Enter Fullscreen", "F11", self._toggle_fullscreen)
        view_menu.clear()
        view_menu.addMenu(self._toolbars_menu)
        view_menu.addAction(self._act_new_view)
        view_menu.addAction(fullscreen)
        view_menu.addAction(self._act_screenshot)
        view_menu.addSeparator()
        view_menu.addAction(self._act_zoom_in)
        view_menu.addAction(self._act_zoom_out)
        view_menu.addAction(self._act_reset_zoom)
        view_menu.addSeparator()
        self._act_ghost_items = self._make_action(
            "Ghost loose items", "G", lambda checked: self._toggle_render_option("ghost_items", checked)
        )
        self._act_ghost_items.setCheckable(True)
        view_menu.addAction(self._act_ghost_items)
        self._act_show_shade = self._make_action(
            "Show shade", "Q", lambda checked: self._toggle_render_option("show_shade", checked)
        )
        self._act_show_shade.setCheckable(True)
        self._act_show_shade.setChecked(True)
        view_menu.addAction(self._act_show_shade)
        self._act_highlight_items = self._make_action(
            "Highlight items", "V", lambda checked: self._toggle_render_option("highlight_items", checked)
        )
        self._act_highlight_items.setCheckable(True)
        view_menu.addAction(self._act_highlight_items)
        self._act_only_modified = self._make_action(
            "Only show modified", "Ctrl+M", lambda checked: self._toggle_render_option("only_modified", checked)
        )
        self._act_only_modified.setCheckable(True)
        view_menu.addAction(self._act_only_modified)
        self._act_ghost_higher_floors = self._make_action(
            "Ghost higher floors", "Ctrl+L", lambda checked: self._toggle_render_option("ghost_higher_floors", checked)
        )
        self._act_ghost_higher_floors.setCheckable(True)
        view_menu.addAction(self._act_ghost_higher_floors)
        view_menu.addAction(self._act_show_all_floors)
        lights_menu = QMenu("Lights", self)
        # Upstream defaults (DrawingOptions::SetDefault): lights off, light
        # strength on. First-run fallbacks mirror them; saved settings win.
        light_defaults = {"show_lights": False, "show_light_strength": True}
        for label, shortcut, option in (("Show lights", "Shift+L", "show_lights"), ("Show light strength", "Shift+K", "show_light_strength")):
            action = self._make_action(label, shortcut, lambda checked, name=option: self._toggle_lights_option(name, checked))
            action.setCheckable(True)
            try:
                initial = bool(self._settings.value(f"view/{option}", light_defaults[option], type=bool))
            except (TypeError, ValueError):
                initial = light_defaults[option]
            action.setChecked(initial)
            self._scene.set_render_option(option, initial)
            lights_menu.addAction(action)
        lights_menu.addSeparator()
        self._act_light_control = self._make_action(
            "Light Control...", "Shift+Alt+L", lambda checked=False: self._show_light_control()
        )
        lights_menu.addAction(self._act_light_control)
        view_menu.addMenu(lights_menu)
        view_menu.addAction(self._act_toggle_grid)
        view_menu.addSeparator()
        self._view_layer_actions = []
        for label, shortcut, layers in (
            ("Show monsters", "F", ("Monsters",)),
            ("Show monster spawns", "S", ("Monster Spawns",)),
            ("Show NPCs", "Shift+N", ("NPCs",)),
            ("Show NPC spawns", "U", ("NPC Spawns",)),
            ("Show special", "E", ("Waypoints", "Zones")),
            ("Show houses", "Ctrl+H", ("Houses",)),
            ("Show pathing", "O", ("Collision/Walkability overlay",)),
        ):
            action = self._make_layer_action(label, shortcut, layers)
            view_menu.addAction(action)
            self._view_layer_actions.append(action)
        show_minimap = self._minimap_dock.toggleViewAction()
        show_minimap.setText("Show as minimap")
        show_minimap.setShortcut(QKeySequence("Shift+E"))
        view_menu.addAction(show_minimap)
        self._act_show_client_box = self._make_action(
            "Show client box", "Shift+I", lambda checked: self._toggle_render_option("show_ingame_box", checked)
        )
        self._act_show_client_box.setCheckable(True)
        view_menu.addAction(self._act_show_client_box)
        view_menu.addAction(self._disabled_action("Only show colors", "Ctrl+E"))
        self._act_show_tooltips = self._make_action(
            "Show Tooltips", "Y", lambda checked: self._toggle_render_option("show_tooltips", checked)
        )
        self._act_show_tooltips.setCheckable(True)
        self._act_show_tooltips.setChecked(True)
        view_menu.addAction(self._act_show_tooltips)
        self._act_show_npc_names = self._make_action(
            "Show NPC names", "Shift+B", lambda checked: self._toggle_render_option("show_npc_names", checked)
        )
        self._act_show_npc_names.setCheckable(True)
        self._act_show_npc_names.setChecked(True)
        view_menu.addAction(self._act_show_npc_names)
        self._act_show_preview = self._make_action("Show Preview", "L", self._toggle_animation_preview)
        self._act_show_preview.setCheckable(True)
        self._act_show_preview.setChecked(True)
        view_menu.addAction(self._act_show_preview)
        speed_menu = QMenu("Animation Speed", self)
        self._animation_speed_group = QActionGroup(self)
        self._animation_speed_group.setExclusive(True)
        for label, rate in (("0.5x", 0.5), ("1x", 1.0), ("2x", 2.0), ("4x", 4.0)):
            speed_action = QAction(label, self)
            speed_action.setCheckable(True)
            speed_action.setData(rate)
            speed_action.triggered.connect(lambda _checked=False, value=rate: self._apply_animation_speed(value))
            self._animation_speed_group.addAction(speed_action)
            speed_menu.addAction(speed_action)
        view_menu.addMenu(speed_menu)
        try:
            initial_speed = float(self._settings.value("viewport/animation_speed", self._scene.animation_speed))
        except (TypeError, ValueError):
            initial_speed = 1.0
        self._apply_animation_speed(initial_speed, announce=False)
        indicators_menu = QMenu("Show Indicators", self)
        for label, shortcut, option in (
            ("Show Wall Hooks", "K", "show_hooks"),
            ("Show Pickupables", None, "show_pickupables"),
            ("Show Moveables", None, "show_moveables"),
        ):
            action = self._make_action(
                label,
                shortcut,
                lambda checked, name=option: self._toggle_render_option(name, checked),
            )
            action.setCheckable(True)
            indicators_menu.addAction(action)
        avoidables = self._make_action("Show Avoidables", None, lambda checked: self._toggle_render_option("show_avoidables", checked))
        avoidables.setCheckable(True)
        indicators_menu.addAction(avoidables)
        view_menu.addMenu(indicators_menu)

        minimap_action = self._minimap_dock.toggleViewAction()
        minimap_action.setText("Minimap")
        minimap_action.setShortcut(QKeySequence("M"))
        history_action = self._action_history_dock.toggleViewAction()
        history_action.setText("Actions History")
        mcp_action = self._mcp_control_dock.toggleViewAction()
        # The server control is exposed in the compact File toolbar, not as a
        # Window HUD entry. Keep the action identity consistent for restored
        # layouts and accessibility clients.
        mcp_action.setText("MCP Server")
        mcp_action.setStatusTip("Launch, stop and inspect the local RME Alpha AI MCP server")
        window_menu.addAction(minimap_action)
        window_menu.addAction(history_action)
        window_menu.addAction(self._make_action("Tile Diagnostic", None, self._open_tile_diagnostic))
        window_menu.addAction(self._make_action("Animation Appearance Inspector", None, self._open_animation_inspector))
        window_menu.addAction(self._make_action("SQLite Materials Inspector", None, self._open_sqlite_inspector))
        window_menu.addAction(self._act_new_palette)
        window_menu.addSeparator()

        palette_shortcuts = {
            "Terrain Palette": "T", "Doodad Palette": "D", "Item Palette": "I",
            "House Palette": "H", "Monster Palette": "C", "Npc Palette": "N",
            "Waypoint Palette": "W", "Zone Palette": "Z", "RAW Palette": "R",
        }
        for name, action in self._palette_actions.items():
            action.setShortcut(QKeySequence(palette_shortcuts[name]))
            window_menu.addAction(action)
        workspace_panels = QMenu("Workspace Panels", self)
        for dock in (self._properties_dock, self._layers_dock, self._coordinates_dock, self._map_properties_dock, self._towns_dock, self._houses_dock, self._spawns_dock, self._npcs_dock, self._waypoints_dock, self._zones_dock):
            workspace_panels.addAction(dock.toggleViewAction())
        workspace_panels.addAction(self._diagnostics_toggle_action)
        workspace_panels.addAction(self._status_bar_toggle_action)
        workspace_panels.addSeparator()
        workspace_panels.addAction(self._act_reset_layout)
        window_menu.addSeparator()
        window_menu.addMenu(workspace_panels)

        floor_menu = QMenu("&Floor", self)
        self._menus["Floor"] = floor_menu
        self._floor_action_group = QActionGroup(self)
        self._floor_action_group.setExclusive(True)
        self._floor_actions = []
        for z in range(16):
            action = self._make_action(f"Floor {z}", None, lambda _checked=False, z=z: self.change_floor(z))
            action.setCheckable(True)
            action.setData(z)
            self._floor_action_group.addAction(action)
            self._floor_actions.append(action)
            floor_menu.addAction(action)

        # Use the dock's native visibility action so the same menu entry both
        # opens and closes AI Studio, and stays synchronized with the HUD.
        self._act_ai_studio = self._ai_dock.toggleViewAction()
        self._act_ai_studio.setText("AI Studio")
        self._act_ai_studio.setStatusTip("Show or hide the AI map design studio")
        self._act_ai_studio.setCheckable(True)
        self._act_ai_studio.triggered.connect(
            lambda checked: self._show_ai_studio() if checked else self._ai_dock.hide()
        )
        selection_export_menu = QMenu("Exportar selección", self)
        self._menus["Exportar selección"] = selection_export_menu
        show_export = self._selection_export_dock.toggleViewAction()
        show_export.setText("Mostrar panel de exportación")
        selection_export_menu.addAction(show_export)
        activate_lasso = self._make_action(
            "Activar lazo poligonal", None,
            lambda: (self._selection_export_dock.show(), self._scene.set_selection_visual_mode("export"), self._scene.set_active_tool("export_selection"), self._view.setFocus()),
        )
        selection_export_menu.addAction(activate_lasso)
        selection_export_menu.addSeparator()
        selection_export_menu.addAction(
            self._make_action("Exportar selección…", None, self._selection_export_dock._choose_destination)
        )
        self._act_cli_control = self._make_action("CLI / Batch", "Ctrl+Alt+B", self._show_cli_control)
        self._act_cli_chat = self._make_action("CLI Chat · Map Brief", "Ctrl+Alt+C", self._show_cli_chat)
        self._act_style_profile = self._make_action("Project Style Profile", "Ctrl+Alt+S", self._show_style_profile)
        self._act_generation_review = self._make_action("Generation Review", "Ctrl+Alt+R", self._show_generation_review)

        help_menu.setTitle("&About")
        self._menus["About"] = help_menu
        menu_bar.removeAction(tools_menu.menuAction())
        menu_bar.removeAction(brushes_menu.menuAction())
        for menu in (file_menu, edit_menu, map_menu, selection_menu, view_menu, window_menu, floor_menu):
            menu_bar.removeAction(menu.menuAction())
            menu_bar.addMenu(menu)
        ai_studio_menu = QMenu("AI Studio", self)
        ai_studio_menu.addAction(self._act_ai_studio)
        ai_studio_menu.addSeparator()
        ai_studio_menu.addAction(self._act_image_reference)
        menu_bar.addMenu(ai_studio_menu)
        menu_bar.addMenu(selection_export_menu)
        cli_menu = QMenu("CLI Control", self)
        cli_batch_menu = QMenu("CLI/Batch", cli_menu)
        cli_batch_menu.addAction(self._act_cli_control)
        cli_chat_menu = QMenu("CLI Chat", cli_menu)
        cli_chat_menu.addAction(self._act_cli_chat)
        cli_chat_menu.addAction(self._make_action("Map Brief", "Ctrl+Alt+M", self._show_cli_chat))
        cli_menu.addMenu(cli_batch_menu)
        cli_menu.addMenu(cli_chat_menu)
        menu_bar.addMenu(cli_menu)
        menu_bar.removeAction(creator_menu.menuAction())
        menu_bar.addMenu(creator_menu)
        live_menu = self._menus.get("Live")
        if live_menu is not None:
            menu_bar.removeAction(live_menu.menuAction())
            menu_bar.addMenu(live_menu)
        extras_menu = QMenu("Extras", self)
        extras_menu.addAction(self._make_action("Map Brief", None, self._show_cli_chat))
        extras_menu.addAction(self._act_style_profile)
        extras_menu.addAction(self._act_generation_review)
        extras_menu.addAction(self._make_action(
            "Map Observation Inspector", None, self._show_map_observation_inspector,
        ))
        sync_menu = QMenu(tr("material_sync_title"), extras_menu)
        for sync_target in ("items_xml", "tilesets", "brushs", "borders"):
            sync_menu.addAction(self._make_action(
                sync_target,
                None,
                lambda _checked=False, target=sync_target: self._show_material_sync(target),
            ))
        sync_menu.addSeparator()
        sync_menu.addAction(self._make_action(
            tr("material_sync_open_hud"), None,
            lambda _checked=False: self._show_material_sync(None),
        ))
        extras_menu.addMenu(sync_menu)
        menu_bar.addMenu(extras_menu)
        lua_menu = QMenu("Lua", self)
        self._menus["Lua"] = lua_menu
        lua_menu.addAction(self._make_action("Lua Studio...", "Ctrl+Shift+U", self._open_lua_studio))
        lua_menu.addAction(self._make_action("Reload Scripts", None, self._reload_lua_scripts))
        lua_menu.addAction(self._make_action("Open Scripts Folder...", None, self._open_lua_folder))
        menu_bar.addMenu(lua_menu)
        menu_bar.addMenu(help_menu)

    def _setup_rme_toolbars(self) -> None:
        self._toolbar_groups.clear()
        file_toolbar = self._add_toolbar_group("File", "toolbar_file")
        file_toolbar.addAction(self._act_new_project)
        file_toolbar.addAction(self._act_open_otbm)
        file_toolbar.addAction(self._act_save)
        mcp_action = self._mcp_control_dock.toggleViewAction()
        mcp_action.setText("MCP Server")
        mcp_action.setStatusTip("Launch, stop and inspect the local MCP server")
        file_toolbar.addAction(mcp_action)

        edit_toolbar = self._add_toolbar_group("Edit", "toolbar_edit")
        edit_toolbar.addAction(self._undo_action)
        edit_toolbar.addAction(self._redo_action)
        edit_toolbar.addAction(self._act_copy)
        edit_toolbar.addAction(self._act_paste)
        edit_toolbar.addAction(self._act_delete)

        view_toolbar = self._add_toolbar_group("View", "toolbar_view")
        view_toolbar.addAction(self._act_zoom_in)
        view_toolbar.addAction(self._act_zoom_out)
        view_toolbar.addAction(self._act_reset_zoom)
        view_toolbar.addAction(self._act_toggle_grid)

        floor_toolbar = self._add_toolbar_group("Floors", "toolbar_floors")
        floor_up = self._make_action("+", "PgUp", lambda: self.change_floor(self._view.floor - 1))
        floor_up.setToolTip("Floor up (Page Up)")
        floor_down = self._make_action("-", "PgDown", lambda: self.change_floor(self._view.floor + 1))
        floor_down.setToolTip("Floor down (Page Down)")
        floor_toolbar.addAction(floor_up)
        floor_toolbar.addAction(floor_down)
        floor_toolbar.addAction(self._act_go_to)

        tools_toolbar = self._add_toolbar_group("Tools", "toolbar_tools")
        for action in (
            self._act_tool_select, self._act_tool_brush, self._act_tool_eraser,
            self._act_tool_move, self._act_tool_fill, self._act_tool_replace,
        ):
            tools_toolbar.addAction(action)
        # Keep the main workspace visually lightweight.  Editing, viewport,
        # floor and tool actions remain available through the menus and their
        # shortcuts, but their dense toolbar row is hidden by default.
        for toolbar in (edit_toolbar, view_toolbar, floor_toolbar, tools_toolbar):
            toolbar.hide()
        self._toolbars_menu.clear()
        for toolbar in self._toolbar_groups.values():
            self._toolbars_menu.addAction(toolbar.toggleViewAction())

    def _add_toolbar_group(self, title: str, object_name: str) -> QToolBar:
        toolbar = QToolBar(title, self)
        toolbar.setObjectName(object_name)
        toolbar.setMovable(True)
        toolbar.setFloatable(False)
        toolbar.setToolButtonStyle(Qt.ToolButtonTextOnly)
        toolbar.setIconSize(QSize(16, 16))
        toolbar.setMinimumHeight(30)
        self.addToolBar(toolbar)
        self._toolbar_groups[title] = toolbar
        return toolbar

    def _disable_until_supported(self, action: QAction) -> QAction:
        action.setEnabled(False)
        action.setToolTip("Not implemented yet")
        self._unsupported_actions.append(action)
        return action

    def _disabled_action(self, text: str, shortcut: str | None = None) -> QAction:
        return self._disable_until_supported(self._make_action(text, shortcut, None))

    def _select_brush_entry(self, entry) -> None:
        """Show a resolved palette entry and arm it (shared Jump-to tail)."""
        self._services.editor.palette_manager.select_brush(entry.id, entry)
        self._brush_state.set_palette_entry(entry)
        self._scene.set_active_tool("brush")
        self._rme_palette_dock.show()
        self._rme_palette_dock.raise_()

    def _jump_to_brush(self) -> None:
        from panels.rme_jump_dialogs import JumpToBrushDialog

        definitions = self._services.editor.brush_database.all_brush_definitions()
        dialog = JumpToBrushDialog(definitions, self)
        if not dialog.exec():
            return
        match = dialog.selected_payload()
        if match is None:
            return
        self._select_brush_entry(self._services.editor.brush_database.entry_from_brush(match))

    def _item_display_name(self, item_id: int) -> str:
        try:
            name = self._scene.item_name(item_id)
        except Exception:
            name = ""
        if name and name != f"Item {item_id}":
            return str(name)
        try:
            from panels.rme_jump_dialogs import load_item_names
            return str(load_item_names().get(int(item_id), "") or "")
        except Exception:
            return ""

    def _jump_to_item(self) -> None:
        from panels.rme_jump_dialogs import JumpToItemDialog

        database = self._services.editor.brush_database
        dialog = JumpToItemDialog(
            database.raw_brush_definitions(), self._item_display_name, self,
            icon_of=self._raw_item_icon)
        if not dialog.exec():
            return
        match = dialog.selected_payload()
        if match is None:
            return
        self._select_brush_entry(database.entry_from_brush(match))

    def _toggle_all_floors(self, checked: bool) -> None:
        self._scene.set_show_all_floors(checked)

    def _toggle_animation_preview(self, checked: bool) -> None:
        # Paridad RME: View > Show Preview (L) activa/congela las
        # animaciones del mapa (agua, objetos animados), no el fantasma del brush.
        self._scene.set_animation_preview_enabled(bool(checked))
        self.statusBar().showMessage(
            "Animations enabled" if checked else "Animations disabled", 2500
        )

    def _apply_animation_speed(self, rate: float, announce: bool = True) -> None:
        """Fija el multiplicador del reloj de animación y lo persiste."""
        speed = self._scene.set_animation_speed(rate)
        self._settings.setValue("viewport/animation_speed", speed)
        group = getattr(self, "_animation_speed_group", None)
        if group is not None:
            for action in group.actions():
                try:
                    action.setChecked(abs(float(action.data()) - speed) < 1e-9)
                except (TypeError, ValueError):
                    pass
        if announce:
            self.statusBar().showMessage(f"Animation speed {speed:g}x", 2500)

    def _toggle_brush_preview(self, checked: bool) -> None:
        self._scene.set_brush_preview_enabled(bool(checked))
        self.statusBar().showMessage(
            "Brush preview enabled" if checked else "Brush preview disabled", 2500
        )

    def _toggle_lights_option(self, name: str, checked: bool) -> None:
        # Lights stay off unless the user enables them; the choice persists.
        self._settings.setValue(f"view/{name}", bool(checked))
        self._toggle_render_option(name, checked)

    def _toggle_render_option(self, name: str, checked: bool) -> None:
        self._scene.set_render_option(name, bool(checked))
        self._view.viewport().update()
        self.statusBar().showMessage(
            f"{name.replace('_', ' ').title()} {'enabled' if checked else 'disabled'}",
            2500,
        )

    def _toggle_fullscreen(self, _checked: bool = False) -> None:
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    def _show_cli_control(self) -> None:
        """Show the non-modal CLI designer without touching the active map."""
        self._cli_control_panel.show()
        self._cli_control_panel.raise_()
        self._cli_control_panel.activateWindow()

    def _show_cli_chat(self) -> None:
        """Show the conversational map brief panel without mutating the map."""
        self._cli_chat_panel.show()
        self._cli_chat_panel.raise_()
        self._cli_chat_panel.activateWindow()

    def _show_style_profile(self) -> None:
        self._style_profile_panel.load_profile()
        self._style_profile_panel.show()
        self._style_profile_panel.raise_()
        self._style_profile_panel.activateWindow()

    def _show_generation_review(self) -> None:
        self._generation_review_panel.show()
        self._generation_review_panel.raise_()
        self._generation_review_panel.activateWindow()

    def _show_material_sync(self, target: str | None = None) -> None:
        """Show the floating Material Sync HUD without touching any file."""
        from panels.material_sync_hud import MaterialSyncHud

        hud = getattr(self, "_material_sync_hud", None)
        try:
            alive = hud is not None and hud.isVisible()
        except RuntimeError:
            hud = None
            alive = False
        if hud is None:
            hud = MaterialSyncHud(self, target=target)
            self._material_sync_hud = hud
        hud.show()
        hud.raise_()
        hud.activateWindow()

    def _show_light_control(self) -> None:
        """Show the floating Light Control HUD (luz/sombra/colisiones)."""
        from panels.light_control_dialog import LightControlDialog

        hud = getattr(self, "_light_control_hud", None)
        try:
            alive = hud is not None and hud.isVisible()
        except RuntimeError:
            hud = None
            alive = False
        if hud is None:
            hud = LightControlDialog(self, self._scene)
            self._light_control_hud = hud
        if not alive:
            hud._load_from_scene()
        hud.show()
        hud.raise_()
        hud.activateWindow()

    def _get_live_hud(self):
        """Return the floating Live HUD, creating it on first use."""
        from panels.live_hud import LiveHud

        hud = getattr(self, "_live_hud", None)
        try:
            alive = hud is not None and hud.isVisible()
        except RuntimeError:
            hud = None
            alive = False
        if hud is None:
            hud = LiveHud(self, view=getattr(self, "_view", None))
            self._live_hud = hud
        return hud

    def _show_live_hud(self) -> None:
        """Show the floating Live HUD (sesión local, cursor, chat)."""
        hud = self._get_live_hud()
        hud.show()
        hud.raise_()
        hud.activateWindow()

    def _live_connect(self) -> None:
        hud = self._get_live_hud()
        hud.show()
        hud.raise_()
        if not hud.is_connected():
            hud.focus_connect()

    def _live_disconnect(self) -> None:
        self._get_live_hud().disconnect_session()

    def _toggle_live_share(self, checked: bool = False) -> None:
        self._get_live_hud().set_share_cursor(bool(checked))

    def _refresh_live_menu(self) -> None:
        try:
            hud = self._get_live_hud()
        except (ImportError, RuntimeError):
            return
        connected = hud.is_connected()
        sharing = hud.is_sharing()
        self._act_live_connect.setDisabled(connected)
        self._act_live_disconnect.setDisabled(not connected)
        self._act_live_share.blockSignals(True)
        self._act_live_share.setChecked(sharing)
        self._act_live_share.blockSignals(False)
        self._act_live_status.setText(
            "Status: Local session" + (" + sharing cursor" if sharing else "")
            if connected else "Status: Offline"
        )

    def _on_tile_painted_human(self, coord) -> None:
        """Registra edición manual del viewport en el LiveDeltaBus (actor=human)."""
        try:
            self._live_bus.record_tile_change(
                int(coord.x), int(coord.y), int(coord.z), (), actor="human"
            )
        except Exception:  # nunca bloquear la UI por el bus de deltas
            logger.debug("live_bus: registro de tile humano omitido", exc_info=True)

    def _live_web_start(self) -> None:
        """Inicia el servidor Live Web local y abre el visor en el navegador."""
        import webbrowser

        from workspace_core.live_web_server import run_server

        if getattr(self, "_live_web_server", None) is None:
            self._live_web_server = run_server(self._live_bus)
            self._act_live_status.setText("Status: Live Web en 127.0.0.1:8765")
        try:
            webbrowser.open("http://127.0.0.1:8765/")
        except Exception:
            pass

    def _live_spectate(self) -> None:
        """Pide host:port y token y conecta como espectador remoto."""
        from workspace_ipc import spectate_host

        host, ok = QInputDialog.getText(
            self, "Espectador", "Host:port (ej. 127.0.0.1:37421):"
        )
        if not ok or not host.strip():
            return
        token, ok2 = QInputDialog.getText(
            self, "Espectador", "Token (deja vacío si no hay):",
            QLineEdit.EchoMode.Password,
        )
        if not ok2:
            return

        def on_delta(packet: dict) -> None:
            logger.info("delta espectador: %s", packet)

        try:
            h, p = host.strip().rsplit(":", 1)
            self._spectator = spectate_host(h, int(p), token or "", on_delta)
            self._act_live_status.setText(f"Status: Espectador {h}:{p}")
        except Exception as exc:  # noqa: BLE001
            QMessageBox.warning(self, "Espectador", f"No se pudo conectar: {exc}")

    def _on_generation_review_diff(self, diff) -> None:
        self._generation_review_panel.set_runtime_diff(diff)
        if diff is not None:
            self._generation_review_panel.set_runtime_quality(self._services)

    def _approve_generation_block(self, coords) -> None:
        """Approve only the selected certified diff block after explicit UI action."""
        result = self._services.ai.approve_proposal_blocks(tuple(coords))
        if not result.ok:
            QMessageBox.warning(self, "Generation block blocked", result.message)
            return
        self._scene.set_ai_diff_overlay(self._services.ai.current_diff)
        self._generation_review_panel.set_runtime_diff(self._services.ai.current_diff)
        self._generation_review_panel.set_runtime_quality(self._services)

    def _show_palette(self, palette_name: str) -> None:
        self._rme_palette_dock.show()
        self._rme_palette_dock.raise_()
        self._rme_palette_dock.select_palette(palette_name)
        for name, action in self._palette_actions.items():
            action.setChecked(name == palette_name)

    def _open_extra_palette(self) -> None:
        """Window > New Palette (RME GUI::NewPalette parity).

        Opens a second, independent palette dock sharing services and
        brush state — e.g. Terrain on the left, RAW list on the right.
        Closed extras are dropped from the registry on destroy.
        """
        dock = RmePaletteDock(self._services, self._brush_state, self)
        dock.setWindowTitle(f"Palette ({len(self._extra_palettes) + 2})")
        dock.setFloating(True)
        self.addDockWidget(Qt.RightDockWidgetArea, dock)
        self._extra_palettes.append(dock)
        dock.destroyed.connect(
            lambda _obj=None, ref=dock: self._extra_palettes.remove(ref)
            if ref in self._extra_palettes else None
        )
        dock.show()
        dock.raise_()
        self.statusBar().showMessage(
            f"Extra palette opened ({len(self._extra_palettes)} extra)", 4000
        )

    def _open_sqlite_inspector(self) -> None:
        """Window > SQLite Materials Inspector (read-only, RME parity)."""
        from panels.sqlite_materials_inspector import (
            SqliteMaterialsInspectorDialog,
            resolve_materials_db,
        )

        if resolve_materials_db() is None:
            QMessageBox.information(
                self, "SQLite Materials Inspector",
                "No materials.db found in the bundled trees.",
            )
            return
        dialog = SqliteMaterialsInspectorDialog(self)
        dialog.exec()

    @staticmethod
    def _show_dock(dock: QDockWidget) -> None:
        dock.show()
        dock.raise_()
        dock.setFocus()

    def _make_layer_action(self, text: str, shortcut: str, layers: tuple[str, ...]) -> QAction:
        action = self._make_action(text, shortcut, None)
        action.setCheckable(True)
        action.setChecked(True)
        action.setProperty("rmeLayers", "|".join(layers))
        action.triggered.connect(lambda checked, source=action, names=layers: self._toggle_layer_action(source, names, checked))
        return action

    def _set_layer_from_dock(self, layer: str, visible: bool) -> None:
        """Keep View layer actions and the Layers dock on the same state."""
        self._scene.set_layer_visible(layer, bool(visible))
        for action in getattr(self, "_view_layer_actions", ()):
            names = tuple(str(action.property("rmeLayers") or "").split("|"))
            if layer not in names:
                continue
            action.blockSignals(True)
            # Combined actions (Show special) reflect the aggregate state.
            action.setChecked(all(bool(self._scene._layers.get(name, True)) for name in names))
            action.blockSignals(False)

    def _toggle_layer_action(self, source: QAction, layers: tuple[str, ...], checked: bool) -> None:
        for name in layers:
            self._scene.set_layer_visible(name, bool(checked))
        key = "|".join(layers)
        for action in getattr(self, "_view_layer_actions", ()):
            if action is source or action.property("rmeLayers") != key:
                continue
            action.blockSignals(True)
            action.setChecked(bool(checked))
            action.blockSignals(False)

    def _operation_scope(self, selection_only: bool) -> tuple[TileCoord, ...] | None:
        if not selection_only:
            return None
        return self._services.editor.selection_controller.get_selection_state().selected_tiles

    def _build_find_special_menu(self, title: str, selection_only: bool) -> QMenu:
        menu = QMenu(title, self)
        for label, category in (
            ("Find Everything", "everything"),
            ("Find Unique", "unique"),
            ("Find Action", "action"),
            ("Find Container", "container"),
            ("Find Writeable", "writeable"),
            ("Find Duplicated Items", "duplicates"),
        ):
            menu.addAction(self._make_action(
                label,
                None,
                lambda _checked=False, kind=category, selected=selection_only: self._find_special_items(kind, selected),
            ))
        menu.addAction(self._disabled_action("Find Walls Upon Walls"))
        return menu

    def _find_special_items(self, category: str, selection_only: bool) -> None:
        scope = self._operation_scope(selection_only)
        if selection_only and not scope:
            QMessageBox.information(self, "Find on Selection", "Select one or more tiles first.")
            return
        result = self._services.editor.find_special_items(category, scope)
        self._show_operation_status(result)
        if not result.ok:
            QMessageBox.information(self, "Find", result.message)
            return
        coords = tuple(result.payload or ())
        self._services.editor.selection_controller.set_selection(coords, coords[0].z)
        self._scene.set_selection_overlay(coords)
        self._scene.selection_changed.emit(self._services.editor.selection_controller.get_selection_state())
        self.change_floor(coords[0].z)
        self._view.center_on_tile(coords[0].x, coords[0].y, coords[0].z)

    def _remove_item_from_map_dialog(self) -> None:
        item_id, ok = QInputDialog.getInt(self, "Remove Items by ID", "Server item ID:", 1, 1, 65535)
        if not ok:
            return
        coords = tuple(
            coord
            for z in range(16)
            for coord in self._services.map.get_floor_tile_coords(z)
        )
        result = self._services.editor.remove_item_id(item_id, coords, "Remove Items by ID")
        self._finish_transactional_menu_operation(result, "Remove Items by ID")

    def _reveal_raw_entry(self, entry: Any) -> None:
        """Reveal a Select RAW result or report why the palette could not."""
        if self._rme_palette_dock.select_raw_entry(entry):
            return
        label = getattr(entry, "name", None) or getattr(entry, "id", "unknown")
        self.statusBar().showMessage(f"RAW brush not revealed: {label}", 4000)

    def _raw_item_icon(self, item_id: int):
        """QPixmap de 32px para un server id raw (None si no hay sprite)."""
        try:
            entry = self._services.editor.brush_database.raw_entry_for_item_id(int(item_id))
            ref = getattr(entry, "icon_ref", None)
            if ref is None:
                return None
            from widgets.sprite_pixmap import pixmap_from_sprite_ref
            pixmap = pixmap_from_sprite_ref(ref)
            return pixmap if pixmap is not None and not pixmap.isNull() else None
        except Exception:
            return None

    def _reload_data_files(self) -> None:
        """File > Reload Data Files, F5 (RME OnReloadDataFiles parity).

        Rebuilds the material catalog, refreshes both creature catalogs,
        drops render caches and repaints. RME additionally ensures the
        client folder; the asset gate here already owns that (Preferences).
        """
        try:
            counts = self._services.editor.refresh_material_catalog()
        except Exception as exc:
            QMessageBox.warning(self, "Reload Data Files", f"Could not reload materials: {exc}")
            return
        try:
            self._services.get_creature_catalog("monster", refresh=True)
            self._services.get_creature_catalog("npc", refresh=True)
        except Exception:
            pass
        try:
            self._scene.clear_render_caches()
        except Exception:
            pass
        try:
            self._rme_palette_dock.refresh_document_state()
            self._rme_palette_dock._refresh_creature_page("Monster Palette")
            self._rme_palette_dock._refresh_creature_page("Npc Palette")
        except Exception:
            pass
        try:
            self._scene.render_visible_chunks()
        except Exception:
            pass
        brushes = counts.get("brushes", "?") if isinstance(counts, dict) else "?"
        self.statusBar().showMessage(f"Data files reloaded ({brushes} brushes)", 5000)
        self._refresh_shell_state()

    def _find_monster_dialog(self) -> None:
        """Edit > Find Monster (RME OnSearchForMonster parity).

        Name search with live-filtered list over loaded monster types;
        matches on the map get selected and the view jumps to the first.
        """
        from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QLineEdit, QListWidget, QVBoxLayout

        try:
            snapshot = self._services.get_creature_catalog("monster")
            names = sorted({entry.name for entry in snapshot.monsters if entry.name})
        except Exception:
            names = []
        if not names:
            QMessageBox.information(self, "Find Monster", "No monsters are loaded.")
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("Find Monster")
        dialog.resize(360, 340)
        layout = QVBoxLayout(dialog)
        layout.addWidget(QLabel("Search for a monster:", dialog))
        search = QLineEdit(dialog)
        search.setPlaceholderText("Type a monster name")
        layout.addWidget(search)
        listing = QListWidget(dialog)
        listing.addItems(names)
        if names:
            listing.setCurrentRow(0)
        layout.addWidget(listing, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dialog)
        layout.addWidget(buttons)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)

        def _refilter(text: str) -> None:
            needle = str(text or "").strip().casefold()
            listing.clear()
            for name in names:
                if not needle or needle in name.casefold():
                    listing.addItem(name)
            if listing.count():
                listing.setCurrentRow(0)

        search.textChanged.connect(_refilter)
        listing.itemDoubleClicked.connect(lambda _item: dialog.accept())
        if not dialog.exec():
            return
        current = listing.currentItem()
        if current is None:
            return
        result = self._services.editor.find_monsters_by_name(current.text())
        self._show_operation_status(result)
        if not result.ok:
            QMessageBox.information(self, "Find Monster", result.message)
            return
        coords = tuple(result.payload or ())
        self._services.editor.selection_controller.set_selection(coords, coords[0].z)
        self._scene.set_selection_overlay(coords)
        self._scene.selection_changed.emit(self._services.editor.selection_controller.get_selection_state())
        self.change_floor(coords[0].z)
        self._view.center_on_tile(coords[0].x, coords[0].y, coords[0].z)

    def _find_item_dialog(self, selection_only: bool = False) -> None:
        from panels.rme_jump_dialogs import SearchItemDialog

        database = self._services.editor.brush_database
        dialog = SearchItemDialog(
            database.raw_brush_definitions(), self._item_display_name, self,
            icon_of=self._raw_item_icon)
        if not dialog.exec():
            return
        item_id = dialog.selected_item_id()
        if item_id is None:
            return
        scope = self._operation_scope(selection_only)
        if scope is None and not selection_only:
            scope = tuple(
                coord
                for z in range(16)
                for coord in self._services.map.get_floor_tile_coords(z)
            )
        result = self._services.editor.find_item(item_id, scope)
        self._show_operation_status(result)
        if not result.ok:
            QMessageBox.information(self, "Search for Item", result.message)
            return
        coords = tuple(result.payload or ())
        self._services.editor.selection_controller.set_selection(coords, coords[0].z)
        self._scene.set_selection_overlay(coords)
        self._scene.selection_changed.emit(self._services.editor.selection_controller.get_selection_state())
        self.change_floor(coords[0].z)
        self._view.center_on_tile(coords[0].x, coords[0].y, coords[0].z)

    def _replace_items_dialog(self, selection_only: bool = False) -> None:
        from panels.rme_search_dialogs import ReplaceItemsDialog

        database = self._services.editor.brush_database
        dialog = ReplaceItemsDialog(
            database.raw_brush_definitions(), self._item_display_name, self,
            icon_of=self._raw_item_icon)
        if not dialog.exec():
            return
        pairs = dialog.pairs()
        if not pairs:
            return
        scope = self._operation_scope(selection_only)
        if scope is None and not selection_only:
            scope = tuple(
                coord
                for z in range(16)
                for coord in self._services.map.get_floor_tile_coords(z)
            )
        label = "Replace Items on Selection" if selection_only else "Replace Items"
        for source_id, target_id in pairs:
            if source_id == target_id:
                continue
            result = self._services.editor.replace_item_id(
                source_id, target_id, scope, label)
            self._finish_transactional_menu_operation(result, "Replace Items")

    def _remove_item_on_selection(self) -> None:
        item_id, ok = QInputDialog.getInt(self, "Remove Item on Selection", "Server item ID:", 1, 1, 65535)
        if ok:
            result = self._services.editor.remove_item_id(item_id, self._operation_scope(True) or ())
            self._finish_transactional_menu_operation(result, "Remove Item")

    def _remove_monsters_on_selection(self) -> None:
        result = self._services.editor.remove_creatures(self._operation_scope(True) or ())
        self._finish_transactional_menu_operation(result, "Remove Monsters")

    def _count_monsters_on_selection(self) -> None:
        coords = self._operation_scope(True) or ()
        count = sum(
            self._services.map.get_tile_stack(coord.x, coord.y, coord.z).creature is not None
            for coord in coords
        )
        QMessageBox.information(self, "Count Monsters", f"Creatures in selection: {count}")

    def _remove_duplicates_on_selection(self) -> None:
        result = self._services.editor.remove_duplicate_items(self._operation_scope(True) or ())
        self._finish_transactional_menu_operation(result, "Remove Duplicated Items")

    def _map_tile_coords(self) -> tuple[TileCoord, ...]:
        coords: list[TileCoord] = []
        for floor in range(16):
            coords.extend(self._services.map.get_floor_tile_coords(floor))
        return tuple(coords)

    def _remove_duplicates_on_map(self) -> None:
        coords = self._map_tile_coords()
        if not coords:
            QMessageBox.information(self, "Remove Duplicates", "The map has no materialized tiles.")
            return
        answer = QMessageBox.question(
            self,
            "Remove duplicated items",
            f"Scan {len(coords):,} materialized tiles and remove duplicate stack items?\n\nThis operation is undoable.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        result = self._services.editor.remove_duplicate_items(coords)
        self._finish_transactional_menu_operation(result, "Remove Duplicated Items")

    def _filter_selection_floors(self, mode: str) -> None:
        selection = self._services.editor.selection_controller.get_selection_state().selected_tiles
        if not selection:
            QMessageBox.information(self, "Selection Mode", "Select tiles first.")
            return
        current = self._view.floor
        if mode == "current":
            allowed = {current}
        elif mode == "lower":
            allowed = set(range(current + 1, 16))
        else:
            start = 7 if current <= 7 else min(15, current + 2)
            allowed = set(range(start, current + 1))
        coords = tuple(coord for coord in selection if coord.z in allowed)
        state = self._services.editor.selection_controller.set_selection(coords, current)
        self._scene.set_selection_overlay(state.selected_tiles)
        self._scene.selection_changed.emit(state)
        self._refresh_shell_state()

    def _set_selection_mode(self, mode: str, checked: bool = True) -> None:
        """Apply the RME selection-floor mode and keep its HUD state coherent."""
        if mode == "compensate":
            # Compensation is an independent RME toggle, unlike the mutually
            # exclusive floor modes.  The certified selection controller does
            # not currently expose compensation semantics, so retain the
            # visible state without changing tile data or inventing behavior.
            self.statusBar().showMessage(
                "Compensate Selection is awaiting certified selection-core support.",
                4000,
            )
            action = self._selection_mode_actions.get("compensate")
            if action is not None and checked:
                action.setChecked(False)
            return
        if not checked:
            return
        self._selection_mode_actions[mode].setChecked(True)
        state = self._services.editor.selection_controller.get_selection_state()
        if state.selected_tiles:
            self._filter_selection_floors(mode)

    def _go_to_previous_position(self) -> None:
        if not self._position_history:
            self.statusBar().showMessage("No previous map position", 2500)
            return
        x, y, z = self._position_history.pop()
        self._view.center_on_tile(x, y, z)
        self.statusBar().showMessage(f"Position: {x}, {y}, {z}", 2500)

    def _update_monster_spawntime_on_selection(self) -> None:
        value, ok = QInputDialog.getInt(
            self,
            "Update Monster Spawntime",
            "Spawn time (seconds):",
            60,
            1,
            3600,
        )
        if not ok:
            return
        result = self._services.editor.update_monster_spawn_time(
            self._operation_scope(True) or (),
            value,
        )
        self._finish_transactional_menu_operation(result, "Update Monster Spawntime")

    def _remove_empty_spawns(self, kind: str) -> None:
        result = self._services.editor.remove_empty_spawns(kind)
        self._finish_transactional_menu_operation(result, f"Remove Empty {kind.title()} Spawns")

    def _clean_map(self) -> None:
        """Map > Cleanup parity (RME OnMapCleanup confirm + clean)."""
        coords = self._map_tile_coords()
        if not coords:
            QMessageBox.information(self, "Clean Map", "The map has no materialized tiles.")
            return
        answer = QMessageBox.question(
            self,
            "Clean map",
            "Do you want to remove all invalid items from the map?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        result = self._services.editor.clean_invalid_items()
        self._finish_transactional_menu_operation(result, "Clean Map")

    def _remove_corpses_on_map(self) -> None:
        """Tools > Remove all corpses parity (RME confirm + sweep)."""
        coords = self._map_tile_coords()
        if not coords:
            QMessageBox.information(self, "Remove Corpses", "The map has no materialized tiles.")
            return
        answer = QMessageBox.question(
            self,
            "Remove Corpses",
            "Do you want to remove all corpses from the map?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        result = self._services.editor.remove_corpses_on_map()
        self._finish_transactional_menu_operation(result, "Remove Corpses")

    def _remove_unreachable_tiles_on_map(self) -> None:
        """Tools > Remove all unreachable tiles (RME parity)."""
        coords = self._map_tile_coords()
        if not coords:
            QMessageBox.information(self, "Remove Unreachable Tiles", "The map has no materialized tiles.")
            return
        answer = QMessageBox.question(
            self,
            "Remove Unreachable Tiles",
            f"Scan {len(coords):,} materialized tiles and delete tiles with no walkable tile nearby?\n\nThis operation is undoable.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        result = self._services.editor.remove_unreachable_tiles()
        self._finish_transactional_menu_operation(result, "Remove Unreachable Tiles")

    def _clear_invalid_houses(self) -> None:
        """Tools > Clear Invalid Houses (RME parity)."""
        answer = QMessageBox.question(
            self,
            "Clear Invalid Houses",
            "Delete houses whose town no longer exists and unassign their orphan tiles?\n\nThis operation is undoable.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        result = self._services.editor.clear_invalid_houses()
        self._finish_transactional_menu_operation(result, "Clear Invalid Houses")

    def _clear_modified_state(self) -> None:
        """Tools > Clear Modified State (RME parity)."""
        answer = QMessageBox.question(
            self,
            "Clear Modified State",
            "Clear the modified-tile marks? This has the same effect as closing the map and opening it again.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        result = self._services.editor.clear_modified_state()
        self._show_operation_status(result)
        if result.ok:
            self._scene.render_visible_chunks()
            self._refresh_shell_state()
        else:
            QMessageBox.warning(self, "Clear Modified State", result.message)

    def _finish_transactional_menu_operation(self, result, title: str) -> None:
        self._show_operation_status(result)
        if not result.ok:
            QMessageBox.warning(self, title, result.message)
            return
        coords = tuple(result.payload or ())
        self._scene.invalidate_changed_chunks(coords)
        self._on_document_mutated(coords)
        self._view.viewport().update()

    def _open_map_properties(self) -> None:
        from panels.map_properties_panel import MapPropertiesDialog

        dialog = MapPropertiesDialog(self._services, self)
        if dialog.exec():
            self._map_properties_dock.refresh()

    def _show_map_statistics(self) -> None:
        metadata = self._services.map.get_map_metadata()
        floor_counts = [len(self._services.map.get_floor_tile_coords(z)) for z in range(16)]
        QMessageBox.information(
            self,
            "Map Statistics",
            f"Map: {self._services.editor.active_document.name}\nSize: {metadata.width} x {metadata.height}\n"
            f"Materialized tiles: {sum(floor_counts):,}\nCurrent floor: {metadata.current_floor}\n"
            f"Towns: {len(metadata.towns)}\nHouses: {len(metadata.houses)}\nSpawns: {len(metadata.spawns)}",
        )

    def _open_secondary_view(self) -> None:
        if self._services.editor.active_document is None:
            return
        window = QMainWindow(self)
        window.setAttribute(Qt.WA_DeleteOnClose, True)
        window.setWindowTitle(f"{self._services.editor.active_document.name} - New View")
        view = MapView(self._scene, window)
        view.set_floor(self._view.floor)
        window.setCentralWidget(view)
        window.resize(900, 650)
        window.destroyed.connect(lambda: self._secondary_views.remove(window) if window in self._secondary_views else None)
        self._secondary_views.append(window)
        window.show()

    def _save_viewport_screenshot(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Save Viewport Screenshot", "viewport.png", "PNG image (*.png)")
        if path:
            saved = self._view.viewport().grab().save(path, "PNG")
            self.statusBar().showMessage("Screenshot saved" if saved else "Screenshot could not be saved", 4000)

    # -----------------------------------------------------------------
    # Action helpers
    # -----------------------------------------------------------------
    def _make_action(
        self, text: str, shortcut: str | None = None, slot=None
    ) -> QAction:
        action = QAction(text, self)
        if shortcut:
            action.setShortcut(QKeySequence(shortcut))
        if slot:
            action.triggered.connect(slot)
        return action

    def _toggle_border_automagic(self, checked: bool) -> None:
        enabled = self._services.editor.set_border_automagic(bool(checked))
        self._settings.setValue("editor/border_automagic", enabled)
        self.statusBar().showMessage(
            "Automagic enabled" if enabled else "Automagic disabled", 3000
        )

    def _borderize_selection(self) -> None:
        coords = self._services.editor.selection_controller.get_selection_state().selected_tiles
        result = self._services.editor.borderize(coords, "Borderize Selection")
        self._finish_border_operation(result)

    def _randomize_selection(self) -> None:
        coords = self._services.editor.selection_controller.get_selection_state().selected_tiles
        result = self._services.editor.randomize_grounds(coords, "Randomize Selection")
        self._finish_border_operation(result)

    def _inpaint_selection(self) -> None:
        """Rellena la seleccion actual con IA (inpainting contextual) en segundo plano."""
        state = self._services.editor.selection_controller.get_selection_state()
        selected = state.selected_tiles
        if not selected:
            QMessageBox.information(self, "Inpainting", "Seleccione un area rectangular primero.")
            return

        xs = [c.x for c in selected]
        ys = [c.y for c in selected]
        zs = [c.z for c in selected]
        x1, x2 = min(xs), max(xs)
        y1, y2 = min(ys), max(ys)
        z = self._view.floor  # piso actual del viewport

        prompt_hint, ok = QInputDialog.getText(
            self,
            "Inpainting Contextual",
            "Pista de estilo (opcional, ej. 'claro de bosque con fogata'):",
        )
        if not ok:
            return

        self._set_busy_cursor(True)
        self.statusBar().showMessage("Inpainting en curso...", 0)

        thread = QThread(self)
        worker = _InpaintWorker(x1, y1, x2, y2, z, prompt_hint or "", True)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_inpaint_completed)
        worker.failed.connect(self._on_inpaint_failed)
        worker.completed.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(lambda: self._set_busy_cursor(False))
        thread.start()
        self._inpaint_thread = thread
        self._inpaint_worker = worker

    @Slot(object)
    def _on_inpaint_completed(self, result: dict) -> None:
        self.statusBar().clearMessage()
        if not result.get("ok"):
            QMessageBox.warning(
                self,
                "Inpainting",
                f"No se pudo completar la seleccion:\n{result.get('error')}\n"
                f"Bloqueador: {result.get('blocker')}",
            )
            return
        # Refrescar viewport y estado.
        self._scene.refresh_visible_bounds(self._view.visible_bounds())
        self._view.update()
        self._refresh_shell_state()
        score = result.get("score") or {}
        QMessageBox.information(
            self,
            "Inpainting completado",
            (
                f"{result.get('message')}\n"
                f"Tiles aplicados: {result.get('tiles_applied')}\n"
                f"Bioma: {result.get('biome')}\n"
                f"Score: {score.get('score', 0):.1f}/100  "
                f"Auto-acepta: {score.get('can_auto_accept', False)}\n"
                "Use Ctrl+Z para deshacer."
            ),
        )

    @Slot(str)
    def _on_inpaint_failed(self, message: str) -> None:
        self.statusBar().clearMessage()
        QMessageBox.critical(self, "Inpainting", f"Error de inpainting:\n{message}")

    def _set_busy_cursor(self, busy: bool) -> None:
        QApplication.setOverrideCursor(Qt.WaitCursor) if busy else QApplication.restoreOverrideCursor()

    def _borderize_map(self) -> None:
        self._start_full_map_material_operation("borderize")

    def _randomize_map(self) -> None:
        self._start_full_map_material_operation("randomize")

    def _start_full_map_material_operation(self, operation: str) -> None:
        coords = tuple(
            coord
            for floor in range(16)
            for coord in self._services.map.get_floor_tile_coords(floor)
        )
        if not coords:
            self.statusBar().showMessage("The map has no materialized tiles", 4000)
            return
        label = "Borderize Map" if operation == "borderize" else "Randomize Map"
        answer = QMessageBox.question(
            self,
            label,
            f"{label} will process {len(coords):,} tiles. Like RME, this full-map operation "
            "is committed in bounded batches. Continue?",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        batches = [coords[index:index + 2048] for index in range(0, len(coords), 2048)]
        self._run_material_batches(operation, batches, 0)

    def _run_material_batches(self, operation: str, batches, index: int) -> None:
        if index >= len(batches):
            self.statusBar().showMessage(f"{operation.title()} map completed", 5000)
            self._on_document_mutated(())
            self._view.viewport().update()
            return
        batch = batches[index]
        if operation == "borderize":
            result = self._services.editor.borderize(batch, "Borderize Map")
        else:
            result = self._services.editor.randomize_grounds(batch, "Randomize Map")
        if not result.ok and "multiple RME variants" not in result.message:
            self._finish_border_operation(result)
            return
        self.statusBar().showMessage(
            f"{operation.title()} map: batch {index + 1}/{len(batches)}", 0
        )
        QTimer.singleShot(0, lambda: self._run_material_batches(operation, batches, index + 1))

    def _finish_border_operation(self, result) -> None:
        self.statusBar().showMessage(result.message, 5000)
        if result.ok:
            self._on_document_mutated(getattr(result.payload, "affected_coords", ()))
            self._view.viewport().update()
        else:
            QMessageBox.warning(self, "RME Border Operation", result.message)

    # -----------------------------------------------------------------
    # File actions
    # -----------------------------------------------------------------
    def new_project(self) -> None:
        # Paridad RME: New abre otra pestaña; los mapas abiertos se quedan.
        # El prompt de descarte vive en el cierre de cada tab, no aquí.
        self._untitled_counter += 1
        name = f"Untitled-{self._untitled_counter}.otbm"
        self._capture_live_tab()
        try:
            doc_id = self._services.new_document()
        except RuntimeError as exc:
            logger.error("MAP_NEW_DOCUMENT_FAILED message=%s", exc)
            self._status_bar.showMessage(str(exc), 5000)
            return
        result = self._services.editor.new_map(name)
        if result.ok:
            document = self._services.editor.active_document
            self._add_document_tab(name, None, pristine=True, document=document, doc_id=doc_id)
            self._on_map_opened_update_viewport()
            self._view.setFocus(Qt.OtherFocusReason)
        else:
            self._services.close_document_id(doc_id)
        self._refresh_shell_state()

    def ensure_initial_new_map(self) -> None:
        """Paridad RME/Canary: arrancar con un new map limpio si no hay tabs."""
        if self._document_tabs.count() == 0 and self._map_open_thread is None:
            self.new_project()

    # -- multi-mapa por tabs (paridad RME) -------------------------------
    def _tab_index_for_id(self, tab_id: int | None) -> int:
        if tab_id is None:
            return -1
        for index in range(self._document_tabs.count()):
            if self._document_tabs.tabData(index) == tab_id:
                return index
        return -1

    def _record_for_index(self, index: int) -> _MapTabRecord | None:
        if index < 0:
            return None
        return self._map_tabs.get(self._document_tabs.tabData(index))

    def _live_record(self) -> _MapTabRecord | None:
        return self._map_tabs.get(self._live_tab_id) if self._live_tab_id is not None else None

    def _current_view_state(self) -> dict[str, float]:
        try:
            center = self._view.mapToScene(self._view.viewport().rect().center())
            cx, cy = float(center.x()), float(center.y())
        except Exception:
            cx, cy = 0.0, 0.0
        try:
            floor = int(self._view.floor)
        except Exception:
            floor = 7
        try:
            zoom = float(self._view.zoom)
        except Exception:
            zoom = 1.0
        return {"floor": floor, "zoom": zoom, "cx": cx, "cy": cy}

    def _capture_live_tab(self) -> None:
        """Guarda doc/view/dirty del tab live (el mundo lo aparca el engine).

        El clipboard no se toca: es service-level e inmutable, así sobrevive
        al cambio de tab y permite copiar/pegar entre mapas.
        """
        record = self._live_record()
        if record is None:
            return
        try:
            lifecycle = self._services.editor.document_lifecycle
            record.dirty = bool(lifecycle.state().dirty) or record.dirty
        except Exception:
            pass
        record.document = self._services.editor.active_document
        record.view_state = self._current_view_state()

    def _add_document_tab(
        self,
        name: str,
        path: str | None,
        *,
        pristine: bool = False,
        document=None,
        doc_id: str | None = None,
    ) -> int:
        """Registra el documento que YA reside en el engine como tab live."""
        self._switching_tabs = True
        try:
            tab_id = self._next_tab_id
            self._next_tab_id += 1
            record = _MapTabRecord(
                tab_id=tab_id,
                name=name,
                path=path,
                doc_id=doc_id,
                pristine=pristine,
                document=document if document is not None else self._services.editor.active_document,
                view_state=self._current_view_state(),
            )
            self._map_tabs[tab_id] = record
            index = self._document_tabs.addTab(name)
            self._document_tabs.setTabData(index, tab_id)
            self._document_tabs.setCurrentIndex(index)
            self._live_tab_id = tab_id
            return tab_id
        finally:
            self._switching_tabs = False

    def _update_tab_text(self, record: _MapTabRecord) -> None:
        index = self._tab_index_for_id(record.tab_id)
        if index >= 0:
            marker = "*" if record.dirty else ""
            self._document_tabs.setTabText(index, f"{record.name}{marker}")

    def _restore_tab(self, tab_id: int) -> None:
        """Activa un tab: el engine aparca el live y restaura el destino."""
        if tab_id == self._live_tab_id or tab_id not in self._map_tabs:
            return
        self._capture_live_tab()
        record = self._map_tabs[tab_id]
        if record.doc_id is not None:
            result = self._services.switch_document(record.doc_id)
            if not result.ok:
                logger.error("MAP_TAB_SWITCH_FAILED doc=%s message=%s", record.doc_id, result.message)
                return
        # La selección pertenece al mapa anterior: no debe pintarse aquí.
        try:
            self._services.editor.selection_controller.clear_selection()
        except Exception:
            pass
        try:
            self._view.clear_selection_overlay()
        except Exception:
            pass
        self._services.editor.session.set_map(record.document)
        try:
            self._services.editor.document_lifecycle.on_document_opened()
        except Exception:
            pass
        if record.dirty and record.document is not None:
            try:
                record.document.mark_dirty()
            except Exception:
                pass
        self._live_tab_id = tab_id
        self._refresh_view_for_live_tab(record)
        self._switching_tabs = True
        try:
            index = self._tab_index_for_id(tab_id)
            if index >= 0:
                self._document_tabs.setCurrentIndex(index)
        finally:
            self._switching_tabs = False

    def _refresh_view_for_live_tab(self, record: _MapTabRecord) -> None:
        """Rebota viewport/escena/paneles al mundo recién restaurado."""
        try:
            metadata = self._services.map.get_map_metadata()
            self._services.editor.viewport_controller.reset_for_document(metadata)
        except Exception:
            pass
        state = record.view_state or {}
        self._view.suspend_visible_refresh(True)
        self._view.setUpdatesEnabled(False)
        try:
            self._scene.clear_render_caches()
            try:
                self._view.set_floor(int(state.get("floor", self._view.floor)))
            except Exception:
                pass
            try:
                self._view.set_zoom(float(state.get("zoom", self._view.zoom)))
            except Exception:
                pass
            try:
                self._view.centerOn(float(state.get("cx", 0.0)), float(state.get("cy", 0.0)))
            except Exception:
                pass
            bounds = self._view.visible_bounds()
            self._scene.render_visible_chunks()
            self._scene.refresh_visible_bounds(bounds)
        finally:
            self._view.suspend_visible_refresh(False)
            self._view.setUpdatesEnabled(True)
            self._view.viewport().update()
        try:
            self._minimap_dock.schedule_refresh(self._view.floor, self._view.visible_bounds())
        except Exception:
            pass
        self._refresh_metadata_panels()
        self._update_tab_text(record)
        if record.dirty:
            self.setWindowTitle(f"{record.name}*")
        else:
            self.setWindowTitle(record.name)
        self._refresh_shell_state()

    def _on_document_tab_changed(self, index: int) -> None:
        if self._switching_tabs or self._map_open_thread is not None:
            return
        record = self._record_for_index(index)
        if record is None or record.tab_id == self._live_tab_id:
            return
        self._restore_tab(record.tab_id)
        self._view.setFocus(Qt.OtherFocusReason)

    def _close_pristine_tabs(self, except_id: int | None = None) -> None:
        """Paridad RME/Canary: el Untitled limpio desaparece al abrir un mapa."""
        for tab_id, record in [item for item in self._map_tabs.items()]:
            if tab_id != except_id and record.pristine and not record.dirty:
                if record.doc_id is not None:
                    try:
                        self._services.close_document_id(record.doc_id)
                    except Exception:
                        logger.exception("MAP_TAB_CLOSE_PRISTINE_FAILED")
                index = -1
                for candidate in range(self._document_tabs.count()):
                    if self._document_tabs.tabData(candidate) == tab_id:
                        index = candidate
                        break
                if index >= 0:
                    self._switching_tabs = True
                    try:
                        self._document_tabs.removeTab(index)
                    finally:
                        self._switching_tabs = False
                self._map_tabs.pop(tab_id, None)
                if self._live_tab_id == tab_id:
                    self._live_tab_id = None

    def _mark_live_tab_mutated(self) -> None:
        record = self._live_record()
        if record is not None:
            record.pristine = False
            record.dirty = True
            self._update_tab_text(record)

    def _prompt_save_tab(self, record: _MapTabRecord) -> bool:
        """Save/Discard/Cancel para un tab. True = continuar."""
        if not record.dirty:
            return True
        if record.tab_id != self._live_tab_id:
            self._restore_tab(record.tab_id)
        answer = QMessageBox.warning(
            self,
            "Unsaved map changes",
            f"{record.name} has unsaved changes.",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if answer == QMessageBox.Cancel:
            return False
        if answer == QMessageBox.Save:
            result = self.save_map()
            ok = bool(result is not None and result.ok)
            if ok:
                record.dirty = False
                record.pristine = False
                document = self._services.editor.active_document
                record.document = document
                if document is not None:
                    record.name = document.name
                    record.path = document.source_path
                self._update_tab_text(record)
            return ok
        record.dirty = False
        return True

    def _close_document_tab(self, index: int) -> None:
        # Paridad RME: cerrar pide Save/Discard/Cancel SOLO para ese tab.
        record = self._record_for_index(index)
        if record is None:
            return
        if not self._prompt_save_tab(record):
            return
        closing_live = record.tab_id == self._live_tab_id
        if record.doc_id is not None:
            try:
                self._services.close_document_id(record.doc_id)
            except Exception:
                logger.exception("MAP_TAB_CLOSE_DOCUMENT_FAILED")
        if closing_live:
            self._live_tab_id = None
        self._switching_tabs = True
        try:
            self._document_tabs.removeTab(index)
        finally:
            self._switching_tabs = False
        self._map_tabs.pop(record.tab_id, None)
        if closing_live:
            if self._document_tabs.count() > 0:
                neighbor = self._record_for_index(self._document_tabs.currentIndex())
                if neighbor is not None:
                    self._restore_tab(neighbor.tab_id)
                    return
            self._services.editor.close_map()
            self._scene.clear_render_caches()
            self._scene.render_visible_chunks()
            self.setWindowTitle("")
        self._refresh_shell_state()

    def _close_current_document(self) -> None:
        index = self._document_tabs.currentIndex()
        if index >= 0:
            self._close_document_tab(index)

    def _rename_document_tab(self, index: int) -> None:
        if index < 0:
            return
        old = self._document_tabs.tabText(index).removesuffix("*")
        name, ok = QInputDialog.getText(self, "Rename map", "Map name:", text=old)
        if not ok or not name.strip():
            return
        name = name.strip()
        if not name.lower().endswith(".otbm"):
            name += ".otbm"
        self._document_tabs.setTabText(index, name)
        document = self._services.editor.active_document
        if document is not None:
            document.display_name = name
            document.mark_dirty()
        record = self._record_for_index(index)
        if record is not None:
            record.name = name
            record.pristine = False
            record.dirty = True
            self._update_tab_text(record)
        self._refresh_document_actions()

    def open_project_dialog(self) -> None:
        for record in [item for item in self._map_tabs.values()]:
            if not self._prompt_save_tab(record):
                return
        path, _filter = QFileDialog.getOpenFileName(
            self, "Open Project", "",
            "RME Projects (*.rme *.json);;All Files (*)"
        )
        if path:
            self._open_project(path)

    def _open_project(self, path: str) -> None:
        result = self._services.project.open_project(path)
        if result.ok:
            self._update_recent_menu()
            self._scene.render_visible_chunks()
        self._refresh_shell_state()

    def open_otbm_dialog(self) -> None:
        # Paridad RME: Open suma una pestaña; el prompt vive en el cierre.
        recent = self._settings.value("recent_otbm", [], type=list)
        initial = str(recent[0]) if recent else ""
        path, _filter = QFileDialog.getOpenFileName(
            self, "Open OTBM", initial, "OTBM maps (*.otbm)"
        )
        if path:
            self.open_map_async(path)

    def _show_map_observation_inspector(self) -> None:
        MapObservationInspector(Path(__file__).resolve().parent, self).exec()

    def _start_reference_learning(self, path: str) -> None:
        """Learn opened/saved maps off-thread without touching the active document."""
        if not str(path).lower().endswith(".otbm"):
            return
        normalized_path = str(Path(path).resolve())
        key = os.path.normcase(normalized_path)
        if key in self._reference_learning_inflight:
            self._reference_learning_pending[key] = normalized_path
            return
        self._reference_learning_inflight.add(key)
        thread = QThread(self)
        worker = _ReferenceLearningWorker(str(Path(__file__).resolve().parent), normalized_path)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_reference_learning_completed)
        worker.failed.connect(self._on_reference_learning_failed)
        worker.completed.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(lambda t=thread, k=key: self._finish_reference_learning(k, t))
        self._reference_learning_threads.append(thread)
        thread.start()

    def _finish_reference_learning(self, key: str, thread: QThread) -> None:
        if thread in self._reference_learning_threads:
            self._reference_learning_threads.remove(thread)
        self._reference_learning_inflight.discard(key)
        pending_path = self._reference_learning_pending.pop(key, None)
        if pending_path:
            self._start_reference_learning(pending_path)

    @Slot(object)
    def _on_reference_learning_completed(self, result: dict) -> None:
        sync = result.get("neon_sync", {})
        logger.info("REFERENCE_LEARNING_OK map=%s sha256=%s floors=%s neon=%s",
                    result.get("map"), result.get("sha256"), result.get("floors"), sync.get("status", "disabled"))
        if sync.get("status") == "PENDING":
            logger.warning("NEON_MAP_SYNC_PENDING error_type=%s", sync.get("error_type", "unknown"))

    @Slot(str)
    def _on_reference_learning_failed(self, message: str) -> None:
        logger.warning("REFERENCE_LEARNING_FAILED %s", message)

    def open_map_async(self, path: str) -> None:
        if self._map_open_thread is not None:
            self._status_bar.showMessage("A map is already loading.", 3000)
            return
        # El load ocupará un documento nuevo: el live queda aparcado en el engine.
        self._capture_live_tab()
        try:
            pending_doc_id = self._services.new_document()
        except RuntimeError as exc:
            logger.error("MAP_OPEN_DOCUMENT_FAILED message=%s", exc)
            self._status_bar.showMessage(str(exc), 5000)
            return
        self._loading_previous_live = self._live_tab_id
        self._loading_doc_id = pending_doc_id
        self._live_tab_id = None
        self._map_open_clock = time.monotonic()
        logger.info("MAP_OPEN_BEGIN path=%s", path)
        self._set_map_loading(True, path)
        thread = QThread(self)
        worker = _MapOpenWorker(self._services.editor.open_map, path)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._on_async_map_opened)
        worker.failed.connect(self._on_async_map_open_failed)
        worker.completed.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._clear_map_open_worker)
        self._map_open_thread = thread
        self._map_open_worker = worker
        thread.start()

    @Slot(object)
    def _on_async_map_opened(self, result) -> None:
        if result.ok:
            viewport_clock = time.monotonic()
            self._on_map_opened_update_viewport()
            viewport_ms = (time.monotonic() - viewport_clock) * 1000
            self._status_bar.showMessage("Map opened successfully.", 5000)
            document = self._services.editor.active_document
            if document is not None:
                new_id = self._add_document_tab(
                    document.name, document.source_path, document=document,
                    doc_id=getattr(self, "_loading_doc_id", None),
                )
                # El Untitled limpio desaparece al abrir un mapa (RME/Canary).
                self._close_pristine_tabs(except_id=new_id)
            if document is not None and document.source_path:
                self._add_recent_otbm(document.source_path)
                self._warn_server_id_map(document.source_path)
                self._start_reference_learning(document.source_path)
            total_ms = (time.monotonic() - getattr(self, "_map_open_clock", time.monotonic())) * 1000
            logger.info(
                "MAP_OPEN_OK path=%s bounds=%s floor=%s render=%s total_ms=%.0f "
                "viewport_update_ms=%.0f (total - viewport_update = tiempo de "
                "parseo OTBM en background thread)",
                document.source_path if document is not None else "",
                self._services.map.get_map_bounds(),
                self._view.floor,
                self._scene.render_stats(),
                total_ms,
                viewport_ms,
            )
        else:
            logger.error("MAP_OPEN_REJECTED message=%s", result.message)
            QMessageBox.critical(self, "Open OTBM", result.message)
        self._set_map_loading(False)
        self._refresh_shell_state()

    def _warn_server_id_map(self, path: str) -> None:
        try:
            from workspace_core.map_id_audit import audit_map_file
            from workspace_core.rendering.appearance_provider import AppearanceProvider
            from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
        except ImportError:
            return
        try:
            dat = resolve_appearances_file(resolve_asset_root())
        except Exception:
            return
        if dat is None:
            return
        try:
            provider = AppearanceProvider(dat)
            provider.load()
            report = audit_map_file(path, lambda i: provider.get(int(i), 1))
        except Exception as exc:
            logger.info("MAP_ID_AUDIT_FAILED error=%s", exc)
            return
        if not report.get("warn"):
            return
        logger.info("MAP_ID_AUDIT_WARN path=%s miss_rate=%.2f missing=%d",
                    path, report.get("miss_rate", 0.0), report.get("missing_count", 0))
        QMessageBox.warning(
            self, "IDs del mapa",
            f"El {report.get('miss_rate', 0.0):.1%} de los tiles muestreados "
            f"({report.get('missing_count')} de {report.get('total')}) usa IDs "
            "que no existen en el pack de assets activo.\n\n"
            "Probable mapa de otra era de cliente (p. ej. OTB 3.x de Tibia 11): "
            "se verá negro o con sprites erróneos. Ubica la carpeta del cliente "
            "correspondiente (Preferences / Locate Tibia Client) o abre la copia "
            "convertida a tu versión.")

    @Slot(str)
    def _on_async_map_open_failed(self, message: str) -> None:
        # El load falló sobre un documento vacío: se descarta y vuelve el live.
        pending = getattr(self, "_loading_doc_id", None)
        if pending is not None:
            try:
                self._services.close_document_id(pending)
            except Exception:
                logger.exception("MAP_OPEN_FAILED_CLEANUP_FAILED")
        previous_tab = getattr(self, "_loading_previous_live", None)
        if previous_tab is not None and previous_tab in self._map_tabs:
            self._restore_tab(previous_tab)
        self._set_map_loading(False)
        logger.error("MAP_OPEN_FAILED message=%s", message)
        QMessageBox.critical(self, "Open OTBM", f"The map could not be opened.\n\n{message}")
        self._refresh_shell_state()

    @Slot()
    def _clear_map_open_worker(self) -> None:
        thread = self._map_open_thread
        self._map_open_worker = None
        self._map_open_thread = None
        if thread is not None:
            thread.deleteLater()

    def _set_map_loading(self, loading: bool, path: str = "") -> None:
        self._view.setEnabled(not loading)
        self._view.suspend_visible_refresh(loading)
        for action in (self._act_open_otbm, self._act_new_project):
            action.setEnabled(not loading)
        if loading:
            self._viewport_observer_timer.stop()
            self._minimap_dock._timer.stop()
            self._status_bar.showMessage(f"Loading {path}...", 0)

    def _show_asset_profiles(self) -> None:
        from panels.asset_profiles_dialog import AssetProfilesDialog

        dialog = AssetProfilesDialog(self)
        dialog.profile_chosen.connect(self._activate_asset_profile)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def _activate_asset_profile(self, folder: str) -> None:
        result = self._services.switch_asset_profile(folder)
        if not result.ok:
            if result.blocker == "RME-PROFILE-RESTART":
                QMessageBox.information(
                    self,
                    "Asset Profiles",
                    f"{result.message}\n\nRestart RME Alpha AI to load the new catalog.",
                )
            else:
                QMessageBox.warning(self, "Asset Profiles", result.message)
            return
        self._scene.reload_render_catalog()
        self._rme_palette_dock.refresh_document_state()
        self._minimap_dock.schedule_refresh(self._view.floor, self._view.visible_bounds())
        self.statusBar().showMessage(str(result.message), 8000)

    def locate_assets(self) -> None:
        from workspace_core.setup_dialog import run_asset_setup_dialog
        from workspace_core.startup import (
            StartupConfigStore,
            configure_asset_environment,
            persist_valid_config,
        )

        initial = getattr(self._engine.asset_provider, "asset_root", "")
        result = run_asset_setup_dialog(initial, parent=self)
        if result is None or not result.ok:
            return
        persist_valid_config(StartupConfigStore(), result)
        configure_asset_environment(result.config)
        if not self._reload_viewport_catalog(result.config):
            QMessageBox.information(
                self,
                "Tibia Assets",
                "The asset location was validated and saved. Restart RME Alpha AI to reload the catalog.",
            )

    def _reload_viewport_catalog(self, config) -> bool:
        """Live-reload the viewport renderer when the database is unchanged.

        Same-database confirmations repaint in place (no restart). A switch to
        a different appearances file keeps the restart requirement: engine
        bindings and tile stacks are version-bound, matching RME.
        """
        scene = getattr(self, "_scene", None)
        if scene is None:
            return False
        current = scene.current_appearances_file()
        wanted = str(getattr(config, "appearances_file", "") or "")
        if not wanted or (current and current != wanted):
            return False
        return bool(scene.reload_render_catalog())

    def _configure_creature_environment(self) -> None:
        """Expose the persisted RME creature directories to the certified loaders."""
        configured = {
            "RME_MONSTER_ROOT": str(
                self._settings.value("creatures/monster_lua_directory", "") or ""
            ).strip(),
            "RME_NPC_ROOT": str(
                self._settings.value("creatures/npc_lua_directory", "") or ""
            ).strip(),
        }
        for variable, path in configured.items():
            if path and os.path.isdir(path):
                os.environ[variable] = path
            else:
                os.environ.pop(variable, None)

    def _on_language_changed(self, _code: str) -> None:
        """Refresh the live surfaces that already support retranslation."""
        action_keys = {
            "_act_new_project": "new", "_act_open_otbm": "open_map", "_act_save": "save",
            "_act_save_as": "save_as", "_act_close_document": "close", "_undo_action": "undo",
            "_redo_action": "redo", "_act_copy": "copy", "_act_paste": "paste",
            "_act_delete": "delete", "_act_zoom_in": "zoom_in", "_act_zoom_out": "zoom_out",
            "_act_reset_zoom": "reset_zoom", "_act_toggle_grid": "show_grid", "_act_go_to": "go_to",
            "_act_tool_select": "select_tool", "_act_tool_brush": "brush", "_act_tool_eraser": "eraser",
            "_act_tool_move": "move", "_act_preferences": "preferences",
        }
        for attribute, key in action_keys.items():
            action = getattr(self, attribute, None)
            if action is not None:
                action.setText(tr(key))
        self._retranslate_menu_actions(self.menuBar().actions())
        self._retranslate_widgets()
        self._act_ai_studio.setText("AI Studio")
        menu_keys = (("File", "file"), ("Edit", "edit"), ("Map", "map"), ("Selection", "select"), ("View", "view"), ("Window", "window"), ("Floor", "floor"), ("About", "about"))
        for menu_name, key in menu_keys:
            menu = self._menus.get(menu_name)
            if menu is not None:
                menu.setTitle(tr(key))
        if hasattr(self, "_mcp_control_dock"):
            self._mcp_control_dock.retranslate()
        self.statusBar().showMessage(tr("language") + ": " + LANGUAGES.get(language(), language()), 2500)

    def _retranslate_menu_actions(self, actions) -> None:
        for action in actions:
            if action.menu() is not None:
                self._retranslate_menu_actions(action.menu().actions())
            source = action.property("rme_source_text") or action.text()
            if not action.property("rme_source_text"):
                action.setProperty("rme_source_text", source)
            translated = translate_action_text(str(source))
            if translated != action.text():
                action.setText(translated)

    def _retranslate_widgets(self) -> None:
        for widget in self.findChildren(QWidget):
            if isinstance(widget, QComboBox):
                for index in range(widget.count()):
                    source = widget.itemData(index, Qt.UserRole + 10) or widget.itemText(index)
                    widget.setItemData(index, source, Qt.UserRole + 10)
                    widget.setItemText(index, translate_action_text(str(source)))
                continue
            if not isinstance(widget, (QPushButton, QLabel, QGroupBox, QDockWidget)):
                continue
            source = widget.property("rme_source_text") or widget.windowTitle() if isinstance(widget, QDockWidget) else widget.property("rme_source_text") or widget.text()
            if not source:
                continue
            widget.setProperty("rme_source_text", source)
            translated = translate_action_text(str(source))
            if isinstance(widget, QDockWidget):
                widget.setWindowTitle(translated)
            else:
                widget.setText(translated)

    def _show_preferences(self) -> None:
        """Configure the same external creature catalogs consumed by Canary/RME."""
        # Use a true top-level dialog. On Windows, a child QDialog with custom
        # window flags can be created behind the maximized editor, which makes
        # the menu action look unresponsive.
        dialog = QDialog(None)
        # Keep Preferences as a real top-level HUD.  A menu-triggered child
        # dialog can otherwise be created behind the main window on Windows,
        # making the action appear to do nothing.
        dialog.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowCloseButtonHint)
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        self._preferences_dialog = dialog
        dialog.finished.connect(lambda _result: setattr(self, "_preferences_dialog", None))
        dialog.setWindowTitle(tr("preferences_title"))
        dialog.setMinimumWidth(700)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        language_combo = QComboBox(dialog)
        for code, label in LANGUAGES.items():
            language_combo.addItem(label, code)
        language_combo.setCurrentIndex(max(0, language_combo.findData(language())))
        form.addRow(tr("language") + ":", language_combo)

        # RME Directories page parity: the client folder owns appearances-*.dat
        # and catalog-content.json, resolved from preferences at startup and
        # here. Users point it at their own client location.
        from workspace_core.startup import StartupConfigStore

        stored_client = StartupConfigStore().load().asset_folder
        initial_client = str(
            stored_client
            or os.environ.get("RME_AGENT_ASSET_PATH", "")
            or getattr(self._engine.asset_provider, "asset_root", "")
            or ""
        )
        client_edit = QLineEdit(initial_client)
        monster_edit = QLineEdit(
            str(self._settings.value("creatures/monster_lua_directory", "") or "")
        )
        npc_edit = QLineEdit(
            str(self._settings.value("creatures/npc_lua_directory", "") or "")
        )

        def directory_row(editor: QLineEdit, title: str) -> QWidget:
            row = QWidget(dialog)
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.addWidget(editor, 1)
            browse = QPushButton(tr("browse"), row)

            def choose_directory() -> None:
                selected = QFileDialog.getExistingDirectory(
                    dialog, title, editor.text().strip()
                )
                if selected:
                    editor.setText(selected)

            browse.clicked.connect(choose_directory)
            row_layout.addWidget(browse)
            return row

        form.addRow(
            tr("client_directory"),
            directory_row(client_edit, tr("select_client_directory")),
        )
        form.addRow(
            tr("monsters_lua"),
            directory_row(monster_edit, tr("select_monsters_lua")),
        )
        form.addRow(
            tr("npcs_lua"),
            directory_row(npc_edit, tr("select_npcs_lua")),
        )
        layout.addLayout(form)

        assets_button = QPushButton(tr("locate_assets"), dialog)
        assets_button.clicked.connect(self.locate_assets)
        layout.addWidget(assets_button)

        from panels.version_widgets import (
            DIM_BADGE_QSS,
            LIME_BADGE_QSS,
            badge_text,
            build_support_table,
        )
        from workspace_core.asset_versions import detect_asset_version, supported_versions

        version_badge = QLabel("", dialog)
        version_badge.setAlignment(Qt.AlignCenter)
        version_badge.setMinimumWidth(150)

        def refresh_version_badge() -> None:
            folder = client_edit.text().strip()
            if not folder or not os.path.isdir(folder):
                version_badge.setText(tr("version_none"))
                version_badge.setStyleSheet(DIM_BADGE_QSS)
                version_badge.setToolTip("")
                return
            info = detect_asset_version(folder)
            text, highlighted = badge_text(info, tr)
            version_badge.setText(text)
            version_badge.setStyleSheet(LIME_BADGE_QSS if highlighted else DIM_BADGE_QSS)
            version_badge.setToolTip(str(info.get("folder") or ""))

        support_box = QGroupBox(tr("version_support"), dialog)
        support_layout = QVBoxLayout(support_box)
        support_layout.addWidget(build_support_table(supported_versions(), tr, support_box))
        layout.addWidget(support_box)

        badge_debounce = QTimer(dialog)
        badge_debounce.setSingleShot(True)
        badge_debounce.setInterval(800)
        badge_debounce.timeout.connect(refresh_version_badge)
        client_edit.textChanged.connect(lambda _text: badge_debounce.start())
        refresh_version_badge()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Cancel,
            parent=dialog,
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        bottom_row = QHBoxLayout()
        bottom_row.addWidget(version_badge)
        bottom_row.addStretch(1)
        bottom_row.addWidget(buttons)
        layout.addLayout(bottom_row)

        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        set_language(str(language_combo.currentData()))

        monster_path = monster_edit.text().strip()
        npc_path = npc_edit.text().strip()
        invalid = [
            label
            for label, path in (
                ("Monsters Lua directory", monster_path),
                ("NPCs Lua directory", npc_path),
            )
            if path and not os.path.isdir(path)
        ]
        if invalid:
            QMessageBox.warning(
                self,
                "Preferences",
                "These directories do not exist:\n\n" + "\n".join(invalid),
            )
            return

        from dataclasses import replace

        from workspace_core.startup import (
            AssetValidationResult,
            AssetValidator,
            StartupConfigStore,
            configure_asset_environment,
            persist_valid_config,
        )

        # RME Apply parity: the client folder is validated (exactly one
        # appearances-*.dat + catalog) before anything is saved.
        client_path = client_edit.text().strip()
        client_changed = bool(client_path) and client_path != initial_client
        if client_path and not os.path.isdir(client_path):
            QMessageBox.warning(
                self,
                "Preferences",
                "This directory does not exist:\n\n" + client_path,
            )
            return
        client_result = None
        if client_changed:
            client_result = AssetValidator().validate(client_path)
            if not client_result.ok:
                QMessageBox.warning(
                    self,
                    "Preferences",
                    "Invalid client folder:\n\n"
                    + "\n".join(client_result.diagnostics.lines()),
                )
                return
            confirmed = AssetValidationResult(
                client_result.state,
                replace(client_result.config, user_confirmed_assets=True),
                client_result.diagnostics,
            )
            persist_valid_config(StartupConfigStore(), confirmed)
            configure_asset_environment(confirmed.config)

        self._settings.setValue("creatures/monster_lua_directory", monster_path)
        self._settings.setValue("creatures/npc_lua_directory", npc_path)
        self._settings.sync()
        self._configure_creature_environment()
        self._services.configure_creature_catalog(
            (monster_path,) if monster_path else (),
            (npc_path,) if npc_path else (),
        )
        self._scene.refresh_creature_roots()
        self._rme_palette_dock.refresh_document_state()
        monsters = self._services.get_creature_catalog("monster")
        npcs = self._services.get_creature_catalog("npc")
        resolved_monsters = sum(1 for entry in monsters.entries("monster") if entry.resolved)
        resolved_npcs = sum(1 for entry in npcs.entries("npc") if entry.resolved)
        self.statusBar().showMessage(
            f"Creature catalogs loaded: {resolved_monsters} monsters, "
            f"{resolved_npcs} NPCs",
            8000,
        )
        if client_changed:
            if self._reload_viewport_catalog(confirmed.config):
                self.statusBar().showMessage("Render catalog reloaded.", 8000)
            else:
                # Switching to a different client version needs an app restart
                # (Redux known issues); providers bind the database at
                # construction and tile stacks are version-bound.
                QMessageBox.information(
                    self,
                    "Tibia Assets",
                    "The client folder was validated and saved. "
                    "Restart RME Alpha AI to reload the render catalog.",
                )

    def open_map(self, path: str):
        self._capture_live_tab()
        try:
            pending_doc_id = self._services.new_document()
        except RuntimeError as exc:
            logger.error("MAP_OPEN_DOCUMENT_FAILED message=%s", exc)
            self._status_bar.showMessage(str(exc), 5000)
            self._refresh_shell_state()
            return None
        result = self._services.editor.open_map(path)
        if result.ok:
            document = self._services.editor.active_document
            if document is not None:
                new_id = self._add_document_tab(
                    document.name, document.source_path, document=document,
                    doc_id=pending_doc_id,
                )
                self._close_pristine_tabs(except_id=new_id)
            self._on_map_opened_update_viewport()
        else:
            try:
                self._services.close_document_id(pending_doc_id)
            except Exception:
                logger.exception("MAP_OPEN_CLEANUP_FAILED")
            live = self._live_record()
            if live is not None and live.doc_id is not None:
                restore = self._services.switch_document(live.doc_id)
                if not restore.ok:
                    logger.error("MAP_OPEN_RESTORE_FAILED message=%s", restore.message)
        self._refresh_shell_state()
        return result

    def save_project(self):
        path = self._services.project.project_path
        if path is None:
            path, _filter = QFileDialog.getSaveFileName(
                self, "Save Project", "",
                "RME Projects (*.rme *.json);;All Files (*)"
            )
            if not path:
                return
        result = self._services.project.save_project(path)
        self._refresh_shell_state()
        return result

    def save_map(self):
        lifecycle = self._services.editor.document_lifecycle
        state = lifecycle.state()
        if not state.source_path:
            return self.save_map_as_dialog()
        result = lifecycle.save()
        self._sync_live_record_after_save(result)
        if result is not None and result.ok:
            document = self._services.editor.active_document
            if document is not None and document.source_path:
                self._start_reference_learning(document.source_path)
        self._show_operation_status(result)
        self._refresh_shell_state()
        return result

    def save_map_as_dialog(self):
        document = self._services.editor.active_document
        suggested = document.source_path if document is not None else ""
        path, _filter = QFileDialog.getSaveFileName(
            self, "Save OTBM As", suggested or "", "OTBM maps (*.otbm)"
        )
        if not path:
            return None
        result = self._services.editor.document_lifecycle.save(path)
        self._sync_live_record_after_save(result)
        if result is not None and result.ok:
            document = self._services.editor.active_document
            if document is not None and document.source_path:
                self._start_reference_learning(document.source_path)
        self._show_operation_status(result)
        self._refresh_shell_state()
        return result

    def _sync_live_record_after_save(self, result) -> None:
        if result is None or not result.ok:
            return
        record = self._live_record()
        if record is None:
            return
        record.dirty = False
        record.pristine = False
        document = self._services.editor.active_document
        record.document = document
        if document is not None:
            record.name = document.name
            record.path = document.source_path
        self._update_tab_text(record)

    def export_otbm_dialog(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export OTBM", "", "OTBM maps (*.otbm)"
        )
        if path:
            self.export_otbm(path)

    def export_otbm(self, path: str):
        result = self._services.editor.document_lifecycle.export_copy(path)
        self._show_operation_status(result)
        self._refresh_shell_state()
        return result

    def export_lua_dialog(self) -> None:
        path, _filter = QFileDialog.getSaveFileName(
            self, "Export Lua", "", "Lua scripts (*.lua)"
        )
        if path:
            self.export_lua(path)

    def export_lua(self, path: str):
        result = self._services.map.export_lua(path)
        self._show_operation_status(result)
        self._refresh_shell_state()
        return result

    def _import_creatures(self, kind: str) -> None:
        """File > Import Monsters/NPCs (RME importXMLFromOT parity).

        Merges creature TYPE definitions from user-picked *.xml/*.lua
        files into the session catalog, renderer looks and both palettes.
        Invalid files are reported, never applied — map tiles and spawns
        are untouched.
        """
        from workspace_core.editor.creature_catalog_loader import (
            CreatureCatalogEntry,
            register_session_entry,
        )
        from workspace_core.rendering.creature_look import (
            import_creature_file,
            register_session_look,
        )

        title = "Import Monsters" if kind == "monster" else "Import NPCs"
        paths, _filter = QFileDialog.getOpenFileNames(
            self, f"{title} (*.xml, *.lua)", "",
            "Creature files (*.xml *.lua)",
        )
        if not paths:
            return
        imported = 0
        warnings: list[str] = []
        for raw in paths:
            accepted, file_warnings = import_creature_file(raw, kind)
            warnings.extend(file_warnings)
            for name, entry_kind, look in accepted:
                if not register_session_look(entry_kind, name, look):
                    warnings.append(f"{os.path.basename(raw)}: rejected '{name}' (empty look)")
                    continue
                register_session_entry(CreatureCatalogEntry(
                    name, entry_kind, str(raw), "imported_session", True,
                ))
                imported += 1
        try:
            self._rme_palette_dock._refresh_creature_page("Monster Palette")
            self._rme_palette_dock._refresh_creature_page("Npc Palette")
        except Exception:
            pass
        lines = [f"Imported {imported} creature type(s) from {len(paths)} file(s)."]
        lines.extend(warnings[:12])
        if len(warnings) > 12:
            lines.append(f"… and {len(warnings) - 12} more warning(s).")
        QMessageBox.information(self, title, "\n".join(lines))

    def _export_tilesets_dialog(self) -> None:
        """File > Export > Export Tilesets (RME parity: tilesets XML)."""
        folder = QFileDialog.getExistingDirectory(self, "Export Tilesets - Output Folder")
        if not folder:
            return
        try:
            text = self._services.editor.brush_database.export_tilesets_xml()
        except Exception as exc:
            QMessageBox.warning(self, "Export Tilesets", f"Could not serialize tilesets: {exc}")
            return
        target = os.path.join(folder, "tilesets.xml")
        try:
            with open(target, "w", encoding="utf-8") as handle:
                handle.write(text)
        except OSError as exc:
            QMessageBox.warning(self, "Export Tilesets", f"Could not write file: {exc}")
            return
        QMessageBox.information(self, "Export Tilesets", f"Successfully saved Tilesets\n{target}")
        self.statusBar().showMessage(f"Tilesets exported to {target}", 5000)

    def _export_minimap_dialog(self) -> None:
        """File > Export > Export Minimap (RME ExportMiniMapWindow parity)."""
        from PySide6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLineEdit, QPushButton, QSpinBox, QVBoxLayout

        document = self._services.editor.active_document
        source_path = getattr(document, "source_path", None) if document is not None else None
        if not source_path:
            QMessageBox.warning(self, "Export Minimap", "Open a map first.")
            return
        stem = os.path.splitext(os.path.basename(str(source_path)))[0] or "minimap"
        dialog = QDialog(self)
        dialog.setWindowTitle("Export Minimap")
        dialog.resize(420, 300)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        folder_edit = QLineEdit(dialog)
        browse = QPushButton("Browse...", dialog)
        folder_row = QHBoxLayout()
        folder_row.addWidget(folder_edit, 1)
        folder_row.addWidget(browse)
        form.addRow("Output Folder", folder_row)
        name_edit = QLineEdit(stem, dialog)
        form.addRow("File Name", name_edit)
        format_combo = QComboBox(dialog)
        format_combo.addItem("PNG Image (*.png)", "PNG")
        format_combo.addItem("BMP Image (*.bmp)", "BMP")
        format_combo.addItem("OTMM Client Minimap (*.otmm) — needs certified writer", "OTMM")
        format_combo.model().item(2).setEnabled(False)
        form.addRow("Format", format_combo)
        has_selection = bool(
            getattr(
                self._services.editor.selection_controller.get_selection_state(),
                "selected_tiles", (),
            )
        )
        area_combo = QComboBox(dialog)
        area_combo.addItem("All Floors", "all")
        area_combo.addItem("Ground Floor", "ground")
        area_combo.addItem("Specific Floor", "floor")
        if has_selection:
            area_combo.addItem("Selected Area", "selection")
        form.addRow("Area", area_combo)
        floor_spin = QSpinBox(dialog)
        floor_spin.setRange(0, 15)
        floor_spin.setValue(7)
        floor_spin.setEnabled(False)
        form.addRow("Floor", floor_spin)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, dialog)
        layout.addWidget(buttons)
        browse.clicked.connect(
            lambda: folder_edit.setText(QFileDialog.getExistingDirectory(dialog, "Export Minimap - Output Folder") or folder_edit.text())
        )
        area_combo.currentIndexChanged.connect(
            lambda index: floor_spin.setEnabled(area_combo.itemData(index) == "floor")
        )
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        if dialog.exec() != QDialog.Accepted:
            return
        folder = folder_edit.text().strip()
        name = name_edit.text().strip()
        if not folder or not os.path.isdir(folder):
            QMessageBox.warning(self, "Export Minimap", "Pick an existing output folder.")
            return
        if not name:
            QMessageBox.warning(self, "Export Minimap", "File name cannot be empty.")
            return
        self._export_minimap(
            folder, name, str(format_combo.currentData() or "PNG"),
            str(area_combo.currentData() or "all"), int(floor_spin.value()),
        )

    def _export_minimap(self, folder: str, name: str, fmt: str, area: str, floor: int) -> None:
        from workspace_core.editor.iominimap import collect_area_pixels, export_image

        try:
            bounds = self._services.map.get_map_bounds()
            x1, y1, x2, y2 = (int(value) for value in bounds)
        except Exception as exc:
            QMessageBox.warning(self, "Export Minimap", f"Cannot read map bounds: {exc}")
            return
        if area == "selection":
            tiles = tuple(
                getattr(
                    self._services.editor.selection_controller.get_selection_state(),
                    "selected_tiles", (),
                )
            )
            if not tiles:
                QMessageBox.warning(self, "Export Minimap", "Nothing selected.")
                return
            xs = [int(tile.x) for tile in tiles]
            ys = [int(tile.y) for tile in tiles]
            zs = sorted({int(tile.z) for tile in tiles})
            x1, y1, x2, y2 = min(xs), min(ys), max(xs) + 1, max(ys) + 1
            floors = zs
        elif area == "ground":
            floors = [7]
        elif area == "floor":
            floors = [max(0, min(15, int(floor)))]
        else:
            floors = [
                z for z in range(16)
                if tuple(self._services.map.get_floor_tile_coords(z))
            ]
            if not floors:
                QMessageBox.warning(self, "Export Minimap", "The map has no tiles.")
                return
        try:
            layers = collect_area_pixels(self._services, x1, y1, x2, y2, floors)
        except Exception as exc:
            QMessageBox.warning(self, "Export Minimap", f"Could not render minimap: {exc}")
            return
        if not layers:
            QMessageBox.warning(self, "Export Minimap", "Nothing to export on those floors.")
            return
        extension = "png" if fmt == "PNG" else "bmp"
        written: list[str] = []
        try:
            for z, (width, height, pixels) in sorted(layers.items()):
                data = export_image(width, height, pixels, fmt)
                target = os.path.join(folder, f"{name}-{z}.{extension}")
                with open(target, "wb") as handle:
                    handle.write(data)
                written.append(target)
        except (OSError, ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "Export Minimap", f"Could not write image: {exc}")
            return
        QMessageBox.information(
            self, "Export Minimap",
            "Minimap exported:\n" + "\n".join(written),
        )
        self.statusBar().showMessage(f"Minimap exported ({len(written)} floor(s))", 5000)

    # -----------------------------------------------------------------
    # Edit actions
    # -----------------------------------------------------------------
    def undo(self):
        result = self._services.map.undo()
        if result.ok:
            coords = tuple(result.payload or ())
            if coords:
                self._scene.invalidate_changed_chunks(coords)
                # Fase 10: registrar edición humana (deshacer de operación IA)
                self._record_human_edit_from_coords(coords)
            else:
                self._scene.clear_render_caches()
                self._scene.render_visible_chunks()
            self._minimap_dock.schedule_refresh(self._view.floor, self._view.visible_bounds())
        self._show_operation_status(result)
        self._refresh_shell_state()
        return result

    def redo(self):
        result = self._services.map.redo()
        if result.ok:
            coords = tuple(result.payload or ())
            if coords:
                self._scene.invalidate_changed_chunks(coords)
                # Fase 10: registrar edición humana (rehacer tras deshacer IA)
                self._record_human_edit_from_coords(coords)
            else:
                self._scene.clear_render_caches()
                self._scene.render_visible_chunks()
            self._minimap_dock.schedule_refresh(self._view.floor, self._view.visible_bounds())
        self._show_operation_status(result)
        self._refresh_shell_state()
        return result

    # -----------------------------------------------------------------
    # Human-in-the-Loop feedback (Fase 10)
    # -----------------------------------------------------------------
    def _record_human_edit_from_coords(self, coords: tuple) -> None:
        """Registra edición humana en las coordenadas dadas tras undo/redo.

        Recopila los tile_stacks actuales de cada coordenada y los envía
        al HumanFeedbackTracker para emparejar con el before_ai almacenado.
        """
        try:
            from workspace_core.interfaces import TileCoord
        except Exception:
            return

        stacks: list = []
        for c in coords:
            if len(c) < 3:
                continue
            x, y, z = int(c[0]), int(c[1]), int(c[2])
            try:
                stack = self._services.map.get_tile_stack(x, y, z)
            except Exception:
                stack = None
            stacks.append(((x, y, z), stack))

        # Registrar una entrada por coordenada (el tracker agrupa por región)
        for (x, y, z), stack in stacks:
            try:
                self._feedback_tracker.record_edit_at_coord(
                    x, y, z, [((x, y, z), stack)],
                    action_kind=ACTION_AI_UNDO_REJECTION,
                )
            except Exception:
                pass  # no bloquear la UI por errores de feedback

    # -----------------------------------------------------------------
    # View actions
    # -----------------------------------------------------------------
    def change_floor(self, z: int) -> None:
        floor = self._services.editor.set_active_floor(z)
        self._view.set_floor(floor)
        for action in getattr(self, "_floor_actions", ()):
            action.setChecked(int(action.data()) == floor)
        self._refresh_shell_state()

    def show_go_to_coordinates(self) -> None:
        min_x, min_y, max_x, max_y = self._view.visible_bounds()
        x = (min_x + max_x) // 2
        y = (min_y + max_y) // 2
        if self._goto_dialog is None:
            self._goto_dialog = GoToCoordinatesDialog(x, y, self._view.floor, self)
            self._goto_dialog.go_button.clicked.connect(self._go_to_dialog_position)
            self._goto_dialog.destroyed.connect(lambda: setattr(self, "_goto_dialog", None))
        else:
            self._goto_dialog.x_spin.setValue(x)
            self._goto_dialog.y_spin.setValue(y)
            self._goto_dialog.z_spin.setValue(self._view.floor)
        self._goto_dialog.show()
        self._goto_dialog.raise_()
        self._goto_dialog.activateWindow()

    def _go_to_dialog_position(self) -> None:
        if self._goto_dialog is None:
            return
        x, y, z = self._goto_dialog.position()
        self._navigate_to_position(x, y, z)
        self._status_bar.showMessage(f"Position: {x}, {y}, {z}", 3000)

    def _go_to_town_position(self, x: int, y: int, z: int) -> None:
        self._navigate_to_position(x, y, z)
        self._status_bar.showMessage(f"Town temple: {x}, {y}, {z}", 3000)

    def _navigate_to_position(self, x: int, y: int, z: int, *, remember: bool = True) -> None:
        """Use the single viewport/camera path for Go To and town navigation."""
        if remember:
            min_x, min_y, max_x, max_y = self._view.visible_bounds()
            self._position_history.append(((min_x + max_x) // 2, (min_y + max_y) // 2, self._view.floor))
            self._position_history = self._position_history[-20:]
        self._view.center_on_tile(x, y, z)
        controller = self._services.editor.viewport_controller
        # MapView has already committed the floor transition through MapScene.
        # Mirror that resulting floor in the navigation state without issuing a
        # second map command.
        controller.state.floor = self._view.floor
        controller.set_center_tile(x, y, self._view.floor)

    def open_log_folder(self) -> None:
        from workspace_core.logging_setup import log_directory

        path = log_directory()
        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except OSError as exc:
            logger.exception("OPEN_LOG_FOLDER_FAILED path=%s", path)
            QMessageBox.warning(self, "Application Log", f"Could not open:\n{path}\n\n{exc}")

    def reset_zoom(self) -> None:
        zoom = self._services.editor.viewport_controller.reset_zoom()
        self._view.set_zoom(zoom)

    def _open_image_reference_dialog(self) -> None:
        dialog = ImageReferenceDialog(Path.cwd(), self)
        dialog.prompt_ready.connect(self._ai_dock.set_prompt_text)
        dialog.exec()

    def toggle_grid(self, checked: bool | None = None) -> None:
        visible = self._services.editor.viewport_controller.toggle_grid(
            self._act_toggle_grid.isChecked() if checked is None else checked
        )
        self._view.set_grid_visible(visible)

    # -----------------------------------------------------------------
    # Tools actions
    # -----------------------------------------------------------------
    def validate_region(self) -> None:
        bounds = self._services.map.get_visible_bounds()
        result = self._services.validator.validate_world_region(bounds)
        msg = (
            "Validation passed"
            if result.ok
            else f"Validation failed: {result.message}"
        )
        self._status_bar.showMessage(msg, 5000)
        self._console_dock.refresh()
        self._refresh_shell_state()

    def run_critic(self) -> None:
        result = self._services.critic.run_critic()
        if result.ok:
            payload = result.payload
            msg = (
                f"Critic passed. Details: {payload}"
                if payload
                else "Critic passed."
            )
        else:
            msg = f"Critic failed: {result.message}"
        QMessageBox.information(self, "Critic Result", msg)
        self._console_dock.refresh()
        self._refresh_shell_state()

    def run_blueprint_dialog(self) -> None:
        blueprint_id, ok = QInputDialog.getText(
            self,
            "Run Blueprint",
            "Blueprint ID:",
        )
        if ok and blueprint_id:
            self._run_blueprint(blueprint_id)

    def _run_blueprint(self, blueprint_id: str) -> None:
        result = self._services.blueprint.run_blueprint(blueprint_id)
        msg = (
            "Blueprint executed successfully"
            if result.ok
            else f"Blueprint failed: {result.message}"
        )
        self._status_bar.showMessage(msg, 5000)
        if result.ok:
            self._services.editor.document_lifecycle.mark_mutated()
            self._mark_live_tab_mutated()
            self._scene.render_visible_chunks()
        self._console_dock.refresh()
        self._refresh_shell_state()

    def generate_region_dialog(self) -> None:
        prompt, ok = QInputDialog.getText(
            self,
            "Generate Region",
            "Describe the region:",
        )
        if ok and prompt:
            self._generate_region(prompt)

    def _generate_region(self, prompt: str) -> None:
        result = self._services.world_engine.generate_region(prompt)
        msg = (
            "Region generated successfully"
            if result.ok
            else f"Generation failed: {result.message}"
        )
        self._status_bar.showMessage(msg, 5000)
        if result.ok:
            payload = result.payload if isinstance(result.payload, dict) else {}
            output = payload.get("output")
            if output:
                opened = self._services.editor.open_map(str(output))
                if opened.ok:
                    self._on_map_opened_update_viewport()
            else:
                self._scene.render_visible_chunks()
        self._console_dock.refresh()
        self._refresh_shell_state()

    # -----------------------------------------------------------------
    # AI actions (delegated to ai_dock)
    # -----------------------------------------------------------------
    def _show_ai_studio(self) -> None:
        self.addDockWidget(Qt.RightDockWidgetArea, self._ai_dock)
        self._ai_dock.show()
        self._ai_dock.raise_()
        self.resizeDocks([self._ai_dock], [320], Qt.Horizontal)
        self._ai_dock.focus_prompt()

    def _ai_generate_proposal(self) -> None:
        self._ai_dock._on_generate()

    def _ai_approve_proposal(self) -> None:
        self._ai_dock._on_approve()

    def _ai_reject_proposal(self) -> None:
        self._ai_dock._on_reject()

    def _on_ai_approval_busy_changed(self, busy: bool) -> None:
        if busy:
            self._viewport_observer_timer.stop()
            self._view.suspend_visible_refresh(True)
            self._view.setEnabled(False)
            self._minimap_dock.setUpdatesEnabled(False)
            self._status_bar.showMessage("AI: validating and applying the certified transaction")
            return

        self._view.setEnabled(True)
        self._minimap_dock.setUpdatesEnabled(True)
        self._view.suspend_visible_refresh(False)
        self._viewport_observer_timer.start()
        self._status_bar.clearMessage()

    def _on_ai_proposal_applied(self, coords) -> None:
        affected = tuple(coords or ())
        if affected:
            # Large AI maps must not force an off-screen repaint or minimap
            # rebuild. The certified transaction already contains every tile;
            # the UI only needs to invalidate what the user can currently see.
            large_update = len(affected) > 4096
            bounds = (
                min(coord.x for coord in affected),
                min(coord.y for coord in affected),
                max(coord.x for coord in affected) + 1,
                max(coord.y for coord in affected) + 1,
            )
            self._services.editor.dirty_chunk_manager.mark_coords(affected)
            visible_bounds = self._view.visible_bounds()
            if large_update:
                vx1, vy1, vx2, vy2 = visible_bounds
                render_coords = tuple(
                    coord for coord in affected
                    if vx1 <= coord.x < vx2 and vy1 <= coord.y < vy2
                )
            else:
                render_coords = affected
            self._scene.invalidate_changed_chunks(render_coords)
            refresh_bounds = visible_bounds if large_update else bounds
            self._scene.refresh_visible_bounds(refresh_bounds)
            if not large_update:
                self._view.fit_initial_region(bounds)
            self._scene.document_mutated.emit(affected)
        self._scene.clear_ai_diff_overlay()
        self._action_history_dock.refresh()
        if len(affected) <= 4096:
            self._minimap_dock.schedule_refresh(self._view.floor, self._view.visible_bounds())
        self._refresh_shell_state()

    # -----------------------------------------------------------------
    # Diagnostics
    # -----------------------------------------------------------------
    def show_matrix_audit_hud(self) -> None:
        from panels.matrix_audit_hud import MatrixAuditHud

        hud = getattr(self, "_matrix_audit_hud", None)
        try:
            visible = hud is not None and hud.isVisible()
        except RuntimeError:
            visible = False
            hud = None
        if not visible:
            hud = MatrixAuditHud(self)
            self._matrix_audit_hud = hud
            hud.show()
        hud.raise_()
        hud.activateWindow()

    def show_diagnostics_dialog(self) -> None:
        report = self._services.diagnostics.get_full_report()
        text = "\n".join(
            f"{k}: {v}" for k, v in report.items()
        )
        QMessageBox.information(
            self, "Workspace Diagnostics", text
        )

    def _show_about(self) -> None:
        hud = AboutHud(self)
        hud.adjustSize()
        hud.move(self.geometry().center() - hud.rect().center())
        hud.show()
        self._about_hud = hud

    def _show_privacy(self) -> None:
        hud = PrivacyHud(self)
        hud.adjustSize()
        hud.move(self.geometry().center() - hud.rect().center())
        hud.show()
        self._privacy_hud = hud

    def _open_tile_diagnostic(self) -> None:
        from panels.tile_diagnostic_hud import TileDiagnosticHud

        hud = getattr(self, "_tile_diagnostic_hud", None)
        try:
            visible = hud is not None and hud.isVisible()
        except RuntimeError:
            visible = False
            hud = None
        if not visible:
            hud = TileDiagnosticHud(self)
            hud.show()
            self._tile_diagnostic_hud = hud
        hud.raise_()
        hud.activateWindow()

    def _open_animation_inspector(self) -> None:
        from panels.animation_inspector_hud import AnimationInspectorHud

        hud = getattr(self, "_animation_inspector_hud", None)
        try:
            visible = hud is not None and hud.isVisible()
        except RuntimeError:
            visible = False
            hud = None
        if not visible:
            hud = AnimationInspectorHud(self)
            hud.show()
            self._animation_inspector_hud = hud
        hud.raise_()
        hud.activateWindow()

    def _open_npc_maker(self) -> None:
        from panels.npc_maker_hud import NpcMakerHud

        hud = getattr(self, "_npc_maker_hud", None)
        try:
            visible = hud is not None and hud.isVisible()
        except RuntimeError:
            visible = False
            hud = None
        if not visible:
            hud = NpcMakerHud(self)
            hud.show()
            self._npc_maker_hud = hud
        hud.raise_()
        hud.activateWindow()

    def _open_house_builder(self) -> None:
        from rme_alpha.house_builder_dock import HouseBuilderDock

        hud = getattr(self, "_house_builder_dock", None)
        try:
            visible = hud is not None and hud.isVisible()
        except RuntimeError:
            visible = False
            hud = None
        if not visible:
            hud = HouseBuilderDock(self)
            hud.show()
            self._house_builder_dock = hud
        hud.raise_()
        hud.activateWindow()


    def _open_lua_studio(self) -> None:
        """Lua menu > Lua Studio (floating script console)."""
        from panels.lua_studio_hud import LuaStudioHud

        hud = getattr(self, "_lua_hud", None)
        try:
            visible = hud is not None and hud.isVisible()
        except RuntimeError:
            visible = False
            hud = None
        if not visible:
            hud = LuaStudioHud(
                self._lua_manager, on_applied=self._on_lua_tiles_applied, parent=self,
            )
            hud.show()
            self._lua_hud = hud
        hud.raise_()
        hud.activateWindow()

    def _on_lua_tiles_applied(self, coords) -> None:
        """Repaint tiles touched by a Lua script run."""
        try:
            self._scene.invalidate_changed_chunks(tuple(coords))
        except Exception:
            pass
        try:
            self._minimap_dock.schedule_refresh(self._view.floor, self._view.visible_bounds())
        except Exception:
            pass
        try:
            self._view.viewport().update()
        except Exception:
            pass

    def _reload_lua_scripts(self) -> None:
        """Lua menu > Reload Scripts (RME LoadScriptsMenu parity)."""
        records = self._lua_manager.discover_scripts()
        self.statusBar().showMessage(f"Lua scripts reloaded ({len(records)} found)", 4000)
        hud = getattr(self, "_lua_hud", None)
        try:
            if hud is not None and hud.isVisible():
                hud.refresh_scripts()
        except RuntimeError:
            pass

    def _open_lua_folder(self) -> None:
        """Lua menu > Open Scripts Folder."""
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._lua_manager.ensure_folder())))

    def _open_script_creator(self) -> None:
        from panels.script_creator_hud import ScriptCreatorHud

        hud = getattr(self, "_script_creator_hud", None)
        try:
            visible = hud is not None and hud.isVisible()
        except RuntimeError:
            visible = False
            hud = None
        if not visible:
            hud = ScriptCreatorHud(self)
            hud.show()
            self._script_creator_hud = hud
        hud.raise_()
        hud.activateWindow()

    # -----------------------------------------------------------------
    # Helpers
    # -----------------------------------------------------------------
    def show_tile_properties(self, x: int, y: int, z: int) -> None:
        self._properties_dock.load_selection(
            (TileCoord(x, y, z),)
        )

    def _show_selected_tile_properties(self) -> None:
        state = self._services.editor.selection_controller.get_selection_state()
        coords = tuple(getattr(state, "selected_tiles", ()) or ())
        if len(coords) != 1:
            QMessageBox.information(self, "Item Properties", "Select exactly one tile.")
            return
        dialog = TilePropertiesDialog(self._services, coords[0], self)
        dialog.metadata_changed.connect(self._on_tile_metadata_changed)
        dialog.exec()

    def _on_selection_changed(self, state) -> None:
        self._status_bar.on_selection_state_changed(state)
        self._properties_dock.load_selection_summary(state)
        if hasattr(self, "_selection_export_dock"):
            self._selection_export_dock.refresh(state)
        # Selection-dependent commands must follow the committed/preview
        # selection immediately; otherwise they remain disabled until some
        # unrelated document-state refresh occurs.
        self._refresh_document_actions()

    def _export_selection(self, path: str) -> None:
        """Export a lossless, serialisable coordinate/tile snapshot."""
        snapshot = self._services.editor.selection_controller.create_snapshot()

        def encode(value):
            if is_dataclass(value):
                return asdict(value)
            if isinstance(value, tuple):
                return list(value)
            if isinstance(value, set):
                return sorted(value)
            return str(value)

        payload = {
            "version": 1,
            "bounds": encode(snapshot.bounds) if snapshot.bounds else None,
            "coords": [encode(coord) for coord in snapshot.coords],
            "tiles": [encode(tile) for tile in snapshot.tiles],
        }
        try:
            renderer = getattr(self._scene, "_tile_renderer", None)
            resolver = getattr(renderer, "sprite_resolver", None)
            sprite_ids: set[int] = set()
            for tile in snapshot.tiles:
                if tile is None:
                    continue
                if tile.ground_id is not None:
                    sprite_ids.add(int(tile.ground_id))
                for item in tile.items or ():
                    raw = item.get("id") if isinstance(item, dict) else getattr(item, "id", item)
                    try:
                        sprite_ids.add(int(raw))
                    except (TypeError, ValueError):
                        continue
            json_data = json.dumps(payload, ensure_ascii=False, indent=2, default=encode).encode("utf-8")
            if path.lower().endswith(".zip"):
                manifest = {"version": 1, "sprites": []}
                with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
                    archive.writestr("map.json", json_data)
                    for sprite_id in sorted(sprite_ids):
                        pixmap = resolver.resolve_pixmap(sprite_id) if resolver is not None else None
                        if pixmap is None:
                            continue
                        buffer = QBuffer()
                        buffer.open(QIODevice.WriteOnly)
                        pixmap.save(buffer, "PNG")
                        filename = f"assets/{sprite_id}.png"
                        archive.writestr(filename, bytes(buffer.data()))
                        buffer.close()
                        manifest["sprites"].append({"id": sprite_id, "file": filename})
                    archive.writestr("manifest.json", json.dumps(manifest, indent=2).encode("utf-8"))
            else:
                Path(path).write_bytes(json_data)
            self.statusBar().showMessage(f"Selección exportada: {path}", 5000)
        except OSError as exc:
            QMessageBox.warning(self, "Exportar selección", f"No se pudo guardar el archivo:\n{exc}")
        self._refresh_document_actions()

    def _on_document_mutated(self, _coords) -> None:
        self._services.editor.document_lifecycle.mark_mutated()
        self._mark_live_tab_mutated()
        self._minimap_dock.schedule_refresh(self._view.floor, self._view.visible_bounds())
        self._schedule_shell_refresh()
        self._schedule_viewport_observer()

    def _schedule_shell_refresh(self) -> None:
        """Coalesce shell/dock rebuilds during a paint stroke."""
        timer = getattr(self, "_shell_refresh_timer", None)
        if timer is None:
            self._refresh_shell_state()
            return
        timer.start()

    def _schedule_viewport_observer(self) -> None:
        timer = getattr(self, "_viewport_observer_timer", None)
        if timer is not None:
            timer.start()

    def _run_viewport_observer(self) -> None:
        if self._viewport_analysis_running or self._map_open_thread is not None:
            return
        self._viewport_analysis_running = True
        bounds = self._view.visible_bounds()
        floor = self._view.floor

        def analyze() -> None:
            result = self._services.viewport_observer.analyze_visible(bounds, floor)
            self.viewport_analysis_completed.emit(result)

        threading.Thread(target=analyze, name="RMEViewportObserver", daemon=True).start()

    @Slot(object)
    def _on_viewport_analysis_completed(self, result) -> None:
        self._viewport_analysis_running = False
        if result.blocker == "RME-VIEWPORT-WARMUP":
            self._viewport_observer_timer.start(1000)
            return
        if not result.ok or not isinstance(result.payload, dict):
            return
        self._viewport_report = result.payload
        self._scene.set_viewport_observations(result.payload)
        self._ai_dock.show_viewport_report(result.payload)
        counts = result.payload.get("counts", {})
        if counts.get("error") or counts.get("warning"):
            self.statusBar().showMessage(
                f"Viewport QA: {counts.get('error', 0)} error(s), {counts.get('warning', 0)} warning(s)",
                5000,
            )

    def _review_viewport_with_ai(self) -> None:
        bounds = self._view.visible_bounds()
        floor = self._view.floor
        self._ai_dock.set_viewport_review_busy(True)

        def review() -> None:
            result = self._services.viewport_observer.review_with_models(bounds, floor)
            self._ai_dock.viewport_review_completed.emit(result)

        threading.Thread(target=review, name="RMEViewportAI", daemon=True).start()

    def _on_viewport_review_completed(self, result) -> None:
        self._ai_dock.set_viewport_review_busy(False)
        if result is None or not result.ok or not isinstance(result.payload, dict):
            if result is not None:
                self._show_operation_status(result)
            return
        self._viewport_report = result.payload
        self._scene.set_viewport_observations(result.payload)
        self._ai_dock.show_viewport_report(result.payload)

    def _on_visual_feedback_blocked(self, report) -> None:
        if not isinstance(report, dict):
            return
        self._viewport_report = report
        self._scene.set_viewport_observations(report)
        self.statusBar().showMessage("Visual QA blocked the transaction; atomic rollback completed", 7000)

        def review() -> None:
            result = self._services.viewport_observer.review_visual_feedback(report)
            self._ai_dock.viewport_review_completed.emit(result)

        threading.Thread(target=review, name="RMEVisualFeedbackAI", daemon=True).start()

    def _stage_viewport_repairs(self) -> None:
        result = self._services.viewport_observer.stage_safe_repairs(self._viewport_report)
        self._ai_dock.show_staged_viewport_diff(result)

    def _on_tile_metadata_changed(self, result) -> None:
        coords = tuple(result.payload or ()) if result and result.ok else ()
        if coords:
            self._services.editor.dirty_chunk_manager.mark_coords(coords)
            self._scene.invalidate_changed_chunks(coords)
            self._scene.update()
        self._on_document_mutated(coords)

    def _on_record_metadata_changed(self, result) -> None:
        if result is None or not result.ok:
            return
        self._services.editor.document_lifecycle.mark_mutated()
        self._mark_live_tab_mutated()
        self._show_operation_status(result)
        self._refresh_metadata_panels()
        self._refresh_document_actions()

    def _on_history_navigated(self, result) -> None:
        if result is None or not result.ok:
            return
        self._scene.render_visible_chunks()
        self._minimap_dock.schedule_refresh(self._view.floor, self._view.visible_bounds())
        self._refresh_shell_state()

    def _update_recent_menu(self) -> None:
        self._recent_menu.clear()
        paths = list(self._settings.value("recent_otbm", [], type=list))
        paths.extend(path for path in self._services.project.recent_projects if path not in paths)
        for path in paths[:10]:
            action = self._make_action(
                path, None, lambda _checked=False, p=path: self._open_recent_path(p)
            )
            self._recent_menu.addAction(action)
        if not paths:
            empty = self._make_action("No recent maps", None, None)
            empty.setEnabled(False)
            self._recent_menu.addAction(empty)

    def _add_recent_otbm(self, path: str) -> None:
        recent = list(self._settings.value("recent_otbm", [], type=list))
        if path in recent:
            recent.remove(path)
        recent.insert(0, path)
        self._settings.setValue("recent_otbm", recent[:10])
        self._update_recent_menu()

    def _open_recent_path(self, path: str) -> None:
        if not os.path.isfile(path):
            QMessageBox.warning(self, "Open Recent", f"The file no longer exists:\n{path}")
            return
        # Paridad RME: abrir suma una pestaña (el prompt vive en el cierre).
        if path.lower().endswith(".otbm"):
            self.open_map_async(path)
        else:
            self._open_project(path)

    def _refresh_shell_state(self, include_metadata: bool = True) -> None:
        self._status_bar.refresh_adapter_state()
        self._status_bar.on_render_stats_changed(self._scene.render_stats())
        self._status_bar.on_tool_changed(self._services.editor.tool_manager.active_tool)
        preview_state = self._services.editor.brush_preview_controller.state
        self._status_bar.on_preview_changed(preview_state.valid, preview_state.visible)
        self._status_bar.on_dirty_chunks_changed(
            len(self._services.editor.dirty_chunk_manager.dirty_chunks)
        )
        self._status_bar.on_selection_state_changed(
            self._services.editor.selection_controller.get_selection_state()
        )
        self._console_dock.refresh()
        if include_metadata:
            self._refresh_metadata_panels()
        self._action_history_dock.refresh()
        self._refresh_document_actions()
        for action in self._unsupported_actions:
            action.setEnabled(False)
            action.setToolTip("Not implemented yet")

    def _poll_core_initialization(self) -> None:
        """Keep the UI responsive while the certified Planner database warms up."""
        state_getter = getattr(self._engine, "initialization_state", None)
        if not callable(state_getter):
            return
        state = state_getter()
        phase = str(state.get("phase", "ready"))
        loading = phase in {"pending", "loading"}
        for action in (
            getattr(self, "_act_open_project", None),
            getattr(self, "_act_open_otbm", None),
            getattr(self, "_act_new_project", None),
        ):
            if action is not None:
                action.setEnabled(not loading and phase == "ready")
        self._view.setEnabled(not loading and phase == "ready")
        if hasattr(self, "_rme_palette_dock"):
            self._rme_palette_dock.setEnabled(not loading and phase == "ready")
        self._status_bar.refresh_adapter_state()
        if loading:
            self.statusBar().showMessage("Loading certified RME Core and Planner knowledge...", 0)
            if not self._core_warmup_timer.isActive():
                self._core_warmup_timer.start()
            return
        self._core_warmup_timer.stop()
        if phase == "ready":
            self._rme_palette_dock.activate_initial_page()
            elapsed = float(state.get("elapsed_ms", 0.0)) / 1000.0
            self.statusBar().showMessage(f"Certified RME Core ready ({elapsed:.1f}s)", 6000)
            self._refresh_shell_state()
            return
        error = str(state.get("error", "Unknown certified Core initialization failure"))
        logger.error("CORE_PROGRESSIVE_UI_FAILED %s", error)
        self.statusBar().showMessage(f"Certified Core unavailable: {error}", 0)

    def _refresh_document_actions(self) -> None:
        state = self._services.editor.document_lifecycle.state()
        self._act_save.setEnabled(state.can_save and state.dirty)
        self._act_save_as.setEnabled(state.can_save_as)
        self._act_export_otbm.setEnabled(state.can_export)
        self._act_export_lua.setEnabled(state.can_export_lua)
        self._undo_action.setEnabled(state.can_undo)
        self._redo_action.setEnabled(state.can_redo)
        has_document = self._services.editor.active_document is not None
        selected = self._services.editor.selection_controller.get_selection_state().selected_tiles
        self._view.set_has_document(has_document)
        for action in getattr(self, "_selection_dependent_actions", ()):
            action.setEnabled(has_document and bool(selected))
        for action in (
            getattr(self, "_act_find_item", None),
            getattr(self, "_act_replace_items", None),
            getattr(self, "_act_new_view", None),
            getattr(self, "_act_screenshot", None),
            getattr(self, "_act_edit_towns", None),
            getattr(self, "_act_edit_items", None),
            getattr(self, "_act_edit_monsters", None),
            getattr(self, "_act_map_properties", None),
            getattr(self, "_act_map_statistics", None),
            getattr(self, "_act_close_document", None),
            getattr(self, "_act_go_to", None),
            getattr(self, "_act_zoom_in", None),
            getattr(self, "_act_zoom_out", None),
            getattr(self, "_act_reset_zoom", None),
            getattr(self, "_act_borderize_map", None),
            getattr(self, "_act_randomize_map", None),
            getattr(self, "_act_cut", None),
            getattr(self, "_act_copy", None),
        ):
            if action is not None:
                action.setEnabled(has_document)
        for action in (
            getattr(self, "_act_delete", None),
            getattr(self, "_act_borderize_selection", None),
            getattr(self, "_act_randomize_selection", None),
        ):
            if action is not None:
                action.setEnabled(has_document and bool(selected))
        if getattr(self, "_act_paste", None) is not None:
            self._act_paste.setEnabled(has_document)
        current_floor = self._view.floor if has_document else -1
        for action in getattr(self, "_floor_actions", ()):
            action.setEnabled(has_document)
            action.setChecked(int(action.data()) == current_floor)
        for action in getattr(self, "_view_layer_actions", ()):
            action.setEnabled(has_document)
        document = self._services.editor.active_document
        name = document.name if document is not None else ""
        marker = "*" if state.dirty else ""
        live = self._live_record()
        if live is not None:
            if state.dirty:
                live.dirty = True
                live.pristine = False
            current_tab = self._tab_index_for_id(live.tab_id)
            if current_tab >= 0:
                self._document_tabs.setTabText(current_tab, f"{name}{marker}")
        elif self._document_tabs.count() > 0:
            current_tab = self._document_tabs.currentIndex()
            if current_tab >= 0:
                self._document_tabs.setTabText(current_tab, f"{name}{marker}")
        if document is None:
            self.setWindowTitle("")
        else:
            self.setWindowTitle(f"{name}{marker}")

    def _show_operation_status(self, result) -> None:
        if result is None:
            return
        prefix = "OK" if result.ok else "Error"
        self._status_bar.showMessage(f"{prefix}: {translate_message(result.message)}", 5000)

    def _confirm_discard_changes(self) -> bool:
        if not self._services.editor.document_lifecycle.state().dirty:
            return True
        answer = QMessageBox.warning(
            self,
            "Unsaved map changes",
            "The current OTBM has unsaved changes.",
            QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel,
            QMessageBox.Save,
        )
        if answer == QMessageBox.Cancel:
            return False
        if answer == QMessageBox.Save:
            result = self.save_map()
            return bool(result and result.ok)
        return True

    def _refresh_metadata_panels(self) -> None:
        self._rme_palette_dock.refresh_document_state()
        for dock in (
            self._coordinates_dock,
            self._map_properties_dock,
            self._towns_dock,
            self._houses_dock,
            self._spawns_dock,
            self._npcs_dock,
            self._waypoints_dock,
            self._zones_dock,
        ):
            dock.refresh()

    def _apply_rme_dock_constraints(self) -> None:
        available = self._available_geometry()
        screen_width = available.width() if available is not None else 1400
        left_max = max(320, min(460, screen_width // 4))
        right_max = max(340, min(480, screen_width // 4))
        left_docks = (
            self._rme_palette_dock,
            self._terrain_dock,
            self._tileset_dock,
            self._sprite_dock,
        )
        right_docks = (
            self._minimap_dock,
            self._selection_export_dock,
            self._action_history_dock,
            self._layers_dock,
            self._properties_dock,
            self._coordinates_dock,
            self._map_properties_dock,
            self._towns_dock,
            self._houses_dock,
            self._spawns_dock,
            self._npcs_dock,
            self._waypoints_dock,
            self._zones_dock,
        )
        for dock in left_docks:
            dock.setMinimumWidth(min(250, max(210, screen_width // 6)))
            dock.setMaximumWidth(left_max)
            dock.setFeatures(
                dock.features()
                | QDockWidget.DockWidgetClosable
                | QDockWidget.DockWidgetMovable
                | QDockWidget.DockWidgetFloatable
            )
        for dock in right_docks:
            dock.setMinimumWidth(min(260, max(220, screen_width // 6)))
            dock.setMaximumWidth(right_max)
            dock.setFeatures(
                dock.features()
                | QDockWidget.DockWidgetClosable
                | QDockWidget.DockWidgetMovable
                | QDockWidget.DockWidgetFloatable
            )
        self._ai_dock.setAllowedAreas(Qt.RightDockWidgetArea)
        # Keep AI Studio dockable and explicitly closable.  The View menu uses
        # the dock's native toggleViewAction(), so the title-bar close button
        # and the menu action must operate on the same visibility state.
        self._ai_dock.setFeatures(
            QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable
        )
        self._ai_dock.setMinimumWidth(320)
        self._ai_dock.setMaximumWidth(430)
        self._selection_export_dock.setMinimumWidth(300)
        self._selection_export_dock.setMaximumWidth(420)
        self._selection_export_dock.setFloating(True)
        self._console_dock.setMinimumHeight(40)
        self._console_dock.setMaximumHeight(160)
        self._console_dock.resize(1400, 110)

    def _restore_default_editor_layout(self) -> None:
        self._rme_palette_dock.raise_()
        self._ai_dock.raise_()
        self._console_dock.hide()
        self.resizeDocks([self._rme_palette_dock, self._ai_dock], [315, 360], Qt.Horizontal)
        self.resizeDocks([self._console_dock], [110], Qt.Vertical)

    def _restore_layout_state(self) -> None:
        state = self._settings.value(f"{LAYOUT_SETTINGS_PREFIX}/window_state")
        # The application always opens maximized. Restoring a rectangle saved on
        # another monitor can exceed the current work area before maximization.
        if state and self.restoreState(state):
            self._apply_rme_layout_constraints()
            # Legacy saved layouts may have docked these utility panels. They
            # are always detached HUDs, independent of historical layout state.
            self._selection_export_dock.setFloating(True)
            self._minimap_dock.setFloating(True)
            # Opt-in HUDs never reopen on their own at startup: a stale saved
            # layout with them visible would pop floating windows over the
            # splash before the main window shows. Reopen via menu instead.
            self._selection_export_dock.hide()
            self._minimap_dock.hide()
            self._mcp_control_dock.hide()
            # Deferred: frameGeometry() margins are zero until the platform
            # window is realized, which made this clamp a silent no-op.
            QTimer.singleShot(0, self._clamp_to_available_geometry)
            return
        self._reset_rme_layout()

    def _save_layout_state(self) -> None:
        self._settings.setValue(f"{LAYOUT_SETTINGS_PREFIX}/geometry", self.saveGeometry())
        self._settings.setValue(f"{LAYOUT_SETTINGS_PREFIX}/window_state", self.saveState())

    def _reset_rme_layout(self) -> None:
        for dock in (
            self._minimap_dock,
            self._action_history_dock,
            self._layers_dock,
            self._properties_dock,
            self._coordinates_dock,
            self._map_properties_dock,
            self._towns_dock,
            self._houses_dock,
            self._spawns_dock,
            self._npcs_dock,
            self._waypoints_dock,
            self._zones_dock,
        ):
            dock.hide()
        self._console_dock.hide()
        self._rme_palette_dock.show()
        self._ai_dock.show()
        # Utility HUDs are opt-in and always detached from the fixed layout.
        self._selection_export_dock.hide()
        self._selection_export_dock.setFloating(True)
        self._terrain_dock.hide()
        self._tileset_dock.hide()
        self._sprite_dock.hide()
        self.addDockWidget(Qt.LeftDockWidgetArea, self._terrain_dock)
        self.addDockWidget(Qt.LeftDockWidgetArea, self._rme_palette_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._ai_dock)
        self.addDockWidget(Qt.RightDockWidgetArea, self._selection_export_dock)
        self._selection_export_dock.setFloating(True)
        self.addDockWidget(Qt.BottomDockWidgetArea, self._console_dock)
        for dock in (
            self._minimap_dock,
            self._action_history_dock,
            self._layers_dock,
            self._properties_dock,
            self._coordinates_dock,
            self._map_properties_dock,
            self._towns_dock,
            self._houses_dock,
            self._spawns_dock,
            self._npcs_dock,
            self._waypoints_dock,
            self._zones_dock,
        ):
            self.tabifyDockWidget(self._ai_dock, dock)
        self._restore_default_editor_layout()
        self._apply_rme_layout_constraints()
        QTimer.singleShot(0, self._clamp_to_available_geometry)

    def _apply_rme_layout_constraints(self) -> None:
        self._apply_rme_dock_constraints()
        for name in ("toolbar_edit", "toolbar_view", "toolbar_floors", "toolbar_tools"):
            toolbar = self.findChild(QToolBar, name)
            if toolbar is not None:
                toolbar.hide()
        self.setDockNestingEnabled(True)
        if self.centralWidget() is not None:
            available = self._available_geometry()
            if available is None:
                self.centralWidget().setMinimumSize(640, 420)
            else:
                self.centralWidget().setMinimumSize(
                    min(640, max(320, available.width() // 4)),
                    min(420, max(160, available.height() // 5)),
                )
        if self._status_bar_toggle_action is not None:
            self._status_bar_toggle_action.setChecked(self.statusBar().isVisible())
        if self._palette_actions:
            active = self._rme_palette_dock.windowTitle()
            for name, action in self._palette_actions.items():
                action.setChecked(name == active and self._rme_palette_dock.isVisible())

    def _toggle_status_bar(self, *_args) -> None:
        visible = not self.statusBar().isVisible()
        self.statusBar().setVisible(visible)
        if self._status_bar_toggle_action is not None:
            self._status_bar_toggle_action.setChecked(visible)

    def _native_workarea(self) -> QRect | None:
        """Work area of the monitor holding this window, straight from Win32.

        The frozen build's Qt reported a stale availableGeometry on some
        machines, which made maximized/clamped windows overlap the taskbar.
        Reading ``GetMonitorInfo`` directly is independent of Qt's cached
        screen data and matches what the user actually sees.
        """
        try:
            import ctypes
            from ctypes import wintypes

            handle = self.windowHandle()
            if handle is None:
                return None
            hwnd = int(handle.winId())

            class RECTw(ctypes.Structure):
                _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                            ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

            class MONITORINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECTw),
                            ("rcWork", RECTw), ("dwFlags", wintypes.DWORD)]

            user32 = ctypes.windll.user32
            monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                return None
            rc = info.rcWork
            # GetMonitorInfoW returns PHYSICAL pixels; Qt geometry is logical.
            dpr = handle.devicePixelRatio() or 1.0
            return QRect(
                round(rc.left / dpr),
                round(rc.top / dpr),
                round((rc.right - rc.left) / dpr),
                round((rc.bottom - rc.top) / dpr),
            )
        except Exception:  # noqa: BLE001 - non-Windows or missing desktop: fall back to Qt
            return None

    def _debug_geometry_log(self, label: str) -> None:
        """Env-gated geometry diagnostics for frozen-build DPI investigations."""
        import os

        if not os.environ.get("RME_DEBUG_GEOMETRY"):
            return
        try:
            from PySide6.QtCore import QCoreApplication

            lines = [f"== {label} =="]
            handle = self.windowHandle()
            lines.append(f"dpr={handle.devicePixelRatio() if handle else None}")
            lines.append(f"window geometry={self.geometry()} frame={self.frameGeometry()}")
            screen = self.screen() if handle is not None else None
            if screen is None:
                app = QCoreApplication.instance()
                screen = app.primaryScreen() if app else None
            if screen is not None:
                lines.append(
                    f"qt screen={screen.name()} geometry={screen.geometry()} "
                    f"available={screen.availableGeometry()} dpr={screen.devicePixelRatio()}"
                )
            native = self._native_workarea()
            lines.append(f"native workarea={native}")
            lines.append(f"maximized={self.isMaximized()}")
            path = os.path.join(os.environ.get("TEMP", "."), "rme_geometry_debug.log")
            with open(path, "a", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
        except Exception:  # noqa: BLE001 - diagnostics must never break startup
            pass

    def _available_geometry(self) -> QRect | None:
        native = self._native_workarea()
        if native is not None and native.width() > 0 and native.height() > 0:
            return native
        app = QApplication.instance()
        screen = self.screen() if self.windowHandle() is not None else None
        if screen is None and app is not None:
            screen = app.primaryScreen()
        return screen.availableGeometry() if screen is not None else None

    def _set_initial_available_geometry(self) -> None:
        available = self._available_geometry()
        if available is None:
            self.resize(1400, 900)
            return
        width = min(1400, available.width())
        height = min(900, available.height())
        x = available.x() + max((available.width() - width) // 2, 0)
        y = available.y() + max((available.height() - height) // 2, 0)
        self.setGeometry(x, y, width, height)

    def _clamp_to_available_geometry(self) -> None:
        available = self._available_geometry()
        self._debug_geometry_log("clamp")
        if available is None or self.isMaximized() or self.isFullScreen():
            return
        rect = self.geometry()
        frame = self.frameGeometry()
        left_frame = rect.left() - frame.left()
        top_frame = rect.top() - frame.top()
        right_frame = frame.right() - rect.right()
        bottom_frame = frame.bottom() - rect.bottom()
        width = min(rect.width(), max(320, available.width() - left_frame - right_frame))
        height = min(rect.height(), max(240, available.height() - top_frame - bottom_frame))
        min_x = available.left() + left_frame
        max_x = available.right() - width - right_frame + 1
        min_y = available.top() + top_frame
        max_y = available.bottom() - height - bottom_frame + 1
        x = min(max(rect.x(), min_x), max_x)
        y = min(max(rect.y(), min_y), max_y)
        self.setGeometry(x, y, width, height)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self.isMaximized() and not self.isFullScreen():
            self.showMaximized()
        self._apply_rme_layout_constraints()
        self._clamp_to_available_geometry()
        QTimer.singleShot(0, self._clamp_to_available_geometry)
        QTimer.singleShot(400, lambda: self._debug_geometry_log("showEvent+400ms"))

    def _on_map_opened_update_viewport(self) -> None:
        metadata = self._services.map.get_map_metadata()
        controller = self._services.editor.viewport_controller
        controller.reset_for_document(metadata)
        self._view.suspend_visible_refresh(True)
        self._view.setUpdatesEnabled(False)
        try:
            # A newly opened document starts in the non-destructive RME brush
            # mode. Ctrl+right-click remains the explicit modifier erase path.
            self._scene.set_active_tool("brush")
            self._scene.clear_render_caches()
            self._view.set_floor(controller.state.floor)
            self._view.reset_zoom()
            initial_position = self._primary_town_position()
            if initial_position is not None:
                x, y, z = initial_position
                self._view.set_floor(z)
                self._view.center_on_tile(x, y, z)
                controller.state.floor = self._view.floor
                controller.set_center_tile(x, y, self._view.floor)
                controller.state.visible_bounds = self._view.visible_bounds()
            min_x, min_y, max_x, max_y = controller.state.visible_bounds
            self._scene.refresh_visible_bounds(controller.state.visible_bounds)
            if initial_position is None:
                self._view.centerOn(
                    ((min_x + max_x) / 2) * 32,
                    ((min_y + max_y) / 2) * 32,
                )
        finally:
            self._view.suspend_visible_refresh(False)
            self._view.setUpdatesEnabled(True)
            self._view.viewport().update()
        self._minimap_dock.schedule_refresh(controller.state.floor, controller.state.visible_bounds)
        self._refresh_metadata_panels()

    def _primary_town_position(self) -> tuple[int, int, int] | None:
        """Return the temple position of the lowest town ID, matching RME towns."""
        candidates: list[tuple[int, int, int, int]] = []
        for town in self._services.metadata.list_records("towns"):
            try:
                x, y, z = int(town["x"]), int(town["y"]), int(town["z"])
                town_id = int(town.get("town_id", town["id"]))
            except (KeyError, TypeError, ValueError):
                continue
            if x < 0 or y < 0 or not 0 <= z <= 15:
                continue
            candidates.append((town_id, x, y, z))
        if not candidates:
            return None
        _town_id, x, y, z = min(candidates)
        return x, y, z

    def closeEvent(self, event) -> None:
        if self._map_open_thread is not None:
            self._status_bar.showMessage("Wait for the current map to finish loading.", 4000)
            event.ignore()
            return
        # Paridad RME: Save/Discard/Cancel por cada mapa con cambios.
        for record in [item for item in self._map_tabs.values()]:
            if not self._prompt_save_tab(record):
                event.ignore()
                return
        self._view._cancel_transient_input()
        self._scene.shutdown()
        self._mcp_control_dock.shutdown()
        self._ipc_bridge.stop()
        self._save_layout_state()
        super().closeEvent(event)

    # -----------------------------------------------------------------
    # Windows: constrain maximized window to work area (exclude taskbar)
    # -----------------------------------------------------------------
    def nativeEvent(self, eventType: bytes, message: object) -> tuple[bool, int]:
        """Handle WM_GETMINMAXINFO to clamp maximized size to the monitor work area.

        On some Windows systems Qt's showMaximized() uses the full monitor rect
        instead of the work area (which excludes the taskbar). Intercepting
        WM_GETMINMAXINFO lets us set ptMaxPosition and ptMaxSize to the work
        area returned by GetMonitorInfoW, matching the physical pixels the user
        actually sees.
        """
        try:
            if eventType == b"windows_generic_MSG" or eventType == b"windows_dispatcher_MSG":
                import ctypes
                from ctypes import wintypes

                msg = ctypes.cast(int(message), ctypes.POINTER(ctypes.wintypes.MSG)).contents
                if msg.message == 0x0024:  # WM_GETMINMAXINFO
                    handle = self.windowHandle()
                    if handle is not None:
                        hwnd = int(handle.winId())
                        user32 = ctypes.windll.user32
                        monitor = user32.MonitorFromWindow(hwnd, 2)  # MONITOR_DEFAULTTONEAREST

                        class RECTw(ctypes.Structure):
                            _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                                        ("right", wintypes.LONG), ("bottom", wintypes.LONG)]

                        class MONITORINFO(ctypes.Structure):
                            _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECTw),
                                        ("rcWork", RECTw), ("dwFlags", wintypes.DWORD)]

                        info = MONITORINFO()
                        info.cbSize = ctypes.sizeof(MONITORINFO)
                        if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                            rc_work = info.rcWork
                            # WM_GETMINMAXINFO requires native screen pixels.
                            # Do not apply Qt's DPR conversion here; Windows
                            # already supplies the coordinates in this unit.
                            left = int(rc_work.left)
                            top = int(rc_work.top)
                            width = int(rc_work.right - rc_work.left)
                            height = int(rc_work.bottom - rc_work.top)

                            class MINMAXINFO(ctypes.Structure):
                                _fields_ = [
                                    ("ptReserved", wintypes.POINT),
                                    ("ptMaxSize", wintypes.POINT),
                                    ("ptMaxPosition", wintypes.POINT),
                                    ("ptMinTrackSize", wintypes.POINT),
                                    ("ptMaxTrackSize", wintypes.POINT),
                                ]

                            mmi = ctypes.cast(msg.lParam, ctypes.POINTER(MINMAXINFO)).contents
                            mmi.ptMaxPosition.x = left
                            mmi.ptMaxPosition.y = top
                            mmi.ptMaxSize.x = width
                            mmi.ptMaxSize.y = height
                            return True, 0
        except Exception:
            pass
        return super().nativeEvent(eventType, message)

    def _on_input_state_changed(self, state: object) -> None:
        values = state if isinstance(state, dict) else {}
        active = [name for name in ("painting", "erasing", "selecting", "moving", "pasting", "panning") if values.get(name)]
        suffix = ", ".join(active) if active else "idle"
        self.statusBar().showMessage(f"Input state reset · {suffix}", 1800)
