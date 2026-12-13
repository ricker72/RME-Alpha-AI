from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from workspace_core.interfaces import CoreOperationResult


@dataclass(frozen=True)
class DocumentCommandState:
    has_document: bool
    source_path: str | None
    dirty: bool
    can_save: bool
    can_save_as: bool
    can_export: bool
    can_export_lua: bool
    can_undo: bool
    can_redo: bool


class DocumentLifecycle:
    """Owns OTBM savepoints without leaking writer details into the UI."""

    def __init__(self, services: Any, session: Any) -> None:
        self._services = services
        self._session = session
        self._saved_undo_depth = 0
        self._history_floor = 0

    def on_document_opened(self) -> None:
        self._saved_undo_depth = self._history_depths()[0]
        self._history_floor = self._saved_undo_depth
        document = self._session.current_map
        if document is not None:
            document.mark_clean(document.source_path)

    def mark_mutated(self) -> None:
        document = self._session.current_map
        if document is not None:
            undo_depth, _redo_depth = self._history_depths()
            document.modified = undo_depth == self._saved_undo_depth

    def state(self) -> DocumentCommandState:
        document = self._session.current_map
        undo_depth, redo_depth = self._history_depths()
        status = self._services.diagnostics.get_status()
        has_document = document is not None
        export_ready = has_document and bool(status.ready) and status.mode == "Certified"
        dirty = bool(
            has_document
            and (
                document.modified
                or undo_depth != self._saved_undo_depth
            )
        )
        return DocumentCommandState(
            has_document=has_document,
            source_path=document.source_path if document is not None else None,
            dirty=dirty,
            can_save=export_ready and bool(document and document.source_path),
            can_save_as=export_ready,
            can_export=export_ready,
            can_export_lua=export_ready,
            can_undo=has_document and undo_depth > self._history_floor,
            can_redo=has_document and redo_depth > 0,
        )

    def save(self, destination: str | None = None) -> CoreOperationResult:
        document = self._session.current_map
        if document is None:
            return CoreOperationResult(False, "No OTBM document is open")
        target = destination or document.source_path
        if not target:
            return CoreOperationResult(False, "Save As destination is required")
        self._services.sync_metadata_to_engine()
        result = self._services.map.export_otbm(target)
        if not result.ok:
            return result
        self._adopt_path(target)
        document.mark_clean(target)
        self._saved_undo_depth = self._history_depths()[0]
        return CoreOperationResult(True, "OTBM document saved", str(Path(target)))

    def export_copy(self, destination: str) -> CoreOperationResult:
        document = self._session.current_map
        if document is None:
            return CoreOperationResult(False, "No OTBM document is open")
        capture = getattr(self._services.engine, "capture_export_state", None)
        restore = getattr(self._services.engine, "restore_export_state", None)
        export_state = capture() if callable(capture) else None
        self._services.sync_metadata_to_engine()
        result = self._services.map.export_otbm(destination)
        if export_state is not None and callable(restore):
            restore(export_state)
        else:
            self._adopt_path(document.source_path)
        return result

    def _adopt_path(self, path: str | None) -> None:
        setter = getattr(self._services.engine, "set_active_document_path", None)
        if callable(setter):
            setter(path)

    def _history_depths(self) -> tuple[int, int]:
        stats = self._services.diagnostics.get_statistics()
        return int(stats.get("undo_depth", 0)), int(stats.get("redo_depth", 0))
