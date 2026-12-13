from __future__ import annotations

import logging
import faulthandler
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from PySide6.QtCore import QtMsgType, qInstallMessageHandler


LOGGER_NAME = "rme_workspace"
_CRASH_STREAM: Any | None = None


def log_directory() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA", Path.home()))
    path = root / "Agente RME" / "RME Workspace" / "logs"
    path.mkdir(parents=True, exist_ok=True)
    return path


def configure_logging() -> Path:
    global _CRASH_STREAM
    log_path = log_directory() / "rme_workspace.log"
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for handler in tuple(root.handlers):
        root.removeHandler(handler)
    handler = RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
        delay=True,
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s.%(msecs)03d %(levelname)s %(threadName)s %(name)s: %(message)s",
        "%Y-%m-%d %H:%M:%S",
    ))
    root.addHandler(handler)
    _install_exception_hooks()
    _install_qt_message_handler()
    crash_path = log_directory() / "native_crash.log"
    if crash_path.exists() and crash_path.stat().st_size > 5 * 1024 * 1024:
        crash_path.unlink()
    _CRASH_STREAM = crash_path.open("a", encoding="utf-8")
    faulthandler.enable(file=_CRASH_STREAM, all_threads=True)
    logging.getLogger(LOGGER_NAME).info("LOGGING_READY path=%s", log_path)
    return log_path


def _install_exception_hooks() -> None:
    logger = logging.getLogger(f"{LOGGER_NAME}.unhandled")

    def handle_exception(exc_type: type[BaseException], exc: BaseException, traceback: Any) -> None:
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc, traceback)
            return
        logger.critical("UNHANDLED_EXCEPTION", exc_info=(exc_type, exc, traceback))

    def handle_thread_exception(args: threading.ExceptHookArgs) -> None:
        logger.critical(
            "UNHANDLED_THREAD_EXCEPTION thread=%s",
            getattr(args.thread, "name", "unknown"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    sys.excepthook = handle_exception
    threading.excepthook = handle_thread_exception


def _install_qt_message_handler() -> None:
    logger = logging.getLogger(f"{LOGGER_NAME}.qt")
    levels = {
        QtMsgType.QtDebugMsg: logging.DEBUG,
        QtMsgType.QtInfoMsg: logging.INFO,
        QtMsgType.QtWarningMsg: logging.WARNING,
        QtMsgType.QtCriticalMsg: logging.ERROR,
        QtMsgType.QtFatalMsg: logging.CRITICAL,
    }

    def handler(message_type: QtMsgType, context: Any, message: str) -> None:
        location = ""
        if context is not None and getattr(context, "file", None):
            location = f" {context.file}:{getattr(context, 'line', 0)}"
        logger.log(levels.get(message_type, logging.INFO), "QT%s %s", location, message)

    qInstallMessageHandler(handler)
