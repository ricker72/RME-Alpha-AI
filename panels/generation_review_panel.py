from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QDialog, QGroupBox, QLabel, QTableWidget, QTableWidgetItem, QVBoxLayout, QPushButton, QMessageBox

from generation_governance import DEFAULT_LAYERS, BlockReview, QualityScore
from i18n import tr


class GenerationReviewPanel(QDialog):
    """Read-only comparison and block-review HUD for staged map proposals."""

    layer_changed = Signal(str, bool)
    block_selected = Signal(object)
    approve_block_requested = Signal(object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("RME Alpha AI · " + tr("generation_review_title"))
        self.setWindowFlags(Qt.Tool | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)
        self.setMinimumSize(620, 560)
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        title = QLabel(tr("generation_review"))
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #edcc7a;")
        root.addWidget(title)
        note = QLabel(tr("generation_review_note"))
        note.setWordWrap(True)
        note.setStyleSheet("color: #aaa397;")
        root.addWidget(note)
        layers_box = QGroupBox(tr("comparison_layers"))
        layers_layout = QVBoxLayout(layers_box)
        self.layer_checks = {}
        for layer in DEFAULT_LAYERS:
            check = QCheckBox(layer.name.replace("_", " ").title())
            check.setChecked(layer.visible)
            check.toggled.connect(lambda value, name=layer.name: self.layer_changed.emit(name, value))
            self.layer_checks[layer.name] = check
            layers_layout.addWidget(check)
        root.addWidget(layers_box)
        self.quality = QLabel(tr("quality_unloaded"))
        self.quality.setWordWrap(True)
        root.addWidget(self.quality)
        self.blocks = QTableWidget(0, 5)
        self.blocks.setHorizontalHeaderLabels(["Block", "Kind", "Scope", "Coordinates", "State"])
        self.blocks.setEditTriggers(QTableWidget.NoEditTriggers)
        self.blocks.setSelectionBehavior(QTableWidget.SelectRows)
        self.blocks.itemSelectionChanged.connect(self._on_block_selected)
        root.addWidget(self.blocks, 1)
        self.approve_block = QPushButton(tr("approve_block"))
        self.approve_block.setEnabled(False)
        self.approve_block.clicked.connect(self._approve_selected_block)
        root.addWidget(self.approve_block)
        self._block_coords = {}

    def set_quality(self, score: QualityScore):
        self.quality.setText(
            f"Overall {score.overall:.1f} · OTBM {score.otbm_validity:.1f} · Connectivity {score.connectivity:.1f} · "
            f"Terrain {score.terrain_coherence:.1f} · Materials {score.material_compliance:.1f} · "
            f"Style {score.style_compatibility:.1f} · Blockers: {', '.join(score.blockers) or 'none'}"
        )

    def set_blocks(self, blocks: list[BlockReview]):
        self.blocks.setRowCount(len(blocks))
        for row, block in enumerate(blocks):
            for col, value in enumerate((block.block_id, block.kind, block.scope, block.coordinates, block.status)):
                self.blocks.setItem(row, col, QTableWidgetItem(str(value)))
        self.blocks.resizeColumnsToContents()

    def set_runtime_diff(self, diff):
        """Refresh the review table from the certified Core visual diff."""
        from generation_integration import block_coordinates_from_diff, blocks_from_diff

        self._block_coords = block_coordinates_from_diff(diff)
        self.set_blocks(blocks_from_diff(diff))

    def _on_block_selected(self):
        row = self.blocks.currentRow()
        if row < 0:
            self.approve_block.setEnabled(False)
            return
        item = self.blocks.item(row, 0)
        coords = self._block_coords.get(item.text(), ()) if item else ()
        self.approve_block.setEnabled(bool(coords))
        self.block_selected.emit(coords)

    def _approve_selected_block(self):
        row = self.blocks.currentRow()
        item = self.blocks.item(row, 0) if row >= 0 else None
        coords = self._block_coords.get(item.text(), ()) if item else ()
        if not coords:
            return
        self.approve_block_requested.emit(coords)

    def set_runtime_quality(self, services):
        """Display critic evidence; unavailable evidence remains a blocker."""
        from generation_integration import quality_from_certified_runtime

        self.set_quality(quality_from_certified_runtime(services))
