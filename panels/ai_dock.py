"""
panels/ai_dock.py
=================
PMX-08 AI Dock panel - redesigned with tabbed layout.

Provides an interface for AI prompt input, proposal generation,
approval, and rejection. Proposals never apply automatically;
the user must approve before changes are applied.

The model/provider selection and API key management are now in
a separate AiModelConfigWidget, giving this dock more space for
core AI Studio functions.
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
    QTabWidget,
    QGroupBox,
    QSplitter,
    QComboBox,
    QListWidget,
    QListWidgetItem,
    QCheckBox,
    QScrollArea,
)

from workspace_core.interfaces import ICoreEngine
from workspace_core.services import AIService
from i18n import tr, register_language_listener

# Multi-agent orchestration + biome planning (read-only control surface).
from map_biome_orchestrator import ModelRole
from map_generation_pipeline import HierarchicalMapPlan, DesignArea
from biome_material_combinations import BiomeCombinationPlanner

from panels.ai_model_config import AiModelConfigWidget
from panels.prompt_builder_dialog import MapPrompterDialog

# CipSoft Style Profiles for human-mapper quality generation
from core.world_generator.cipsoft_style_profiles import (
    CIPSTYLE_PROFILES,
    get_profile,
    list_profiles,
    build_style_prompt,
    build_multi_style_prompt,
    BiomeArchetype,
)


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
        # Allow floatable and movable for better UX
        self.setFeatures(QDockWidget.DockWidgetFloatable | QDockWidget.DockWidgetMovable)
        self.setMinimumWidth(320)
        self.setMaximumWidth(520)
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

        # Create the model config widget (separate module)
        self._model_config = AiModelConfigWidget(ai_service, self)
        self._model_config.provider_changed.connect(self._on_external_provider_changed)

        self._build_ui()
        register_language_listener(self._on_language_changed)

    def _build_ui(self) -> None:
        container = QWidget()
        self.setWidget(container)
        main_layout = QVBoxLayout(container)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Create a tab widget for the main AI Studio functions
        self._tabs = QTabWidget()
        self._tabs.setTabPosition(QTabWidget.North)
        self._tabs.setDocumentMode(True)
        self._tabs.setTabsClosable(False)
        self._tabs.setMovable(True)

        # ---- Tab 1: AI Studio (Main) ----
        studio_tab = QWidget()
        studio_layout = QVBoxLayout(studio_tab)
        studio_layout.setContentsMargins(8, 8, 8, 8)
        studio_layout.setSpacing(8)

        # Prompt input group
        prompt_group = QGroupBox(tr("prompt"))
        prompt_layout = QVBoxLayout(prompt_group)
        prompt_layout.setContentsMargins(6, 6, 6, 6)
        self._prompt_input = QTextEdit()
        self._prompt_input.setMaximumHeight(100)
        self._prompt_input.setPlaceholderText(tr("prompt_placeholder"))
        self._prompt_input.setLineWrapMode(QTextEdit.WidgetWidth)
        prompt_layout.addWidget(self._prompt_input)
        studio_layout.addWidget(prompt_group)

        # Action buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self._generate_btn = QPushButton(tr("generate_proposal"))
        self._generate_btn.setMinimumHeight(32)
        self._generate_btn.clicked.connect(self._on_generate)
        self._approve_btn = QPushButton(tr("approve"))
        self._approve_btn.setMinimumHeight(32)
        self._approve_btn.clicked.connect(self._on_approve)
        self._approve_btn.setEnabled(False)
        self._reject_btn = QPushButton(tr("reject"))
        self._reject_btn.setMinimumHeight(32)
        self._reject_btn.clicked.connect(self._on_reject)
        self._reject_btn.setEnabled(False)
        btn_row.addWidget(self._generate_btn, 2)
        btn_row.addWidget(self._approve_btn, 1)
        btn_row.addWidget(self._reject_btn, 1)
        studio_layout.addLayout(btn_row)

        # Viewport tools group
        viewport_group = QGroupBox(tr("viewport_tools"))
        viewport_layout = QVBoxLayout(viewport_group)
        viewport_layout.setContentsMargins(6, 6, 6, 6)
        viewport_layout.setSpacing(6)

        viewport_row1 = QHBoxLayout()
        viewport_row1.setSpacing(6)
        self._inspect_viewport_btn = QPushButton(tr("inspect_view"))
        self._inspect_viewport_btn.setToolTip(tr("inspect_view_tooltip"))
        self._inspect_viewport_btn.clicked.connect(self.viewport_inspect_requested.emit)
        self._review_viewport_btn = QPushButton(tr("ai_review"))
        self._review_viewport_btn.setToolTip(tr("ai_review_tooltip"))
        self._review_viewport_btn.clicked.connect(self.viewport_review_requested.emit)
        viewport_row1.addWidget(self._inspect_viewport_btn)
        viewport_row1.addWidget(self._review_viewport_btn)
        viewport_layout.addLayout(viewport_row1)

        viewport_row2 = QHBoxLayout()
        viewport_row2.setSpacing(6)
        self._repair_viewport_btn = QPushButton(tr("stage_fix"))
        self._repair_viewport_btn.setToolTip(tr("stage_fix_tooltip"))
        self._repair_viewport_btn.clicked.connect(self.viewport_repair_requested.emit)
        self._repair_viewport_btn.setEnabled(False)
        viewport_row2.addWidget(self._repair_viewport_btn)
        viewport_row2.addStretch()
        viewport_layout.addLayout(viewport_row2)

        studio_layout.addWidget(viewport_group)

        # Diff preview (compact)
        diff_group = QGroupBox(tr("tile_diff"))
        diff_layout = QVBoxLayout(diff_group)
        diff_layout.setContentsMargins(6, 6, 6, 6)
        self._diff_tree = QTreeWidget()
        self._diff_tree.setHeaderLabels((tr("diff_type"), tr("diff_position"), tr("diff_before"), tr("diff_after")))
        self._diff_tree.setRootIsDecorated(False)
        self._diff_tree.setAlternatingRowColors(True)
        self._diff_tree.setMaximumHeight(160)
        self._diff_tree.setUniformRowHeights(True)
        diff_layout.addWidget(self._diff_tree)
        studio_layout.addWidget(diff_group)

        # Result display
        result_group = QGroupBox(tr("proposal_result"))
        result_layout = QVBoxLayout(result_group)
        result_layout.setContentsMargins(6, 6, 6, 6)
        self._result_display = QTextEdit()
        self._result_display.setReadOnly(True)
        self._result_display.setMaximumHeight(100)
        self._result_display.setPlaceholderText(tr("result_placeholder"))
        result_layout.addWidget(self._result_display)
        studio_layout.addWidget(result_group)

        studio_layout.addStretch()
        self._tabs.addTab(studio_tab, tr("ai_studio"))

        # ---- Prompter: guided requirements form ----
        prompter_tab = QWidget()
        prompter_layout = QVBoxLayout(prompter_tab)
        prompter_layout.setAlignment(Qt.AlignCenter)
        prompter_info = QLabel("Convierte tus requisitos en un prompt procedural claro y validable.")
        prompter_info.setAlignment(Qt.AlignCenter)
        prompter_info.setWordWrap(True)
        prompter_layout.addWidget(prompter_info)
        self._prompter_btn = QPushButton("Abrir Prompter")
        self._prompter_btn.setMinimumSize(220, 48)
        self._prompter_btn.clicked.connect(self._open_prompter)
        prompter_layout.addWidget(self._prompter_btn, 0, Qt.AlignCenter)
        self._tabs.addTab(prompter_tab, "Prompter")

        # ---- Tab 2: Model Config ----
        self._tabs.addTab(self._model_config, tr("model_config"))

        # ---- Tab 3: CipSoft Style Profiles ----
        self._style_profile_tab = self._build_style_profile_tab()
        self._tabs.addTab(self._style_profile_tab, tr("style_profiles"))

        # ---- Tab 4: History / Logs (future) ----
        history_tab = QWidget()
        history_layout = QVBoxLayout(history_tab)
        history_layout.setContentsMargins(8, 8, 8, 8)
        self._history_display = QTextEdit()
        self._history_display.setReadOnly(True)
        self._history_display.setPlaceholderText(tr("history_placeholder"))
        history_layout.addWidget(self._history_display)
        self._tabs.addTab(history_tab, tr("history"))

        main_layout.addWidget(self._tabs)

        # Status bar at bottom (always visible)
        self._status_label = QLabel(tr("ai_status_idle"))
        self._status_label.setStyleSheet("font-size: 11px; color: #888; padding: 6px 8px; border-top: 1px solid #333;")
        self._status_label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        main_layout.addWidget(self._status_label)

    def focus_prompt(self) -> None:
        """Place keyboard focus in the primary AI Studio input."""
        self._tabs.setCurrentIndex(0)  # Switch to AI Studio tab
        self._prompt_input.setFocus(Qt.ShortcutFocusReason)

    def set_prompt_text(self, prompt: str) -> None:
        """Load a prompt produced by the visual reference analyzer."""
        self._prompt_input.setPlainText(str(prompt))
        self.show()
        self.raise_()
        self.focus_prompt()

    def _open_prompter(self) -> None:
        dialog = getattr(self, "_prompter_dialog", None)
        if dialog is None:
            dialog = MapPrompterDialog(self)
            self._prompter_dialog = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def focus_model_config(self) -> None:
        """Focus the model configuration tab."""
        self._tabs.setCurrentIndex(1)
        self._model_config.focus_provider()

    def focus_style_profiles(self) -> None:
        """Focus the style profiles tab."""
        self._tabs.setCurrentIndex(2)

    def _build_style_profile_tab(self) -> QWidget:
        """Build the CipSoft Style Profiles tab for human-mapper quality generation."""
        tab = QWidget()
        layout = QVBoxLayout(tab)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)

        # Header
        header = QLabel(tr("style_profile_header"))
        header.setWordWrap(True)
        header.setStyleSheet("font-size: 12px; color: #aaa; padding: 4px;")
        layout.addWidget(header)

        # Profile list
        list_group = QGroupBox(tr("style_profile_list"))
        list_layout = QVBoxLayout(list_group)
        list_layout.setContentsMargins(6, 6, 6, 6)

        self._style_profile_list = QListWidget()
        self._style_profile_list.setSelectionMode(QListWidget.MultiSelection)
        self._style_profile_list.setMaximumHeight(200)
        self._style_profile_list.setAlternatingRowColors(True)
        self._populate_style_profile_list()
        list_layout.addWidget(self._style_profile_list)

        # Profile info
        self._style_profile_info = QTextEdit()
        self._style_profile_info.setReadOnly(True)
        self._style_profile_info.setMaximumHeight(120)
        self._style_profile_info.setPlaceholderText(tr("style_profile_info_placeholder"))
        list_layout.addWidget(self._style_profile_info)

        layout.addWidget(list_group)

        # Generation options
        options_group = QGroupBox(tr("style_generation_options"))
        options_layout = QVBoxLayout(options_group)
        options_layout.setContentsMargins(6, 6, 6, 6)

        self._style_blend_mode = QCheckBox(tr("style_blend_mode"))
        self._style_blend_mode.setToolTip(tr("style_blend_mode_tooltip"))
        self._style_blend_mode.setChecked(False)
        options_layout.addWidget(self._style_blend_mode)

        self._style_use_canonical_coords = QCheckBox(tr("style_use_canonical_coords"))
        self._style_use_canonical_coords.setToolTip(tr("style_use_canonical_coords_tooltip"))
        self._style_use_canonical_coords.setChecked(True)
        options_layout.addWidget(self._style_use_canonical_coords)

        self._style_include_landmarks = QCheckBox(tr("style_include_landmarks"))
        self._style_include_landmarks.setToolTip(tr("style_include_landmarks_tooltip"))
        self._style_include_landmarks.setChecked(True)
        options_layout.addWidget(self._style_include_landmarks)

        layout.addWidget(options_group)

        # Quick actions
        actions_group = QGroupBox(tr("style_quick_actions"))
        actions_layout = QHBoxLayout(actions_group)
        actions_layout.setSpacing(6)

        self._style_apply_btn = QPushButton(tr("style_apply_to_prompt"))
        self._style_apply_btn.setToolTip(tr("style_apply_to_prompt_tooltip"))
        self._style_apply_btn.clicked.connect(self._apply_style_to_prompt)
        actions_layout.addWidget(self._style_apply_btn)

        self._style_generate_btn = QPushButton(tr("style_generate_from_profile"))
        self._style_generate_btn.setToolTip(tr("style_generate_from_profile_tooltip"))
        self._style_generate_btn.clicked.connect(self._generate_from_style_profile)
        actions_layout.addWidget(self._style_generate_btn)

        layout.addWidget(actions_group)

        layout.addStretch()

        # Connect signals
        self._style_profile_list.itemSelectionChanged.connect(self._on_style_profile_selection_changed)

        return tab

    def _populate_style_profile_list(self) -> None:
        """Populate the style profile list widget."""
        self._style_profile_list.clear()
        for profile_info in list_profiles():
            item = QListWidgetItem()
            item.setText(f"{profile_info['display_name']} ({profile_info['archetype']})")
            item.setData(Qt.UserRole, profile_info['name'])
            item.setToolTip(profile_info['description'])
            self._style_profile_list.addItem(item)

    def _on_style_profile_selection_changed(self) -> None:
        """Update info panel when selection changes."""
        selected = self._style_profile_list.selectedItems()
        if not selected:
            self._style_profile_info.clear()
            return
        if len(selected) == 1:
            profile = get_profile(selected[0].data(Qt.UserRole))
            if profile:
                self._style_profile_info.setPlainText(build_style_prompt(profile))
        else:
            profiles = [get_profile(item.data(Qt.UserRole)) for item in selected]
            self._style_profile_info.setPlainText(build_multi_style_prompt(profiles))

    def _apply_style_to_prompt(self) -> None:
        """Apply selected style profile(s) to the prompt input."""
        selected = self._style_profile_list.selectedItems()
        if not selected:
            self._status_label.setText(tr("style_no_profile_selected"))
            return
        if len(selected) == 1:
            profile = get_profile(selected[0].data(Qt.UserRole))
            if profile:
                prompt_text = build_style_prompt(profile, "")
        else:
            profiles = [get_profile(item.data(Qt.UserRole)) for item in selected]
            prompt_text = build_multi_style_prompt(profiles, "")
        # Prepend to existing prompt or replace
        current = self._prompt_input.toPlainText().strip()
        if current:
            self._prompt_input.setPlainText(prompt_text + "\n\n---\n\nUSER OBJECTIVE:\n" + current)
        else:
            self._prompt_input.setPlainText(prompt_text)
        self._tabs.setCurrentIndex(0)  # Switch to AI Studio
        self._prompt_input.setFocus()
        self._status_label.setText(tr("style_applied_to_prompt").format(count=len(selected)))

    def _generate_from_style_profile(self) -> None:
        """Generate a map directly from selected style profile(s)."""
        selected = self._style_profile_list.selectedItems()
        if not selected:
            self._status_label.setText(tr("style_no_profile_selected"))
            return
        if len(selected) == 1:
            profile = get_profile(selected[0].data(Qt.UserRole))
            if profile:
                prompt_text = build_style_prompt(profile, "Generate a complete playable map in this style")
        else:
            profiles = [get_profile(item.data(Qt.UserRole)) for item in selected]
            prompt_text = build_multi_style_prompt(profiles, "Generate a complete playable map blending these styles")
        self._prompt_input.setPlainText(prompt_text)
        self._tabs.setCurrentIndex(0)
        self._on_generate()

    def _on_external_provider_changed(self, mode: str) -> None:
        """Handle provider change from the model config widget."""
        self._status_label.setText(tr("ai_status_mode_changed").format(mode=mode))

    def _on_generate(self) -> None:
        prompt = self._prompt_input.toPlainText().strip()
        
        # Auto-apply selected style profiles if any and not already in prompt
        selected_profiles = self._style_profile_list.selectedItems()
        if selected_profiles and "CIPSTYLE PROFILE" not in prompt.upper():
            if len(selected_profiles) == 1:
                profile = get_profile(selected_profiles[0].data(Qt.UserRole))
                if profile:
                    style_prompt = build_style_prompt(profile, "")
            else:
                profiles = [get_profile(item.data(Qt.UserRole)) for item in selected_profiles]
                style_prompt = build_multi_style_prompt(profiles, "")
            if style_prompt:
                if prompt:
                    prompt = style_prompt + "\n\n---\n\nUSER OBJECTIVE:\n" + prompt
                else:
                    prompt = style_prompt + "\n\nUSER OBJECTIVE:\nGenerate a complete playable map following this design language."
                self._prompt_input.setPlainText(prompt)
        
        if not prompt:
            self._result_display.setPlainText(tr("prompt_empty_error"))
            return
        if self._generation_busy:
            self._result_display.setPlainText(tr("generation_in_progress"))
            return
        self._generation_busy = True
        self._generation_serial += 1
        serial = self._generation_serial
        self._generate_btn.setEnabled(False)
        self._approve_btn.setEnabled(False)
        self._reject_btn.setEnabled(False)
        self._status_label.setText(tr("ai_status_generating"))
        self._generation_started_at = time.monotonic()
        self._progress_timer.start()

        def generate() -> None:
            try:
                started = time.monotonic()
                logger.info("AI_GENERATE_BEGIN serial=%s prompt_chars=%s", serial, len(prompt))
                result = self._ai.generate_proposal(prompt)
                logger.info(
                    "AI_GENERATE_PROPOSAL_END serial=%s ok=%s elapsed_ms=%.1f",
                    serial, result.ok, (time.monotonic() - started) * 1000,
                )
                preview_started = time.monotonic()
                preview = self._ai.preview_current() if result.ok else None
                logger.info(
                    "AI_GENERATE_PREVIEW_END serial=%s ok=%s elapsed_ms=%.1f total_ms=%.1f",
                    serial, getattr(preview, "ok", None),
                    (time.monotonic() - preview_started) * 1000,
                    (time.monotonic() - started) * 1000,
                )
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
                    f"{preview.message}\n{tr('completed_in').format(elapsed=elapsed)}"
                )
                self._approve_btn.setEnabled(bool(preview.ok))
                self._reject_btn.setEnabled(True)
                self._status_label.setText(
                    f"AI: {self._ai.ai_state} ({elapsed:.1f}s)"
                    if preview.ok
                    else f"AI: {tr('preview_blocked')} ({elapsed:.1f}s)"
                )
                if preview.ok and preview.payload is not None:
                    self.preview_changed.emit(preview.payload)
                    self._log_history(tr("proposal_generated").format(prompt=preview.message[:80], elapsed=elapsed))
            else:
                self._result_display.setPlainText(
                    f"{tr('proposal_no_active')}\n{tr('completed_in').format(elapsed=elapsed)}"
                )
                self._status_label.setText(f"AI: {tr('proposal_unavailable')} ({elapsed:.1f}s)")
        else:
            self._result_display.setPlainText(
                f"{tr('proposal_blocked')}: {result.message}\n{tr('completed_in').format(elapsed=elapsed)}"
            )
            self._status_label.setText(f"AI: {tr('proposal_blocked')} ({elapsed:.1f}s)")
            self._log_history(tr("proposal_blocked_log").format(msg=result.message))

    def _on_generation_failed(self, message: str) -> None:
        self._finish_generation_busy()
        self._result_display.setPlainText(f"{tr('proposal_failed')}: {message}")
        self._status_label.setText(tr("ai_status_provider_error"))
        self._log_history(tr("proposal_failed_log").format(msg=message))

    def _finish_generation_busy(self) -> None:
        self._progress_timer.stop()
        self._generation_busy = False
        self._generate_btn.setEnabled(True)

    def _update_generation_progress(self) -> None:
        if not self._generation_busy:
            self._progress_timer.stop()
            return
        elapsed = max(0, int(time.monotonic() - self._generation_started_at))
        self._status_label.setText(tr("ai_status_analyzing").format(elapsed=elapsed))

    def _on_approve(self) -> None:
        if self._approval_busy:
            return
        self._approval_busy = True
        self._approval_serial += 1
        serial = self._approval_serial
        self._approve_btn.setEnabled(False)
        self._reject_btn.setEnabled(False)
        self._generate_btn.setEnabled(False)
        self._status_label.setText(tr("ai_status_validating"))
        self.approval_busy_changed.emit(True)

        def approve() -> None:
            try:
                started = time.monotonic()
                logger.info("AI_APPROVE_BEGIN serial=%s", serial)
                result = self._ai.approve_proposal()
                logger.info(
                    "AI_APPROVE_END serial=%s ok=%s elapsed_ms=%.1f",
                    serial, result.ok, (time.monotonic() - started) * 1000,
                )
            except Exception as exc:  # noqa: BLE001 - worker failures must not terminate Qt
                logger.exception("AI_APPROVAL_WORKER_EXCEPTION serial=%s", serial)
                self.approval_failed.emit(f"{type(exc).__name__}: {exc}")
                return
            self.approval_completed.emit((serial, result))

        # Certified map mutation touches Qt-backed document/render state.
        # Running it from a Python worker violates QObject thread affinity and
        # leaves approval stuck with timer/child-object warnings.  Generation
        # remains worker-based; approval is queued on the owning Qt thread.
        QTimer.singleShot(0, approve)

    def _on_approval_failed(self, message: str) -> None:
        self._finish_approval_busy()
        self._result_display.setPlainText(f"{tr('approval_failed')}: {message}")
        self._status_label.setText(tr("ai_status_approval_error"))
        self._approve_btn.setEnabled(self._ai.current_diff is not None)
        self._reject_btn.setEnabled(self._ai.current_diff is not None)
        self._log_history(tr("approval_failed_log").format(msg=message))

    def _on_approval_completed(self, payload) -> None:
        serial, result = payload
        if serial != self._approval_serial:
            return
        self._finish_approval_busy()
        if result.ok:
            self._result_display.setPlainText(tr("proposal_approved"))
            self._status_label.setText(f"AI: {self._ai.ai_state}")
            payload = result.payload if isinstance(result.payload, dict) else {}
            self.proposal_applied.emit(tuple(payload.get("affected_coords", ())))
            self.preview_changed.emit(None)
            self._diff_tree.clear()
            self._log_history(tr("proposal_approved_log"))
        else:
            self._result_display.setPlainText(
                f"{tr('approval_failed')}: {result.message}"
            )
            if result.blocker == "RME-VISUAL-FEEDBACK" and isinstance(result.payload, dict):
                self.show_viewport_report(result.payload)
                self.visual_feedback_blocked.emit(result.payload)
            self._log_history(tr("approval_blocked_log").format(msg=result.message))
        self._approve_btn.setEnabled(False)
        self._reject_btn.setEnabled(not result.ok and self._ai.current_diff is not None)

    def _finish_approval_busy(self) -> None:
        self._approval_busy = False
        self._generate_btn.setEnabled(True)
        self.approval_busy_changed.emit(False)

    def _on_reject(self) -> None:
        result = self._ai.reject_proposal()
        if result.ok:
            self._result_display.setPlainText(tr("proposal_rejected"))
            self._status_label.setText(f"AI: {self._ai.ai_state}")
            self._diff_tree.clear()
            self.proposal_rejected.emit()
            self.preview_changed.emit(None)
            self._log_history(tr("proposal_rejected_log"))
        else:
            self._result_display.setPlainText(
                f"{tr('rejection_failed')}: {result.message}"
            )
        self._approve_btn.setEnabled(False)
        self._reject_btn.setEnabled(False)

    def _log_history(self, message: str) -> None:
        """Append a message to the history tab."""
        from datetime import datetime
        timestamp = datetime.now().strftime("%H:%M:%S")
        self._history_display.append(f"[{timestamp}] {message}")
        # Keep history manageable
        doc = self._history_display.document()
        if doc.blockCount() > 200:
            cursor = self._history_display.textCursor()
            cursor.movePosition(cursor.MoveOperation.Start)
            cursor.select(cursor.SelectionType.BlockUnderCursor)
            cursor.removeSelectedText()

    def refresh(self) -> None:
        self._status_label.setText(f"AI: {self._ai.ai_state}")
        self._model_config.refresh()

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
            self._status_label.setText(tr("viewport_ai_reviewing"))

    def show_staged_viewport_diff(self, result) -> None:
        diff = result.payload if result and result.ok else None
        self._show_diff(diff)
        self._result_display.setPlainText(result.message if result else tr("viewport_repair_unavailable"))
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
            summary = QTreeWidgetItem((tr("summary"), f"{hidden} {tr('more_tiles')}", "", ""))
            summary.setToolTip(0, tr("diff_summary_tooltip"))
            self._diff_tree.addTopLevelItem(summary)
        for column in range(4):
            self._diff_tree.resizeColumnToContents(column)

    def _on_language_changed(self) -> None:
        """Rebuild UI text when language changes."""
        self.setWindowTitle(tr("ai_assistant"))
        # Tab texts
        self._tabs.setTabText(0, tr("ai_studio"))
        self._tabs.setTabText(1, tr("model_config"))
        self._tabs.setTabText(2, "Prompter")
        self._tabs.setTabText(3, tr("style_profiles"))
        self._tabs.setTabText(4, tr("history"))

        # Studio tab widgets
        # Find and update group boxes and buttons
        for group in self.findChildren(QGroupBox):
            if group.title() in (tr("prompt"), tr("viewport_tools"), tr("tile_diff"), tr("proposal_result")):
                group.setTitle(tr(group.title().lower().replace(" ", "_")))

        self._prompt_input.setPlaceholderText(tr("prompt_placeholder"))
        self._generate_btn.setText(tr("generate_proposal"))
        self._approve_btn.setText(tr("approve"))
        self._reject_btn.setText(tr("reject"))
        self._inspect_viewport_btn.setText(tr("inspect_view"))
        self._inspect_viewport_btn.setToolTip(tr("inspect_view_tooltip"))
        self._review_viewport_btn.setText(tr("ai_review"))
        self._review_viewport_btn.setToolTip(tr("ai_review_tooltip"))
        self._repair_viewport_btn.setText(tr("stage_fix"))
        self._repair_viewport_btn.setToolTip(tr("stage_fix_tooltip"))
        self._diff_tree.setHeaderLabels((tr("diff_type"), tr("diff_position"), tr("diff_before"), tr("diff_after")))
        self._result_display.setPlaceholderText(tr("result_placeholder"))
        self._history_display.setPlaceholderText(tr("history_placeholder"))
        self._status_label.setText(tr("ai_status_idle"))
        self._model_config._on_language_changed()  # Trigger model config language update

    # ---- New translation keys needed ----
    # prompt_placeholder: "Describe the map changes you want..."
    # viewport_tools: "Herramientas de vista"
    # inspect_view_tooltip: "Inspecciona el piso visible actual"
    # ai_review_tooltip: "Pide al modelo seleccionado que revise los hallazgos certificados"
    # stage_fix_tooltip: "Prepara correcciones no ambiguas como un diff visual atómico"
    # diff_type: "Tipo"
    # diff_position: "Posición"
    # diff_before: "Antes"
    # diff_after: "Después"
    # summary: "Resumen"
    # more_tiles: "tiles más"
    # diff_summary_tooltip: "El diff certificado completo permanece en staging; esta tabla es una vista previa acotada."
    # result_placeholder: "Resultado de la propuesta aparecerá aquí…"
    # history_placeholder: "Historial de operaciones AI…"
    # completed_in: "Completado en {elapsed:.1f}s."
    # proposal_generated: "Propuesta generada: {prompt}… ({elapsed:.1f}s)"
    # proposal_blocked_log: "Propuesta bloqueada: {msg}"
    # proposal_failed_log: "Propuesta falló: {msg}"
    # proposal_approved: "Propuesta aprobada. Cambios pasados al pipeline certificado."
    # proposal_approved_log: "Propuesta aprobada y aplicada"
    # approval_blocked_log: "Aprobación bloqueada: {msg}"
    # proposal_rejected: "Propuesta rechazada. Mapa sin cambios."
    # proposal_rejected_log: "Propuesta rechazada por el usuario"
    # rejection_failed: "Rechazo falló"
    # approval_failed: "Aprobación falló"
    # proposal_failed: "Propuesta falló"
    # prompt_empty_error: "Por favor, ingresa una instrucción primero."
    # generation_in_progress: "Ya hay una propuesta AI en curso."
    # proposal_no_active: "Propuesta completada sin una propuesta activa."
    # proposal_unavailable: "propuesta no disponible"
    # preview_blocked: "previsualización bloqueada"
    # viewport_repair_unavailable: "Reparación de vista no disponible"
    # viewport_ai_reviewing: "Viewport AI: revisando…"
    # ai_status_idle: "AI: Listo"
    # ai_status_generating: "AI: Generando propuesta…"
    # ai_status_analyzing: "AI: Planificador y análisis del modelo ({elapsed}s)"
    # ai_status_validating: "AI: Validando y aplicando…"
    # ai_status_provider_error: "AI: Error del proveedor"
    # ai_status_approval_error: "AI: Error de aprobación"
    # ai_status_mode_changed: "AI: Modo cambiado a {mode}"
    # ai_status_error: "AI: Error - {msg}"
    # ai_status_empty_key: "AI: Clave vacía"
    # ai_status_key_saved: "AI: Clave guardada para {provider}"
    # ai_status_testing: "AI: Probando {provider}…"
    # ai_status_connected: "AI: Conectado a {provider}"
    # ai_status_connection_failed: "AI: Conexión fallida - {msg}"
    # ai_status_keys_cleared: "AI: Todas las claves borradas"
