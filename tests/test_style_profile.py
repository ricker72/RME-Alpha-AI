from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from style_profile import StyleProfile, StyleProfileStore
from panels.style_profile_panel import StyleProfilePanel


def test_style_profile_roundtrip_and_prompt_constraints(tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    store = StyleProfileStore(settings)
    path = str(tmp_path / "project.rme")
    profile = StyleProfile("Port Mapper", "town", "dense", "organic", "mixed floors", "balanced", "low", "temple square", "keep the north gate open")
    store.save(path, profile)
    loaded = store.load(path)
    assert loaded == profile
    assert "Port Mapper" in loaded.prompt_constraints()
    assert "temple square" in loaded.prompt_constraints()
    panel = StyleProfilePanel(store, lambda: path)
    assert panel.environment.currentText() == "town"
    panel.deleteLater()
    app.processEvents()
