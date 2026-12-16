from __future__ import annotations

import json
import threading
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QSpinBox, QTextEdit, QVBoxLayout,
)

from core.world_generator.image_blueprint import (
    ROLE_PREVIEW_RGB, VALID_ROLES, parse_remap, render_preview, render_textured, segment_image,
)
from core.world_generator.image_reference_analyzer import analyze_reference_image, build_reconstruction_prompt


def _pixmap(image, limit: int = 340) -> QPixmap:
    rgb = image.convert("RGB")
    qimage = QImage(rgb.tobytes("raw", "RGB"), rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()
    pixmap = QPixmap.fromImage(qimage)
    return pixmap.scaled(limit, limit, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)


class ImageReferenceDialog(QDialog):
    """Image -> terrain segmentation preview -> AI Studio prompt (columns/rows are MAP TILES)."""

    prompt_ready = Signal(str)
    _analysis_done = Signal(object, str)   # (result dict | None, error text)

    def __init__(self, root: str | Path, parent=None) -> None:
        super().__init__(parent)
        self.root = Path(root)
        self._image_size = (0, 0)
        self._busy = False
        self.setWindowTitle("Diseñar mapa desde imagen")
        self.setMinimumWidth(760)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.path = QLineEdit()
        browse = QPushButton("Elegir imagen…")
        browse.clicked.connect(self._browse)
        row = QHBoxLayout(); row.addWidget(self.path, 1); row.addWidget(browse)
        form.addRow("Imagen:", row)
        self.columns, self.rows, self.floor, self.origin_x, self.origin_y = (QSpinBox() for _ in range(5))
        self.columns.setRange(1, 512); self.columns.setValue(160); self.columns.setSuffix(" tiles")
        self.rows.setRange(1, 512); self.rows.setValue(120); self.rows.setSuffix(" tiles")
        self.floor.setRange(0, 15); self.floor.setValue(7)
        for spin in (self.origin_x, self.origin_y):
            spin.setRange(0, 65000); spin.setSpecialValueText("auto")
        self.keep_ratio = QCheckBox("Mantener proporción de la imagen"); self.keep_ratio.setChecked(True)
        self.scale_mode = QComboBox()
        self.scale_mode.addItem("Captura del cliente (32 px = 1 tile)", 32)
        self.scale_mode.addItem("Minimapa / imagen plana (1 px = 1 tile)", 1)
        self.scale_mode.addItem("Ancho personalizado (tiles)", 0)
        self.scale_mode.currentIndexChanged.connect(self._scale_changed)
        self.remap = QLineEdit()
        self.remap.setPlaceholderText("opcional, ej.: dirt=structure, sand=grass")
        self.remap.setToolTip("Reasigna zonas mal detectadas. Roles: " + ", ".join(VALID_ROLES))
        self.columns.valueChanged.connect(self._sync_rows)
        form.addRow("Escala:", self.scale_mode)
        form.addRow("Ancho del mapa:", self.columns)
        form.addRow("Alto del mapa:", self.rows)
        form.addRow("", self.keep_ratio)
        form.addRow("Floor:", self.floor)
        form.addRow("Origen X (esquina):", self.origin_x)
        form.addRow("Origen Y (esquina):", self.origin_y)
        form.addRow("Reasignar zonas:", self.remap)
        layout.addLayout(form)

        previews = QHBoxLayout()
        self.original_label = QLabel("Imagen"); self.segmented_label = QLabel("Mapa trazado (aproximado)")
        for label in (self.original_label, self.segmented_label):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter); label.setMinimumSize(340, 240)
            label.setStyleSheet("border: 1px solid #555;")
            previews.addWidget(label, 1)
        layout.addLayout(previews)
        legend = "  ".join(f"<span style='color:rgb{ROLE_PREVIEW_RGB[k]}'>■</span> {k}" for k in
                           ("water", "grass", "swamp", "sand", "dirt", "mountain", "lava", "road", "structure"))
        self.legend = QLabel(legend); self.legend.setTextFormat(Qt.TextFormat.RichText)
        layout.addWidget(self.legend)
        self.flat_view = QCheckBox("Ver zonas en colores planos"); self.flat_view.toggled.connect(self._refresh_preview)
        layout.addWidget(self.flat_view)
        self._previews: dict[str, QPixmap] = {}
        self.status = QLabel("Elige una imagen y pulsa Analizar para ver qué zonas se van a construir.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.output = QTextEdit(); self.output.setReadOnly(True); self.output.setMaximumHeight(110)
        layout.addWidget(self.output)
        buttons = QHBoxLayout()
        self.analyze_btn = QPushButton("Analizar y previsualizar")
        self.use_btn = QPushButton("Usar en AI Studio"); self.use_btn.setEnabled(False)
        self.analyze_btn.clicked.connect(self._analyze)
        self.use_btn.clicked.connect(self._use)
        buttons.addWidget(self.analyze_btn); buttons.addWidget(self.use_btn)
        layout.addLayout(buttons)
        self._analysis_done.connect(self._show_result)
        self._prompt = ""

    # ------------------------------------------------------------------
    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Elegir referencia", "", "Imágenes (*.png *.jpg *.jpeg *.bmp)")
        if not path:
            return
        self.path.setText(path)
        try:
            from PIL import Image

            with Image.open(path) as image:
                self._image_size = image.size
            width, height = self._image_size
            thumb = Image.open(path).convert("RGB"); thumb.thumbnail((256, 256))
            flat = len(thumb.getcolors(maxcolors=70) or ()) > 0          # few colours = minimap/flat art
            self.scale_mode.setCurrentIndex(1 if flat else 0)            # also fills width/height
            self._scale_changed()
            self.original_label.setPixmap(_pixmap(Image.open(path)))
        except Exception as exc:  # noqa: BLE001
            self.status.setText(f"No se pudo abrir la imagen: {exc}")

    def _scale_changed(self, *_args) -> None:
        ppt = int(self.scale_mode.currentData() or 0)
        custom = ppt == 0
        for widget in (self.columns, self.rows, self.keep_ratio):
            widget.setEnabled(custom)
        if not custom and self._image_size[0]:
            self.columns.blockSignals(True); self.rows.blockSignals(True)
            self.columns.setValue(max(1, min(512, round(self._image_size[0] / ppt))))
            self.rows.setValue(max(1, min(512, round(self._image_size[1] / ppt))))
            self.columns.blockSignals(False); self.rows.blockSignals(False)

    def _sync_rows(self) -> None:
        if self.keep_ratio.isChecked() and self._image_size[0]:
            self.rows.setValue(max(24, min(512, round(self.columns.value() * self._image_size[1] / self._image_size[0]))))

    def _analyze(self) -> None:
        if self._busy:
            return
        self._busy = True
        self.analyze_btn.setEnabled(False); self.use_btn.setEnabled(False)
        self.status.setText("Analizando…")
        origin = (self.origin_x.value(), self.origin_y.value()) if self.origin_x.value() and self.origin_y.value() else None
        args = (self.path.text(), self.columns.value(), self.rows.value(), self.floor.value(), origin,
                int(self.scale_mode.currentData() or 0), self.remap.text())

        def work() -> None:
            try:
                path, cols, rows, floor, org, ppt, remap = args
                analysis = analyze_reference_image(path, columns=cols, rows=rows, floor=floor, origin=org,
                                                   px_per_tile=ppt, remap=remap)
                segmentation = segment_image(path, cols, rows, px_per_tile=ppt, remap=parse_remap(remap))
                analysis["reconstruction_prompt"] = build_reconstruction_prompt(analysis)
                scale = max(3, 340 // max(1, segmentation.cols))
                tile = max(6, min(32, 340 // max(1, segmentation.cols)))
                self._analysis_done.emit({"analysis": analysis, "preview": render_preview(segmentation, scale),
                                          "textured": render_textured(segmentation, tile)}, "")
            except Exception as exc:  # noqa: BLE001
                self._analysis_done.emit(None, f"{type(exc).__name__}: {exc}")

        threading.Thread(target=work, daemon=True, name="ImageReferenceAnalysis").start()

    def _show_result(self, result, error: str) -> None:
        self._busy = False
        self.analyze_btn.setEnabled(True)
        if result is None:
            self.status.setText(f"Análisis bloqueado: {error}")
            return
        analysis = result["analysis"]
        self._previews = {"flat": _pixmap(result["preview"]), "textured": _pixmap(result["textured"])}
        self._refresh_preview()
        destination = self.root / "exports" / "IMAGE_REFERENCE_ANALYSIS.json"
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps(analysis, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        self._prompt = analysis["reconstruction_prompt"]
        self.output.setPlainText(self._prompt)
        histogram = analysis["role_histogram"]
        total = max(1, sum(v for k, v in histogram.items() if k != "road"))
        shares = ", ".join(f"{k} {v * 100 // total}%" for k, v in sorted(histogram.items(), key=lambda kv: -kv[1]) if k != "road")
        self.status.setText(f"Mapa de {analysis['grid']['columns']}x{analysis['grid']['rows']} tiles — {shares}. "
                            f"{'; '.join(analysis['notes'])}. Vista aproximada con texturas: el mapa real usa tus brushes y sprites "
                            f"(render_image_map.py lo dibuja con ellos). Revisa que las zonas coincidan con la imagen.")
        self.use_btn.setEnabled(True)

    def _refresh_preview(self, *_args) -> None:
        pixmap = self._previews.get("flat" if self.flat_view.isChecked() else "textured")
        if pixmap is not None:
            self.segmented_label.setPixmap(pixmap)

    def _use(self) -> None:
        if self._prompt:
            self.prompt_ready.emit(self._prompt)
            self.accept()
