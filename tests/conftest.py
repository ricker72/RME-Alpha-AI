"""Test-suite bootstrap: one Qt application and clean thread teardown.

Several widgets start background QThreads that are normally stopped through
``QApplication.aboutToQuit``; pytest never emits that signal, so the wrappers
are destroyed while still running and Qt aborts the interpreter (CI reports
exit 134, Windows 0xC0000409).  This hook gives those threads a chance to stop
before Qt tears the process down.
"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def pytest_sessionfinish(session, exitstatus):
    import gc

    try:
        from PySide6.QtCore import QThread

        for obj in gc.get_objects():
            try:
                if isinstance(obj, QThread) and obj.isRunning():
                    obj.quit()
                    obj.wait(3000)
            except RuntimeError:
                continue
    except Exception:
        pass
