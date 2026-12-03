"""Floating Matrix Render Audit HUD backed by the workspace audit engine."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from workspace_core.matrix_audit import (
    collect_live_metrics,
    format_report,
    run_render_benchmark,
    scan_with_fallback,
)


class MatrixAuditHud(QDialog):
    """Inspect static render hotspots, filter findings and copy the report."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Matrix Render Audit")
        self.setMinimumSize(780, 620)
        self._root = Path(__file__).resolve().parents[1]
        self._report = None
        self._source = "not-run"
        self._report_text = ""
        self._rows: list[tuple[str, str, str, str]] = []

        layout = QVBoxLayout(self)
        filters = QHBoxLayout()
        filters.addWidget(QLabel("Filter:"))
        self._filter_edit = QLineEdit(self)
        self._filter_edit.setPlaceholderText("Filter by file, rule or finding...")
        self._filter_edit.textChanged.connect(self._apply_filter)
        filters.addWidget(self._filter_edit, 1)
        self._scan_button = QPushButton("Run scan", self)
        self._scan_button.clicked.connect(self.run_scan)
        filters.addWidget(self._scan_button)
        self._copy_button = QPushButton("Copy report", self)
        self._copy_button.clicked.connect(self.copy_report)
        filters.addWidget(self._copy_button)
        layout.addLayout(filters)

        self._table = QTableWidget(0, 4, self)
        self._table.setHorizontalHeaderLabels(("File", "Risk", "Hits", "Findings"))
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectRows)
        self._table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self._table, 2)

        self._code = QPlainTextEdit(self)
        self._code.setReadOnly(True)
        self._code.setLineWrapMode(QPlainTextEdit.NoWrap)
        layout.addWidget(self._code, 3)

        self._status = QLabel("Audit not run", self)
        layout.addWidget(self._status)

    def run_scan(self) -> None:
        self._scan_button.setEnabled(False)
        try:
            report, source = scan_with_fallback(self._root)
            metrics = collect_live_metrics(None)
            benchmark = run_render_benchmark(tiles=20)
            self._report = report
            self._source = source
            self._report_text = format_report(report, metrics, benchmark)
            if not report.files_scanned:
                self._report_text += "\n\nsin fuentes disponibles: 0 archivos"
            self._rows = []
            for entry in report.files:
                findings = "; ".join(
                    f"{hit.rule_id}: {hit.title}" for hit in entry.hits
                )
                self._rows.append((
                    str(entry.path),
                    str(entry.risk),
                    str(len(entry.hits)),
                    findings,
                ))
            self._apply_filter()
            self._code.setPlainText(self._report_text)
            self._status.setText(
                f"{report.files_scanned} archivos · {report.total_hits} hallazgos · source: {source}"
            )
        except Exception as exc:
            self._report = None
            self._rows = []
            self._report_text = f"Matrix Render Audit failed: {type(exc).__name__}: {exc}"
            self._table.setRowCount(0)
            self._code.setPlainText(self._report_text)
            self._status.setText("Audit failed")
        finally:
            self._scan_button.setEnabled(True)

    def _apply_filter(self, _value: str = "") -> None:
        needle = self._filter_edit.text().strip().casefold()
        visible = [
            row for row in self._rows
            if not needle or needle in " ".join(row).casefold()
        ]
        self._table.setRowCount(len(visible))
        for row_index, values in enumerate(visible):
            for column, value in enumerate(values):
                self._table.setItem(row_index, column, QTableWidgetItem(value))

    def report_text(self) -> str:
        return self._report_text

    def copy_report(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(self._report_text)
            self._status.setText("Report copied to clipboard")
        else:
            self._status.setText("Clipboard unavailable")
