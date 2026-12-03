"""Tile Diagnostic HUD — examen puntual flotante de item_id + coordenadas.

HUD flotante (Qt.Tool, no dock: no ocupa espacio fijo) con campos ID +
X/Y/Z opcionales, botones Clear / Examinar / Close con texto centrado,
y diálogo flotante de reporte copiable.

Arquitectura: UI -> TileRenderer real (workspace_core.rendering) ->
Appearances reales. Sin IDs inventados: todo sale del .dat cargado.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from workspace_core.interfaces import TileCoord, TileStack
from workspace_core.rendering.render_context import RenderContext
from workspace_core.rendering.tile_renderer import create_tile_renderer

logger = logging.getLogger("rme_workspace.tile_diagnostic")

_INTERESTING_FLAGS = (
    "top", "top_effect", "bottom", "unpass", "unmove", "unsight",
    "hangable", "hook_south", "hook_east", "stackable", "splash",
    "fluid_container", "elevation", "draw_offset_x", "draw_offset_y",
    "light_brightness", "light_color",
)

# Botones con texto perfectamente centrado (requisito de la HUD).
_CENTERED_BUTTON_QSS = (
    "QPushButton { text-align: center; padding: 8px 12px; "
    "min-height: 30px; min-width: 110px; border-radius: 6px; }"
)


def run_tile_diagnosis(item_ids: list[int], coord: TileCoord | None) -> str:
    """Ejecuta el diagnóstico real y devuelve el reporte como texto.

    Misma lógica que diagnose_tile.py: resolve categoria=1, capa de
    DRAW_ORDER, muestreo de animation frame_at y, solo si se da coord,
    draw_commands()/render() sobre un TileStack sintético + diagnostics
    acumulados.
    """
    lines: list[str] = []
    try:
        renderer = create_tile_renderer(None)
    except RuntimeError as exc:
        return (
            "No se pudo crear el TileRenderer.\n"
            f"Motivo: {exc}\n"
            "Configura los assets del cliente (appearances-*.dat) e inténtalo de nuevo."
        )

    for item_id in item_ids:
        lines.append(f"=== item_id {item_id} ===")
        appearance = renderer.appearance_resolver.resolve(item_id)
        if appearance is None:
            lines.append("  NO RESUELVE como appearance_id categoria=1 (objetos).")
            lines.append("  -> Ese id no existe en el appearances-*.dat cargado.")
            lines.append("     Revisa la versión del asset (CLIENT_VERSION 1100) y los")
            lines.append("     catálogos APPEARANCE_ITEM/RENDER del core certificado;")
            lines.append("     este proyecto no usa Tibia.dat clásico, .spr ni items.otb.")
            continue
        layer = renderer._item_draw_layer(item_id)
        lines.append(f"  layer asignada       : {layer}")
        lines.append(f"  animation_frames     : {appearance.animation_frames}")
        lines.append(
            "  pattern (x,y,z)      : "
            f"{appearance.pattern_x},{appearance.pattern_y},{appearance.pattern_z}"
        )
        lines.append(f"  layers               : {appearance.layers}")
        lines.append(f"  sprite_ids (n={len(appearance.sprite_ids)})")
        for key in _INTERESTING_FLAGS:
            if key in appearance.flags:
                lines.append(f"  flag[{key:<16}] = {appearance.flags[key]}")
        if appearance.animation_frames > 1:
            lines.append("  --- muestreo de animation_resolver.frame_at ---")
            for t in (0, 500, 1500):
                frame = renderer.animation_resolver.frame_at(
                    appearance, elapsed_ms=t, seed=0
                )
                lines.append(f"    elapsed_ms={t:>5} -> frame={frame}")
            sampled = {
                renderer.animation_resolver.frame_at(appearance, elapsed_ms=t, seed=0)
                for t in (0, 500, 1500)
            }
            if len(sampled) == 1:
                lines.append("  *** ALERTA: el frame NO cambia entre timestamps. ***")
                lines.append("      Revisa animation_phases/duration_ms para este id")
                lines.append("      (puede que las fases vengan vacías o en 0ms).")

    if coord is None:
        lines.append("\n(sin coord: solo descripción de items, sin tile sintético)")
        return "\n".join(lines)

    lines.append(f"\n=== tile sintético en ({coord.x}, {coord.y}, {coord.z}) con items {item_ids} ===")
    items = [{"id": item_id} for item_id in item_ids]
    stack = TileStack(coord=coord, ground_id=None, flags=0, items=tuple(items))
    context = RenderContext(elapsed_ms=0)
    try:
        commands = renderer.draw_commands(stack, context)
    except Exception as exc:  # noqa: BLE001 - el reporte debe mostrar el fallo
        logger.exception("TILE_DIAGNOSTIC_DRAW_COMMANDS_FAILED")
        return "\n".join(lines) + f"\ndraw_commands() falló: {type(exc).__name__}: {exc}"
    if not commands:
        lines.append("  draw_commands() devolvió 0 comandos -> nada que pintar.")
    for command in commands:
        lines.append(
            f"  layer={command.layer:<12} appearance_id={command.appearance_id:<6} "
            f"sprites={len(command.sprite_ids)} animated={command.animated} frame={command.frame}"
        )
    try:
        result = renderer.render(stack, context)
    except Exception as exc:  # noqa: BLE001 - el reporte debe mostrar el fallo
        logger.exception("TILE_DIAGNOSTIC_RENDER_FAILED")
        return "\n".join(lines) + f"\nrender() falló: {type(exc).__name__}: {exc}"
    lines.append(
        f"\n  render() -> pixmap_none={result.pixmap is None} "
        f"stack_height={result.stack_height}"
    )
    if result.diagnostics:
        lines.append("  diagnostics de este render:")
        for line in result.diagnostics:
            lines.append(f"    - {line}")
    lines.append("\n  diagnostics acumulados del renderer (missing sprite/appearance):")
    accumulated = renderer.diagnostics()
    if not accumulated:
        lines.append("    (sin diagnostics acumulados)")
    for line in accumulated:
        lines.append(f"    - {line}")
    return "\n".join(lines)


class TileDiagnosticReportDialog(QDialog):
    """HUD flotante con el reporte. Texto copiable + botones Copy/Close."""

    def __init__(self, report: str, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Tile Diagnostic — Reporte")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(560, 460)
        self.setStyleSheet(
            "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
            "QLabel#diag_title { color:#edcc7a; font-size:17px; font-weight:700; }"
            "QTextEdit { background:#1a1916; border:1px solid #47402f; border-radius:8px; "
            "padding:10px; font-family: Consolas, monospace; font-size:12px; }"
            "QPushButton { background:#302a1d; border:1px solid #d2ad58; "
            "padding:8px 22px; border-radius:6px; text-align: center; }"
            "QPushButton:hover { background:#3d3524; }"
        )
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(10)

        title = QLabel("🔍  Reporte de diagnóstico")
        title.setObjectName("diag_title")
        title.setAlignment(Qt.AlignCenter)
        root.addWidget(title)

        self.report_view = QTextEdit(self)
        self.report_view.setReadOnly(True)
        # Solo-lectura pero con selección+copia habilitadas.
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


class TileDiagnosticHud(QDialog):
    """HUD flotante: IDs + coordenadas opcionales, Clear / Examinar / Close."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Tile Diagnostic")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(520, 340)
        self.setStyleSheet(
            "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
            "QLabel#diag_title { color:#edcc7a; font-size:16px; font-weight:700; }"
            "QLineEdit { background:#1a1916; border:1px solid #47402f; border-radius:6px; padding:6px; }"
            "QPushButton { background:#302a1d; border:1px solid #d2ad58; "
            "padding:8px 22px; border-radius:6px; text-align: center; }"
            "QPushButton:hover { background:#3d3524; }"
        )
        self._report_dialog: TileDiagnosticReportDialog | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(10)

        header = QLabel("🔍  Tile Diagnostic")
        header.setObjectName("diag_title")
        header.setAlignment(Qt.AlignCenter)
        root.addWidget(header)

        hint = QLabel("IDs separados por espacio o coma  ·  coord opcional para el tile sintético")
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignCenter)
        root.addWidget(hint)

        form_row = QHBoxLayout()
        form_row.addWidget(QLabel("Item ID(s):", self))
        self.ids_edit = QLineEdit(self)
        self.ids_edit.setPlaceholderText("e.g. 8492 8493")
        self.ids_edit.setClearButtonEnabled(True)
        form_row.addWidget(self.ids_edit, 1)
        root.addLayout(form_row)

        coord_row = QHBoxLayout()
        coord_row.addWidget(QLabel("Coord:", self))
        self.x_edit = self._coord_edit("e.g. 132")
        self.y_edit = self._coord_edit("e.g. 87")
        self.z_edit = self._coord_edit("e.g. 7")
        for label_text, edit in (("X:", self.x_edit), ("Y:", self.y_edit), ("Z:", self.z_edit)):
            coord_row.addWidget(QLabel(label_text, self))
            coord_row.addWidget(edit, 1)
        root.addLayout(coord_row)

        self.error_label = QLabel("", self)
        self.error_label.setWordWrap(True)
        self.error_label.setAlignment(Qt.AlignCenter)
        self.error_label.setStyleSheet("QLabel { color:#ff9d6b; }")
        root.addWidget(self.error_label)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        buttons.addStretch(1)
        self.clear_button = QPushButton("Clear", self)
        self.clear_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.clear_button.setToolTip("Borrar los campos ID y coordenadas")
        self.clear_button.clicked.connect(self.clear_fields)
        buttons.addWidget(self.clear_button)
        self.examine_button = QPushButton("Examinar", self)
        self.examine_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.examine_button.setDefault(True)
        self.examine_button.setToolTip("Diagnosticar los IDs (y la coord si se dio)")
        self.examine_button.clicked.connect(self.examine)
        buttons.addWidget(self.examine_button)
        self.close_button = QPushButton("Close", self)
        self.close_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.close_button.setToolTip("Cerrar esta HUD")
        self.close_button.clicked.connect(self.close)
        buttons.addWidget(self.close_button)
        buttons.addStretch(1)
        root.addLayout(buttons)
        root.addStretch(1)

    def _coord_edit(self, placeholder: str) -> QLineEdit:
        edit = QLineEdit(self)
        edit.setPlaceholderText(placeholder)
        edit.setAlignment(Qt.AlignCenter)
        edit.setMaximumWidth(110)
        return edit

    def clear_fields(self) -> None:
        """Clear: borra IDs, coords y error (sin valores fijos)."""
        self.ids_edit.clear()
        self.x_edit.clear()
        self.y_edit.clear()
        self.z_edit.clear()
        self.error_label.setText("")
        self.ids_edit.setFocus()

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
                raise ValueError(f"ID inválido: {token!r} (usa números, ej: 8492 8493)") from exc
        return ids

    def parsed_coord(self) -> TileCoord | None:
        """Coord opcional: las tres vacías -> None; parcial -> error."""
        raw = (self.x_edit.text().strip(), self.y_edit.text().strip(), self.z_edit.text().strip())
        if all(not part for part in raw):
            return None
        if any(not part for part in raw):
            raise ValueError("Coord incompleta: da X, Y y Z o déjalas vacías.")
        try:
            x, y, z = (int(part) for part in raw)
        except ValueError as exc:
            raise ValueError("Coord inválida: X, Y y Z deben ser números.") from exc
        if not (0 <= x <= 65535 and 0 <= y <= 65535 and 0 <= z <= 15):
            raise ValueError("Coord fuera de rango (X/Y 0-65535, Z 0-15).")
        return TileCoord(x, y, z)

    def examine(self) -> None:
        """Examinar: valida, diagnostica y abre la HUD flotante del reporte."""
        self.error_label.setText("")
        try:
            item_ids = self.parsed_ids()
            coord = self.parsed_coord()
        except ValueError as exc:
            self.error_label.setText(str(exc))
            return
        if not item_ids:
            self.error_label.setText("Escribe al menos un item ID (ej: 8492).")
            return
        self.examine_button.setEnabled(False)
        try:
            report = run_tile_diagnosis(item_ids, coord)
        finally:
            self.examine_button.setEnabled(True)
        self._show_report(report)

    def _show_report(self, report: str) -> None:
        if self._report_dialog is not None:
            try:
                self._report_dialog.close()
            except RuntimeError:
                pass
            self._report_dialog = None
        self._report_dialog = TileDiagnosticReportDialog(report, self)
        self._report_dialog.show()
        self._report_dialog.raise_()
        self._report_dialog.activateWindow()
