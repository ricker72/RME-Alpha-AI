"""Animation Appearance Inspector HUD — escaneo flotante de appearances.

HUD flotante (Qt.Tool, no dock: no ocupa espacio fijo) con campo de IDs y
botones Examinar / Close con texto centrado. Al pulsar Examinar lee el
appearances-*.dat real a través del TileRenderer certificado y escanea
sprite por sprite mostrando:

- Preview: un icono por frame con su sprite_id (QListWidget con iconos 32px).
- Composición: dimensiones, patrón x/y/z, capas, nº de sprites, flags.
- Familia/materials: brushes del materials.xml que referencian el item
  (best-effort vía RmeMaterialLoader; si no hay registro se dice).
- Animaciones: frames, fases (duraciones), loop, sync, muestreo fino de
  frame_at (evita el aliasing de muestrear en múltiplos del ciclo total).
- Fallos de parseo: sprites que dan pixmap nulo (missing vs decode failed).

Al finalizar se abre el diálogo flotante del reporte (content box copiable
con botones Copy / Close).

Arquitectura: UI -> TileRenderer real (workspace_core.rendering) ->
Appearances reales. Sin IDs inventados: todo sale del .dat cargado.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

from PySide6.QtCore import Qt, QSize, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

logger = logging.getLogger("rme_workspace.animation_inspector")

# Tope de sprites probados por appearance (las appearances reales rondan
# 1-112 sprites; el tope solo acota casos patológicos y mantiene el
# escaneo chunked por debajo del frame GUI).
SPRITE_PROBE_CAP = 64
# Iconos por frame en el preview (las animaciones reales no pasan de 16).
FRAME_PREVIEW_CAP = 16
# Muestreo fino: evita muestrear solo en múltiplos del ciclo total, que
# por construcción caen siempre en el mismo frame (falso "congelado").
SAMPLE_TIMESTAMPS = (0, 50, 100, 150, 200, 250, 300, 400, 500, 750, 1000)

_INTERESTING_FLAGS = (
    "name", "top", "top_effect", "bottom", "unpass", "unmove", "unsight",
    "hangable", "hook_south", "hook_east", "stackable", "splash",
    "fluid_container", "elevation", "draw_offset_x", "draw_offset_y",
    "light_brightness", "light_color", "bounding_square", "take",
)

_CENTERED_BUTTON_QSS = (
    "QPushButton { text-align: center; padding: 8px 12px; "
    "min-height: 30px; min-width: 110px; border-radius: 6px; }"
)

_HUD_QSS = (
    "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
    "QLabel#diag_title { color:#edcc7a; font-size:16px; font-weight:700; }"
    "QLabel#status_label { color:#c9c2b2; }"
    "QLabel#error_label { color:#ff9d6b; }"
    "QLineEdit { background:#1a1916; border:1px solid #47402f; border-radius:6px; padding:6px; }"
    "QListWidget { background:#1a1916; border:1px solid #47402f; border-radius:8px; }"
    "QTextEdit { background:#1a1916; border:1px solid #47402f; border-radius:8px; "
    "padding:10px; font-family: Consolas, monospace; font-size:12px; }"
    "QProgressBar { border:1px solid #47402f; border-radius:6px; text-align:center; "
    "background:#1a1916; color:#edcc7a; }"
    "QProgressBar::chunk { background:#6b5a2e; border-radius:4px; }"
    "QPushButton { background:#302a1d; border:1px solid #d2ad58; "
    "padding:8px 22px; border-radius:6px; text-align: center; }"
    "QPushButton:hover { background:#3d3524; }"
    "QPushButton:disabled { background:#23201a; border-color:#5a5344; color:#8a8474; }"
)


@dataclass
class PreviewEntry:
    """Un icono del preview: item + frame + sprite resuelto (o None si falló)."""

    item_id: int
    frame: int
    sprite_id: int
    pixmap: QPixmap | None = None
    ok: bool = False


@dataclass
class AppearanceScan:
    """Resultado del escaneo de una appearance (núcleo compartido CLI/HUD)."""

    item_id: int
    resolved: bool = False
    detail_lines: list[str] = field(default_factory=list)
    previews: list[PreviewEntry] = field(default_factory=list)
    failing_sprites: list[tuple[int, str]] = field(default_factory=list)
    probed_sprites: int = 0


def _brush_hits(item_id: int) -> tuple[list[str] | None, str]:
    """Brushes del materials.xml que referencian item_id (best-effort).

    Devuelve (hits, diagnostics). hits es None cuando el catálogo no se
    pudo cargar; nunca inventa familias: solo lo que el XML declara.
    """
    try:
        from workspace_core.editor.rme_material_loader import RmeMaterialLoader

        catalog = RmeMaterialLoader().load()
    except Exception as exc:  # noqa: BLE001 - el reporte muestra el motivo
        return None, f"catálogo materials no disponible ({type(exc).__name__}: {exc})"
    if getattr(catalog, "diagnostics", ()):
        details = "; ".join(str(line) for line in catalog.diagnostics)
    else:
        details = ""
    hits: list[str] = []
    for definition in getattr(catalog, "brushes", ()):
        ids: set[int] = set()
        for raw in (
            tuple(getattr(definition, "item_ids", ()) or ())
            + tuple(getattr(definition, "ground_ids", ()) or ())
        ):
            try:
                ids.add(int(raw))
            except (TypeError, ValueError):
                continue
        icon_id = getattr(definition, "icon_item_id", None)
        try:
            if icon_id is not None:
                ids.add(int(icon_id))
        except (TypeError, ValueError):
            pass
        if int(item_id) in ids:
            brush_type = getattr(definition, "brush_type", "?")
            family = getattr(definition, "family", "?") or "?"
            name = getattr(definition, "name", "?") or "?"
            hit = f"brush type={brush_type} family={family} name={name}"
            if hit not in hits:
                hits.append(hit)
    if details:
        return hits, f"materials: {details}"
    return hits, ""


def scan_appearances(
    item_ids: list[int],
    sprite_cap: int = SPRITE_PROBE_CAP,
) -> tuple[str, list[AppearanceScan]]:
    """Escanea appearances contra el .dat real. Núcleo compartido CLI/HUD.

    Devuelve (reporte_texto, scans). Nunca lanza: los fallos quedan en el
    reporte y en failing_sprites de cada scan.
    """
    try:
        from workspace_core.rendering.tile_renderer import create_tile_renderer
    except Exception as exc:  # noqa: BLE001 - sin renderer no hay escaneo
        return f"No se pudo importar el TileRenderer.\nMotivo: {exc}", []
    try:
        renderer = create_tile_renderer(None)
    except RuntimeError as exc:
        return (
            "No se pudo crear el TileRenderer.\n"
            f"Motivo: {exc}\n"
            "Configura los assets del cliente (appearances-*.dat) e inténtalo de nuevo."
        ), []
    except Exception as exc:  # noqa: BLE001 - el reporte muestra el fallo
        logger.exception("ANIMATION_INSPECTOR_RENDERER_FAILED")
        return f"No se pudo crear el TileRenderer: {type(exc).__name__}: {exc}", []

    provider = getattr(renderer, "appearance_provider", None)
    dat_path = getattr(provider, "appearances_path", "?") if provider is not None else "?"
    lines = [f"appearances.dat: {dat_path}", f"items pedidos: {len(item_ids)}", ""]
    scans: list[AppearanceScan] = []

    for item_id in item_ids:
        scan = AppearanceScan(item_id=item_id)
        section_start = len(lines)
        lines.append(f"=== appearance {item_id} ===")
        try:
            appearance = renderer.appearance_resolver.resolve(item_id)
        except Exception as exc:  # noqa: BLE001 - fallo de resolve reportado
            appearance = None
            scan.detail_lines.append(f"  resolve() falló: {type(exc).__name__}: {exc}")
        if appearance is None:
            lines.append("  NO RESUELVE como appearance_id categoria=1 (objetos).")
            lines.append("  -> Ese id no existe en el appearances-*.dat cargado.")
            scans.append(scan)
            lines.append("")
            continue
        scan.resolved = True

        # -- composición -------------------------------------------------
        try:
            layer = renderer._item_draw_layer(item_id)  # noqa: SLF001 - misma vía que tile_diagnostic_hud
        except Exception:
            layer = "?"
        lines.append(f"  capa DRAW_ORDER       : {layer}")
        lines.append(
            f"  tamaño (w,h)          : {appearance.width}x{appearance.height}  "
            f"layers={appearance.layers}  pattern=({appearance.pattern_x},"
            f"{appearance.pattern_y},{appearance.pattern_z})"
        )
        lines.append(
            f"  sprites (n={len(appearance.sprite_ids)}): "
            f"{list(appearance.sprite_ids[:12])}"
            f"{' ...' if len(appearance.sprite_ids) > 12 else ''}"
        )
        for key in _INTERESTING_FLAGS:
            if key in appearance.flags:
                lines.append(f"  flag[{key:<16}] = {appearance.flags[key]}")
        other_flags = sorted(set(appearance.flags) - set(_INTERESTING_FLAGS))
        if other_flags:
            lines.append(f"  (+{len(other_flags)} flags más: {', '.join(other_flags[:10])})")

        # -- familia / materials -----------------------------------------
        hits, materials_note = _brush_hits(item_id)
        if hits is None:
            lines.append(f"  familia/materials     : sin registro ({materials_note})")
        elif not hits:
            lines.append("  familia/materials     : sin registro en materials.xml")
            if materials_note:
                lines.append(f"    nota: {materials_note}")
        else:
            lines.append(f"  familia/materials ({len(hits)}):")
            for hit in hits[:8]:
                lines.append(f"    - {hit}")
            if len(hits) > 8:
                lines.append(f"    ... y {len(hits) - 8} más")
            if materials_note:
                lines.append(f"    nota: {materials_note}")

        # -- animaciones ---------------------------------------------------
        phases = tuple(getattr(appearance, "animation_phases", ()) or ())
        total_ms = sum(max(1, int(p[0])) for p in phases) if phases else 0
        lines.append(
            f"  animación: frames={appearance.animation_frames} "
            f"fases={list(phases) if phases else '(sin bloque: fallback 500ms)'} "
            f"ciclo~{total_ms}ms"
        )
        lines.append(
            f"    loop_type={getattr(appearance, 'animation_loop_type', '?')} "
            f"loop_count={getattr(appearance, 'animation_loop_count', '?')} "
            f"sync={getattr(appearance, 'animation_synchronized', '?')} "
            f"random_start={getattr(appearance, 'animation_random_start', '?')} "
            f"start_phase={getattr(appearance, 'animation_start_phase', '?')}"
        )
        if int(getattr(appearance, "animation_frames", 1) or 1) > 1:
            try:
                frames = renderer.animation_resolver.frames_for(appearance, 0)
                lines.append(
                    "    duraciones: "
                    + ", ".join(f"f{f.frame}={f.duration_ms}ms" for f in frames)
                )
                sampled = [
                    renderer.animation_resolver.frame_at(appearance, elapsed_ms=t, seed=0)
                    for t in SAMPLE_TIMESTAMPS
                ]
                lines.append(
                    "    frame_at(seed=0): "
                    + ", ".join(f"{t}ms->{f}" for t, f in zip(SAMPLE_TIMESTAMPS, sampled))
                )
                if len(set(sampled)) == 1:
                    lines.append(
                        "    *** frame fijo en este muestreo (revisa phases; "
                        "si el ciclo es divisor de los timestamps puede ser aliasing) ***"
                    )
            except Exception as exc:  # noqa: BLE001 - fallo reportado, no crash
                lines.append(f"    muestreo de animación falló: {type(exc).__name__}: {exc}")
        else:
            lines.append("    (1 frame: estático, sin animación)")

        # -- sprites: parseo + preview por frame ---------------------------
        sprite_resolver = getattr(renderer, "sprite_resolver", None)
        if sprite_resolver is None:
            lines.append("  sprites: sin sprite_resolver en el renderer.")
        else:
            unique_ids = list(dict.fromkeys(tuple(appearance.sprite_ids or ())))
            probe_ids = unique_ids[: max(0, int(sprite_cap))]
            if len(unique_ids) > len(probe_ids):
                lines.append(
                    f"  sprites: probando {len(probe_ids)}/{len(unique_ids)} "
                    f"(tope --sprite-cap {sprite_cap})"
                )
            ok_count = 0
            for sprite_id in probe_ids:
                scan.probed_sprites += 1
                diag_before = len(tuple(sprite_resolver.diagnostics()))
                try:
                    pixmap = sprite_resolver.resolve_pixmap(sprite_id)
                    ok = pixmap is not None and not pixmap.isNull()
                except Exception as exc:  # noqa: BLE001 - fallo de decode reportado
                    pixmap, ok = None, False
                    scan.failing_sprites.append(
                        (sprite_id, f"{type(exc).__name__}: {exc}")
                    )
                if ok:
                    ok_count += 1
                else:
                    reason = "pixmap nulo"
                    for diag_line in tuple(sprite_resolver.diagnostics())[diag_before:]:
                        if str(sprite_id) in str(diag_line):
                            reason = str(diag_line)
                            break
                    scan.failing_sprites.append((sprite_id, reason))
            lines.append(f"  sprites: {ok_count}/{len(probe_ids)} OK")
            for sprite_id, reason in scan.failing_sprites:
                lines.append(f"    FALLO sprite {sprite_id}: {reason}")
            # Preview: un icono por frame (primer sprite de cada frame).
            try:
                frames_total = max(1, int(appearance.animation_frames or 1))
                for frame in range(min(frames_total, FRAME_PREVIEW_CAP)):
                    ids = sprite_resolver.sprite_ids_for_appearance(appearance, frame, 0, 0, 0, 0)
                    if not ids:
                        scan.previews.append(
                            PreviewEntry(item_id, frame, -1, None, False)
                        )
                        continue
                    sprite_id = int(ids[0])
                    try:
                        pixmap = sprite_resolver.resolve_pixmap(sprite_id)
                        ok = pixmap is not None and not pixmap.isNull()
                    except Exception:  # noqa: BLE001 - ya contado arriba
                        pixmap, ok = None, False
                    scan.previews.append(
                        PreviewEntry(item_id, frame, sprite_id, pixmap, ok)
                    )
            except Exception as exc:  # noqa: BLE001 - preview best-effort
                lines.append(f"  preview por frame no disponible: {type(exc).__name__}: {exc}")

        scan.detail_lines = list(lines[section_start:])
        scans.append(scan)
        lines.append("")

    # -- resumen de fallos --------------------------------------------------
    failing_items = [s for s in scans if not s.resolved or s.failing_sprites]
    lines.append("=== RESUMEN ===")
    lines.append(f"  appearances OK: {len(scans) - len(failing_items)}/{len(scans)}")
    if not failing_items:
        lines.append("  sin fallos de resolve ni de sprites.")
    for scan in failing_items:
        if not scan.resolved:
            lines.append(f"  - {scan.item_id}: NO RESUELVE en el .dat")
        for sprite_id, reason in scan.failing_sprites:
            lines.append(f"  - {scan.item_id} sprite {sprite_id}: {reason}")
    return "\n".join(lines), scans


class AnimationInspectorReportDialog(QDialog):
    """Content box flotante con el reporte. Texto copiable + Copy/Close."""

    def __init__(self, report: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Animation Inspector — Reporte")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(620, 480)
        self.setStyleSheet(_HUD_QSS)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(10)

        title = QLabel("📋  Reporte del escaneo")
        title.setObjectName("diag_title")
        title.setAlignment(Qt.AlignCenter)
        root.addWidget(title)

        self.report_view = QTextEdit(self)
        self.report_view.setReadOnly(True)
        self.report_view.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        self.report_view.setPlainText(report)
        root.addWidget(self.report_view, 1)

        row = QHBoxLayout()
        row.addStretch(1)
        self.copy_button = QPushButton("Copy", self)
        self.copy_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.copy_button.setMinimumWidth(130)
        self.copy_button.clicked.connect(self._copy_report)
        self.copy_button.setToolTip("Copiar el reporte al portapapeles")
        row.addWidget(self.copy_button)
        self.close_button = QPushButton("Close", self)
        self.close_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.close_button.setMinimumWidth(130)
        self.close_button.clicked.connect(self.close)
        self.close_button.setToolTip("Cerrar este reporte")
        row.addWidget(self.close_button)
        row.addStretch(1)
        root.addLayout(row)

        self._copied_note = QLabel("", self)
        self._copied_note.setAlignment(Qt.AlignCenter)
        root.addWidget(self._copied_note)

    def _copy_report(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self.report_view.toPlainText())
            self._copied_note.setText("✓ Reporte copiado al portapapeles")
        else:
            self._copied_note.setText("No hay portapapeles disponible")


class AnimationInspectorHud(QDialog):
    """HUD flotante: IDs, Examinar / Close, preview por sprite y progreso."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Animation Appearance Inspector")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(760, 560)
        self.setStyleSheet(_HUD_QSS)
        self._report_dialog: AnimationInspectorReportDialog | None = None
        self._scan_queue: list[int] = []
        self._scan_timer = QTimer(self)
        self._scan_timer.setInterval(0)
        self._scan_timer.timeout.connect(self._scan_step)
        self._pending_scans: list[AppearanceScan] = []
        self._report_lines: list[str] = []
        self._detail_blocks: dict[int, list[str]] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(10)

        header = QLabel("🎞️  Animation Appearance Inspector")
        header.setObjectName("diag_title")
        header.setAlignment(Qt.AlignCenter)
        root.addWidget(header)

        hint = QLabel(
            "IDs separados por espacio o coma · Examinar lee appearances-*.dat "
            "y escanea cada sprite con su preview"
        )
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignCenter)
        root.addWidget(hint)

        form_row = QHBoxLayout()
        form_row.addWidget(QLabel("Item ID(s):", self))
        self.ids_edit = QLineEdit(self)
        self.ids_edit.setPlaceholderText("e.g. 946 5064 5066")
        self.ids_edit.setClearButtonEnabled(True)
        form_row.addWidget(self.ids_edit, 1)
        root.addLayout(form_row)

        splitter = QSplitter(Qt.Horizontal, self)
        self.preview_list = QListWidget(splitter)
        self.preview_list.setViewMode(QListWidget.IconMode)
        self.preview_list.setIconSize(QSize(32, 32))
        self.preview_list.setResizeMode(QListWidget.Adjust)
        self.preview_list.setMovement(QListWidget.Static)
        self.preview_list.setMinimumWidth(240)
        self.detail_view = QTextEdit(splitter)
        self.detail_view.setReadOnly(True)
        self.detail_view.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        self.detail_view.setPlaceholderText("El detalle por sprite aparecerá aquí…")
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

        self.status_label = QLabel("Listo.", self)
        self.status_label.setObjectName("status_label")
        self.status_label.setAlignment(Qt.AlignCenter)
        root.addWidget(self.status_label)

        self.progress = QProgressBar(self)
        self.progress.setMinimum(0)
        self.progress.setMaximum(100)
        self.progress.setValue(0)
        root.addWidget(self.progress)

        self.error_label = QLabel("", self)
        self.error_label.setObjectName("error_label")
        self.error_label.setWordWrap(True)
        self.error_label.setAlignment(Qt.AlignCenter)
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.examine_button = QPushButton("Examinar", self)
        self.examine_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.examine_button.setDefault(True)
        self.examine_button.setToolTip("Escanear los IDs en appearances-*.dat")
        self.examine_button.clicked.connect(self.examine)
        buttons.addWidget(self.examine_button)
        self.close_button = QPushButton("Close", self)
        self.close_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.close_button.setToolTip("Cerrar esta HUD")
        self.close_button.clicked.connect(self._abort_and_close)
        buttons.addWidget(self.close_button)
        buttons.addStretch(1)
        root.addLayout(buttons)

    # -- entrada -----------------------------------------------------------
    def parsed_ids(self) -> list[int]:
        raw = self.ids_edit.text().replace(",", " ")
        ids: list[int] = []
        for token in raw.split():
            token = token.strip()
            if not token:
                continue
            try:
                ids.append(int(token))
            except ValueError as exc:
                raise ValueError(
                    f"ID inválido: {token!r} (usa números, ej: 946 5064)"
                ) from exc
        # Sin duplicados, manteniendo el orden pedido.
        return list(dict.fromkeys(ids))

    # -- escaneo chunked (no congela la UI) ---------------------------------
    def examine(self) -> None:
        """Examinar: valida y escanea item por item con preview en vivo."""
        self.error_label.setText("")
        try:
            item_ids = self.parsed_ids()
        except ValueError as exc:
            self.error_label.setText(str(exc))
            return
        if not item_ids:
            self.error_label.setText("Escribe al menos un item ID (ej: 946).")
            return
        self.preview_list.clear()
        self.detail_view.clear()
        self._detail_blocks.clear()
        self._pending_scans = []
        self._report_lines = []
        self._scan_queue = list(item_ids)
        self.progress.setMaximum(max(1, len(item_ids)))
        self.progress.setValue(0)
        self.examine_button.setEnabled(False)
        self.status_label.setText(f"Escaneando 0/{len(item_ids)}…")
        self._scan_timer.start()

    def _scan_step(self) -> None:
        if not self._scan_queue:
            self._scan_timer.stop()
            self._finish_scan()
            return
        item_id = self._scan_queue.pop(0)
        done = self.progress.maximum() - len(self._scan_queue)
        total = self.progress.maximum()
        self.status_label.setText(f"Escaneando {item_id} ({done}/{total})…")
        try:
            report, scans = scan_appearances([item_id])
        except Exception as exc:  # noqa: BLE001 - un item roto no tumba el resto
            logger.exception("ANIMATION_INSPECTOR_ITEM_FAILED")
            report, scans = f"=== appearance {item_id} ===\n  escaneo falló: {exc}", []
        if not self._report_lines:
            header, _, _ = report.partition(f"=== appearance {item_id} ===")
            self._report_lines.append(header.rstrip())
        body_start = report.find(f"=== appearance {item_id} ===")
        self._report_lines.append(
            report[body_start:].split("=== RESUMEN ===")[0].rstrip() if body_start >= 0 else report
        )
        for scan in scans:
            self._pending_scans.append(scan)
            self._detail_blocks[item_id] = [
                line for line in report.splitlines()
                if not line.startswith("appearances.dat:") and not line.startswith("items pedidos:")
            ]
            for preview in scan.previews:
                text = f"{preview.item_id} f{preview.frame} · spr {preview.sprite_id}"
                if not preview.ok:
                    text += " ✗"
                list_item = QListWidgetItem(text, self.preview_list)
                if preview.pixmap is not None and not preview.pixmap.isNull():
                    from PySide6.QtGui import QIcon

                    list_item.setIcon(QIcon(preview.pixmap))
                list_item.setToolTip(text)
        self.detail_view.setPlainText(
            "\n".join(
                line
                for block in self._detail_blocks.values()
                for line in block
            )
        )
        self.progress.setValue(done)

    def _finish_scan(self) -> None:
        failing = [s for s in self._pending_scans if not s.resolved or s.failing_sprites]
        ok = len(self._pending_scans) - len(failing)
        summary = [
            "",
            "=== RESUMEN ===",
            f"  appearances OK: {ok}/{len(self._pending_scans)}",
        ]
        if not failing:
            summary.append("  sin fallos de resolve ni de sprites.")
        for scan in failing:
            if not scan.resolved:
                summary.append(f"  - {scan.item_id}: NO RESUELVE en el .dat")
            for sprite_id, reason in scan.failing_sprites:
                summary.append(f"  - {scan.item_id} sprite {sprite_id}: {reason}")
        full_report = "\n".join(self._report_lines + summary)
        self.status_label.setText(
            f"Escaneo completo: {ok}/{len(self._pending_scans)} OK · "
            f"{sum(len(s.failing_sprites) for s in failing)} sprites con fallo."
        )
        self.progress.setValue(self.progress.maximum())
        self.examine_button.setEnabled(True)
        self._show_report(full_report)

    def _show_report(self, report: str) -> None:
        if self._report_dialog is not None:
            try:
                self._report_dialog.close()
            except RuntimeError:
                pass
            self._report_dialog = None
        self._report_dialog = AnimationInspectorReportDialog(report, self)
        self._report_dialog.show()
        self._report_dialog.raise_()
        self._report_dialog.activateWindow()

    def _abort_and_close(self) -> None:
        try:
            self._scan_timer.stop()
        except RuntimeError:
            pass
        self.examine_button.setEnabled(True)
        self.close()
