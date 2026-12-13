from __future__ import annotations

from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QDockWidget, QHBoxLayout, QMessageBox, QPushButton, QStyle,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)


class ActionHistoryDock(QDockWidget):
    history_navigated = Signal(object)

    def __init__(self, services: Any, parent: QWidget | None = None) -> None:
        super().__init__("Action History", parent)
        self.setObjectName("dock_action_history")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setMinimumWidth(160)
        self.setMaximumWidth(380)
        self._services = services

        container = QWidget(self)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(4, 4, 4, 4)
        self.tree = QTreeWidget(container)
        self.tree.setHeaderLabels(("Action", "Tiles", "State"))
        self.tree.setRootIsDecorated(False)
        self.tree.setAlternatingRowColors(True)
        self.tree.itemDoubleClicked.connect(self._navigate_to_item)
        layout.addWidget(self.tree, 1)

        controls = QHBoxLayout()
        self.undo_button = QPushButton(container)
        self.undo_button.setIcon(self.style().standardIcon(QStyle.SP_ArrowBack))
        self.undo_button.setToolTip("Undo")
        self.undo_button.clicked.connect(self.undo)
        self.redo_button = QPushButton(container)
        self.redo_button.setIcon(self.style().standardIcon(QStyle.SP_ArrowForward))
        self.redo_button.setToolTip("Redo")
        self.redo_button.clicked.connect(self.redo)
        controls.addWidget(self.undo_button)
        controls.addWidget(self.redo_button)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.setWidget(container)
        self.refresh()

    def refresh(self) -> None:
        self.tree.clear()
        entries = self._services.map.get_action_history()
        applied = 0
        for entry in entries:
            item = QTreeWidgetItem((entry.label, str(entry.tile_count), entry.state.title()))
            item.setData(0, Qt.UserRole, entry.index + 1)
            if entry.state == "applied":
                applied += 1
            else:
                muted = QColor(130, 130, 130)
                for column in range(3):
                    item.setForeground(column, muted)
            self.tree.addTopLevelItem(item)
        self.undo_button.setEnabled(applied > 0)
        self.redo_button.setEnabled(any(entry.state == "redo" for entry in entries))
        self.tree.resizeColumnToContents(0)
        if applied:
            self.tree.setCurrentItem(self.tree.topLevelItem(applied - 1))

    def undo(self) -> None:
        self._finish(self._services.map.undo())

    def redo(self) -> None:
        self._finish(self._services.map.redo())

    def _navigate_to_item(self, item: QTreeWidgetItem, _column: int) -> None:
        target = int(item.data(0, Qt.UserRole) or 0)
        current = sum(entry.state == "applied" for entry in self._services.map.get_action_history())
        result = None
        while current > target:
            result = self._services.map.undo()
            if not result.ok:
                break
            current -= 1
        while current < target:
            result = self._services.map.redo()
            if not result.ok:
                break
            current += 1
        if result is not None:
            self._finish(result)

    def _finish(self, result) -> None:
        if not result.ok:
            QMessageBox.warning(self, "Action History", result.message)
            return
        self.refresh()
        self.history_navigated.emit(result)
