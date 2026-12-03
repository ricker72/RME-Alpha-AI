from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QDialog

from panels.rme_search_dialogs import ReplaceItemsDialog


def _app():
    return QApplication.instance() or QApplication([])


def test_replace_dialog_builds_and_queries_empty():
    app = _app()
    dialog = ReplaceItemsDialog()
    assert dialog.windowTitle() == "Replace Items"
    assert dialog.query() == ""
    assert dialog.pairs() == []
    dialog.close()
    app.processEvents()


def test_replace_dialog_add_remove_execute():
    app = _app()
    raw = [SimpleNamespace(item_ids=(100,), icon_item_id=100),
           SimpleNamespace(item_ids=(101,), icon_item_id=101)]
    names = {100: "sword", 101: "shield"}
    dialog = ReplaceItemsDialog(raw, names.get)
    assert not dialog._add_button.isEnabled()
    assert not dialog._execute_button.isEnabled()
    dialog._set_box("from", 100)
    assert not dialog._add_button.isEnabled()
    dialog._set_box("to", 101)
    assert dialog._add_button.isEnabled()
    dialog._add_pair()
    assert dialog.pairs() == [(100, 101)]
    assert dialog._from_id is None and dialog._to_id is None
    assert dialog._status.text() == "1 pair"
    assert dialog._execute_button.isEnabled()
    dialog._set_box("from", 100)
    dialog._set_box("to", 101)
    dialog._add_pair()
    assert dialog.pairs() == [(100, 101)]
    dialog._list.setCurrentRow(0)
    assert dialog._remove_button.isEnabled()
    dialog._remove_pair()
    assert dialog.pairs() == []
    assert not dialog._execute_button.isEnabled()
    dialog._set_box("from", 100)
    dialog._set_box("to", 101)
    dialog._add_pair()
    dialog._on_execute()
    assert dialog.result() == QDialog.Accepted
    dialog.close()
    app.processEvents()
