from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QDialog, QFormLayout, QGroupBox, QLabel, QLineEdit, QMessageBox, QPushButton, QVBoxLayout

from style_profile import StyleProfile, StyleProfileStore
from i18n import tr


class StyleProfilePanel(QDialog):
    """Floating editor for project style constraints; no map mutation."""

    def __init__(self, store: StyleProfileStore, project_path_getter, parent=None):
        super().__init__(parent)
        self.store = store
        self.project_path_getter = project_path_getter
        self.setWindowTitle("RME Alpha AI · " + tr("style_profile"))
        self.setWindowFlags(Qt.Tool | Qt.WindowCloseButtonHint | Qt.WindowMinimizeButtonHint)
        self.setMinimumSize(480, 520)
        self._build_ui()
        self.load_profile()

    def _build_ui(self):
        root = QVBoxLayout(self)
        title = QLabel(tr("style_profile"))
        title.setStyleSheet("font-size: 18px; font-weight: 700; color: #edcc7a;")
        root.addWidget(title)
        note = QLabel("Estas preferencias guían Planner y AI Studio. No contienen IDs y no modifican el mapa por sí solas.")
        note.setWordWrap(True)
        note.setStyleSheet("color: #aaa397;")
        root.addWidget(note)
        box = QGroupBox(tr("mapper_constraints"))
        form = QFormLayout(box)
        self.name = QLineEdit()
        self.environment = self._combo(["town", "village", "dungeon", "temple", "wilderness", "mixed region"])
        self.density = self._combo(["sparse", "balanced", "dense"])
        self.street_layout = self._combo(["organic", "grid", "radial", "mixed"])
        self.verticality = self._combo(["single floor", "mixed floors", "multi-level"])
        self.decoration = self._combo(["restrained", "balanced", "rich"])
        self.symmetry = self._combo(["low", "medium", "high"])
        self.protected_zones = QLineEdit()
        self.notes = QLineEdit()
        for label, widget in (("Profile name", self.name), ("Environment", self.environment), ("Density", self.density), ("Street layout", self.street_layout), ("Verticality", self.verticality), ("Decoration", self.decoration), ("Symmetry", self.symmetry), ("Protected zones", self.protected_zones), ("Mapper notes", self.notes)):
            form.addRow(label, widget)
        root.addWidget(box)
        self.status = QLabel(tr("ready"))
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        save = QPushButton(tr("save_profile"))
        save.clicked.connect(self.save_profile)
        root.addWidget(save)

    @staticmethod
    def _combo(values):
        combo = QComboBox()
        combo.addItems(values)
        return combo

    def load_profile(self):
        profile = self.store.load(self.project_path_getter())
        self.name.setText(profile.name)
        for widget, value in ((self.environment, profile.environment), (self.density, profile.density), (self.street_layout, profile.street_layout), (self.verticality, profile.verticality), (self.decoration, profile.decoration), (self.symmetry, profile.symmetry)):
            widget.setCurrentText(value)
        self.protected_zones.setText(profile.protected_zones)
        self.notes.setText(profile.notes)

    def save_profile(self):
        profile = StyleProfile(self.name.text().strip() or "Default Human Mapper", self.environment.currentText(), self.density.currentText(), self.street_layout.currentText(), self.verticality.currentText(), self.decoration.currentText(), self.symmetry.currentText(), self.protected_zones.text().strip(), self.notes.text().strip())
        self.store.save(self.project_path_getter(), profile)
        self.status.setText("Saved. New CLI/AI Studio prompts will include this profile.")
