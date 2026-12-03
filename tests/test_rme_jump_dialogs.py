"""Jump-to dialogs: live search like RME FindBrushDialog/FindItemDialog."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from types import SimpleNamespace

from PySide6.QtWidgets import QApplication

from panels.rme_jump_dialogs import JumpToBrushDialog, JumpToItemDialog, SearchItemDialog


def _app():
    return QApplication.instance() or QApplication([])


def test_jump_to_brush_filters_by_name_and_id():
    app = _app()
    definitions = [
        SimpleNamespace(name="Fire Field", id="fire"),
        SimpleNamespace(name="Water", id="water"),
        SimpleNamespace(name="Fire Wall", id="firewall"),
    ]
    dialog = JumpToBrushDialog(definitions)
    assert dialog._list.count() == 3
    dialog._query.setText("fire")
    assert dialog._list.count() == 2
    dialog._query.setText("water")
    assert dialog._list.count() == 1
    assert dialog.selected_payload().id == "water"
    dialog._query.setText("zzz-no-match")
    assert dialog._list.count() == 0
    assert dialog.selected_payload() is None
    dialog.close()
    app.processEvents()


def _item_dialog(raw, names, attrs=None):
    return JumpToItemDialog(raw, names.get, item_attrs_of=(attrs.get if attrs is not None else None))


def test_jump_to_item_searches_by_id_and_name():
    app = _app()
    raw = [
        SimpleNamespace(item_ids=(100,), icon_item_id=100),
        SimpleNamespace(item_ids=(101, 102), icon_item_id=101),
    ]
    names = {100: "sword", 101: "shield", 102: "magic shield"}
    dialog = _item_dialog(raw, names, attrs={})

    assert dialog._list.count() == 3
    dialog._query.setText("shield")
    assert dialog._list.count() == 2
    dialog._query.setText("sword")
    assert dialog._list.count() == 1
    assert dialog.selected_payload() is raw[0]
    dialog._query.setText("zzz-no-match")
    assert dialog._list.count() == 1
    assert dialog._rows == []
    assert dialog.selected_payload() is None
    assert not dialog._ok_button.isEnabled()

    dialog._mode_radios["id"].setChecked(True)
    dialog._id_spin.setValue(101)
    assert dialog._list.count() == 1
    assert dialog.selected_payload() is raw[1]
    dialog._id_spin.setValue(999)
    assert dialog._rows == []
    assert dialog.selected_payload() is None
    dialog.close()
    app.processEvents()


def test_jump_to_item_filters_by_type_and_properties():
    app = _app()
    raw = [
        SimpleNamespace(item_ids=(1628,), icon_item_id=1628),
        SimpleNamespace(item_ids=(2128,), icon_item_id=2128),
        SimpleNamespace(item_ids=(100,), icon_item_id=100),
    ]
    names = {1628: "closed door", 2128: "magic wall", 100: "sword"}
    attrs = {
        1628: {"type": "door", "blockprojectile": "1"},
        2128: {"type": "magicfield", "blocking": "1"},
        100: {},
    }
    dialog = _item_dialog(raw, names, attrs=attrs)
    dialog._mode_radios["types"].setChecked(True)
    for value, radio in dialog._type_radios:
        if value == "door":
            radio.setChecked(True)
    assert dialog._list.count() == 1
    assert dialog.selected_payload() is raw[0]
    dialog._mode_radios["properties"].setChecked(True)
    assert dialog._list.count() == 3
    for matcher, check in dialog._prop_checks:
        if check.text() == "Unpassable":
            check.setChecked(True)
    assert dialog._list.count() == 1
    assert dialog.selected_payload() is raw[1]
    dialog._mode_radios["tiletypes"].setChecked(True)
    assert dialog._rows == []
    assert dialog.selected_payload() is None
    dialog.close()
    app.processEvents()


def test_search_item_dialog_reports_item_id_and_icons():
    from PySide6.QtGui import QPixmap
    app = _app()
    raw = [SimpleNamespace(item_ids=(100,), icon_item_id=100), SimpleNamespace(item_ids=(101,), icon_item_id=101)]
    names = {100: 'sword', 101: 'shield'}
    pixmap = QPixmap(32, 32); pixmap.fill(255)
    dialog = SearchItemDialog(raw, names.get, icon_of=lambda _iid: pixmap)
    assert dialog.windowTitle() == 'Search for Item'
    assert dialog.selected_item_id() == 100
    assert not dialog._list.item(0).icon().isNull()
    dialog._query.setText('shield')
    assert dialog.selected_item_id() == 101
    broken = SearchItemDialog(raw, names.get, icon_of=lambda _iid: None)
    assert broken._list.item(0).icon().isNull()
    assert broken.selected_item_id() == 100
    dialog.close(); broken.close()
    app.processEvents()


def test_jump_item_dialog_shows_icons_and_bundled_names():
    from PySide6.QtGui import QPixmap
    from panels.rme_jump_dialogs import load_item_names
    app = _app()
    assert load_item_names().get(100) == "void"
    assert load_item_names().get(1628) == "closed door"
    raw = [SimpleNamespace(item_ids=(100,), icon_item_id=100)]
    pixmap = QPixmap(32, 32); pixmap.fill(255)
    dialog = JumpToItemDialog(raw, {}.get, icon_of=lambda _iid: pixmap)
    assert dialog._list.count() == 1
    assert not dialog._list.item(0).icon().isNull()
    dialog.close()
    app.processEvents()
