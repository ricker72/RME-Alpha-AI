"""
panels/ai_dock.py
=================
PMX-08 AI Dock panel.
Provides an interface for AI prompt input, proposal generation,
approval, and rejection.  Proposals never apply automatically;
the user must approve before changes are applied.
"""

from __future__ import annotations

import logging
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDockWidget,
    QTextEdit,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QLabel,
    QWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QComboBox,
    QLineEdit,
    QGroupBox,
)

from workspace_core.interfaces import ICoreEngine
from workspace_core.services import AIService
from i18n import tr

# Multi-agent orchestration + biome planning (read-only control surface).
from map_biome_orchestrator import ModelRole
from map_generation_pipeline import HierarchicalMapPlan, DesignArea
from biome_material_combinations import BiomeCombinationPlanner


logger = logging.getLogger("rme_workspace.panels.ai_dock")
MAX_VISIBLE_DIFF_ROWS = 500


class AiDock(QDockWidget):
    """AI dock panel for sending prompts and managing proposals."""

    preview_changed = Signal(object)
    proposal_applied = Signal(object)
    proposal_rejected = Signal()
    viewport_inspect_requested = Signal()
    viewport_review_requested = Signal()
    viewport_repair_requested = Signal()
    viewport_review_completed = Signal(object)
    visual_feedback_blocked = Signal(object)
    generation_completed = Signal(object)
    generation_failed = Signal(str)
    approval_completed = Signal(object)
    approval_failed = Signal(str)
    approval_busy_changed = Signal(bool)

    def __init__(self, ai_service: AIService, parent: QWidget | None = None) -> None:
        super().__init__(tr("ai_assistant"), parent)
        self.setObjectName("dock_ai_assistant")
        self.setAllowedAreas(Qt.RightDockWidgetArea)
        self.setFeatures(QDockWidget.NoDockWidgetFeatures)
        self.setMinimumWidth(260)
        self.setMaximumWidth(380)
        self._ai = ai_service
        self._generation_busy = False
        self._generation_serial = 0
        self._approval_busy = False
        self._approval_serial = 0
        self._generation_started_at = 0.0
        self._progress_timer = QTimer(self)
        self._progress_timer.setInterval(1000)
        self._progress_timer.timeout.connect(self._update_generation_progress)
        self.generation_completed.connect(self._on_generation_completed)
        self.generation_failed.connect(self._on_generation_failed)
        self.approval_completed.connect(self._on_approval_completed)
        self.approval_failed.connect(self._on_approval_failed)

        container = QWidget()
        self.setWidget(container)
        layout = QVBoxLayout(container)

        provider_row = QHBoxLayout()
        provider_row.addWidget(QLabel(tr("model_mode")))
        self._provider_mode = QComboBox()
        self._provider_mode.addItem(tr("automatic_failover"), "auto")
        self._provider_mode.addItem(tr("ollama"), "ollama")
        self._provider_mode.addItem(tr("openrouter"), "openrouter")
        self._provider_mode.addItem(tr("paxsenix"), "paxsenix")
        self._provider_mode.addItem(tr("triple_consensus"), "triple_consensus")
        self._provider_mode.setToolTip("Select one provider or validated consensus from all three providers")
        current_mode = self._ai.provider_mode()
        selected = self._provider_mode.findData(current_mode)
        self._provider_mode.setCurrentIndex(max(0, selected))
        self._provider_mode.currentIndexChanged.connect(self._on_provider_changed)
        provider_row.addWidget(self._provider_mode, 1)
        layout.addLayout(provider_row)

        # Biome / model-role control: divide map work across specialized models
        # so no single model is saturated.
        bio_box = QGroupBox(tr("biome_role_control"))
        bio_layout = QVBoxLayout(bio_box)
        env_row = QHBoxLayout()
        env_row.addWidget(QLabel(tr("environment")))
        self._bio_env = QComboBox()
        self._bio_env.addItems(["town", "village", "wilderness", "coast", "desert", "snow", "dungeon"])
        env_row.addWidget(self._bio_env, 1)
        bio_layout.addLayout(env_row)
        bio_btn_row = QHBoxLayout()
        self._bio_recipes_btn = QPushButton(tr("biome_recipes"))
        self._bio_recipes_btn.setToolTip("Show human-mapper biome recipes for the selected environment")
        self._bio_recipes_btn.clicked.connect(self._on_biome_recipes)
        self._bio_divide_btn = QPushButton(tr("divide_plan_roles"))
        self._bio_divide_btn.setToolTip("Divide the current map plan into per-role tasks across models")
        self._bio_divide_btn.clicked.connect(self._on_divide_plan)
        bio_btn_row.addWidget(self._bio_recipes_btn)
        bio_btn_row.addWidget(self._bio_divide_btn)
        bio_layout.addLayout(bio_btn_row)
        self._bio_output = QTextEdit()
        self._bio_output.setReadOnly(True)
        self._bio_output.setMaximumHeight(110)
        self._bio_output.setPlaceholderText("Role assignments and biome plans appear here...")
        bio_layout.addWidget(self._bio_output)
        layout.addWidget(bio_box)

        api_row = QHBoxLayout()
        api_row.addWidget(QLabel(tr("api")))
        self._api_key = QLineEdit()
        self._api_key.setEchoMode(QLineEdit.Password)
        self._api_key.setPlaceholderText("API key for the selected model")
        self._api_save = QPushButton(tr("save"))
        self._api_save.clicked.connect(self._on_save_api_key)
        api_row.addWidget(self._api_key, 1)
        api_row.addWidget(self._api_save)
        layout.addLayout(api_row)

        # Prompt input
        layout.addWidget(QLabel(tr("prompt")))
        self._prompt_input = QTextEdit()
        self._prompt_input.setMaximumHeight(80)
        self._prompt_input.setPlaceholderText(
            "Describe the map changes you want..."
        )
        layout.addWidget(self._prompt_input)

        # Action buttons
        btn_row = QHBoxLayout()
        self._generate_btn = QPushButton(tr("generate_proposal"))
        self._generate_btn.clicked.connect(self._on_generate)
        self._approve_btn = QPushButton(tr("approve"))
        self._approve_btn.clicked.connect(self._on_approve)
        self._approve_btn.setEnabled(False)
        self._reject_btn = QPushButton(tr("reject"))
        self._reject_btn.clicked.connect(self._on_reject)
        self._reject_btn.setEnabled(False)
        btn_row.addWidget(self._generate_btn)
        btn_row.addWidget(self._approve_btn)
        btn_row.addWidget(self._reject_btn)
        layout.addLayout(btn_row)

        viewport_row = QHBoxLayout()
        self._inspect_viewport_btn = QPushButton(tr("inspect_view"))
        self._inspect_viewport_btn.setToolTip("Inspect the current visible floor")
        self._inspect_viewport_btn.clicked.connect(self.viewport_inspect_requested.emit)
        self._review_viewport_btn = QPushButton(tr("ai_review"))
        self._review_viewport_btn.setToolTip("Ask the selected model to review certified viewport findings")
        self._review_viewport_btn.clicked.connect(self.viewport_review_requested.emit)
        self._repair_viewport_btn = QPushButton(tr("stage_fix"))
        self._repair_viewport_btn.setToolTip("Stage unambiguous repairs as an atomic visual diff")
        self._repair_viewport_btn.clicked.connect(self.viewport_repair_requested.emit)
        self._repair_viewport_btn.setEnabled(False)
        viewport_row.addWidget(self._inspect_viewport_btn)
        viewport_row.addWidget(self._review_viewport_btn)
        viewport_row.addWidget(self._repair_viewport_btn)
        layout.addLayout(viewport_row)

        layout.addWidget(QLabel(tr("tile_diff")))
        self._diff_tree = QTreeWidget()
        self._diff_tree.setHeaderLabels(("Type", "Position", "Before", "After"))
        self._diff_tree.setRootIsDecorated(False)
        self._diff_tree.setAlternatingRowColors(True)
        self._diff_tree.setMaximumHeight(180)
        layout.addWidget(self._diff_tree)

        layout.addWidget(QLabel(tr("proposal_result")))
        self._result_display = QTextEdit()
        self._result_display.setReadOnly(True)
        self._result_display.setMaximumHeight(120)
        layout.addWidget(self._result_display)

        # Status label
        self._status_label = QLabel("AI: idle")
        layout.addWidget(self._status_label)

    def focus_prompt(self) -> None:
        """Place keyboard focus in the primary AI Studio input."""
        self._prompt_input.setFocus(Qt.ShortcutFocusReason)

    def _on_provider_changed(self, _index: int) -> None:
        mode = str(self._provider_mode.currentData())
        result = self._ai.set_provider_mode(mode)
        if result.ok:
            self._status_label.setText(f"AI: {mode}")
        else:
            self._result_display.setPlainText(result.message)

    def _on_save_api_key(self) -> None:
        provider = str(self._provider_mode.currentData())
        result = self._ai.set_provider_api_key(provider, self._api_key.text())
        if result.ok:
            self._api_key.clear()
            self._status_label.setText(f"API: {provider} saved")
        else:
            self._result_display.setPlainText(result.message)

    def _on_generate(self) -> None:
        prompt = self._prompt_input.toPlainText().strip()
        if not prompt:
            self._result_display.setPlainText("Please enter a prompt first.")
            return
        if self._generation_busy:
            self._result_display.setPlainText("An AI proposal is already running.")
            return
        self._generation_busy = True
        self._generation_serial += 1
        serial = self._generation_serial
        self._generate_btn.setEnabled(False)
        self._provider_mode.setEnabled(False)
        self._approve_btn.setEnabled(False)
        self._reject_btn.setEnabled(False)
        self._status_label.setText("AI: generating proposal")
        self._generation_started_at = time.monotonic()
        self._progress_timer.start()

        def generate() -> None:
            try:
                result = self._ai.generate_proposal(prompt)
                preview = self._ai.preview_current() if result.ok else None
            except Exception as exc:  # noqa: BLE001 - provider failures must not terminate Qt
                logger.exception("AI_PROPOSAL_WORKER_EXCEPTION serial=%s", serial)
                self.generation_failed.emit(f"{type(exc).__name__}: {exc}")
                return
            self.generation_completed.emit((serial, result, preview))

        threading.Thread(
            target=generate,
            name=f"RMEAIProposal-{serial}",
            daemon=True,
        ).start()

    def _on_generation_completed(self, payload) -> None:
        serial, result, preview = payload
        if serial != self._generation_serial:
            return
        elapsed = max(0.0, time.monotonic() - self._generation_started_at)
        self._finish_generation_busy()
        if result.ok:
            proposal = self._ai.current_proposal
            if proposal:
                self._show_diff(preview.payload if preview.payload is not None else None)
                self._result_display.setPlainText(
                    f"{preview.message}\nCompleted in {elapsed:.1f}s."
                )
                self._approve_btn.setEnabled(bool(preview.ok))
                self._reject_btn.setEnabled(True)
                self._status_label.setText(
                    f"AI: {self._ai.ai_state} ({elapsed:.1f}s)"
                    if preview.ok
                    else f"AI: preview blocked ({elapsed:.1f}s)"
                )
                if preview.ok and preview.payload is not None:
                    self.preview_changed.emit(preview.payload)
            else:
                self._result_display.setPlainText(
                    f"Proposal completed without an active proposal.\nCompleted in {elapsed:.1f}s."
                )
                self._status_label.setText(f"AI: proposal unavailable ({elapsed:.1f}s)")
        else:
            self._result_display.setPlainText(
                f"Proposal blocked: {result.message}\nCompleted in {elapsed:.1f}s."
            )
            self._status_label.setText(f"AI: proposal blocked ({elapsed:.1f}s)")

    def _on_generation_failed(self, message: str) -> None:
        self._finish_generation_busy()
        self._result_display.setPlainText(f"Proposal failed: {message}")
        self._status_label.setText("AI: provider error")

    def _finish_generation_busy(self) -> None:
        self._progress_timer.stop()
        self._generation_busy = False
        self._generate_btn.setEnabled(True)
        self._provider_mode.setEnabled(True)

    def _update_generation_progress(self) -> None:
        if not self._generation_busy:
            self._progress_timer.stop()
            return
        elapsed = max(0, int(time.monotonic() - self._generation_started_at))
        self._status_label.setText(f"AI: Planner and model analysis ({elapsed}s)")

    def _on_approve(self) -> None:
        if self._approval_busy:
            return
        self._approval_busy = True
        self._approval_serial += 1
        serial = self._approval_serial
        self._approve_btn.setEnabled(False)
        self._reject_btn.setEnabled(False)
        self._generate_btn.setEnabled(False)
        self._provider_mode.setEnabled(False)
        self._status_label.setText("AI: validating and applying")
        self.approval_busy_changed.emit(True)

        def approve() -> None:
            try:
                result = self._ai.approve_proposal()
            except Exception as exc:  # noqa: BLE001 - worker failures must not terminate Qt
                logger.exception("AI_APPROVAL_WORKER_EXCEPTION serial=%s", serial)
                self.approval_failed.emit(f"{type(exc).__name__}: {exc}")
                return
            self.approval_completed.emit((serial, result))

        threading.Thread(
            target=approve,
            name=f"RMEAIApproval-{serial}",
            daemon=True,
        ).start()

    def _on_approval_failed(self, message: str) -> None:
        self._finish_approval_busy()
        self._result_display.setPlainText(f"Approval failed: {message}")
        self._status_label.setText("AI: approval error")
        self._approve_btn.setEnabled(self._ai.current_diff is not None)
        self._reject_btn.setEnabled(self._ai.current_diff is not None)

    def _on_approval_completed(self, payload) -> None:
        serial, result = payload
        if serial != self._approval_serial:
            return
        self._finish_approval_busy()
        if result.ok:
            self._result_display.setPlainText(
                "Proposal approved. "
                "Changes passed to certified pipeline."
            )
            self._status_label.setText(f"AI: {self._ai.ai_state}")
            payload = result.payload if isinstance(result.payload, dict) else {}
            self.proposal_applied.emit(tuple(payload.get("affected_coords", ())))
            self.preview_changed.emit(None)
        else:
            self._result_display.setPlainText(
                f"Approval failed: {result.message}"
            )
            if result.blocker == "RME-VISUAL-FEEDBACK" and isinstance(result.payload, dict):
                self.show_viewport_report(result.payload)
                self.visual_feedback_blocked.emit(result.payload)
        self._approve_btn.setEnabled(False)
        self._reject_btn.setEnabled(not result.ok and self._ai.current_diff is not None)

    def _finish_approval_busy(self) -> None:
        self._approval_busy = False
        self._generate_btn.setEnabled(True)
        self._provider_mode.setEnabled(True)
        self.approval_busy_changed.emit(False)

    def _on_reject(self) -> None:
        result = self._ai.reject_proposal()
        if result.ok:
            self._result_display.setPlainText(
                "Proposal rejected. Map unchanged."
            )
            self._status_label.setText(f"AI: {self._ai.ai_state}")
            self._diff_tree.clear()
            self.proposal_rejected.emit()
            self.preview_changed.emit(None)
        else:
            self._result_display.setPlainText(
                f"Rejection failed: {result.message}"
            )
        self._approve_btn.setEnabled(False)
        self._reject_btn.setEnabled(False)

    def _on_biome_recipes(self) -> None:
        env = self._bio_env.currentText()
        result = self._ai.biome_recipes_for(env)
        lines = [f"Biome recipes for {env}:"]
        if result.ok and isinstance(result.payload, dict):
            for r in result.payload.get("recipes", ()):
                lines.append(
                    f"  - {r['name']}: ground={r['ground_family']}, "
                    f"nature={', '.join(r['nature_families']) or 'none'}, "
                    f"decoration={', '.join(r['decoration_families']) or 'none'}, "
                    f"density={r['max_nature_density']:.0%}"
                )
                if r.get("style_notes"):
                    lines.append(f"      notes: {r['style_notes']}")
        else:
            lines.append(f"  {result.message}")
        self._bio_output.setPlainText("\n".join(lines))

    def _on_divide_plan(self) -> None:
        env = self._bio_env.currentText()
        plan = HierarchicalMapPlan(
            project="current",
            region=env,
            town="",
            areas=(
                DesignArea(name="main", kind="district", scope="100x100", coordinates="0,0,7"),
            ),
            style_constraints="organic streets, human-mapper style, restrained decoration",
        )
        result = self._ai.divide_map_plan(plan)
        lines = [f"Plan division ({env}):"]
        if result.ok and isinstance(result.payload, dict):
            lines.append(f"  roles: {', '.join(result.payload.get('roles', ()))}")
            for t in result.payload.get("tasks", ()):
                lines.append(
                    f"  - {t['task_id']}: area={t['area']} role={t['role']} "
                    f"stages={', '.join(t['stages'])} max_tiles={t['max_tiles']}"
                )
        else:
            lines.append(f"  {result.message}")
        self._bio_output.setPlainText("\n".join(lines))

    def refresh(self) -> None:
        self._status_label.setText(f"AI: {self._ai.ai_state}")

    def show_viewport_report(self, report: dict | None) -> None:
        if not isinstance(report, dict):
            return
        counts = report.get("counts", {})
        observations = list(report.get("observations", ()))
        lines = [
            f"Viewport: {counts.get('error', 0)} error(s), {counts.get('warning', 0)} warning(s)."
        ]
        for item in observations[:8]:
            lines.append(f"[{str(item.get('severity', 'warning')).upper()}] {item.get('message', item.get('code', ''))}")
        review = report.get("model_review", {})
        guidance = review.get("guidance", {}) if isinstance(review, dict) else {}
        if guidance.get("assessment"):
            lines.append(f"AI: {guidance['assessment']}")
        for hint in guidance.get("prompt_adjustments", ())[:3]:
            lines.append(f"Prompt: {hint}")
        self._result_display.setPlainText("\n".join(lines))
        self._repair_viewport_btn.setEnabled(bool(report.get("safe_repairs")))
        self._status_label.setText(f"Viewport: {report.get('status', 'unknown')}")

    def set_viewport_review_busy(self, busy: bool) -> None:
        self._review_viewport_btn.setEnabled(not busy)
        if busy:
            self._status_label.setText("Viewport AI: reviewing")

    def show_staged_viewport_diff(self, result) -> None:
        diff = result.payload if result and result.ok else None
        self._show_diff(diff)
        self._result_display.setPlainText(result.message if result else "Viewport repair unavailable")
        self._approve_btn.setEnabled(bool(result and result.ok))
        self._reject_btn.setEnabled(bool(diff))
        if diff is not None:
            self.preview_changed.emit(diff)

    def _show_diff(self, diff) -> None:
        self._diff_tree.clear()
        if diff is None:
            return
        colors = {
            "add": QColor("#4caf78"),
            "modify": QColor("#d4aa4f"),
            "remove": QColor("#d85c5c"),
        }
        entries = tuple(getattr(diff, "entries", ()))
        for entry in entries[:MAX_VISIBLE_DIFF_ROWS]:
            before = entry.before.ground_id if entry.before.ground_id is not None else "empty"
            after = entry.after.ground_id if entry.after.ground_id is not None else "empty"
            item = QTreeWidgetItem(
                (
                    entry.change_type,
                    f"{entry.coord.x}, {entry.coord.y}, {entry.coord.z}",
                    str(before),
                    str(after),
                )
            )
            item.setToolTip(0, entry.diagnostic or entry.change_type)
            color = colors.get(entry.change_type, QColor("#d4aa4f"))
            for column in range(4):
                item.setForeground(column, color if entry.valid else QColor("#ff5252"))
            self._diff_tree.addTopLevelItem(item)
        hidden = len(entries) - MAX_VISIBLE_DIFF_ROWS
        if hidden > 0:
            summary = QTreeWidgetItem(("summary", f"{hidden} more tile(s)", "", ""))
            summary.setToolTip(0, "The complete certified diff remains staged; this table is a bounded preview.")
            self._diff_tree.addTopLevelItem(summary)
        for column in range(4):
            self._diff_tree.resizeColumnToContents(column)
