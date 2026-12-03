"""Regression tests for asynchronous sprite-sheet worker lifecycle."""
from __future__ import annotations

import threading
import time

import pytest
from PySide6.QtCore import QCoreApplication

from workspace_core.rendering.async_sheet_loader import AsyncSheetLoader


_APP = None


def _app():
    global _APP
    if _APP is None:
        _APP = QCoreApplication.instance() or QCoreApplication([])
    return _APP


def test_worker_completion_clears_pending_before_shutdown(tmp_path):
    app = _app()
    loader = AsyncSheetLoader()
    failed = threading.Event()
    loader.sheet_failed.connect(lambda *_args: failed.set())

    try:
        missing_path = tmp_path / "missing-sheet.png"
        assert loader.request("missing-sheet", str(missing_path), 7)

        deadline = time.monotonic() + 5.0
        while not failed.is_set() and time.monotonic() < deadline:
            app.processEvents()
            failed.wait(0.005)

        assert failed.is_set(), "worker did not report the missing sheet"
        assert loader.pending_count() == 0
    finally:
        loader.shutdown()

    assert not loader._thread.isRunning()


def test_shutdown_clears_pending_stops_thread_and_is_idempotent():
    _app()
    loader = AsyncSheetLoader()
    thread = loader._thread

    try:
        with loader._lock:
            loader._pending["queued-sheet"] = 1
        assert loader.pending_count() == 1

        loader.shutdown()

        assert loader.pending_count() == 0
        assert not thread.isRunning()
        loader.shutdown()
        assert not thread.isRunning()
    finally:
        if thread.isRunning():
            loader.shutdown()


def test_shutdown_raises_on_unconfirmed_thread_exit_and_keeps_owner_reference():
    _app()
    loader = AsyncSheetLoader()
    real_thread = loader._thread

    class UnstoppableThread:
        def __init__(self):
            self.quit_requested = False
            self.wait_timeout = None

        def isRunning(self):
            return True

        def quit(self):
            self.quit_requested = True

        def wait(self, timeout_ms):
            self.wait_timeout = timeout_ms
            return False

    simulated_thread = UnstoppableThread()
    loader._thread = simulated_thread
    try:
        with loader._lock:
            loader._pending["queued-sheet"] = 1

        with pytest.raises(RuntimeError, match="5000 ms"):
            loader.shutdown()

        assert loader._thread is simulated_thread
        assert simulated_thread.quit_requested
        assert simulated_thread.wait_timeout == 5000
        assert loader.pending_count() == 0
    finally:
        loader._thread = real_thread
        loader.shutdown()

    assert not real_thread.isRunning()
