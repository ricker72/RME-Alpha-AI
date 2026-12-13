"""
panels/ai_model_config.py
=========================
Dedicated widget for AI model selection and API key management.

Extracted from AiDock to give AI Studio more space for its core functions
(prompt input, proposal generation, diff review, viewport tools).
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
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
    api_key_saved = Signal(str, str)  # provider, api_key

    def __init__(self, ai_service: AIService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ai = ai_service
        self._build_ui()
        self._connect_signals()
        register_language_listener(self._on_language_changed)
        self._refresh_provider_status()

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

    def _on_provider_changed(self, _index: int) -> None:
        mode = str(self._provider_mode.currentData())
        result = self._ai.set_provider_mode(mode)
        if result.ok:
            self._status_label.setText(tr("ai_status_mode_changed").format(mode=mode))
            self.provider_changed.emit(mode)
            self._refresh_provider_status()
            self._update_capabilities_display()
        else:
            self._status_label.setText(tr("ai_status_error").format(msg=result.message))

    def _on_save_api_key(self) -> None:
        provider = str(self._provider_mode.currentData())
        if provider == "auto":
            # For auto mode, save to the currently active provider
            provider = self._ai.get_active_provider() or "openrouter"
        api_key = self._api_key.text().strip()
        if not api_key:
            self._status_label.setText(tr("ai_status_empty_key"))
            return
        result = self._ai.set_provider_api_key(provider, api_key)
        if result.ok:
            self._api_key.clear()
            self._status_label.setText(tr("ai_status_key_saved").format(provider=provider))
            self.api_key_saved.emit(provider, api_key)
            self._refresh_provider_status()
            self._update_capabilities_display()
        else:
            self._status_label.setText(tr("ai_status_error").format(msg=result.message))

    def _on_test_connection(self) -> None:
        provider = str(self._provider_mode.currentData())
        if provider == "auto":
            provider = self._ai.get_active_provider() or "openrouter"
        self._status_label.setText(tr("ai_status_testing").format(provider=provider))
        # Test in background thread
        import threading
        def test():
            try:
                result = self._ai.test_provider_connection(provider)
                if result.ok:
                    self._status_label.setText(tr("ai_status_connected").format(provider=provider))
                else:
                    self._status_label.setText(tr("ai_status_connection_failed").format(msg=result.message))
            except Exception as exc:
                self._status_label.setText(tr("ai_status_error").format(msg=str(exc)))
        threading.Thread(target=test, daemon=True, name="AIConnectionTest").start()

    def _on_clear_all_keys(self) -> None:
        for provider in ("ollama", "openrouter", "paxsenix", "nvidia"):
            self._ai.set_provider_api_key(provider, "")
        self._api_key.clear()
        self._status_label.setText(tr("ai_status_keys_cleared"))
        self._refresh_provider_status()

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
        """Update the status labels for each provider."""
        for provider_id, label in self._provider_status.items():
            has_key = self._ai.has_provider_api_key(provider_id)
            is_active = (self._ai.provider_mode() == provider_id or
                         (self._ai.provider_mode() == "auto" and self._ai.get_active_provider() == provider_id))
            if is_active:
                prefix = "🟢 "
            elif has_key:
                prefix = "🟡 "
            else:
                prefix = "⚪ "
            label.setText(f"{prefix}{tr(f'provider_{provider_id}')}: {tr('configured' if has_key else 'not_configured')}")

    def _update_capabilities_display(self) -> None:
        """Show capabilities for the selected provider."""
        provider = str(self._provider_mode.currentData())
        caps = self._ai.get_provider_capabilities(provider)
        if caps:
            models = caps.get("models") or []
            self._current_model_label.setText(str(models[0]) if models else "—")
            lines = []
            if caps.get("supports_streaming"):
                lines.append("✓ " + tr("cap_streaming"))
            if caps.get("supports_tools"):
                lines.append("✓ " + tr("cap_tools"))
            if caps.get("supports_vision"):
                lines.append("✓ " + tr("cap_vision"))
            if caps.get("max_tokens"):
                lines.append(f"• {tr('cap_max_tokens')}: {caps['max_tokens']:,}")
            if models:
                lines.append(f"• {tr('cap_models')}: {', '.join(models[:5])}" + ("…" if len(models) > 5 else ""))
            self._capabilities_text.setText("\n".join(lines) if lines else tr("cap_unknown"))
        else:
            self._current_model_label.setText("—")
            self._capabilities_text.setText(tr("cap_unknown"))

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
        """Refresh all dynamic content."""
        self._refresh_provider_status()
        self._update_capabilities_display()
        current = self._ai.provider_mode()
        idx = self._provider_mode.findData(current)
        if idx >= 0:
            self._provider_mode.setCurrentIndex(idx)


# Need to import QTextEdit for the biome output
from PySide6.QtWidgets import QTextEdit
