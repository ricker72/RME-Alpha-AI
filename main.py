"""
main.py
=========
Punto de entrada del RME Workspace.

Carga el Core certificado del Agente RME (EP/WGL/PH) a través de
workspace_core/adapter.py — nunca importado directamente aquí — y lanza la ventana
principal (mainwindow.RmeWorkspaceMainWindow), que reutiliza la
organización funcional de RME: viewport dominante + flujo de paletas
Terrain -> Tileset -> Sprite Grid + StatusBar.
"""

from __future__ import annotations
import importlib
import logging
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer, Qt, QByteArray
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox, QSplashScreen

from workspace_core.artifact_retention import cleanup_expired_artifacts
from workspace_core.setup_dialog import run_asset_setup_dialog, run_first_run_language_dialog
from workspace_core.startup import (
    AssetValidator,
    StartupConfigStore,
    StartupSession,
    StartupState,
    configure_asset_environment,
    mark_ready,
    persist_valid_config,
    validate_startup_config,
)
from workspace_core.logging_setup import configure_logging
from app_theme import apply_application_theme
from workspace_core.updater import check_latest, prompt_update


def _run_retention_cleanup() -> None:
    try:
        cleanup_expired_artifacts()
    except Exception:
        logging.exception("ARTIFACT_RETENTION_FAILED")


def _resource_path(relative: str) -> Path:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / relative


def _acquire_single_instance(app: QApplication) -> QLocalServer | None:
    """Keep one editor process and forward a map path to it.

    QLocalServer uses a per-user local IPC endpoint on Windows, avoiding a
    global TCP port and preventing accidental double launches from opening
    two competing editors.
    """
    name = "AgenteRME.RMEAlphaAI.instance"
    probe = QLocalSocket(app)
    probe.connectToServer(name)
    if probe.waitForConnected(150):
        payload = "\n".join(str(arg) for arg in sys.argv[1:])
        probe.write(QByteArray(payload.encode("utf-8")))
        probe.flush()
        probe.waitForBytesWritten(150)
        probe.disconnectFromServer()
        return None
    QLocalServer.removeServer(name)
    server = QLocalServer(app)
    if not server.listen(name):
        logging.warning("SINGLE_INSTANCE_LISTEN_FAILED error=%s", server.errorString())
        return server

    def _forward_arguments() -> None:
        socket = server.nextPendingConnection()
        if socket is None:
            return
        socket.readyRead.connect(lambda: _handle_arguments(socket))

    def _handle_arguments(socket: QLocalSocket) -> None:
        raw = bytes(socket.readAll()).decode("utf-8", errors="ignore")
        for argument in raw.splitlines():
            candidate = Path(argument)
            if candidate.suffix.lower() == ".otbm" and candidate.is_file():
                window = getattr(app, "_rme_main_window", None)
                if window is not None:
                    window.raise_()
                    window.activateWindow()
                    window.open_map_async(str(candidate))
        socket.disconnectFromServer()

    server.newConnection.connect(_forward_arguments)
    return server


def run_self_test() -> int:
    """Verify packaged imports/resources without opening a window or writing data."""
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    required_resources = (
        "resources/rmeAIstudio.png",
        "resources/asset_versions.json",
        "resources/creatures/monsters.xml",
        "workspace_core/matrix_snapshot.json",
        "data/rme_connected_item_tables.json",
        "data/rme_ground_border_table.json",
        "APPEARANCE_ITEM_CATALOG.json",
        "APPEARANCE_RENDER_CATALOG.json",
        "ReleaseNotes.md",
    )
    failures: list[str] = []
    missing = [name for name in required_resources if not (root / name).is_file()]
    if missing:
        failures.append("missing resources: " + ", ".join(missing))
    modules = (
        "mainwindow",
        "workspace_core.adapter",
        "workspace_core.services",
        "workspace_core.rendering.tile_renderer",
        "rme_rendering",
        "panels.matrix_audit_hud",
        "panels.npc_maker_hud",
        "core.editor.workspace_agent_service",
    )
    for module_name in modules:
        try:
            importlib.import_module(module_name)
        except Exception as exc:
            failures.append(f"{module_name}: {type(exc).__name__}: {exc}")
    if failures:
        for failure in failures:
            print(f"RME_ALPHA_AI_SELF_TEST: FAIL: {failure}", file=sys.stderr)
        return 1
    print("RME_ALPHA_AI_SELF_TEST: PASS")
    print(f"bundle_root={root}")
    print(f"modules_checked={len(modules)} resources_checked={len(required_resources)}")
    return 0


def main() -> int:
    configure_logging()
    startup_clock = time.monotonic()

    app = QApplication(sys.argv)
    app.setApplicationName("RME Alpha AI")
    app.setApplicationDisplayName("RME Alpha AI")
    app.setApplicationVersion("1.0.0 Alpha")
    app.setOrganizationName("Agente RME")
    single_instance = _acquire_single_instance(app)
    if single_instance is None:
        return 0
    app._rme_single_instance = single_instance
    apply_application_theme(app)
    icon_path = _resource_path("resources/rmeAIstudio.png")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    # Language must be selected before constructing the editor so every menu,
    # dock and startup dialog is created in the chosen language. Existing
    # installations already have ui/language and continue without interruption.
    language_settings = QSettings("Agente RME", "RME Workspace")
    if not language_settings.contains("ui/language"):
        if not run_first_run_language_dialog():
            logging.info("LANGUAGE_SELECTION_CANCELLED")
            return 0
        logging.info("LANGUAGE_SELECTED code=%s", language_settings.value("ui/language"))
    # Check before constructing the editor. Network failure is intentionally
    # non-blocking: users must still be able to work offline.
    update = check_latest()
    if update is not None and prompt_update(app, update):
        return 0
    # Put visible feedback in front of validation/Core discovery. Retention is
    # housekeeping and must never delay the first frame of the editor.
    splash = QSplashScreen(app.windowIcon().pixmap(256, 256))
    splash.showMessage("RME Alpha AI\nPreparando el editor…", Qt.AlignCenter, Qt.white)
    splash.show()
    app.processEvents()
    QTimer.singleShot(0, _run_retention_cleanup)

    session = StartupSession()
    store = StartupConfigStore()
    validator = AssetValidator()

    logging.info("STARTUP_BEGIN")
    result = validate_startup_config(store, validator)
    logging.info(
        "ASSET_VALIDATION state=%s folder=%s appearances=%s sheets=%s",
        result.state,
        result.diagnostics.asset_folder,
        result.diagnostics.appearance_count,
        result.diagnostics.sprite_sheets_found,
    )
    for event in result.diagnostics.events:
        logging.info(event)

    first_run = not store.path.is_file() or not result.config.user_confirmed_assets
    if first_run or not result.ok:
        session.transition(StartupState.SETUP_DIALOG, "SETUP_DIALOG")
        logging.info("SETUP_DIALOG")
        result = run_asset_setup_dialog(result.config.asset_folder, validator)
        if result is None:
            logging.info("VALIDATION_FAILED")
            return 1
        for event in result.diagnostics.events:
            logging.info(event)
        if not result.ok:
            return 1

    if result.config.remember_location:
        persist_valid_config(store, result)
    configure_asset_environment(result.config)
    mark_ready(session, result.diagnostics)
    for event in session.events:
        logging.info(event)

    from workspace_core.adapter import load_core_engine
    from mainwindow import RmeWorkspaceMainWindow

    try:
        core_load_clock = time.monotonic()
        engine = load_core_engine(start_progressive=False)
        core_load_ms = (time.monotonic() - core_load_clock) * 1000
    except RuntimeError as exc:
        logging.exception("CORE_INITIALIZATION_FAILED")
        if os.environ.get("RME_WORKSPACE_HEADLESS") != "1":
            QMessageBox.critical(
                None,
                "RME Alpha AI - Core unavailable",
                str(exc),
            )
        return 2
    mainwindow_clock = time.monotonic()
    window = RmeWorkspaceMainWindow(engine)
    app._rme_main_window = window
    mainwindow_init_ms = (time.monotonic() - mainwindow_clock) * 1000
    if icon_path.is_file():
        window.setWindowIcon(QIcon(str(icon_path)))
    # Open maximized: a native maximized window fills exactly the monitor
    # work area (taskbar included in its computation), verified with
    # physical-pixel measurements in the packaged build.  The deferred clamp
    # below is a safety net for restored non-maximized states; it no-ops
    # while maximized.  _available_geometry() reads the native Win32 work
    # area in logical units, immune to stale Qt screen caches.
    # Always occupy the monitor work area while preserving native Qt layout.
    window.show()
    window.setWindowState(window.windowState() | Qt.WindowMaximized)
    window.showMaximized()
    splash.finish(window)
    QTimer.singleShot(0, window._clamp_to_available_geometry)
    progressive_start = getattr(engine, "start_background_initialization", None)
    if callable(progressive_start):
        QTimer.singleShot(100, progressive_start)

    startup_map = next(
        (Path(argument) for argument in sys.argv[1:] if str(argument).lower().endswith(".otbm")),
        None,
    )
    if startup_map is not None and startup_map.is_file():
        startup_open_timer = QTimer(window)
        startup_open_timer.setInterval(250)

        def open_startup_map_when_ready() -> None:
            if not engine.is_ready():
                return
            startup_open_timer.stop()
            window.open_map_async(str(startup_map))

        startup_open_timer.timeout.connect(open_startup_map_when_ready)
        startup_open_timer.start()
    else:
        # Paridad RME/Canary: arrancar con un new map limpio (desaparece
        # solo al abrir un mapa real, ver _close_pristine_tabs).
        initial_map_timer = QTimer(window)
        initial_map_timer.setInterval(250)

        def create_initial_map_when_ready() -> None:
            if not engine.is_ready():
                return
            initial_map_timer.stop()
            window.ensure_initial_new_map()

        initial_map_timer.timeout.connect(create_initial_map_when_ready)
        initial_map_timer.start()

    retention_timer = QTimer(app)
    retention_timer.setInterval(60 * 60 * 1000)
    retention_timer.timeout.connect(_run_retention_cleanup)
    retention_timer.start()

    return app.exec()


if __name__ == "__main__":
    if "--self-test" in sys.argv[1:]:
        sys.exit(run_self_test())
    sys.exit(main())
