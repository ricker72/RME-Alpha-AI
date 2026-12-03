"""Fase 10: worker sin bloqueo, renombres fail-soft, layout 2 filas."""
from __future__ import annotations

import os
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from i18n import tr
from panels.material_sync_hud import MaterialSyncHud
from workspace_core.material_sync.items_sync import apply_renames, parse_canary_items
from workspace_core.material_sync.source import MaterialSyncError


def _hud(**kwargs):
    app = QApplication.instance() or QApplication([])
    hud = MaterialSyncHud(**kwargs)
    return app, hud


def _pump_until(hud, timeout=15.0):
    from PySide6.QtWidgets import QApplication

    deadline = time.time() + timeout
    while hud._worker_thread is not None and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    QApplication.processEvents()
    assert hud._worker_thread is None, "el worker no terminó a tiempo"


def test_buttons_in_two_rows():
    app, hud = _hud()
    names = [b.text() for b in hud._action_buttons]
    assert len(names) == 8
    assert any("Escanear" in n for n in names)
    assert any("Renombres" in n for n in names)
    assert hud.minimumWidth() >= 1000
    hud.close()
    app.processEvents()


def test_worker_thread_runs_and_reenables(tmp_path):
    import panels.material_sync_hud as hud_module

    app, hud = _hud(target="items_xml")
    assert hud._worker_thread is None
    hud._run_async(lambda: 42, lambda payload: setattr(hud, "_probe", payload))
    _pump_until(hud)
    assert getattr(hud, "_probe", None) == 42
    assert all(b.isEnabled() or b is hud._confirm_button for b in hud._action_buttons)
    hud.close()
    app.processEvents()


def test_worker_error_dispatches_controlled():
    app, hud = _hud()
    hud._run_async(lambda: (_ for _ in ()).throw(MaterialSyncError("plan viejo")),
                   lambda payload: None)
    _pump_until(hud)
    assert hud._status.text() == "plan viejo"
    hud._run_async(lambda: (_ for _ in ()).throw(ValueError("raro")),
                   lambda payload: None)
    _pump_until(hud)
    assert "inesperado" in hud._status.text()
    hud.close()
    app.processEvents()


def test_worker_busy_guard():
    app, hud = _hud()
    started = []

    def slow():
        import time as _time
        _time.sleep(0.5)
        started.append(True)
        return True

    hud._run_async(slow, lambda payload: None)
    hud._run_async(slow, lambda payload: None)  # ignorado: ocupado
    _pump_until(hud)
    assert started == [True]
    hud.close()
    app.processEvents()


def test_renames_skip_conflict_end_to_end(tmp_path):
    doc = parse_canary_items(_write_doc(tmp_path))
    text, skipped = apply_renames(
        doc, [(10, "r", "alpha"), (11, "r", "beta"), (20, "s", "tau")])
    assert 'name="tau"' in text and 'name="r"' in text
    assert sorted(i for i, _ in skipped) == [10, 11]


def _write_doc(tmp_path):
    target = tmp_path / "items.xml"
    target.write_text(
        '<?xml version="1.0"?>\n<items>\n'
        '\t<item fromid="10" toid="11" name="r"/>\n'
        '\t<item id="20" name="s"/>\n</items>\n',
        encoding="utf-8")
    return target


def test_backup_note_key_exists():
    assert tr("material_sync_backup_note").format(backup="x.bak") != \
        "material_sync_backup_note"
    assert tr("material_sync_working") != "material_sync_working"
