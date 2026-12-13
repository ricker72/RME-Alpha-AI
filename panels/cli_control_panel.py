from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox, QLabel,
    QLineEdit, QMessageBox, QPushButton, QPlainTextEdit, QVBoxLayout,
)

from rme_batch_cli import write_bat, load_spec
from i18n import tr


class CliControlPanel(QDialog):
    """Floating, fail-closed designer for RME Alpha AI batch instructions."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("RME Alpha AI · CLI / Batch")
        self.setObjectName("floating_cli_control")
        self.setWindowFlags(Qt.Tool | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)
        self.setMinimumSize(520, 510)
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(12)
        title = QLabel(tr("cli_batch_control"))
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #edcc7a;")
        root.addWidget(title)
        note = QLabel("Genera instrucciones Planner-constrained para RME Alpha AI. No ejecuta comandos arbitrarios.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #aaa397;")
        root.addWidget(note)

        box = QGroupBox(tr("map_instruction"))
        form = QFormLayout(box)
        self.operation = QComboBox()
        self.operation.addItem("Create proposal", "create_proposal")
        self.operation.addItem("Open OTBM", "open_map")
        self.operation.addItem("Planner query", "planner_query")
        form.addRow("Operation", self.operation)
        self.path = QLineEdit()
        self.path.setPlaceholderText("Existing .otbm path (required for Open OTBM)")
        browse = QPushButton(tr("browse"))
        browse.clicked.connect(self._browse_otbm)
        path_row = QVBoxLayout()
        path_row.addWidget(self.path)
        path_row.addWidget(browse)
        form.addRow("OTBM", path_row)
        self.request = QPlainTextEdit()
        self.request.setPlaceholderText("Specify town, coordinates, scope and intended change. Planner will reject missing constraints.")
        self.request.setMaximumHeight(130)
        form.addRow("Instruction", self.request)
        root.addWidget(box)

        output_box = QGroupBox(tr("batch_output"))
        output_form = QFormLayout(output_box)
        self.spec_path = QLineEdit()
        self.spec_path.setPlaceholderText("Path for validated request.json")
        self.bat_path = QLineEdit()
        self.bat_path.setPlaceholderText("Path for generated .bat")
        output_form.addRow("JSON spec", self.spec_path)
        output_form.addRow("BAT file", self.bat_path)
        root.addWidget(output_box)

        self.status = QLabel(tr("ready") + " · Planner and official assets remain mandatory.")
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        generate = QPushButton(tr("generate_bat"))
        generate.setDefault(True)
        generate.clicked.connect(self._generate)
        root.addWidget(generate)

    def _browse_otbm(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select OTBM", "", "OTBM maps (*.otbm)")
        if path:
            self.path.setText(path)

    def _generate(self):
        operation = self.operation.currentData()
        data = {"operation": operation}
        if operation == "open_map":
            data["path"] = self.path.text().strip()
        else:
            data["query" if operation == "planner_query" else "request"] = self.request.toPlainText().strip()
        spec = Path(self.spec_path.text().strip()).expanduser()
        bat = Path(self.bat_path.text().strip()).expanduser()
        if not spec.name or not bat.name:
            self.status.setText("Specify both the JSON spec path and the BAT output path.")
            return
        try:
            spec.parent.mkdir(parents=True, exist_ok=True)
            spec.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            load_spec(spec)
            write_bat(spec, bat)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            self.status.setText(f"Blocked: {exc}")
            return
        self.status.setText(f"Validated batch generated: {bat.resolve()}")
        QMessageBox.information(self, "RME Alpha AI", "The validated .BAT was generated. It is not executed automatically.")
