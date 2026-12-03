"""MapPropertiesDialog: layout RME y apply fail-closed."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QDialog

from panels.map_properties_panel import MapPropertiesDialog
from workspace_core.interfaces import CoreOperationResult


def _app():
    return QApplication.instance() or QApplication([])


def _services(**overrides):
    metadata = {
        "source_path": "/maps/Thais.otbm",
        "width": 2048,
        "height": 2048,
        "description": "",
        "version": "",
    }
    metadata.update(overrides.pop("metadata", {}))
    base = SimpleNamespace(
        get_world_metadata=lambda: dict(metadata),
        editor=SimpleNamespace(**overrides),
    )
    return base


def test_dialog_shows_rme_defaults_from_metadata():
    app = _app()
    dialog = MapPropertiesDialog(_services(), None)
    assert dialog.windowTitle() == "Map Properties"
    assert dialog.width_spin.value() == 2048
    assert dialog.height_spin.value() == 2048
    assert dialog.version.currentText() == "1.0.0"
    assert dialog.description.toPlainText() == ""
    assert dialog.description.placeholderText() == "No map description available."
    values = dialog.values()
    assert values["externals"]["house"] == "Thais-house.xml"
    assert values["externals"]["zones"] == "Thais-zones.xml"
    assert values["externals"]["monster"] == "Thais-monster.xml"
    assert values["externals"]["npc"] == "Thais-npc.xml"
    dialog.close()
    app.processEvents()


def test_ok_without_changes_accepts():
    app = _app()
    dialog = MapPropertiesDialog(_services(), None)
    dialog._on_accept()
    assert dialog.result() == QDialog.Accepted
    dialog.close()
    app.processEvents()


def test_changed_field_without_setter_warns_and_stays_open(monkeypatch):
    app = _app()
    dialog = MapPropertiesDialog(_services(), None)
    dialog.description.setPlainText("Mi mapa")
    warnings = []
    monkeypatch.setattr(
        "panels.map_properties_panel.QMessageBox.warning",
        lambda *args, **kwargs: warnings.append(args[2] if len(args) > 2 else ""),
    )
    dialog._on_accept()
    assert warnings and "Map Description" in warnings[0]
    assert dialog.result() != QDialog.Accepted
    dialog.close()
    app.processEvents()


def test_supported_setter_applies_and_accepts():
    app = _app()
    applied = {}

    def set_map_description(text):
        applied["description"] = text
        return CoreOperationResult(True, "ok")

    services = _services(set_map_description=set_map_description)
    dialog = MapPropertiesDialog(services, None)
    dialog.description.setPlainText("Mi mapa")
    dialog._on_accept()
    assert applied == {"description": "Mi mapa"}
    assert dialog.result() == QDialog.Accepted
    dialog.close()
    app.processEvents()
