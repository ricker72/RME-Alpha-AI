from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from PySide6.QtCore import QObject, Signal, Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from rme_batch_cli import load_spec, write_bat
from map_generation_pipeline import GenerationStage
from generation_governance import ReproducibilityManifest, stable_seed
from i18n import tr


class _ProposalWorker(QObject):
    completed = Signal(object, object)

    def __init__(self, ai, prompt: str):
        super().__init__()
        self.ai = ai
        self.prompt = prompt

    def run(self):
        try:
            result = self.ai.generate_proposal(self.prompt)
            preview = self.ai.preview_current() if result.ok else None
            self.completed.emit(result, preview)
        except Exception as exc:  # provider/Core boundary must not kill Qt
            self.completed.emit(None, exc)


class CliChatPanel(QDialog):
    """Floating conversational CLI planner; proposal/preview only."""

    def __init__(self, services, parent=None, style_profile_getter=None):
        super().__init__(parent)
        self.services = services
        self.style_profile_getter = style_profile_getter
        self.setWindowTitle("RME Alpha AI · CLI Chat")
        self.setObjectName("floating_cli_chat")
        self.setWindowFlags(Qt.Tool | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)
        self.setMinimumSize(620, 680)
        self._messages: list[str] = []
        self._busy = False
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 18)
        root.setSpacing(10)
        title = QLabel("CLI CHAT · " + tr("map_instruction"))
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #edcc7a;")
        root.addWidget(title)
        intro = QLabel("Describe el mundo por partes. El Planner exigirá datos faltantes y solo se usarán assets oficiales.")
        intro.setWordWrap(True)
        intro.setStyleSheet("color: #aaa397;")
        root.addWidget(intro)
        stage_note = QLabel("Pipeline: terrain → boundaries → areas → structures → interiors → dungeons → decoration → validation")
        stage_note.setWordWrap(True)
        stage_note.setStyleSheet("color: #8f9aaa; font-family: Consolas, monospace;")
        root.addWidget(stage_note)

        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        self.transcript.setPlaceholderText("La conversación y los estados de Planner aparecerán aquí.")
        root.addWidget(self.transcript, 1)
        self.message = QPlainTextEdit()
        self.message.setPlaceholderText("Ejemplo: necesito una ciudad portuaria, un templo y una mazmorra al norte; especificaré town y coordenadas…")
        self.message.setMaximumHeight(110)
        root.addWidget(self.message)
        send_row = QHBoxLayout()
        send = QPushButton(tr("add_requirement"))
        send.clicked.connect(self._add_message)
        clear = QPushButton(tr("clear_brief"))
        clear.clicked.connect(self._clear)
        send_row.addWidget(send)
        send_row.addWidget(clear)
        root.addLayout(send_row)

        output = QGroupBox(tr("controlled_output"))
        form = QFormLayout(output)
        self.operation = QComboBox()
        self.operation.addItem("Create proposal", "create_proposal")
        self.operation.addItem("Planner query", "planner_query")
        form.addRow("Mode", self.operation)
        self.spec_path = QLineEdit()
        self.spec_path.setPlaceholderText("cli_batches/map_request.json")
        form.addRow("JSON spec", self.spec_path)
        self.bat_path = QLineEdit()
        self.bat_path.setPlaceholderText("cli_batches/map_request.bat")
        form.addRow("BAT output", self.bat_path)
        root.addWidget(output)

        action_row = QHBoxLayout()
        self.prompt_button = QPushButton(tr("build_prompt"))
        self.prompt_button.clicked.connect(self._show_prompt)
        self.bat_button = QPushButton(tr("generate_bat"))
        self.bat_button.clicked.connect(self._generate_bat)
        self.ai_button = QPushButton(tr("send_preview"))
        self.ai_button.clicked.connect(self._send_to_ai)
        action_row.addWidget(self.prompt_button)
        action_row.addWidget(self.bat_button)
        action_row.addWidget(self.ai_button)
        root.addLayout(action_row)
        self.status = QLabel(tr("ready") + " · no map mutation has been requested.")
        self.status.setWordWrap(True)
        root.addWidget(self.status)

    def _add_message(self):
        value = self.message.toPlainText().strip()
        if not value:
            return
        self._messages.append(value)
        self.transcript.appendPlainText(f"User: {value}")
        self.message.clear()
        self.status.setText("Requirement added. Continue with areas, towns, coordinates and scope.")

    def _clear(self):
        self._messages.clear()
        self.transcript.clear()
        self.status.setText("Brief cleared; no map changes were made.")

    def _prompt(self) -> str:
        if not self._messages:
            raise ValueError("Add at least one map requirement first")
        style = self.style_profile_getter().prompt_constraints() if self.style_profile_getter else "Use the project style profile and official assets."
        return ("Create a Planner-constrained OpenTibia map proposal from this user brief. "
                "Require explicit town, coordinates, scope, floors, areas and dungeon boundaries when missing. "
                "Use only official catalogs, materials and certified brushes; never invent IDs or designs. "
                "Do not mutate or export until explicit approval. Execute stages in order: "
                + " → ".join(stage.value for stage in GenerationStage) + ". " + style + "\n\n" +
                "\n".join(f"- {item}" for item in self._messages))

    def _manifest(self, prompt: str) -> ReproducibilityManifest:
        return ReproducibilityManifest(
            seed=stable_seed(prompt), prompt=prompt,
            planner_version=os.environ.get("RME_PLANNER_VERSION", "certified-runtime"),
            model=os.environ.get("OLLAMA_MODEL", "configured-provider"),
            catalogs=(), assets=(), coordinates=(), changes=(),
        )

    def _show_prompt(self):
        try:
            prompt = self._prompt()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.transcript.appendPlainText(f"Planner prompt:\n{prompt}")
        self.status.setText("Prompt built; it is ready for the batch generator or AI Studio preview.")

    def _generate_bat(self):
        try:
            prompt = self._prompt()
            spec = Path(self.spec_path.text().strip() or "cli_batches/map_request.json").expanduser()
            bat = Path(self.bat_path.text().strip() or "cli_batches/map_request.bat").expanduser()
            manifest = self._manifest(prompt)
            data = {"operation": str(self.operation.currentData()), "request": prompt,
                    "seed": manifest.seed, "manifest_fingerprint": manifest.fingerprint()}
            spec.parent.mkdir(parents=True, exist_ok=True)
            spec.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            load_spec(spec)
            write_bat(spec, bat)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            self.status.setText(f"Blocked: {exc}")
            return
        self.status.setText(f"Validated BAT generated: {bat.resolve()}; seed={manifest.seed}; not executed automatically.")
        QMessageBox.information(self, "RME Alpha AI", "Batch generated safely. Preview/approval remains required.")

    def _send_to_ai(self):
        if self._busy:
            return
        try:
            prompt = self._prompt()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self._busy = True
        self.ai_button.setEnabled(False)
        self.bat_button.setEnabled(False)
        self.status.setText("AI Studio: Planner and model analysis in progress…")
        worker = _ProposalWorker(self.services.ai, prompt)
        worker.completed.connect(self._proposal_done)
        self._worker = worker
        threading.Thread(target=worker.run, daemon=True, name="RMEAlphaAI-CLIChat").start()

    def _proposal_done(self, result, preview):
        self._busy = False
        self.ai_button.setEnabled(True)
        self.bat_button.setEnabled(True)
        if isinstance(preview, Exception):
            self.status.setText(f"AI Studio blocked: {preview}")
            return
        if result is None or not result.ok:
            self.status.setText(f"Proposal blocked: {getattr(result, 'message', result)}")
            return
        self.transcript.appendPlainText("AI Studio: proposal generated and previewed; awaiting explicit approval.")
        self.status.setText("Preview ready. No map mutation or export has occurred.")
