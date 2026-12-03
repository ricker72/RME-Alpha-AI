from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)


class GoToCoordinatesDialog(QDialog):
    def __init__(self, x: int, y: int, z: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Go to Position")
        self.setModal(False)
        self.setWindowFlag(Qt.Tool, True)
        self.setMinimumWidth(300)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel("Map position"))
        form = QFormLayout()
        self.x_spin = self._coordinate_spin(x)
        self.y_spin = self._coordinate_spin(y)
        self.z_spin = QSpinBox(self)
        self.z_spin.setRange(0, 15)
        self.z_spin.setValue(max(0, min(15, int(z))))
        form.addRow("X:", self.x_spin)
        form.addRow("Y:", self.y_spin)
        form.addRow("Z:", self.z_spin)
        layout.addLayout(form)
        floor_row = QHBoxLayout()
        floor_down = QPushButton("Floor -", self)
        floor_up = QPushButton("Floor +", self)
        floor_down.clicked.connect(lambda: self.z_spin.setValue(min(15, self.z_spin.value() + 1)))
        floor_up.clicked.connect(lambda: self.z_spin.setValue(max(0, self.z_spin.value() - 1)))
        floor_row.addWidget(floor_down)
        floor_row.addWidget(floor_up)
        layout.addLayout(floor_row)
        buttons = QDialogButtonBox(QDialogButtonBox.Close, parent=self)
        self.go_button = buttons.addButton("Go", QDialogButtonBox.AcceptRole)
        buttons.rejected.connect(self.close)
        layout.addWidget(buttons)

    @staticmethod
    def _coordinate_spin(value: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(0, 65535)
        spin.setValue(max(0, min(65535, int(value))))
        spin.setAccelerated(True)
        return spin

    def position(self) -> tuple[int, int, int]:
        return self.x_spin.value(), self.y_spin.value(), self.z_spin.value()
