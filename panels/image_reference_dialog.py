from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QDialog, QFileDialog, QFormLayout, QSpinBox, QLineEdit, QPushButton, QTextEdit, QVBoxLayout, QLabel

from core.world_generator.image_reference_analyzer import analyze_reference_image, build_reconstruction_prompt


class ImageReferenceDialog(QDialog):
    """Grid-based visual reference importer; it produces semantic prompt evidence."""

    prompt_ready = Signal(str)

    def __init__(self, root: str | Path, parent=None) -> None:
        super().__init__(parent)
        self.root = Path(root)
        self.setWindowTitle("Diseñar mapa desde imagen")
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.path = QLineEdit()
        browse = QPushButton("Elegir imagen…")
        browse.clicked.connect(self._browse)
        form.addRow("Imagen:", self.path)
        form.addRow("", browse)
        self.columns, self.rows, self.floor = (QSpinBox() for _ in range(3))
        for control, value in ((self.columns, 32), (self.rows, 32), (self.floor, 7)):
            control.setValue(value)
        self.columns.setRange(1, 256); self.rows.setRange(1, 256); self.floor.setRange(0, 15)
        form.addRow("Columnas:", self.columns); form.addRow("Filas:", self.rows); form.addRow("Floor:", self.floor)
        layout.addLayout(form)
        self.status = QLabel("La imagen se analizará sin crear IDs inventados.")
        layout.addWidget(self.status)
        self.output = QTextEdit(); self.output.setReadOnly(True); layout.addWidget(self.output)
        analyze = QPushButton("Analizar grid y preparar prompt")
        analyze.clicked.connect(self._analyze); layout.addWidget(analyze)

    def _browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Elegir referencia", "", "Imágenes (*.png *.jpg *.jpeg *.bmp)")
        if path: self.path.setText(path)

    def _analyze(self) -> None:
        try:
            result = analyze_reference_image(self.path.text(), columns=self.columns.value(), rows=self.rows.value(), floor=self.floor.value())
            result["reconstruction_prompt"] = build_reconstruction_prompt(result)
            destination = self.root / "exports" / "IMAGE_REFERENCE_ANALYSIS.json"
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
            self.output.setPlainText(result["reconstruction_prompt"])
            self.prompt_ready.emit(result["reconstruction_prompt"])
            self.status.setText(f"Grid listo: {len(result['cells'])} celdas; análisis guardado en {destination.name}.")
        except Exception as exc:
            self.status.setText(f"Análisis bloqueado: {exc}")

