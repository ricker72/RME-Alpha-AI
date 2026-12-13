from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from panels.cli_control_panel import CliControlPanel


def test_cli_panel_is_floating_and_aligned():
    app = QApplication.instance() or QApplication([])
    panel = CliControlPanel()
    assert panel.windowFlags() & Qt.Tool
    assert panel.operation.count() == 3
    assert panel.minimumWidth() >= 520
    assert panel.minimumHeight() >= 510
    panel.deleteLater()
    app.processEvents()
