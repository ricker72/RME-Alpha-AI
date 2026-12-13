from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from generation_governance import BlockReview, QualityScore
from panels.generation_review_panel import GenerationReviewPanel


def test_review_panel_shows_layers_quality_and_blocks():
    app = QApplication.instance() or QApplication([])
    panel = GenerationReviewPanel()
    panel.set_quality(QualityScore(95, 90, 85, 100, 80, 90, 88, 0))
    panel.set_blocks([BlockReview("district-1", "district", "harbor", "100,100,7")])
    assert len(panel.layer_checks) >= 10
    assert "Overall 91.0" in panel.quality.text()
    assert panel.blocks.rowCount() == 1
    assert panel.blocks.item(0, 4).text() == "pending"
    panel.deleteLater()
    app.processEvents()
