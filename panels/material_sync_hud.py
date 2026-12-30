"""Material Sync HUD — diálogo flotante del sincronizador de materiales.

Abierta desde Extras > Sincronizar materiales (mainwindow). Qt.Tool flotante
con el estilo dorado/oscuro de la app. Flujo:

1. Elegir proveedor IA (Zen, Ministral, Cerebras, LLM7, NVIDIA NIM), pegar su
   API key → Conectar → el combo lista sus modelos.
2. Escanear → plan + construcción en el visor (solo lectura, nada se escribe).
3. Proponer con IA (directo o vía ⧉ Copiar plan / 📋 Pegar propuesta).
4. Confirmar escribe con .bak + recarga; Descartar limpia.

La key solo vive en memoria (nunca en disco, logs ni QSettings).
"""
from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QThread, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from i18n import tr
from workspace_core.material_sync import TARGET_DESCRIPTIONS, TARGETS, DEFAULT_VERSION_TAG
from workspace_core.material_sync.borders_sync import (
    apply_border_proposals,
    brush_border_refs,
    build_border_prompt,
    describe_construction as describe_borders,
    diff_borders,
    ground_brushes_without_borders,
    load_border_docs,
    parse_border_response,
    validate_border_proposals,
)
from workspace_core.material_sync.brushs_sync import (
    apply_brush_placements,
    build_brush_prompt,
    describe_construction as describe_brushs,
    diff_brushs,
    load_brush_docs,
    parse_brush_response,
    validate_brush_placements,
)
from workspace_core.material_sync.compare import (
    provider_object_ids,
    scan_target,
)
from workspace_core.material_sync.items_sync import (
    applicable_renames,
    appearance_flag_names,
    appearance_name,
    apply_renames,
    apply_renames_to_text,
    build_names_prompt,
    build_updated_text,
    describe_construction as describe_items,
    destination_path,
    diff_items,
    load_base_doc,
    parse_canary_items_text,
    parse_names_response,
    validate_name_proposals,
)
from workspace_core.material_sync.providers import (
    PROVIDER_ORDER,
    PROVIDERS,
    ProviderError,
    list_models as list_provider_models,
)
from panels.rme_palette_dock import clear_overlay_name_cache
from workspace_core.material_sync.refresh import refresh_materials
from workspace_core.material_sync.tilesets_sync import (
    apply_placements,
    brush_names_in_brushs,
    build_placement_prompt,
    describe_construction as describe_tilesets,
    diff_tilesets,
    fix_toid1_lines,
    load_tileset_docs,
    parse_placements_response,
    validate_placements,
)
from workspace_core.material_sync.source import (
    MaterialSyncError,
    active_client_source,
    catalog_sprite_count,
    catalog_summary,
    make_provider,
    target_root,
)
from workspace_core.material_sync.writer import upsert_validated, write_validated
from workspace_core.material_sync.zen_client import ZenError

logger = logging.getLogger("rme_workspace.material_sync_hud")

_CENTERED_BUTTON_QSS = (
    "QPushButton { text-align: center; padding: 8px 12px; "
    "min-height: 30px; min-width: 110px; border-radius: 6px; }"
)
_PHASE_OF_TARGET = {"items_xml": 1, "tilesets": 2, "brushs": 3, "borders": 4}


class _Worker(QObject):
    """Ejecuta una tarea pesada fuera del hilo GUI (anti '(No responde)').

    `work` no debe tocar Qt: devuelve datos. `finished` emite
    (True, resultado) o (False, traza) y siempre corre en el hilo GUI.
    """

    finished = Signal(object)

    def __init__(self, work) -> None:
        super().__init__()
        self._work = work

    def run(self) -> None:
        try:
            self.finished.emit((True, self._work()))
        except Exception as exc:  # noqa: BLE001 - se reporta, no se traga
            self.finished.emit((False, exc))


class MaterialSyncHud(QDialog):
    """HUD flotante del sincronizador (Extras > Sincronizar materiales)."""

    def __init__(self, parent: QWidget | None = None, target: str | None = None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle(tr("material_sync_title"))
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(1020, 700)
        self.setStyleSheet(
            "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
            "QLabel#sync_title { color:#edcc7a; font-size:18px; font-weight:700; }"
            "QLabel#notice_error { color:#ff9d6b; }"
            "QLabel#notice_ok { color:#9fe6a0; }"
            "QLabel#notice_dim { color:#aaa397; }"
            "QComboBox { background:#141310; border:1px solid #47402f; border-radius:6px; padding:6px; }"
            "QLineEdit { background:#141310; border:1px solid #47402f; border-radius:6px; padding:6px; }"
            "QTextEdit { background:#141310; border:1px solid #47402f; border-radius:8px; "
            "padding:10px; font-family: Consolas, monospace; font-size:12px; }"
            "QProgressBar { border:1px solid #47402f; border-radius:6px; background:#141310; }"
            "QProgressBar::chunk { background:#d2ad58; border-radius:4px; }"
        )
        self._plan = None
        self._free_models: list = []
        self._ai_placements: list = []
        self._ai_items: list = []  # [(id, name)] propuestos por la IA para items_xml
        self._last_prompt: tuple[str, str] | None = None  # (system, prompt) para copiar
        self._worker_thread: QThread | None = None
        self._worker: _Worker | None = None
        self._worker_callback = None
        self._confirm_armed = False
        self._foreground = False  # tests: ejecuta el worker en línea

        layout = QVBoxLayout(self)
        title = QLabel(tr("material_sync_title"), self)
        title.setObjectName("sync_title")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        # ---- Proveedor IA ----
        zen_form = QFormLayout()
        self._provider_combo = QComboBox(self)
        for provider_id in PROVIDER_ORDER:
            self._provider_combo.addItem(PROVIDERS[provider_id].label, provider_id)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        zen_form.addRow(QLabel(tr("material_sync_provider"), self), self._provider_combo)
        self._key_edit = QLineEdit(self)
        self._key_edit.setEchoMode(QLineEdit.Password)
        zen_row = QHBoxLayout()
        zen_row.addWidget(self._key_edit, 1)
        self._connect_button = QPushButton(tr("material_sync_connect"), self)
        self._connect_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self._connect_button.clicked.connect(self._on_connect)
        zen_row.addWidget(self._connect_button)
        zen_form.addRow(QLabel(tr("material_sync_api_key"), self), zen_row)
        self._model_combo = QComboBox(self)
        self._model_combo.addItem(tr("material_sync_connect_first"), "")
        zen_form.addRow(QLabel(tr("material_sync_model_name"), self), self._model_combo)
        layout.addLayout(zen_form)
        self._on_provider_changed()

        # ---- Objetivo ----
        target_form = QFormLayout()
        self._target_combo = QComboBox(self)
        for name in TARGETS:
            self._target_combo.addItem(f"{name} — {TARGET_DESCRIPTIONS[name]}", name)
        if target in TARGETS:
            self._target_combo.setCurrentIndex(list(TARGETS).index(target))
        target_form.addRow(QLabel(tr("material_sync_target"), self), self._target_combo)
        self._tag_edit = QLineEdit(DEFAULT_VERSION_TAG, self)
        target_form.addRow(QLabel(tr("material_sync_version"), self), self._tag_edit)
        layout.addLayout(target_form)

        # Opt-in: aplicar renombres seguros (bloques de 1 id) en el Confirm.
        # Desmarcado por defecto; los de rango compartido nunca se tocan.
        self._apply_renames_checkbox = QCheckBox(tr("material_sync_apply_renames"), self)
        self._apply_renames_checkbox.setChecked(False)
        layout.addWidget(self._apply_renames_checkbox)

        buttons = QGridLayout()
        buttons.setSpacing(6)
        self._scan_button = QPushButton(tr("material_sync_scan"), self)
        self._scan_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self._scan_button.clicked.connect(self._on_scan)
        self._reload_button = QPushButton(tr("material_sync_reload"), self)
        self._reload_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self._reload_button.clicked.connect(self._on_reload)
        self._propose_button = QPushButton(tr("material_sync_propose"), self)
        self._propose_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        # clicked(bool) inyectaría su flag en answer_text: aislar con lambda.
        self._propose_button.clicked.connect(lambda _checked=False: self._on_propose())
        self._copy_button = QPushButton(tr("material_sync_copy_plan"), self)
        self._copy_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self._copy_button.clicked.connect(self._on_copy_plan)
        self._paste_button = QPushButton(tr("material_sync_paste_proposal"), self)
        self._paste_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self._paste_button.clicked.connect(self._on_paste)
        self._renames_button = QPushButton(tr("material_sync_renames"), self)
        self._renames_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self._renames_button.clicked.connect(lambda _checked=False: self._on_apply_renames())
        self._confirm_button = QPushButton(tr("material_sync_confirm"), self)
        self._confirm_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self._confirm_button.setEnabled(False)
        self._confirm_button.clicked.connect(self._on_confirm)
        self._discard_button = QPushButton(tr("material_sync_discard"), self)
        self._discard_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self._discard_button.clicked.connect(self._on_discard)
        self._action_buttons = [
            self._scan_button, self._propose_button,
            self._copy_button, self._paste_button,
            self._renames_button, self._reload_button,
            self._confirm_button, self._discard_button,
        ]
        for col, button in enumerate(self._action_buttons):
            buttons.addWidget(button, col // 4, col % 4)
            buttons.setColumnStretch(col % 4, 1)
        layout.addLayout(buttons)

        self._progress = QProgressBar(self)
        self._progress.setRange(0, 0)
        self._progress.setVisible(False)
        layout.addWidget(self._progress)

        self._status = QLabel(tr("material_sync_ready"), self)
        self._status.setObjectName("notice_dim")
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        self._diff_view = QTextEdit(self)
        self._diff_view.setReadOnly(True)
        layout.addWidget(self._diff_view, 1)

    def closeEvent(self, event) -> None:
        thread, self._worker_thread = self._worker_thread, None
        self._worker_callback = None
        self._worker = None
        if thread is not None:
            thread.quit()
            thread.wait(3000)
        super().closeEvent(event)

    def _arm_confirm(self, armed: bool) -> None:
        self._confirm_armed = armed
        if self._worker_thread is None:
            self._confirm_button.setEnabled(armed)

    def _set_busy(self, busy: bool) -> None:
        for button in self._action_buttons:
            if button is self._confirm_button:
                button.setEnabled(self._confirm_armed and not busy)
            else:
                button.setEnabled(not busy)
        self._progress.setVisible(busy)

    def _fail_controlled(self, exc: Exception) -> None:
        if isinstance(exc, (MaterialSyncError, ZenError, ProviderError)):
            self._fail(str(exc))
        else:
            self._fail_unexpected(exc)

    def _run_async(self, work, on_success) -> None:
        """Corre `work()` en hilo worker; `on_success(payload)` en GUI.

        Los errores llegan a `_fail_controlled`. Con `_foreground=True`
        (tests) corre en línea por el mismo camino.

        El resultado del worker se entrega vía `worker.finished` conectada
        a `_on_worker_finished` (slot del diálogo, vive en el hilo GUI),
        así que `on_success`, `_set_busy` y `_fail_*` (que tocan Qt) nunca
        corren en el hilo worker. Antes se usaba un closure local como
        receptor: Qt lo ejecutaba en el hilo worker (conexión directa) y
        tocar widgets desde ahí cerraba la app al pulsar Conectar.
        """
        if self._foreground:
            try:
                on_success(work())
            except Exception as exc:  # noqa: BLE001 - mismo camino que el hilo
                self._fail_controlled(exc)
            return
        if self._worker_thread is not None:
            return
        self._set_busy(True)
        thread = QThread(self)
        worker = _Worker(work)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        self._worker_callback = on_success
        self._worker = worker
        # Receptor QObject en hilo GUI -> Qt encola la entrega (Queued).
        worker.finished.connect(self._on_worker_finished)
        self._worker_thread = thread
        thread.start()

    @Slot(object)
    def _on_worker_finished(self, outcome) -> None:
        """Recibe (ok, payload) en el hilo GUI; limpia el hilo y continúa."""
        thread, self._worker_thread = self._worker_thread, None
        worker, self._worker = self._worker, None
        callback, self._worker_callback = self._worker_callback, None
        try:
            ok, payload = outcome
        except (TypeError, ValueError):
            ok, payload = False, outcome
        if thread is not None:
            thread.quit()
            thread.wait(5000)
            if worker is not None:
                worker.deleteLater()
            thread.deleteLater()
        self._set_busy(False)
        if callback is None:
            return
        if ok:
            callback(payload)
        else:
            self._fail_controlled(payload)

    # ---- Proveedor IA ----
    def _selected_provider(self) -> str:
        return str(self._provider_combo.currentData() or "zen")

    def _on_provider_changed(self) -> None:
        spec = PROVIDERS.get(self._selected_provider(), PROVIDERS["zen"])
        self._key_edit.setPlaceholderText(f"API key ({spec.key_env})")
        self._model_combo.clear()
        self._model_combo.addItem(tr("material_sync_connect_first"), "")
        self._free_models = []

    def _on_connect(self) -> None:
        provider_id = self._selected_provider()
        key = self._key_edit.text()
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: (provider_id, list_provider_models(provider_id, key)),
                        self._finish_connect)

    def _finish_connect(self, result: tuple) -> None:
        provider_id, models = result
        self._free_models = models
        self._model_combo.clear()
        if not models:
            self._model_combo.addItem(tr("material_sync_no_free_models"), "")
            self._fail(tr("material_sync_no_free_models"))
            return
        default_model = PROVIDERS[provider_id].default_model
        for model in models:
            self._model_combo.addItem(f"{model.label} ({model.id})", model.id)
        default_index = next(
            (i for i, m in enumerate(models) if m.id == default_model), 0
        )
        self._model_combo.setCurrentIndex(default_index)
        self._ok(tr("material_sync_connected").format(count=len(models)))

    # ---- Escaneo (solo lectura; cómputo en worker) ----
    def _on_scan(self) -> None:
        tag = self._tag_edit.text().strip() or DEFAULT_VERSION_TAG
        target = str(self._target_combo.currentData() or "items_xml")
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_scan(tag, target), self._finish_scan)

    def _do_scan(self, tag: str, target: str) -> dict:
        """Todo el cómputo del escaneo. Sin Qt, sin tr() y sin tocar
        atributos del diálogo (corre en worker; el GUI asigna el plan)."""
        source = active_client_source()
        sheets = catalog_sprite_count(source.root)
        provider = make_provider(source.appearances_dat)
        has_id = lambda item_id: provider.has(int(item_id), 1)  # noqa: E731
        known = provider_object_ids(provider)
        root = target_root(tag)
        plan = scan_target(root, target, has_id, provider_ids=known,
                           version_tag=tag)
        catalog = catalog_summary(source.root)
        detail: dict = {"kind": target}
        if target == "borders":
            gdocs = load_border_docs(root)
            detail["docs"] = gdocs
            detail["diff"] = diff_borders(
                list(gdocs.values()), has_id,
                refs=brush_border_refs(root),
                bare_grounds=ground_brushes_without_borders(root))
        elif target == "brushs":
            bdocs = load_brush_docs(root)
            detail["docs"] = bdocs
            detail["diff"] = diff_brushs(
                list(bdocs.values()), has_id,
                provider_ids=provider_object_ids(provider))
        elif target == "items_xml":
            base_doc = load_base_doc(tag)
            detail["docs"] = base_doc
            detail["diff"] = diff_items(base_doc, provider)
        elif target == "tilesets":
            docs = load_tileset_docs(root)
            detail["docs"] = docs
            detail["diff"] = diff_tilesets(
                list(docs.values()), has_id,
                provider_ids=provider_object_ids(provider),
                known_brushes=brush_names_in_brushs(root))
        return {"source": source, "sheets": sheets, "plan": plan,
                "catalog": catalog, "detail": detail,
                "tag": tag, "target": target}

    def _finish_scan(self, result: dict) -> None:
        source = result["source"]
        sheets = result["sheets"]
        plan = result["plan"]
        self._plan = plan
        target = result["target"]
        detail = result["detail"]
        catalog = catalog_summary(source.root)
        sprite_range = ""
        if catalog["first_sprite"] is not None:
            sprite_range = f" (sprites {catalog['first_sprite']}–{catalog['last_sprite']})"
        lines = [
            plan.summary(),
            f"Cliente: {source.label} · {source.objects} objetos · "
            f"{catalog['sheets'] or sheets or source.sprite_sheets} sheets{sprite_range} · "
            f"{source.appearances_sha256[:12]}…",
            f"Carpeta: {source.root}",
        ]
        dead = plan.dead_refs[:50]
        if dead:
            lines.append("")
            lines.append(tr("material_sync_dead_refs").format(count=len(plan.dead_refs)))
            lines.extend(f"  {path} → item {item_id}" for path, item_id in dead)
        if plan.new_ids:
            preview = ", ".join(map(str, plan.new_ids[:50]))
            lines.append("")
            lines.append(tr("material_sync_new_ids").format(count=len(plan.new_ids)))
            lines.append(f"  {preview}")
        if plan.diagnostics:
            lines.append("")
            lines.extend(f"  ⚠ {note}" for note in plan.diagnostics[:20])
        allow_confirm = False
        if target == "borders":
            try:
                gdocs = detail["docs"]
                gdiff = detail["diff"]
                lines.append("")
                lines.append(tr("material_sync_construction").format(
                    detail=describe_borders(gdocs)))
                lines.append(
                    tr("material_sync_border_diff").format(
                        dead=len(gdiff.dead), partial=len(gdiff.partial),
                        dangling=len(gdiff.dangling_refs),
                        uncovered=len(gdiff.uncovered_grounds),
                    )
                )
                for path, group, item_id in gdiff.dead[:10]:
                    lines.append(f"  ✖ {Path(path).name} / grupo {group} → item {item_id}")
                if gdiff.excluded:
                    lines.append(tr("material_sync_excluded").format(count=len(gdiff.excluded)))
                for path, group, missing in gdiff.partial[:10]:
                    lines.append(f"  ◐ {Path(path).name} / grupo {group} sin {','.join(missing)}")
                for filename, brush, group in gdiff.dangling_refs[:10]:
                    lines.append(f"  ⚠ {filename} / {brush} → grupo inexistente {group}")
                if gdiff.uncovered_grounds:
                    sample = ", ".join(b for _, b in gdiff.uncovered_grounds[:15])
                    lines.append(f"  + suelos sin borde: {sample}")
                    allow_confirm = True
            except MaterialSyncError as exc:
                lines.append(f"  ⚠ borders: {exc}")
        if target == "brushs":
            try:
                bdocs = detail["docs"]
                bdiff = detail["diff"]
                lines.append("")
                lines.append(tr("material_sync_construction").format(
                    detail=describe_brushs(bdocs)))
                lines.append(
                    tr("material_sync_brush_diff").format(
                        dead=len(bdiff.dead), empty=len(bdiff.empty),
                        new=len(bdiff.new_ids), borders=bdiff.border_refs,
                    )
                )
                for path, brush, item_id in bdiff.dead[:10]:
                    lines.append(f"  ✖ {Path(path).name} / {brush} → item {item_id}")
                if bdiff.excluded:
                    lines.append(tr("material_sync_excluded").format(count=len(bdiff.excluded)))
                if bdiff.new_ids:
                    lines.append(tr("material_sync_curation").format(
                        count=len(bdiff.new_ids),
                        sample=", ".join(map(str, bdiff.new_ids[:20]))))
                    allow_confirm = True
            except MaterialSyncError as exc:
                lines.append(f"  ⚠ brushs: {exc}")
        if target == "items_xml":
            try:
                base_doc = detail["docs"]
                detail = detail["diff"]
                lines.append("")
                lines.append(tr("material_sync_construction").format(
                    detail=describe_items(base_doc)))
                lines.append(
                    tr("material_sync_items_diff").format(
                        additions=len(detail.additions), unnamed=len(detail.unnamed),
                        dead=len(detail.dead), renames=len(detail.renames),
                    )
                )
                if detail.excluded:
                    lines.append(tr("material_sync_excluded").format(count=len(detail.excluded)))
                if detail.additions:
                    sample = sorted(detail.additions)[:10]
                    lines.append("  + " + ", ".join(
                        f"{i} ({detail.additions[i]})" for i in sample
                    ))
                    allow_confirm = True
                if detail.unnamed:
                    lines.append(f"  + sin nombre (solo id): {len(detail.unnamed)}")
                    allow_confirm = True
                if detail.renames:
                    applicable, blocked = applicable_renames(base_doc, detail.renames)
                    lines.append(
                        tr("material_sync_renames_detail").format(
                            applicable=len(applicable), blocked=len(blocked),
                        )
                    )
                    if applicable:
                        sample = applicable[:8]
                        lines.append("  ~ " + ", ".join(
                            f"{i} ({old!r}→{new!r})" for i, old, new in sample
                        ))
                        allow_confirm = True
                    if blocked:
                        lines.append(
                            "  ~ bloqueados por rango compartido (requieren división manual): "
                            f"{[i for i, _o, _n in blocked[:8]]}"
                        )
            except MaterialSyncError as exc:
                lines.append(f"  ⚠ items.xml: {exc}")
        if target == "tilesets":
            try:
                docs = detail["docs"]
                tdiff = detail["diff"]
                lines.append("")
                lines.append(tr("material_sync_construction").format(
                    detail=describe_tilesets(docs)))
                lines.append(
                    tr("material_sync_tiles_diff").format(
                        dead=len(tdiff.dead), toid1=len(tdiff.toid1_fixes),
                        new=len(tdiff.new_ids), brushes=len(tdiff.unknown_brushes),
                    )
                )
                for path, item_id in tdiff.dead[:10]:
                    lines.append(f"  ✖ {Path(path).name} → item {item_id}")
                if tdiff.excluded:
                    lines.append(tr("material_sync_excluded").format(count=len(tdiff.excluded)))
                for path, lineno in tdiff.toid1_fixes:
                    lines.append(f"  ⚠ {Path(path).name}:{lineno} toid1 sin efecto")
                if tdiff.new_ids or tdiff.toid1_fixes:
                    # Curación editorial continua (no casilla de cobertura).
                    lines.append(tr("material_sync_curation").format(
                        count=len(tdiff.new_ids),
                        sample=", ".join(map(str, tdiff.new_ids[:20]))))
                    allow_confirm = True
            except MaterialSyncError as exc:
                lines.append(f"  ⚠ tilesets: {exc}")
        lines.append("")
        lines.append(tr("material_sync_plan_ready"))
        self._diff_view.setPlainText("\n".join(lines))
        self._arm_confirm(allow_confirm)
        self._ok(tr("material_sync_plan_ready"))

    def _on_confirm(self) -> None:
        target = str(self._target_combo.currentData() or "")
        if target == "items_xml":
            self._confirm_items_xml()
        elif target == "tilesets":
            self._confirm_tilesets()
        elif target == "brushs":
            self._confirm_brushs()
        elif target == "borders":
            self._confirm_borders()
        else:
            self._fail(tr("material_sync_confirm_unavailable"))

    def _confirm_items_xml(self) -> None:
        """Cobertura total en worker (no bloquea la GUI).

        Los renombres son opt-in (checkbox, leído aquí en GUI) y solo tocan
        bloques de 1 id; el flag viaja al worker, nunca un widget.
        """
        tag = self._tag_edit.text().strip() or DEFAULT_VERSION_TAG
        ai_items = list(self._ai_items)
        apply_renames_flag = self._apply_renames_checkbox.isChecked()
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_confirm_items(tag, ai_items, apply_renames_flag),
                        self._finish_confirm_items)

    def _do_confirm_items(self, tag: str, ai_items: list, apply_renames_flag: bool = False) -> dict:
        """Cobertura total: con nombre del pack o de la IA; sin nombre entra
        solo con id (+ comentario de flags). Nada se inventa ni se borra."""
        source = active_client_source()
        provider = make_provider(source.appearances_dat)
        doc = load_base_doc(tag)
        diff = diff_items(doc, provider)
        renames_applied: list[int] = []
        if apply_renames_flag and diff.renames:
            applicable, _blocked = applicable_renames(doc, diff.renames)
            accepted = {item_id: new_name for item_id, _old, new_name in applicable}
            renamed_text, renames_applied = apply_renames_to_text(doc, accepted)
            if renames_applied:
                # Re-parsear: el doc que alimenta build_updated_text queda
                # con spans/attrs 100% consistentes con el texto renombrado
                # (en vez de reusar attrs ya obsoletos del doc original).
                doc = parse_canary_items_text(renamed_text, doc.path)
                diff = diff_items(doc, provider)
        additions = dict(diff.additions)
        for item_id, name in ai_items:
            if item_id in additions or item_id in doc.entries:
                continue
            additions[item_id] = name
        for item_id in diff.unnamed:
            additions.setdefault(item_id, "")
        if not additions and not renames_applied:
            return {"empty": True}
        by_id = {int(getattr(a, "appearance_id")): a for a in provider.all(1)}
        flag_notes = {
            item_id: appearance_flag_names(by_id[item_id])
            for item_id in additions if item_id in by_id
        }
        flag_notes = {i: f for i, f in flag_notes.items() if f}
        new_text = build_updated_text(doc, additions, flag_notes)
        dest = destination_path(tag)
        result = upsert_validated(dest, dest.parent, new_text, validator="canary")
        return {"count": len(additions), "path": str(result.path),
                "backup": str(result.backup), "size": result.bytes_written,
                "renames_applied": len(renames_applied),
                "refresh": self._do_refresh(dest.parent)}

    def _finish_confirm_items(self, result: dict) -> None:
        if result.get("empty"):
            self._fail(tr("material_sync_no_additions"))
            return
        self._plan = None
        self._ai_items = []
        written_msg = tr("material_sync_written").format(
            path=result["path"], count=result["count"],
            size=result["size"], backup=result["backup"],
        )
        if result.get("renames_applied"):
            written_msg += "\n" + tr("material_sync_renames_applied").format(
                count=result["renames_applied"])
        self._diff_view.setPlainText(
            written_msg + "\n" + self._format_refresh(result["refresh"]))
        self._arm_confirm(False)
        self._ok(written_msg)

    def _confirm_tilesets(self) -> None:
        """Aplica fixes toid1 + colocaciones validadas (nada más)."""
        tag = self._tag_edit.text().strip() or DEFAULT_VERSION_TAG
        placements = list(self._ai_placements)
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_confirm_tilesets(tag, placements),
                        self._finish_confirm_generic)

    def _do_confirm_tilesets(self, tag: str, placements: list) -> dict:
        root = target_root(tag)
        docs = load_tileset_docs(root)
        written: list[str] = []
        for filename, doc in docs.items():
            if any(e.kind == "toid1" for s in doc.sections for e in s.entries):
                new_text = fix_toid1_lines(doc)
                result = write_validated(root / "tilesets" / filename, root, new_text)
                written.append(f"{filename} (toid1, backup {result.backup.name})")
        if placements:
            by_file: dict[str, list] = {}
            for placement in placements:
                by_file.setdefault(placement.file, []).append(placement)
            subset = {name: docs[name] for name in by_file if name in docs}
            for filename, new_text in apply_placements(subset, placements).items():
                result = write_validated(root / "tilesets" / filename, root, new_text)
                written.append(f"{filename} ({len(by_file[filename])} colocaciones)")
        if not written:
            return {"empty": True}
        return {"written": written, "refresh": self._do_refresh(root)}

    def _finish_confirm_generic(self, result: dict) -> None:
        if result.get("empty"):
            self._fail(tr("material_sync_no_additions"))
            return
        self._ai_placements = []
        message = (tr("material_sync_tiles_written").format(items="; ".join(result["written"]))
                   + "\n" + self._format_refresh(result["refresh"]))
        self._diff_view.setPlainText(message)
        self._arm_confirm(False)
        self._ok(tr("material_sync_tiles_written").format(items="; ".join(result["written"])))

    def _confirm_brushs(self) -> None:
        """Aplica colocaciones validadas en brushes (nada más)."""
        tag = self._tag_edit.text().strip() or DEFAULT_VERSION_TAG
        placements = list(self._ai_placements)
        if not placements:
            self._fail(tr("material_sync_no_additions"))
            return
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_confirm_brushs(tag, placements),
                        self._finish_confirm_generic)

    def _do_confirm_brushs(self, tag: str, placements: list) -> dict:
        root = target_root(tag)
        docs = load_brush_docs(root)
        by_file: dict[str, list] = {}
        for placement in placements:
            by_file.setdefault(placement.file, []).append(placement)
        subset = {name: docs[name] for name in by_file if name in docs}
        written: list[str] = []
        for filename, new_text in apply_brush_placements(subset, placements).items():
            result = write_validated(root / "brushs" / filename, root, new_text)
            written.append(f"{filename} ({len(by_file[filename])} altas)")
        if not written:
            return {"empty": True}
        return {"written": written, "refresh": self._do_refresh(root)}

    def _confirm_borders(self) -> None:
        """Añade grupos nuevos validados (nada más)."""
        tag = self._tag_edit.text().strip() or DEFAULT_VERSION_TAG
        placements = list(self._ai_placements)
        if not placements:
            self._fail(tr("material_sync_no_additions"))
            return
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_confirm_borders(tag, placements),
                        self._finish_confirm_generic)

    def _do_confirm_borders(self, tag: str, placements: list) -> dict:
        root = target_root(tag)
        docs = load_border_docs(root)
        written: list[str] = []
        for filename, new_text in apply_border_proposals(docs, placements).items():
            result = write_validated(root / "borders" / filename, root, new_text)
            written.append(f"{filename} ({len(placements)} grupos)")
        if not written:
            return {"empty": True}
        return {"written": written, "refresh": self._do_refresh(root)}

    def _on_copy_plan(self) -> None:
        """Copia plan + prompt al portapapeles para pedir la propuesta fuera
        (p. ej. al asistente dentro de OpenCode, con acceso free legítimo)."""
        from PySide6.QtWidgets import QApplication

        if self._last_prompt is None:
            self._fail(tr("material_sync_copy_empty"))
            return
        system, prompt = self._last_prompt
        QApplication.clipboard().setText(
            f"{system}\n\n{prompt}\n\n---\n{self._diff_view.toPlainText()}")
        self._ok(tr("material_sync_copied"))

    def _on_paste(self) -> None:
        """Propone desde el JSON del portapapeles (misma validación que Zen)."""
        from PySide6.QtWidgets import QApplication

        text = (QApplication.clipboard().text() or "").strip()
        if not text:
            self._fail(tr("material_sync_paste_empty"))
            return
        self._on_propose(answer_text=text)

    def _on_propose(self, answer_text: str | None = None) -> None:
        """La IA reescribe el objetivo a partir del plan del escaneo.

        Con ``answer_text`` (portapapeles) se salta la llamada de red y se
        usa ese texto con la misma validación fail-closed. El cómputo y la
        red corren en worker para no congelar la GUI.
        """
        target = str(self._target_combo.currentData() or "")
        if target not in ("items_xml", "tilesets", "brushs", "borders"):
            self._fail(tr("material_sync_propose_tiles_only"))
            return
        provider_id = self._selected_provider()
        spec = PROVIDERS[provider_id]
        ctx = {
            "tag": self._tag_edit.text().strip() or DEFAULT_VERSION_TAG,
            "provider_id": provider_id,
            "key": self._key_edit.text(),
            "model": str(self._model_combo.currentData() or spec.default_model),
            "answer_text": answer_text,
        }
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_propose(target, ctx), self._finish_propose)

    def _do_propose(self, target: str, ctx: dict) -> dict:
        """Propuesta completa en worker. Sin Qt, sin tr() y sin tocar
        atributos del diálogo (el GUI asigna `_last_prompt`)."""
        from workspace_core.material_sync import providers as _providers

        tag = ctx["tag"]
        answer_text = ctx.get("answer_text")
        source = active_client_source()
        provider = make_provider(source.appearances_dat)
        has_id = lambda item_id: provider.has(int(item_id), 1)  # noqa: E731
        known = provider_object_ids(provider)
        by_id = {int(getattr(a, "appearance_id")): a for a in provider.all(1)}
        last_prompt: tuple[str, str] | None = None

        def resolve(system: str, prompt: str) -> str:
            nonlocal last_prompt
            last_prompt = (system, prompt)
            if isinstance(answer_text, str) and answer_text.strip():
                return answer_text
            return _providers.chat(
                ctx["provider_id"], ctx["model"], system, prompt,
                api_key=ctx["key"])

        if target == "items_xml":
            doc = load_base_doc(tag)
            diff = diff_items(doc, provider)
            if not diff.unnamed:
                return {"kind": target, "empty": True}
            flags_of = {i: dict(getattr(by_id.get(i), "flags", None) or {})
                        for i in diff.unnamed}
            system, prompt = build_names_prompt(diff.unnamed, flags_of, tag)
            proposals = parse_names_response(resolve(system, prompt))
            valid, rejected = validate_name_proposals(proposals, diff, provider.has)
            return {"kind": target, "valid": valid, "rejected": rejected,
                    "prompt": last_prompt}
        if target == "tilesets":
            docs = load_tileset_docs(target_root(tag))
            diff = diff_tilesets(list(docs.values()), has_id, provider_ids=known)
            if not diff.new_ids:
                return {"kind": target, "empty": True}
            named = [(i, appearance_name(by_id[i])) for i in diff.new_ids if i in by_id]
            inventory = [
                (name, section.tag, len(section.entries))
                for name, doc in docs.items()
                for section in doc.sections
            ]
            system, prompt = build_placement_prompt(named, inventory)
            proposals = parse_placements_response(resolve(system, prompt))
            covered = {i for doc in docs.values() for s in doc.sections
                       for e in s.entries for i in e.ids}
            valid, rejected = validate_placements(proposals, target_root(tag), has_id, covered)
            return {"kind": target, "valid": valid, "rejected": rejected,
                    "prompt": last_prompt}
        if target == "brushs":
            docs = load_brush_docs(target_root(tag))
            diff = diff_brushs(list(docs.values()), has_id, provider_ids=known)
            if not diff.new_ids:
                return {"kind": target, "empty": True}
            named = [(i, appearance_name(by_id[i])) for i in diff.new_ids if i in by_id]
            inventory = [
                (name, brush.name, brush.brush_type, len(brush.item_ids + brush.wall_ids))
                for name, doc in docs.items()
                for brush in doc.brushes
            ]
            system, prompt = build_brush_prompt(named, inventory)
            proposals = parse_brush_response(resolve(system, prompt))
            covered = {i for doc in docs.values() for b in doc.brushes
                       for i in b.item_ids + b.wall_ids}
            valid, rejected = validate_brush_placements(proposals, docs, has_id, covered)
            return {"kind": target, "valid": valid, "rejected": rejected,
                    "prompt": last_prompt}
        docs = load_border_docs(target_root(tag))
        bare = ground_brushes_without_borders(target_root(tag))
        if not bare:
            return {"kind": target, "empty": True}
        sample = [(g.id, len(g.items)) for doc in docs.values() for g in doc.groups][:120]
        system, prompt = build_border_prompt(bare, sample, tag=tag)
        proposals = parse_border_response(resolve(system, prompt))
        valid, rejected = validate_border_proposals(proposals, docs, has_id)
        return {"kind": target, "valid": valid, "rejected": rejected,
                "prompt": last_prompt}

    def _finish_propose(self, result: dict) -> None:
        kind = result.get("kind", "")
        if result.get("prompt") is not None:
            self._last_prompt = result["prompt"]
        if result.get("empty"):
            self._fail(tr("material_sync_no_additions"))
            return
        valid = result.get("valid", [])
        rejected = result.get("rejected", [])
        if kind == "items_xml":
            self._ai_items = valid
            rows = [f"  + {i} ({n})" for i, n in valid[:50]]
        elif kind == "tilesets":
            self._ai_placements = valid
            rows = [f"  + {p.file} / {p.section}: {p.ids[:12]}" for p in valid]
        elif kind == "brushs":
            self._ai_placements = valid
            rows = [f"  + {p.file} / {p.brush}: {p.ids[:12]}" for p in valid]
        else:
            self._ai_placements = valid
            rows = [f"  + grupo {p.id} (clon {p.clone_from}): {len(p.edges)} piezas"
                    for p in valid]
        lines = [tr("material_sync_proposed").format(ok=len(valid), bad=len(rejected))]
        lines.extend(rows)
        lines.extend(f"  ✖ {note}" for note in rejected[:20])
        self._diff_view.setPlainText("\n".join(lines))
        self._arm_confirm(bool(valid))
        self._ok(tr("material_sync_proposed").format(ok=len(valid), bad=len(rejected)))

    def _on_reload(self) -> None:
        """Recarga manual del árbol destino con los loaders certificados."""
        tag = self._tag_edit.text().strip() or DEFAULT_VERSION_TAG
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_refresh(target_root(tag)),
                        self._finish_reload)

    def _finish_reload(self, refresh: dict) -> None:
        if not refresh.get("ok"):
            self._fail_controlled(MaterialSyncError(str(refresh.get("error"))))
            return
        message = (
            tr("material_sync_refreshed").format(summary=refresh.get("summary"))
            + "\n" + tr("material_sync_restart_note")
        )
        diags = refresh.get("diagnostics", [])
        if diags:
            message += "\n" + "\n".join(f"  ⚠ {n}" for n in diags[:10])
        self._diff_view.setPlainText(message)
        self._ok(tr("material_sync_refreshed").format(summary=refresh.get("summary")))

    def _do_refresh(self, root) -> dict:
        """Recarga con loaders certificados. Sin Qt ni tr() (worker).

        Un fallo aquí NO deshace lo escrito: se reporta como dato.
        """
        clear_overlay_name_cache()
        try:
            report = refresh_materials(root)
        except MaterialSyncError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True, "summary": report.summary(),
                "diagnostics": list(report.catalog_diagnostics[:10])}

    def _format_refresh(self, refresh: dict) -> str:
        if not refresh.get("ok"):
            return tr("material_sync_refresh_failed").format(error=refresh.get("error"))
        text = tr("material_sync_refreshed").format(summary=refresh.get("summary"))
        text += "\n" + tr("material_sync_restart_note")
        for note in refresh.get("diagnostics", [])[:10]:
            text += f"\n  ⚠ {note}"
        return text

    def _on_apply_renames(self) -> None:
        """Acción explícita y separada: vista previa en worker, pregunta en
        GUI y escritura+recarga en worker. Solo toca name existentes."""
        target = str(self._target_combo.currentData() or "")
        if target != "items_xml":
            self._fail(tr("material_sync_renames_items_only"))
            return
        tag = self._tag_edit.text().strip() or DEFAULT_VERSION_TAG
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_renames_preview(tag), self._finish_renames_preview)

    def _do_renames_preview(self, tag: str) -> dict:
        """Calcula renombres + vista previa. Sin Qt ni tr()."""
        source = active_client_source()
        provider = make_provider(source.appearances_dat)
        doc = load_base_doc(tag)
        diff = diff_items(doc, provider)
        if not diff.renames:
            return {"empty": True}
        return {"renames": diff.renames, "tag": tag}

    def _finish_renames_preview(self, result: dict) -> None:
        if result.get("empty"):
            self._fail(tr("material_sync_no_additions"))
            return
        renames = result["renames"]
        preview = [tr("material_sync_renames_preview").format(count=len(renames))]
        preview.extend(f"  {i}: {old} → {new}" for i, old, new in renames[:50])
        self._diff_view.setPlainText("\n".join(preview))
        answer = QMessageBox.question(
            self, tr("material_sync_title"),
            tr("material_sync_renames_confirm").format(count=len(renames)),
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        tag = result["tag"]
        self._ok(tr("material_sync_working"))
        self._run_async(lambda: self._do_renames_apply(tag, renames),
                        self._finish_renames_apply)

    def _do_renames_apply(self, tag: str, renames: list) -> dict:
        """Aplica renombres + recarga. Sin Qt ni tr()."""
        source = active_client_source()
        provider = make_provider(source.appearances_dat)
        doc = load_base_doc(tag)
        new_text, skipped = apply_renames(doc, renames)
        dest = destination_path(tag)
        result = upsert_validated(dest, dest.parent, new_text, validator="canary")
        refresh = self._do_refresh(dest.parent)
        return {"count": len(renames) - len(skipped), "skipped": skipped,
                "path": str(result.path), "backup": str(result.backup),
                "size": result.bytes_written, "refresh": refresh}

    def _finish_renames_apply(self, result: dict) -> None:
        lines = [tr("material_sync_renames_written").format(
            count=result["count"], path=result["path"])]
        for item_id, reason in result["skipped"][:20]:
            lines.append(f"  ⊘ {item_id}: {reason}")
        lines.append(tr("material_sync_backup_note").format(backup=result["backup"]))
        lines.append(self._format_refresh(result["refresh"]))
        self._diff_view.setPlainText("\n".join(lines))
        self._ok(tr("material_sync_renames_written").format(
            count=result["count"], path=result["path"]))

    def _on_discard(self) -> None:
        self._plan = None
        self._ai_placements = []
        self._ai_items = []
        self._diff_view.clear()
        self._arm_confirm(False)
        self._status.setObjectName("notice_dim")
        self._status.setText(tr("material_sync_ready"))
        self._status.style().unpolish(self._status)
        self._status.style().polish(self._status)

    def _fail(self, message: str) -> None:
        logger.warning("material-sync: %s", message)
        self._status.setObjectName("notice_error")
        self._status.setText(message)
        self._status.style().unpolish(self._status)
        self._status.style().polish(self._status)

    def _fail_unexpected(self, exc: Exception) -> None:
        """Errores no controlados: van al visor para poder pegarlos al asistente."""
        import traceback

        tail = "".join(traceback.format_exception(exc)).strip().splitlines()[-6:]
        self._diff_view.setPlainText("\n".join(tail))
        self._fail(tr("material_sync_unexpected").format(
            error=f"{type(exc).__name__}: {exc}"))

    def _ok(self, message: str) -> None:
        self._status.setObjectName("notice_ok")
        self._status.setText(message)
        self._status.style().unpolish(self._status)
        self._status.style().polish(self._status)

    # ---- Ayuda IA (expuesto para tests) ----
    def ask_ai(self, system: str, prompt: str) -> str:
        """Asistencia editorial vía el proveedor elegido. La key nunca sale de memoria."""
        from workspace_core.material_sync import providers as _providers

        provider_id = self._selected_provider()
        spec = PROVIDERS[provider_id]
        model = str(self._model_combo.currentData() or spec.default_model)
        return _providers.chat(
            provider_id, model, system, prompt,
            api_key=self._key_edit.text(),
        )
