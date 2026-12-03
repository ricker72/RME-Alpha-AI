"""Script Creator HUD — floating AI Lua generator/reviewer.

Ports https://github.com/ricker72/Npc-Maker (MIT) ScriptCreator.jsx:
Create panel (script types, NPC context, prompt, generate/redo/clear,
explanation, Lua result + copy/download) and Review panel (paste or
load .lua, analyze & fix, explanation, fixed script + copy/download).

Provider freedom (requested): Claude, DeepSeek, Codex/OpenAI, Gemini,
Mistral, Paxsenix or any OpenAI-compatible endpoint, with user-owned
endpoint/model/API key. The key lives in memory only (or the
RME_SCRIPT_CREATOR_API_KEY env var) and is never persisted or logged.

Opened from the Creator menu (mainwindow). Qt.Tool floating dialog;
HTTP runs on a worker thread so the UI never blocks.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import QObject, Qt, QSettings, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from workspace_core import script_creator as script_creator_module
from workspace_core.script_creator import (
    SCRIPT_TYPE_LABELS,
    SCRIPT_TYPES,
    ScriptCreatorSettings,
    provider_by_key,
)

logger = logging.getLogger("rme_workspace.script_creator_hud")

_CENTERED_BUTTON_QSS = (
    "QPushButton { text-align: center; padding: 8px 12px; "
    "min-height: 30px; min-width: 110px; border-radius: 6px; }"
)

_SETTINGS_ORG = "Agente RME"
_SETTINGS_APP = "RME Workspace"


class _AiWorker(QObject):
    finished = Signal(str)
    failed = Signal(str)

    def __init__(self, payload: dict, on_done, busy_widgets: tuple) -> None:
        super().__init__()
        self._payload = payload
        self.on_done = on_done
        self.busy_widgets = busy_widgets

    @Slot()
    def run(self) -> None:
        try:
            self.finished.emit(script_creator_module.call_ai(**self._payload))
        except Exception as exc:  # noqa: BLE001 - forwarded to the HUD as text
            self.failed.emit(str(exc))


class ScriptCreatorHud(QDialog):
    """Floating Script Creator (Creator > Script Creator)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Script Creator")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(980, 720)
        self.setStyleSheet(
            "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
            "QLabel#maker_title { color:#edcc7a; font-size:18px; font-weight:700; }"
            "QLabel#key_pill { background:#23211c; border:1px solid #47402f; border-radius:10px; padding:4px 12px; }"
            "QLabel#error_label { color:#ff9d6b; }"
            "QTabWidget::pane { border:1px solid #47402f; border-radius:8px; background:#1a1916; }"
            "QTabBar::tab { background:#23211c; color:#eee9df; padding:8px 16px; border-top-left-radius:6px; border-top-right-radius:6px; }"
            "QTabBar::tab:selected { background:#302a1d; color:#edcc7a; }"
            "QTextEdit { background:#141310; border:1px solid #47402f; border-radius:8px; "
            "padding:10px; font-family: Consolas, monospace; font-size:12px; }"
            "QPushButton { background:#302a1d; border:1px solid #d2ad58; "
            "padding:8px 14px; border-radius:6px; text-align: center; }"
            "QPushButton:hover { background:#3d3524; }"
            "QPushButton:disabled { color:#68645d; border-color:#47402f; }"
        )
        self._settings = self._load_settings()
        self._api_key = ""
        self._system_prompt: str | None = None
        self._npc_context: dict | None = None
        # Retained (thread, worker) pairs, released only after finished:
        # dropping the last Python ref earlier destroys the C++ thread
        # mid-flight (GC crash) or disconnects started -> run.
        self._threads: list[tuple[QThread, _AiWorker]] = []
        self._last_create_args: dict | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 12)
        root.setSpacing(8)
        root.addLayout(self._build_header())
        root.addWidget(self._build_advanced())

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_create_tab(), "✨ Create")
        self.tabs.addTab(self._build_review_tab(), "🛠️ Review")
        root.addWidget(self.tabs, 1)
        self._update_key_pill()

    # ---------------------------------------------------------------- settings
    def _load_settings(self) -> ScriptCreatorSettings:
        store = QSettings(_SETTINGS_ORG, _SETTINGS_APP)
        return ScriptCreatorSettings.from_dict(
            {
                "provider": store.value("scriptcreator/provider", ""),
                "endpoint": store.value("scriptcreator/endpoint", ""),
                "model": store.value("scriptcreator/model", ""),
            }
        )

    def _save_settings(self) -> None:
        store = QSettings(_SETTINGS_ORG, _SETTINGS_APP)
        store.setValue("scriptcreator/provider", self._settings.provider)
        store.setValue("scriptcreator/endpoint", self._settings.endpoint)
        store.setValue("scriptcreator/model", self._settings.model)

    def _system(self) -> str:
        if self._system_prompt is None:
            try:
                self._system_prompt = script_creator_module.load_system_prompt()
            except OSError as exc:
                raise script_creator_module.ScriptCreatorError(
                    f"System prompt unavailable: {exc}"
                ) from exc
        return self._system_prompt

    # ------------------------------------------------------------------ header
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        title = QLabel("🤖  Script Creator", self)
        title.setObjectName("maker_title")
        row.addWidget(title)
        row.addStretch(1)
        row.addWidget(QLabel("Provider:", self))
        self.provider_combo = QComboBox(self)
        for provider in script_creator_module.AI_PROVIDERS:
            self.provider_combo.addItem(provider["label"], provider["key"])
        index = self.provider_combo.findData(self._settings.provider)
        self.provider_combo.setCurrentIndex(max(0, index))
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        row.addWidget(self.provider_combo)
        self.key_pill = QLabel("", self)
        self.key_pill.setObjectName("key_pill")
        row.addWidget(self.key_pill)
        close_button = QPushButton("Close", self)
        close_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        close_button.setMinimumWidth(110)
        close_button.clicked.connect(self.close)
        row.addWidget(close_button)
        return row

    def _update_key_pill(self) -> None:
        import os as _os

        if (self._api_key or "").strip():
            self.key_pill.setText("🔒 Key: custom (memory only)")
        elif _os.environ.get(script_creator_module.ENV_API_KEY, "").strip():
            self.key_pill.setText(f"🔒 Key: from {script_creator_module.ENV_API_KEY}")
        else:
            self.key_pill.setText("🔒 Key: missing — set it below")

    def _on_provider_changed(self) -> None:
        self._settings.provider = str(self.provider_combo.currentData() or "paxsenix")
        self._apply_provider_preset()
        self._save_settings()

    def _apply_provider_preset(self) -> None:
        preset = provider_by_key(self._settings.provider)
        self._settings.endpoint = preset["endpoint"]
        self._settings.model = preset["model"]
        self._endpoint_edit.setText(preset["endpoint"])
        self._model_edit.setText(preset["model"])

    # ---------------------------------------------------------------- advanced
    def _build_advanced(self) -> QWidget:
        box = QWidget(self)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(0, 0, 0, 0)
        self.advanced_toggle = QPushButton("⚙️ Advanced settings ▼", box)
        self.advanced_toggle.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.toggled.connect(self._on_advanced_toggled)
        layout.addWidget(self.advanced_toggle, 0, Qt.AlignLeft)

        self.advanced_body = QWidget(box)
        body = QVBoxLayout(self.advanced_body)
        hint = QLabel(
            "Endpoint, model and your own API key. The key stays in memory only "
            f"(or set {script_creator_module.ENV_API_KEY}); it is never saved to disk.",
            self.advanced_body,
        )
        hint.setWordWrap(True)
        body.addWidget(hint)
        form = QFormLayout()
        form.setSpacing(8)
        self._endpoint_edit = QLineEdit(self._settings.endpoint, self.advanced_body)
        self._endpoint_edit.setPlaceholderText("https://…/v1/chat/completions")
        self._endpoint_edit.editingFinished.connect(self._sync_settings_from_inputs)
        form.addRow("Endpoint:", self._endpoint_edit)
        self._model_edit = QLineEdit(self._settings.model, self.advanced_body)
        self._model_edit.setPlaceholderText("model id, e.g. gpt-4o")
        self._model_edit.editingFinished.connect(self._sync_settings_from_inputs)
        form.addRow("Model:", self._model_edit)
        self._key_edit = QLineEdit(self.advanced_body)
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._key_edit.setPlaceholderText("Paste your API key (memory only)")
        self._key_edit.textChanged.connect(self._on_key_typed)
        form.addRow("API key:", self._key_edit)
        body.addLayout(form)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        restore_button = QPushButton("↺ Restore defaults", self.advanced_body)
        restore_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        restore_button.clicked.connect(self._restore_defaults)
        buttons.addWidget(restore_button)
        forget_button = QPushButton("🧹 Forget key", self.advanced_body)
        forget_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        forget_button.setToolTip("Clear the in-memory API key")
        forget_button.clicked.connect(self._forget_key)
        buttons.addWidget(forget_button)
        buttons.addStretch(1)
        body.addLayout(buttons)
        self.advanced_body.setVisible(False)
        layout.addWidget(self.advanced_body)
        return box

    def _on_advanced_toggled(self, checked: bool) -> None:
        self.advanced_body.setVisible(checked)
        self.advanced_toggle.setText(f"⚙️ Advanced settings {'▲' if checked else '▼'}")

    def _on_key_typed(self, text: str) -> None:
        self._api_key = text
        self._update_key_pill()

    def _forget_key(self) -> None:
        self._api_key = ""
        self._key_edit.clear()
        self._update_key_pill()

    def _restore_defaults(self) -> None:
        preset = provider_by_key(self._settings.provider)
        self._settings.endpoint = preset["endpoint"]
        self._settings.model = preset["model"]
        self._endpoint_edit.setText(preset["endpoint"])
        self._model_edit.setText(preset["model"])
        self._forget_key()
        self._save_settings()

    def _sync_settings_from_inputs(self) -> None:
        self._settings.endpoint = self._endpoint_edit.text().strip()
        self._settings.model = self._model_edit.text().strip()
        self._save_settings()

    # ------------------------------------------------------------------ create
    def _build_create_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        type_row = QHBoxLayout()
        type_row.addWidget(QLabel("Script type:", page))
        self.script_type_combo = QComboBox(page)
        for key in SCRIPT_TYPES:
            self.script_type_combo.addItem(SCRIPT_TYPE_LABELS[key], key)
        self.script_type_combo.currentIndexChanged.connect(self._refresh_context_row)
        type_row.addWidget(self.script_type_combo)
        type_row.addStretch(1)
        layout.addLayout(type_row)

        self.context_row = QHBoxLayout()
        self.context_label = QLabel("No NPC context loaded.", page)
        self.context_label.setWordWrap(True)
        self.context_row.addWidget(self.context_label, 1)
        load_npc_button = QPushButton("📂 NPC JSON", page)
        load_npc_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        load_npc_button.setToolTip("Load an NPC Maker JSON to use its real data as AI context")
        load_npc_button.clicked.connect(self._load_npc_context)
        self.context_row.addWidget(load_npc_button)
        clear_npc_button = QPushButton("Clear", page)
        clear_npc_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        clear_npc_button.setMinimumWidth(80)
        clear_npc_button.clicked.connect(self._clear_npc_context)
        self.context_row.addWidget(clear_npc_button)
        layout.addLayout(self.context_row)

        layout.addWidget(QLabel("Describe the script:", page))
        self.create_description = QTextEdit(page)
        self.create_description.setMaximumHeight(110)
        self.create_description.setPlaceholderText(
            "Describe what the script must do… (optional when an NPC context is loaded)"
        )
        layout.addWidget(self.create_description)

        actions = QHBoxLayout()
        actions.addStretch(1)
        self.create_generate_button = QPushButton("🚀 Generate", page)
        self.create_generate_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.create_generate_button.clicked.connect(self._create_generate)
        actions.addWidget(self.create_generate_button)
        self.create_redo_button = QPushButton("🔄 Redo", page)
        self.create_redo_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.create_redo_button.setEnabled(False)
        self.create_redo_button.clicked.connect(self._create_redo)
        actions.addWidget(self.create_redo_button)
        self.create_clear_button = QPushButton("🗑️ Clear", page)
        self.create_clear_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.create_clear_button.clicked.connect(self._create_clear)
        actions.addWidget(self.create_clear_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.create_error = QLabel("", page)
        self.create_error.setObjectName("error_label")
        self.create_error.setWordWrap(True)
        self.create_error.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.create_error)
        self.create_explanation = QTextEdit(page)
        self.create_explanation.setReadOnly(True)
        self.create_explanation.setMaximumHeight(90)
        self.create_explanation.setVisible(False)
        layout.addWidget(self.create_explanation)

        result_head = QHBoxLayout()
        result_head.addWidget(QLabel("📄 Generated script:", page))
        result_head.addStretch(1)
        self.create_copy_button = QPushButton("📋 Copy", page)
        self.create_copy_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.create_copy_button.setMinimumWidth(90)
        self.create_copy_button.clicked.connect(
            lambda: self._copy_text(self.create_result.toPlainText())
        )
        result_head.addWidget(self.create_copy_button)
        self.create_download_button = QPushButton("📥 Download", page)
        self.create_download_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.create_download_button.setMinimumWidth(110)
        self.create_download_button.clicked.connect(self._create_download)
        result_head.addWidget(self.create_download_button)
        layout.addLayout(result_head)
        self.create_result = QTextEdit(page)
        self.create_result.setReadOnly(True)
        self.create_result.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        layout.addWidget(self.create_result, 1)
        return page

    def _script_type(self) -> str:
        return str(self.script_type_combo.currentData() or "npc")

    def _refresh_context_row(self) -> None:
        visible = self._script_type() == "npc"
        for index in range(self.context_row.count()):
            item = self.context_row.itemAt(index)
            if item is not None and item.widget() is not None:
                item.widget().setVisible(visible)

    def _load_npc_context(self) -> None:
        filename, _selected = QFileDialog.getOpenFileName(
            self, "Load NPC JSON for context", "", "JSON files (*.json)"
        )
        if not filename:
            return
        try:
            from workspace_core.npc_maker import npc_from_json, npc_to_dict, npc_to_json

            with open(filename, encoding="utf-8") as handle:
                npc = npc_from_json(handle.read())
            self._npc_context = npc_to_dict(npc)
            name = self._npc_context.get("name") or "(unnamed)"
            shop = len((self._npc_context.get("shop") or {}).get("items", []))
            keywords = len(self._npc_context.get("keywords", []))
            self.context_label.setText(f"NPC context: {name} · shop {shop} · keywords {keywords}.")
            _ = npc_to_json(npc)
        except (OSError, ValueError) as exc:
            self.create_error.setText(f"⚠️ NPC context failed: {exc}")

    def _clear_npc_context(self) -> None:
        self._npc_context = None
        self.context_label.setText("No NPC context loaded.")

    def _create_generate(self) -> None:
        description = self.create_description.toPlainText().strip()
        if not description:
            self.create_error.setText("⚠️ Describe the script first.")
            return
        args = {"script_type": self._script_type(), "description": description}
        self._last_create_args = args
        self.create_redo_button.setEnabled(True)
        self._run_create(args)

    def _create_redo(self) -> None:
        if self._last_create_args is not None:
            self._run_create(self._last_create_args)
        else:
            self._create_generate()

    def _run_create(self, args: dict) -> None:
        self._sync_settings_from_inputs()
        context = None
        if args["script_type"] == "npc" and self._npc_context is not None:
            context = script_creator_module.build_npc_context_summary(self._npc_context)
        prompt = script_creator_module.build_create_prompt(
            args["script_type"], context, args["description"]
        )
        self._launch(
            prompt=prompt,
            max_tokens=4000,
            on_done=self._on_create_done,
            busy_widgets=(
                self.create_generate_button,
                self.create_redo_button,
                self.create_clear_button,
            ),
        )
        self.create_error.setText("")

    def _on_create_done(self, text: str) -> None:
        self.create_explanation.setPlainText(script_creator_module.split_explanation(text))
        self.create_explanation.setVisible(bool(self.create_explanation.toPlainText()))
        self.create_result.setPlainText(script_creator_module.extract_lua_code(text))

    def _create_clear(self) -> None:
        self.create_description.clear()
        self.create_result.clear()
        self.create_explanation.clear()
        self.create_explanation.setVisible(False)
        self.create_error.setText("")
        self._last_create_args = None
        self.create_redo_button.setEnabled(False)

    def _create_download(self) -> None:
        filename, _selected = QFileDialog.getSaveFileName(
            self, "Download Lua", f"{self._script_type()}_script.lua", "Lua scripts (*.lua)"
        )
        if not filename:
            return
        try:
            with open(filename, "w", encoding="utf-8") as handle:
                handle.write(self.create_result.toPlainText())
        except OSError as exc:
            self.create_error.setText(f"⚠️ Could not write file: {exc}")

    # ------------------------------------------------------------------ review
    def _build_review_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Script to review/fix:", page))
        self.review_input = QTextEdit(page)
        self.review_input.setPlaceholderText("-- Paste a TFS/OTX/Canary/CrystalServer Lua script…")
        layout.addWidget(self.review_input, 1)

        actions = QHBoxLayout()
        actions.addStretch(1)
        load_button = QPushButton("📂 Load file", page)
        load_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        load_button.clicked.connect(self._review_load_file)
        actions.addWidget(load_button)
        self.review_go_button = QPushButton("🔍 Analyze & fix", page)
        self.review_go_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.review_go_button.clicked.connect(self._review_go)
        actions.addWidget(self.review_go_button)
        self.review_redo_button = QPushButton("🔄 Redo", page)
        self.review_redo_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.review_redo_button.setEnabled(False)
        self.review_redo_button.clicked.connect(self._review_redo)
        actions.addWidget(self.review_redo_button)
        self.review_clear_button = QPushButton("🗑️ Clear", page)
        self.review_clear_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.review_clear_button.clicked.connect(self._review_clear)
        actions.addWidget(self.review_clear_button)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.review_error = QLabel("", page)
        self.review_error.setObjectName("error_label")
        self.review_error.setWordWrap(True)
        self.review_error.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.review_error)
        self.review_explanation = QTextEdit(page)
        self.review_explanation.setReadOnly(True)
        self.review_explanation.setMaximumHeight(110)
        self.review_explanation.setVisible(False)
        layout.addWidget(self.review_explanation)

        result_head = QHBoxLayout()
        result_head.addWidget(QLabel("✅ Fixed script:", page))
        result_head.addStretch(1)
        self.review_copy_button = QPushButton("📋 Copy", page)
        self.review_copy_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.review_copy_button.setMinimumWidth(90)
        self.review_copy_button.clicked.connect(
            lambda: self._copy_text(self.review_result.toPlainText())
        )
        result_head.addWidget(self.review_copy_button)
        self.review_download_button = QPushButton("📥 Download", page)
        self.review_download_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.review_download_button.setMinimumWidth(110)
        self.review_download_button.clicked.connect(self._review_download)
        result_head.addWidget(self.review_download_button)
        layout.addLayout(result_head)
        self.review_result = QTextEdit(page)
        self.review_result.setReadOnly(True)
        self.review_result.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        layout.addWidget(self.review_result, 1)
        return page

    def _review_load_file(self) -> None:
        filename, _selected = QFileDialog.getOpenFileName(
            self, "Load Lua file", "", "Lua scripts (*.lua *.txt)"
        )
        if not filename:
            return
        try:
            with open(filename, encoding="utf-8", errors="replace") as handle:
                self.review_input.setPlainText(handle.read())
        except OSError as exc:
            self.review_error.setText(f"⚠️ Could not read file: {exc}")

    def _review_go(self) -> None:
        script = self.review_input.toPlainText().strip()
        if not script:
            self.review_error.setText("⚠️ Paste a script first.")
            return
        self.review_redo_button.setEnabled(True)
        self._sync_settings_from_inputs()
        self._launch(
            prompt=script_creator_module.build_review_prompt(script),
            max_tokens=6000,
            on_done=self._on_review_done,
            busy_widgets=(
                self.review_go_button,
                self.review_redo_button,
                self.review_clear_button,
            ),
        )
        self.review_error.setText("")

    def _review_redo(self) -> None:
        if self.review_input.toPlainText().strip():
            self._review_go()

    def _on_review_done(self, text: str) -> None:
        explanation = script_creator_module.split_explanation(text)
        self.review_explanation.setPlainText(explanation)
        self.review_explanation.setVisible(bool(explanation))
        self.review_result.setPlainText(script_creator_module.extract_lua_code(text))

    def _review_clear(self) -> None:
        self.review_input.clear()
        self.review_result.clear()
        self.review_explanation.clear()
        self.review_explanation.setVisible(False)
        self.review_error.setText("")
        self.review_redo_button.setEnabled(False)

    def _review_download(self) -> None:
        filename, _selected = QFileDialog.getSaveFileName(
            self, "Download fixed Lua", "script_corregido.lua", "Lua scripts (*.lua)"
        )
        if not filename:
            return
        try:
            with open(filename, "w", encoding="utf-8") as handle:
                handle.write(self.review_result.toPlainText())
        except OSError as exc:
            self.review_error.setText(f"⚠️ Could not write file: {exc}")

    # ------------------------------------------------------------------- async
    def _copy_text(self, text: str) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)

    def _launch(self, *, prompt: str, max_tokens: int, on_done, busy_widgets: tuple) -> None:
        for widget in busy_widgets:
            widget.setEnabled(False)
        try:
            system = self._system()
        except script_creator_module.ScriptCreatorError as exc:
            for widget in busy_widgets:
                widget.setEnabled(True)
            self._worker_failed(str(exc))
            return
        payload = {
            "system": system,
            "prompt": prompt,
            "endpoint": self._settings.endpoint,
            "model": self._settings.model,
            "api_key": self._api_key,
            "protocol": provider_by_key(self._settings.provider)["protocol"],
            "max_tokens": max_tokens,
        }
        worker = _AiWorker(payload, on_done, busy_widgets)
        thread = QThread(self)
        worker.moveToThread(thread)
        self._threads.append((thread, worker))
        # Queued into the HUD (main) thread: plain lambdas would execute
        # in the worker thread and crash on widget access.
        worker.finished.connect(self._on_worker_finished)
        worker.failed.connect(self._on_worker_failed_message)
        thread.started.connect(worker.run)
        worker.finished.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(thread.deleteLater)
        thread.finished.connect(lambda: self._release_thread(thread))
        thread.start()

    def _release_thread(self, thread: QThread) -> None:
        self._threads = [(kept, worker) for kept, worker in self._threads if kept is not thread]

    @Slot(str)
    def _on_worker_finished(self, text: str) -> None:
        worker = self.sender()
        on_done = getattr(worker, "on_done", None)
        busy_widgets = getattr(worker, "busy_widgets", ())
        for widget in busy_widgets:
            try:
                widget.setEnabled(True)
            except RuntimeError:
                pass
        self.create_redo_button.setEnabled(self._last_create_args is not None)
        if callable(on_done):
            on_done(text)

    @Slot(str)
    def _on_worker_failed_message(self, message: str) -> None:
        worker = self.sender()
        busy_widgets = getattr(worker, "busy_widgets", ())
        for widget in busy_widgets:
            try:
                widget.setEnabled(True)
            except RuntimeError:
                pass
        self._worker_failed(message)

    def _worker_failed(self, message: str) -> None:
        logger.warning("SCRIPT_CREATOR_CALL_FAILED %s", message[:200])
        if self.tabs.currentIndex() == 0:
            self.create_error.setText(f"⚠️ {message}")
        else:
            self.review_error.setText(f"⚠️ {message}")

    def closeEvent(self, event) -> None:  # noqa: N802 - Qt override
        self._save_settings()
        for thread, _worker in list(self._threads):
            try:
                thread.quit()
                thread.wait(2000)
            except RuntimeError:
                pass
        self._threads.clear()
        super().closeEvent(event)
