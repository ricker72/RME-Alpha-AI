"""Floor coverage viewer for locally scanned maps and normalized recordings."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QThread, Signal, Slot, Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QMessageBox,
    QPushButton, QVBoxLayout,
)


class _ObservationWorker(QObject):
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self, root: str, path: str, reprocess: bool = False) -> None:
        super().__init__()
        self.root, self.path, self.reprocess = root, path, reprocess

    @Slot()
    def run(self) -> None:
        try:
            from core.world_generator.map_observation_store import MapObservationStore
            store = MapObservationStore(self.root)
            result = store.reprocess(self.path) if self.reprocess else store.ingest(self.path)
            self.completed.emit(result)
        except Exception as exc:
            self.failed.emit(f"{type(exc).__name__}: {exc}")


class MapObservationInspector(QDialog):
    """Import/reprocess map observations and inspect per-floor coverage."""

    def __init__(self, root: str | Path, parent=None) -> None:
        super().__init__(parent)
        self.root = str(Path(root).resolve())
        self.setWindowTitle("Map Observation Inspector")
        self.resize(760, 620)
        self._source_path = ""
        self._thread: QThread | None = None
        self._worker: _ObservationWorker | None = None
        self._floors: list[dict] = []

        self._status = QLabel("Import an OTBM map or versioned RME JSONL capture.")
        self._status.setWordWrap(True)
        self._floor = QComboBox()
        self._floor.currentIndexChanged.connect(self._show_floor)
        self._image = QLabel("Floor minimap appears here")
        self._image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._image.setMinimumSize(520, 420)
        self._image.setStyleSheet("background:#242424;border:1px solid #555")
        self._open = QPushButton("Scan map or recording…")
        self._open.clicked.connect(self._choose_source)
        self._reprocess = QPushButton("Reprocess source")
        self._reprocess.setEnabled(False)
        self._reprocess.clicked.connect(lambda: self._start(reprocess=True))
        buttons = QHBoxLayout()
        buttons.addWidget(self._open)
        buttons.addWidget(self._reprocess)
        layout = QVBoxLayout(self)
        layout.addWidget(self._status)
        layout.addLayout(buttons)
        layout.addWidget(self._floor)
        layout.addWidget(self._image, 1)

    def _choose_source(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Scan map observations", "", "Maps and recordings (*.otbm *.jsonl *.ndjson)"
        )
        if path:
            self._source_path = path
            self._start()

    def _start(self, reprocess: bool = False) -> None:
        if self._thread is not None:
            return
        self._open.setEnabled(False)
        self._reprocess.setEnabled(False)
        self._status.setText("Scanning locally in background…")
        thread = QThread(self)
        worker = _ObservationWorker(self.root, self._source_path, reprocess)
        worker.moveToThread(thread)
        thread.started.connect(worker.run)
        worker.completed.connect(self._completed)
        worker.failed.connect(self._failed)
        worker.completed.connect(thread.quit)
        worker.failed.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._finished)
        self._thread, self._worker = thread, worker
        thread.start()

    @Slot(object)
    def _completed(self, report: dict) -> None:
        self._floors = report.get("floors", [])
        self._floor.clear()
        for item in self._floors:
            self._floor.addItem(f"Floor {item['floor']} · {item['coverage_percent']}% coverage", item)
        self._status.setText(
            f"{report.get('source_label', Path(self._source_path).name)} · "
            f"{report.get('source_kind')} · {len(self._floors)} floors · "
            f"{sum(report.get('entities', {}).values())} gameplay observations · "
            f"SHA-256 {report.get('source_sha256', '')}"
        )
        self._reprocess.setEnabled(bool(self._source_path))
        self._show_floor(self._floor.currentIndex())

    @Slot(str)
    def _failed(self, message: str) -> None:
        self._status.setText("Observation scan failed.")
        QMessageBox.warning(self, "Map observation", message)

    @Slot()
    def _finished(self) -> None:
        self._thread = None
        self._worker = None
        self._open.setEnabled(True)

    @Slot(int)
    def _show_floor(self, index: int) -> None:
        if not 0 <= index < len(self._floors):
            return
        path = self._floors[index].get("minimap_path", "")
        pixmap = QPixmap(path)
        if not pixmap.isNull():
            self._image.setPixmap(pixmap.scaled(
                self._image.size(), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation,
            ))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._show_floor(self._floor.currentIndex())

    def closeEvent(self, event) -> None:
        if self._thread is not None and self._thread.isRunning():
            event.ignore()
            self._status.setText("Wait for the local scan to finish before closing.")
            return
        super().closeEvent(event)
