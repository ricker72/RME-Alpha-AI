from __future__ import annotations

import sys
import json
import socket
from collections import deque
from pathlib import Path

from PySide6.QtCore import QProcess, QTimer, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDockWidget,
    QGroupBox,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QPlainTextEdit,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QHBoxLayout,
    QWidget,
)
from i18n import tr, translate_message


class McpControlDock(QDockWidget):
    """Operator HUD for the local RME Alpha AI MCP process."""

    status_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("MCP Control", parent)
        self.setObjectName("dock_mcp_control")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setFeatures(QDockWidget.DockWidgetClosable | QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable)
        self.setMinimumWidth(320)
        self.setMinimumHeight(520)
        self._process: QProcess | None = None
        self._ipc_environment = None
        self._metrics_source = None
        self._proxy_health_state = "Crashed"
        self._stop_requested = False
        self._restart_requested = False
        self._metrics_history: deque[dict[str, float]] = deque(maxlen=60)
        self._build_ui()
        self._metrics_timer = QTimer(self)
        self._metrics_timer.setInterval(1000)
        self._metrics_timer.timeout.connect(self._refresh_metrics)
        # Metrics are diagnostic-only and are not sampled while the compact
        # HUD is active.
        self._refresh_plugins()

    def _build_ui(self) -> None:
        root = QWidget(self)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel(tr("external_control"))
        title.setStyleSheet("font-size: 16px; font-weight: 700; color: #edcc7a;")
        layout.addWidget(title)
        self.status_label = QLabel("●  " + tr("stopped"))
        self.status_label.setStyleSheet("color: #aaa397; font-weight: 600;")
        layout.addWidget(self.status_label)

        server_box = QGroupBox(tr("mcp_server"))
        server_layout = QVBoxLayout(server_box)
        buttons = QHBoxLayout()
        self.start_button = QPushButton(tr("launch"))
        self.start_button.setToolTip(tr("start_mcp_tooltip"))
        self.stop_button = QPushButton(tr("shutdown"))
        self.stop_button.setToolTip(tr("stop_mcp_tooltip"))
        self.restart_button = QPushButton(tr("restart_proxy"))
        for button in (self.start_button, self.stop_button, self.restart_button):
            button.setMinimumWidth(96)
        self.restart_button.setToolTip(tr("restart_mcp_tooltip"))
        self.stop_button.setEnabled(False)
        self.start_button.clicked.connect(self.start_server)
        self.stop_button.clicked.connect(self.stop_server)
        self.restart_button.clicked.connect(self.restart_proxy)
        buttons.addWidget(self.start_button)
        buttons.addWidget(self.stop_button)
        buttons.addWidget(self.restart_button)
        server_layout.addLayout(buttons)
        self.proxy_health_label = QLabel(tr("proxy_crashed"))
        self.proxy_health_label.setToolTip("Estado del proceso proxy MCP; no controla el Core ni el mapa.")
        server_layout.addWidget(self.proxy_health_label)
        self.endpoint_label = QLabel("Transport: STDIO · Protocol: 2025-06-18")
        self.endpoint_label.setStyleSheet("color: #aaa397;")
        server_layout.addWidget(self.endpoint_label)
        layout.addWidget(server_box)

        config_box = QGroupBox(tr("client_config"))
        config_layout = QVBoxLayout(config_box)
        self.client_combo = QComboBox()
        self.client_combo.addItems(["OpenCode", "Claude Code", "ChatGPT / Codex"])
        self.client_combo.currentIndexChanged.connect(self._refresh_client_config)
        client_label = QLabel(tr("client_target"))
        client_label.setWordWrap(True)
        config_layout.addWidget(client_label)
        config_layout.addWidget(self.client_combo)
        self.config_preview = QPlainTextEdit()
        self.config_preview.setReadOnly(True)
        self.config_preview.setMaximumHeight(150)
        config_layout.addWidget(self.config_preview)
        copy_row = QHBoxLayout()
        copy_config = QPushButton(tr("copy_config"))
        copy_command = QPushButton(tr("copy_command"))
        test_connection = QPushButton(tr("test_connection"))
        copy_config.clicked.connect(self._copy_config)
        copy_command.clicked.connect(self._copy_command)
        test_connection.clicked.connect(self._test_connection)
        copy_row.addWidget(copy_config)
        copy_row.addWidget(copy_command)
        copy_row.addWidget(test_connection)
        copy_row.setSpacing(5)
        config_layout.addLayout(copy_row)
        layout.addWidget(config_box)
        self._refresh_client_config()

        # Keep diagnostic widgets alive for the internal sampler/tests, while
        # deliberately leaving the box out of the compact operator layout.
        metrics_box = QGroupBox("Runtime metrics", self)
        self._metrics_box = metrics_box
        metrics_layout = QVBoxLayout(metrics_box)
        self.metrics_label = QLabel("RAM: — · CPU: — · Ollama: —")
        self.metrics_label.setStyleSheet("color: #b8c7d9; font-family: Consolas, monospace;")
        metrics_layout.addWidget(self.metrics_label)
        self.metrics_history_label = QLabel("History: —")
        self.metrics_history_label.setStyleSheet("color: #8f9aaa; font-family: Consolas, monospace;")
        metrics_layout.addWidget(self.metrics_history_label)
        metrics_note = QLabel("Sampled once per second; monitoring only.")
        metrics_note.setStyleSheet("color: #aaa397;")
        metrics_layout.addWidget(metrics_note)
        # Runtime metrics are retained as an internal diagnostic source, but
        # deliberately omitted from the operator HUD to keep it compact.

        stages_box = QGroupBox("Stage audit", self)
        self._stages_box = stages_box
        stages_layout = QVBoxLayout(stages_box)
        self.stage_table = QTableWidget(0, 7)
        self.stage_table.setHorizontalHeaderLabels(["Stage", "ms", "RAM₀", "RAM₁", "CPU₀", "CPU₁", "State"])
        self.stage_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.stage_table.setMaximumHeight(190)
        stages_layout.addWidget(self.stage_table)
        # Stage audit remains available through the audit source/logs and is
        # intentionally not rendered in the compact floating HUD.

        policy_box = QGroupBox(tr("permission_gate"))
        policy_layout = QVBoxLayout(policy_box)
        self.permission_combo = QComboBox()
        self.permission_combo.addItems(["Observe — read only", "Propose — preview required", "Approve — explicit confirmation"])
        self.permission_combo.setCurrentIndex(1)
        self.permission_combo.setToolTip("The server never receives direct tile or OTBM write access.")
        policy_layout.addWidget(self.permission_combo)
        policy_note = QLabel(tr("planner_validation_required"))
        policy_note.setWordWrap(True)
        policy_note.setStyleSheet("color: #aaa397;")
        policy_layout.addWidget(policy_note)
        layout.addWidget(policy_box)

        plugins_box = QGroupBox(tr("plugins"))
        plugins_layout = QVBoxLayout(plugins_box)
        self.plugin_list = QListWidget()
        self.plugin_list.setMinimumHeight(100)
        plugins_layout.addWidget(self.plugin_list)
        self.plugin_status = QLabel(tr("no_plugins"))
        self.plugin_status.setWordWrap(True)
        self.plugin_status.setStyleSheet("color: #aaa397;")
        plugins_layout.addWidget(self.plugin_status)
        refresh_plugins = QPushButton(tr("refresh_manifests"))
        refresh_plugins.clicked.connect(self._refresh_plugins)
        plugins_layout.addWidget(refresh_plugins)
        layout.addWidget(plugins_box)

        audit_box = QGroupBox(tr("live_audit"))
        audit_layout = QVBoxLayout(audit_box)
        self.audit = QPlainTextEdit()
        self.audit.setReadOnly(True)
        self.audit.setMaximumBlockCount(100)
        self.audit.setPlaceholderText("Server and proposal events appear here.")
        audit_layout.addWidget(self.audit)
        layout.addWidget(audit_box, 1)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(root)
        self.setWidget(scroll)

    def _refresh_plugins(self) -> None:
        self.plugin_list.clear()
        plugins_root = Path(__file__).resolve().parents[1] / "plugins"
        if not plugins_root.is_dir():
            self.plugin_status.setText(translate_message("Plugin directory unavailable; plugin loading is disabled."))
            return
        entries = sorted(path for path in plugins_root.iterdir() if path.is_dir() and (path / "manifest.json").is_file())
        if not entries:
            self.plugin_status.setText(translate_message("No signed plugin manifests found. Nothing is loaded."))
            return
        for path in entries:
            item = QListWidgetItem(f"{path.name}  ·  manifest found")
            item.setToolTip("Activation requires manifest validation and declared permissions.")
            self.plugin_list.addItem(item)
        self.plugin_status.setText(translate_message("Plugins are discoverable only; activation remains fail-closed until validation is implemented."))

    def retranslate(self) -> None:
        self.setWindowTitle("MCP Control")
        self.start_button.setText(tr("launch"))
        self.stop_button.setText(tr("shutdown"))
        self.restart_button.setText(tr("restart_proxy"))

    def _profile(self) -> tuple[str, str]:
        root = str(Path(__file__).resolve().parents[1])
        if getattr(sys, "frozen", False):
            root = str(Path(sys.executable).resolve().parent)
            command_program = str(Path(root) / "RME_Alpha_AI_MCP.exe")
            command_args = ["--stdio"]
        else:
            command_program = sys.executable
            command_args = [str(Path(root) / "mcp_server.py"), "--stdio"]
        client = self.client_combo.currentText()
        if client == "OpenCode":
            data = {"mcp": {"servers": {"rme-alpha-ai": {
                "type": "local", "command": [command_program, *command_args], "cwd": root,
                "environment": {"RME_IPC_HOST": "127.0.0.1", "RME_IPC_PORT": "37421", "RME_IPC_TOKEN": "{env:RME_IPC_TOKEN}"}
            }}}}
            return json.dumps(data, indent=2), f'opencode mcp add rme-alpha-ai -- "{command_program}" ' + " ".join(f'"{arg}"' for arg in command_args)
        if client == "Claude Code":
            command = f'claude mcp add --transport stdio rme-alpha-ai -- "{command_program}" ' + " ".join(f'"{arg}"' for arg in command_args)
            data = {"type": "stdio", "command": command_program, "args": command_args, "env": {"RME_IPC_HOST": "127.0.0.1", "RME_IPC_PORT": "37421", "RME_IPC_TOKEN": "${RME_IPC_TOKEN}"}}
            return json.dumps(data, indent=2), command
        args_text = ", ".join(repr(arg) for arg in command_args)
        data = f'[mcp_servers.rme-alpha-ai]\ncommand = {command_program!r}\nargs = [{args_text}]\ncwd = {root!r}\n\n[mcp_servers.rme-alpha-ai.env]\nRME_IPC_HOST = "127.0.0.1"\nRME_IPC_PORT = "37421"\nenv_vars = ["RME_IPC_TOKEN"]'
        command = f'codex mcp add rme-alpha-ai -- "{command_program}" ' + " ".join(f'"{arg}"' for arg in command_args)
        return data, command

    def _refresh_client_config(self, *_args) -> None:
        config, _command = self._profile()
        self.config_preview.setPlainText(config)

    def _copy_config(self) -> None:
        QApplication.clipboard().setText(self.config_preview.toPlainText())
        self.audit.appendPlainText(f"Configuración copiada: {self.client_combo.currentText()} (token omitido)")

    def _copy_command(self) -> None:
        _config, command = self._profile()
        QApplication.clipboard().setText(command)
        self.audit.appendPlainText(f"Comando copiado: {self.client_combo.currentText()} (token omitido)")

    def _test_connection(self) -> None:
        try:
            with socket.create_connection(("127.0.0.1", 37421), timeout=1.5):
                self.audit.appendPlainText("Conexión IPC disponible en 127.0.0.1:37421")
        except OSError as exc:
            self.audit.appendPlainText(f"Prueba IPC fallida: {exc}")

    def start_server(self) -> None:
        if self._process is not None and self._process.state() != QProcess.NotRunning:
            return
        self._process = QProcess(self)
        self._stop_requested = False
        self._restart_requested = False
        self._set_proxy_health("Restarting" if self._proxy_health_state == "Crashed" else "Running")
        if getattr(sys, "frozen", False):
            # MCP requires inherited stdin/stdout pipes; the GUI-subsystem
            # application bootloader does not preserve those handles.
            mcp_executable = Path(sys.executable).resolve().with_name("RME_Alpha_AI_MCP.exe")
            self._process.setProgram(str(mcp_executable))
            self._process.setArguments(["--stdio"])
        else:
            self._process.setProgram(sys.executable)
            self._process.setArguments([str(Path(__file__).resolve().parents[1] / "mcp_server.py"), "--stdio"])
        if self._ipc_environment is not None:
            self._process.setProcessEnvironment(self._ipc_environment)
        self._process.setProcessChannelMode(QProcess.SeparateChannels)
        self._process.started.connect(self._on_started)
        self._process.finished.connect(self._on_finished)
        self._process.errorOccurred.connect(self._on_process_error)
        self._process.readyReadStandardError.connect(self._read_stderr)
        self._process.start()
        self._set_status("Starting", "Launching local MCP server…")

    def restart_proxy(self) -> None:
        """Restart only the MCP child process; the Qt/Core process is untouched."""
        self._restart_requested = True
        self._set_proxy_health("Restarting")
        self.restart_button.setEnabled(False)
        if self._process is None or self._process.state() == QProcess.NotRunning:
            self.start_server()
            return
        self.stop_server()
        QTimer.singleShot(200, self.start_server)

    def stop_server(self) -> None:
        if self._process is None:
            return
        self._stop_requested = True
        self._process.terminate()
        if not self._process.waitForFinished(1500):
            self._process.kill()
        self._set_status("Stopped", "MCP server stopped by operator")

    def _on_started(self) -> None:
        self._set_status("Running", "MCP server running · awaiting client session")
        self._set_proxy_health("Recovered" if self._proxy_health_state == "Restarting" else "Running")
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.restart_button.setEnabled(True)

    def _on_finished(self, _code: int, _status: QProcess.ExitStatus) -> None:
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.restart_button.setEnabled(True)
        if self._restart_requested:
            return
        if not self._stop_requested:
            self._set_proxy_health("Crashed")
            self._set_status("Error", "MCP proxy exited unexpectedly; RME Alpha AI remains open")
        else:
            self._set_status("Stopped", "MCP server process ended")

    def _on_process_error(self, _error: QProcess.ProcessError) -> None:
        self._set_proxy_health("Crashed")
        self._set_status("Error", "MCP process failed to start")

    def _set_proxy_health(self, state: str) -> None:
        colors = {"Running": "#8ec07c", "Recovered": "#56b6c2", "Restarting": "#edcc7a", "Crashed": "#e06c75"}
        self._proxy_health_state = state
        color = colors.get(state, "#aaa397")
        self.proxy_health_label.setText(f"Proxy health: ● {state}")
        self.proxy_health_label.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.audit.appendPlainText(f"Proxy health: {state}")

    def _read_stderr(self) -> None:
        if self._process is None:
            return
        text = bytes(self._process.readAllStandardError()).decode("utf-8", "replace").strip()
        if text:
            self.audit.appendPlainText(text)

    def _refresh_metrics(self) -> None:
        from runtime_metrics import snapshot, warnings
        metrics = snapshot()
        if not metrics.get("available"):
            self.metrics_label.setText("RAM: unavailable · CPU: unavailable · Ollama: unavailable")
            self.metrics_history_label.setText("History: unavailable")
            return
        self._metrics_history.append({
            "ram": float(metrics["process_rss_mb"]),
            "cpu": float(metrics["process_cpu_percent"]),
            "ollama_ram": float(metrics["ollama_rss_mb"]),
            "ollama_cpu": float(metrics["ollama_cpu_percent"]),
        })
        alerts = warnings(metrics)
        self.metrics_label.setStyleSheet(
            f"color: {'#e06c75' if alerts else '#b8c7d9'}; font-family: Consolas, monospace;"
        )
        self.metrics_label.setText(
            f"RAM: {metrics['process_rss_mb']:.1f} MB · CPU: {metrics['process_cpu_percent']:.1f}%\n"
            f"Ollama: {metrics['ollama_rss_mb']:.1f} MB · {metrics['ollama_cpu_percent']:.1f}%"
            + (f"\n⚠ {'; '.join(alerts)}" if alerts else "")
        )
        recent = list(self._metrics_history)[-12:]
        self.metrics_history_label.setText(
            "History 12s · RAM " + " ".join(f"{item['ram']:.0f}" for item in recent)
            + "\nCPU " + " ".join(f"{item['cpu']:.0f}" for item in recent)
        )
        self._refresh_stage_table()

    def set_metrics_source(self, source) -> None:
        """Attach the read-only MCP audit source owned by the local IPC bridge."""
        self._metrics_source = source
        self._refresh_stage_table()

    def _refresh_stage_table(self) -> None:
        source = self._metrics_source
        if source is None or not hasattr(source, "stage_summary"):
            return
        rows = source.stage_summary()
        self.stage_table.setRowCount(len(rows))
        for row_index, row in enumerate(rows):
            values = [row.get("stage", "—"), row.get("duration_ms", "—"),
                      row.get("ram_before", "—"), row.get("ram_after", "—"),
                      row.get("cpu_before", "—"), row.get("cpu_after", "—"), row.get("status", "—")]
            for column, value in enumerate(values):
                self.stage_table.setItem(row_index, column, QTableWidgetItem(str(value)))
        self.stage_table.resizeColumnsToContents()

    def _set_status(self, state: str, message: str) -> None:
        color = {"Running": "#8ec07c", "Starting": "#edcc7a", "Error": "#e06c75"}.get(state, "#aaa397")
        self.status_label.setText(f"●  {state}")
        self.status_label.setStyleSheet(f"color: {color}; font-weight: 600;")
        self.audit.appendPlainText(message)
        self.status_changed.emit(state)

    def shutdown(self) -> None:
        if self._process is not None and self._process.state() != QProcess.NotRunning:
            self.stop_server()

    def set_ipc_state(self, active: bool) -> None:
        if active:
            self.endpoint_label.setText("IPC: 127.0.0.1:37421 · MCP: STDIO proxy")
            self.audit.appendPlainText("UI bridge active · MCP clients control this RME process")
        else:
            self.endpoint_label.setText(tr("ipc_unavailable"))
            self.audit.appendPlainText("UI bridge unavailable; MCP process cannot control this window")

    def set_ipc_token(self, token: str) -> None:
        if self._process is not None and self._process.state() != QProcess.NotRunning:
            return
        environment = self._process_environment()
        if token:
            environment.insert("RME_IPC_TOKEN", token)
        self._ipc_environment = environment

    def _process_environment(self):
        from PySide6.QtCore import QProcessEnvironment
        return QProcessEnvironment.systemEnvironment()
