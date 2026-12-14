"""
panels/ai_model_config.py
=========================
Dedicated widget for AI model selection and API key management.

Extracted from AiDock to give AI Studio more space for its core functions
(prompt input, proposal generation, diff review, viewport tools).
"""

from __future__ import annotations

import logging
import threading

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QComboBox,
    QLineEdit,
    QPushButton,
    QLabel,
    QGroupBox,
    QFormLayout,
    QTabWidget,
    QScrollArea,
    QSizePolicy,
)

from workspace_core.services import AIService
from i18n import tr, register_language_listener

logger = logging.getLogger("rme_workspace.panels.ai_model_config")


class AiModelConfigWidget(QWidget):
    """Standalone widget for AI model/provider selection and API key management."""

    provider_changed = Signal(str)  # emitted when provider mode changes
    api_key_saved = Signal(str, str)  # provider, "" (the key itself is never broadcast)

    # Worker threads never touch widgets: they emit these (queued to the GUI thread).
    _info_ready = Signal(int, object)      # refresh serial, info dict
    _status_text = Signal(str)
    _mode_applied = Signal(str)
    _key_saved = Signal(str, bool, str)    # provider, ok, message
    _model_applied = Signal(str, str, bool, str)  # provider, model, ok, message
    _test_done = Signal()
    _refresh_request = Signal()

    PROVIDERS = ("ollama", "openrouter", "paxsenix", "nvidia")

    def __init__(self, ai_service: AIService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ai = ai_service
        self._refresh_serial = 0
        self._sync_mode = True  # adopt the server-side provider mode on first refresh
        self._build_ui()
        self._connect_signals()
        register_language_listener(self._on_language_changed)
        # Never hit the local Planner server from the GUI thread.
        QTimer.singleShot(0, self._refresh_async)

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(10)

        # Provider selection tab
        tabs = QTabWidget()
        tabs.setTabPosition(QTabWidget.North)
        tabs.setDocumentMode(True)

        # ---- Tab 1: Provider & Model ----
        provider_tab = QWidget()
        provider_layout = QVBoxLayout(provider_tab)
        provider_layout.setContentsMargins(6, 6, 6, 6)
        provider_layout.setSpacing(10)

        # Provider mode selector
        provider_group = QGroupBox(tr("model_mode"))
        provider_form = QFormLayout(provider_group)
        provider_form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        provider_form.setFormAlignment(Qt.AlignHCenter | Qt.AlignTop)
        provider_form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

        self._provider_mode = QComboBox()
        self._provider_mode.addItem(tr("automatic_failover"), "auto")
        self._provider_mode.addItem(tr("ollama"), "ollama")
        self._provider_mode.addItem(tr("openrouter"), "openrouter")
        self._provider_mode.addItem(tr("paxsenix"), "paxsenix")
        self._provider_mode.addItem(tr("nvidia"), "nvidia")
        self._provider_mode.addItem(tr("triple_consensus"), "triple_consensus")
        self._provider_mode.setToolTip(tr("Select one provider or validated consensus from all available providers"))
        provider_form.addRow(tr("model_mode"), self._provider_mode)

        # Current model display (read-only, fetched from AI service)
        self._current_model_label = QLabel("—")
        self._current_model_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._current_model_label.setStyleSheet("color: #888; font-size: 11px;")
        provider_form.addRow(tr("current_model"), self._current_model_label)

        # Model selector: live catalog of the selected provider (editable so a
        # custom model id can be typed), plus an explicit refresh button.
        model_row = QHBoxLayout()
        self._model_combo = QComboBox()
        self._model_combo.setEditable(True)
        self._model_combo.setInsertPolicy(QComboBox.NoInsert)
        self._model_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self._model_combo.setMinimumContentsLength(24)
        self._model_combo.setEnabled(False)
        self._model_combo.setToolTip(tr("Pick a model, or type a model id and press Enter", "Pick a model, or type a model id and press Enter"))
        self._model_refresh_btn = QPushButton(tr("Reload models", "Reload models"))
        model_row.addWidget(self._model_combo, 1)
        model_row.addWidget(self._model_refresh_btn)
        provider_form.addRow(tr("Model", "Model"), model_row)

        provider_layout.addWidget(provider_group)

        # Model capabilities / info
        caps_group = QGroupBox(tr("model_capabilities"))
        caps_layout = QVBoxLayout(caps_group)
        self._capabilities_text = QLabel()
        self._capabilities_text.setWordWrap(True)
        self._capabilities_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self._capabilities_text.setStyleSheet("font-size: 11px; color: #aaa;")
        self._capabilities_text.setAlignment(Qt.AlignTop)
        caps_layout.addWidget(self._capabilities_text)
        provider_layout.addWidget(caps_group)

        provider_layout.addStretch()
        tabs.addTab(provider_tab, tr("provider"))

        # ---- Tab 2: API Keys ----
        api_tab = QWidget()
        api_layout = QVBoxLayout(api_tab)
        api_layout.setContentsMargins(6, 6, 6, 6)
        api_layout.setSpacing(10)

        # API key input for selected provider
        api_group = QGroupBox(tr("api_key_management"))
        api_form = QFormLayout(api_group)
        api_form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        api_form.setFormAlignment(Qt.AlignHCenter | Qt.AlignTop)
        api_form.setFieldGrowthPolicy(QFormLayout.ExpandingFieldsGrow)

        self._api_key = QLineEdit()
        self._api_key.setEchoMode(QLineEdit.Password)
        self._api_key.setPlaceholderText(tr("api_key_placeholder"))
        self._api_key.setClearButtonEnabled(True)
        api_form.addRow(tr("api_key"), self._api_key)

        self._api_save = QPushButton(tr("save"))
        self._api_save.setDefault(True)
        api_form.addRow("", self._api_save)

        # Status for each provider
        self._provider_status = {}
        for provider_id in ("ollama", "openrouter", "paxsenix", "nvidia"):
            status_label = QLabel("⚪ " + tr(f"provider_{provider_id}") + ": " + tr("not_configured"))
            status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            status_label.setStyleSheet("font-size: 11px;")
            self._provider_status[provider_id] = status_label
            api_form.addRow("", status_label)

        api_layout.addWidget(api_group)

        # Quick actions
        actions_group = QGroupBox(tr("quick_actions"))
        actions_layout = QHBoxLayout(actions_group)
        self._test_connection_btn = QPushButton(tr("test_connection"))
        self._test_connection_btn.setToolTip(tr("test_connection_tooltip"))
        self._clear_keys_btn = QPushButton(tr("clear_all_keys"))
        self._clear_keys_btn.setToolTip(tr("clear_all_keys_tooltip"))
        actions_layout.addWidget(self._test_connection_btn)
        actions_layout.addWidget(self._clear_keys_btn)
        api_layout.addWidget(actions_group)

        api_layout.addStretch()
        tabs.addTab(api_tab, tr("api_keys"))

        # ---- Tab 3: Advanced / Biome Roles ----
        advanced_tab = QWidget()
        advanced_layout = QVBoxLayout(advanced_tab)
        advanced_layout.setContentsMargins(6, 6, 6, 6)
        advanced_layout.setSpacing(10)

        # Biome/environment selector for role-based planning
        bio_group = QGroupBox(tr("biome_role_control"))
        bio_layout = QVBoxLayout(bio_group)
        env_row = QHBoxLayout()
        env_row.addWidget(QLabel(tr("environment")))
        self._bio_env = QComboBox()
        self._bio_env.addItems(["town", "village", "wilderness", "coast", "desert", "snow", "dungeon"])
        env_row.addWidget(self._bio_env, 1)
        bio_layout.addLayout(env_row)

        bio_btn_row = QHBoxLayout()
        self._bio_recipes_btn = QPushButton(tr("biome_recipes"))
        self._bio_recipes_btn.setToolTip(tr("biome_recipes_tooltip"))
        self._bio_divide_btn = QPushButton(tr("divide_plan_roles"))
        self._bio_divide_btn.setToolTip(tr("divide_plan_roles_tooltip"))
        bio_btn_row.addWidget(self._bio_recipes_btn)
        bio_btn_row.addWidget(self._bio_divide_btn)
        bio_layout.addLayout(bio_btn_row)

        self._bio_output = QTextEdit()
        self._bio_output.setReadOnly(True)
        self._bio_output.setMaximumHeight(110)
        self._bio_output.setPlaceholderText(tr("biome_output_placeholder"))
        bio_layout.addWidget(self._bio_output)
        advanced_layout.addWidget(bio_group)

        advanced_layout.addStretch()
        tabs.addTab(advanced_tab, tr("advanced"))

        main_layout.addWidget(tabs)

        # Status bar at bottom
        self._status_label = QLabel(tr("ai_status_idle"))
        self._status_label.setStyleSheet("font-size: 11px; color: #888; padding: 4px;")
        main_layout.addWidget(self._status_label)

    def _connect_signals(self) -> None:
        self._provider_mode.currentIndexChanged.connect(self._on_provider_changed)
        self._api_save.clicked.connect(self._on_save_api_key)
        self._test_connection_btn.clicked.connect(self._on_test_connection)
        self._clear_keys_btn.clicked.connect(self._on_clear_all_keys)
        self._bio_recipes_btn.clicked.connect(self._on_biome_recipes)
        self._bio_divide_btn.clicked.connect(self._on_divide_plan)
        self._model_refresh_btn.clicked.connect(self._refresh_async)
        self._model_combo.activated.connect(self._on_model_chosen)
        line_edit = self._model_combo.lineEdit()
        if line_edit is not None:
            line_edit.returnPressed.connect(self._on_model_chosen)
        self._info_ready.connect(self._apply_info)
        self._status_text.connect(self._status_label.setText)
        self._mode_applied.connect(self._on_mode_applied)
        self._key_saved.connect(self._on_key_saved)
        self._model_applied.connect(self._on_model_applied)
        self._test_done.connect(lambda: self._test_connection_btn.setEnabled(True))
        self._refresh_request.connect(self._refresh_async)

    # ---- helpers -------------------------------------------------------
    def _run_bg(self, name: str, target) -> None:
        threading.Thread(target=target, daemon=True, name=name).start()

    @staticmethod
    def _failure(exc: BaseException) -> str:
        return f"{type(exc).__name__}: {exc}"

    # ---- provider mode -------------------------------------------------
    def _on_provider_changed(self, _index: int) -> None:
        mode = str(self._provider_mode.currentData())
        self._model_combo.setEnabled(False)

        def work() -> None:
            try:
                result = self._ai.set_provider_mode(mode)
            except Exception as exc:  # noqa: BLE001 - never kill a worker silently
                self._status_text.emit(tr("ai_status_error").format(msg=self._failure(exc)))
                return
            if result.ok:
                self._mode_applied.emit(mode)
            else:
                self._status_text.emit(tr("ai_status_error").format(msg=result.message))

        self._run_bg("AIProviderMode", work)

    def _on_mode_applied(self, mode: str) -> None:
        self._status_label.setText(tr("ai_status_mode_changed").format(mode=mode))
        self.provider_changed.emit(mode)
        self._refresh_async()

    # ---- API key -------------------------------------------------------
    def _on_save_api_key(self) -> None:
        mode = str(self._provider_mode.currentData())
        api_key = self._api_key.text().strip()
        if not api_key:
            self._status_label.setText(tr("ai_status_empty_key"))
            return
        if mode not in self.PROVIDERS:
            # "Auto"/"consensus" have no single owner for a key; guessing one
            # (the old fallback) silently filed keys under the wrong provider.
            self._status_label.setText(tr(
                "Select a specific provider (not Auto) to save its key",
                "Select a specific provider (not Auto) to save its key",
            ))
            return
        self._api_save.setEnabled(False)
        self._status_label.setText(tr("Saving key…", "Saving key…"))

        def work() -> None:
            try:
                result = self._ai.set_provider_api_key(mode, api_key)
                ok, message = bool(result.ok), str(result.message)
            except Exception as exc:  # noqa: BLE001
                ok, message = False, self._failure(exc)
            self._key_saved.emit(mode, ok, message)

        self._run_bg("AIKeySave", work)

    def _on_key_saved(self, provider: str, ok: bool, message: str) -> None:
        self._api_save.setEnabled(True)
        if ok:
            self._api_key.clear()
            self._status_label.setText(tr("ai_status_key_saved").format(provider=provider))
            self.api_key_saved.emit(provider, "")
            self._refresh_async()
        else:
            self._status_label.setText(tr("ai_status_error").format(msg=message))

    def _on_test_connection(self) -> None:
        mode = str(self._provider_mode.currentData())
        self._test_connection_btn.setEnabled(False)

        def work() -> None:
            provider = mode
            try:
                if provider not in self.PROVIDERS:
                    provider = self._ai.get_active_provider() or ""
                if not provider:
                    self._status_text.emit(tr("ai_status_error").format(msg="no active provider"))
                    return
                self._status_text.emit(tr("ai_status_testing").format(provider=provider))
                result = self._ai.test_provider_connection(provider)
                if result.ok:
                    self._status_text.emit(tr("ai_status_connected").format(provider=provider))
                else:
                    self._status_text.emit(tr("ai_status_connection_failed").format(msg=result.message))
            except Exception as exc:  # noqa: BLE001
                self._status_text.emit(tr("ai_status_error").format(msg=self._failure(exc)))
            finally:
                self._test_done.emit()

        self._run_bg("AIConnectionTest", work)

    def _on_clear_all_keys(self) -> None:
        self._api_key.clear()

        def work() -> None:
            failures: list[str] = []
            for provider in self.PROVIDERS:
                try:
                    result = self._ai.set_provider_api_key(provider, "")
                    if not result.ok:
                        failures.append(f"{provider}: {result.message}")
                except Exception as exc:  # noqa: BLE001
                    failures.append(f"{provider}: {self._failure(exc)}")
            if failures:
                self._status_text.emit(tr("ai_status_error").format(msg="; ".join(failures)))
            else:
                self._status_text.emit(tr("ai_status_keys_cleared"))
            self._refresh_request.emit()

        self._run_bg("AIKeysClear", work)

    # ---- model selection -----------------------------------------------
    def _on_model_chosen(self, *_args) -> None:
        model = self._model_combo.currentText().strip()
        mode = str(self._provider_mode.currentData())
        if not model or mode not in self.PROVIDERS:
            return
        self._model_combo.setEnabled(False)

        def work() -> None:
            try:
                result = self._ai.set_provider_model(mode, model)
                ok, message = bool(result.ok), str(result.message)
            except Exception as exc:  # noqa: BLE001
                ok, message = False, self._failure(exc)
            self._model_applied.emit(mode, model, ok, message)

        self._run_bg("AIModelSelect", work)

    def _on_model_applied(self, provider: str, model: str, ok: bool, message: str) -> None:
        if ok:
            self._status_label.setText(tr("Model for {provider}: {model}", "Model for {provider}: {model}").format(provider=provider, model=model))
        else:
            self._status_label.setText(tr("ai_status_error").format(msg=message))
        self._refresh_async()

    def _on_biome_recipes(self) -> None:
        env = self._bio_env.currentText()
        result = self._ai.biome_recipes_for(env)
        lines = [tr("biome_recipes_for").format(env=env)]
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
        from map_generation_pipeline import HierarchicalMapPlan, DesignArea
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
        lines = [tr("plan_division").format(env=env)]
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

    def _refresh_provider_status(self) -> None:
        """Compatibility wrapper: all status/capability reads are asynchronous now."""
        self._refresh_async()

    def _update_capabilities_display(self) -> None:
        """Compatibility wrapper (see _refresh_provider_status)."""
        self._refresh_async()

    def _refresh_async(self, *_args) -> None:
        """Read key status, mode, capabilities and the live model catalog off the GUI thread."""
        mode = str(self._provider_mode.currentData())
        self._refresh_serial += 1
        serial = self._refresh_serial
        self._model_refresh_btn.setEnabled(False)

        def work() -> None:
            info: dict = {"mode": mode, "has_key": {}, "errors": []}
            try:
                for provider_id in self.PROVIDERS:
                    info["has_key"][provider_id] = bool(self._ai.has_provider_api_key(provider_id))
                info["server_mode"] = self._ai.provider_mode()
                info["active"] = self._ai.get_active_provider()
                provider = mode if mode in self.PROVIDERS else (info["active"] if mode == "auto" else None)
                info["provider"] = provider
                if provider:
                    info["caps"] = self._ai.get_provider_capabilities(provider)
                    info["models"] = self._ai.list_provider_models(provider)
            except Exception as exc:  # noqa: BLE001
                info["errors"].append(self._failure(exc))
            self._info_ready.emit(serial, info)

        self._run_bg("AIModelConfigRefresh", work)

    def _apply_info(self, serial: int, info: dict) -> None:
        if serial != self._refresh_serial:
            return  # a newer refresh is in flight
        self._model_refresh_btn.setEnabled(True)
        if self._sync_mode and info.get("server_mode"):
            index = self._provider_mode.findData(info["server_mode"])
            if index >= 0 and index != self._provider_mode.currentIndex():
                self._provider_mode.blockSignals(True)
                self._provider_mode.setCurrentIndex(index)
                self._provider_mode.blockSignals(False)
            self._sync_mode = False
        server_mode = info.get("server_mode") or info.get("mode")
        active = info.get("active")
        for provider_id, label in self._provider_status.items():
            has_key = bool(info.get("has_key", {}).get(provider_id))
            is_active = server_mode == provider_id or (server_mode == "auto" and active == provider_id)
            prefix = "🟢 " if is_active else ("🟡 " if has_key else "⚪ ")
            label.setText(f"{prefix}{tr(f'provider_{provider_id}')}: {tr('configured' if has_key else 'not_configured')}")

        provider = info.get("provider")
        caps = info.get("caps")
        models_info = info.get("models") or {}
        models = [str(m) for m in (models_info.get("models") or [])]
        selected = str(models_info.get("selected") or "")
        lines: list[str] = []
        if isinstance(caps, dict):
            if caps.get("supports_streaming"):
                lines.append("✓ " + tr("cap_streaming"))
            if caps.get("supports_tools"):
                lines.append("✓ " + tr("cap_tools"))
            if caps.get("supports_vision"):
                lines.append("✓ " + tr("cap_vision"))
            if caps.get("max_tokens"):
                lines.append(f"• {tr('cap_max_tokens')}: {caps['max_tokens']:,}")
            if not models:
                models = [str(m) for m in (caps.get("models") or [])]
        if models:
            source = models_info.get("source")
            suffix = f" ({source})" if source else ""
            lines.append(f"• {tr('cap_models')}: {len(models)}{suffix}")
        if models_info.get("error"):
            lines.append("⚠ " + tr("Model catalog: {error}", "Model catalog: {error}").format(error=models_info["error"]))
        for err in info.get("errors", ()):
            lines.append("⚠ " + err)
        self._capabilities_text.setText("\n".join(lines) if lines else tr("cap_unknown"))
        self._current_model_label.setText(selected or (models[0] if models else "—"))

        typed = self._model_combo.currentText()
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        self._model_combo.addItems(models)
        if selected:
            at = self._model_combo.findText(selected)
            if at >= 0:
                self._model_combo.setCurrentIndex(at)
            else:
                self._model_combo.setEditText(selected)
        elif typed:
            self._model_combo.setEditText(typed)
        self._model_combo.blockSignals(False)
        self._model_combo.setEnabled(bool(provider))
        if not provider:
            self._model_combo.setEditText("")

    def _on_language_changed(self) -> None:
        """Rebuild UI text when language changes."""
        # Update tab texts
        tab_widget = self.findChild(QTabWidget)
        if tab_widget:
            tab_widget.setTabText(0, tr("provider"))
            tab_widget.setTabText(1, tr("api_keys"))
            tab_widget.setTabText(2, tr("advanced"))
        # Update all translatable widgets
        self._provider_mode.setItemText(0, tr("automatic_failover"))
        self._provider_mode.setItemText(1, tr("ollama"))
        self._provider_mode.setItemText(2, tr("openrouter"))
        self._provider_mode.setItemText(3, tr("paxsenix"))
        self._provider_mode.setItemText(4, tr("nvidia"))
        self._provider_mode.setItemText(5, tr("triple_consensus"))
        self._provider_mode.setToolTip(tr("Select one provider or validated consensus from all available providers"))
        self._api_key.setPlaceholderText(tr("api_key_placeholder"))
        self._api_save.setText(tr("save"))
        self._test_connection_btn.setText(tr("test_connection"))
        self._test_connection_btn.setToolTip(tr("test_connection_tooltip"))
        self._clear_keys_btn.setText(tr("clear_all_keys"))
        self._clear_keys_btn.setToolTip(tr("clear_all_keys_tooltip"))
        self._bio_recipes_btn.setText(tr("biome_recipes"))
        self._bio_recipes_btn.setToolTip(tr("biome_recipes_tooltip"))
        self._bio_divide_btn.setText(tr("divide_plan_roles"))
        self._bio_divide_btn.setToolTip(tr("divide_plan_roles_tooltip"))
        self._bio_output.setPlaceholderText(tr("biome_output_placeholder"))
        self._refresh_provider_status()
        self._update_capabilities_display()

    def focus_provider(self) -> None:
        """Focus the provider combo box."""
        self._provider_mode.setFocus()

    def refresh(self) -> None:
        """Refresh all dynamic content (asynchronous)."""
        self._sync_mode = True
        self._refresh_async()


# Need to import QTextEdit for the biome output
from PySide6.QtWidgets import QTextEdit
