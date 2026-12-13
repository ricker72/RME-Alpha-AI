from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QSettings
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
)

from workspace_core.startup import AssetValidationResult, AssetValidator, StartupState
from i18n import LANGUAGES, language, set_language, tr


class FirstRunLanguageDialog(QDialog):
    """Small modal language chooser shown before the editor is initialized."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("RME Alpha AI · Language / Idioma")
        self.setModal(True)
        self._language_combo = QComboBox(self)
        for code, label in LANGUAGES.items():
            self._language_combo.addItem(label, code)
        self._language_combo.setCurrentIndex(
            max(0, self._language_combo.findData(language()))
        )

        title = QLabel("Choose the language for RME Alpha AI / Elige el idioma de RME Alpha AI")
        title.setWordWrap(True)
        apply_button = QPushButton("Continue / Continuar", self)
        apply_button.clicked.connect(self.accept)
        self._language_combo.setMinimumWidth(220)

        layout = QVBoxLayout(self)
        layout.addWidget(title)
        layout.addWidget(self._language_combo)
        layout.addWidget(apply_button)
        self.resize(420, 150)

    @property
    def selected_language(self) -> str:
        return str(self._language_combo.currentData() or language())


def run_first_run_language_dialog(parent=None) -> bool:
    """Return whether the user confirmed a language and persist that choice."""
    dialog = FirstRunLanguageDialog(parent)
    if dialog.exec() != QDialog.Accepted:
        return False
    set_language(dialog.selected_language)
    QSettings("Agente RME", "RME Workspace").sync()
    return True


class AssetSetupDialog(QDialog):
    def __init__(
        self,
        initial_folder: str | Path | None = None,
        validator: AssetValidator | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("locate_client"))
        self.setModal(True)
        self._validator = validator or AssetValidator()
        self._result: AssetValidationResult | None = None

        language_row = QHBoxLayout()
        language_row.addWidget(QLabel(f"{tr('language')}:"))
        self._language_combo = QComboBox()
        for code, label in LANGUAGES.items():
            self._language_combo.addItem(label, code)
        self._language_combo.setCurrentIndex(max(0, self._language_combo.findData(language())))
        self._language_combo.currentIndexChanged.connect(self._language_changed)
        language_row.addWidget(self._language_combo, 1)

        self._folder_edit = QLineEdit(str(initial_folder or ""))
        self._remember = QCheckBox(tr("remember"))
        self._remember.setChecked(True)
        self._diagnostics = QTextEdit()
        self._diagnostics.setReadOnly(True)
        self._diagnostics.setMinimumHeight(180)

        intro = QLabel(
            "Select the complete Tibia client folder or its assets folder. The selected "
            "location must contain appearances-*.dat, catalog-content.json, and every "
            "sprites-*.bmp.lzma file referenced by that catalog. OTClient folders "
            "(dudantas 13.20-15.25: client.exe + cache/) are accepted: the payload is "
            "resolved inside assets/ or cache/. Hybrid mode then shows only palette "
            "items present in that appearances-*.dat — nothing is invented. The editor validates and "
            "remembers the external client; sprite files are not bundled into the application."
        )
        intro.setWordWrap(True)

        browse = QPushButton(tr("browse"))
        browse.clicked.connect(self._browse)
        validate = QPushButton(tr("validate"))
        validate.clicked.connect(self._validate)
        cancel = QPushButton(tr("cancel"))
        cancel.clicked.connect(self.reject)

        folder_row = QHBoxLayout()
        folder_row.addWidget(self._folder_edit, 1)
        folder_row.addWidget(browse)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        button_row.addWidget(validate)
        button_row.addWidget(cancel)

        layout = QVBoxLayout(self)
        layout.addLayout(language_row)
        layout.addWidget(intro)
        layout.addLayout(folder_row)
        layout.addWidget(self._remember)
        layout.addWidget(QLabel(tr("diagnostics")))
        layout.addWidget(self._diagnostics)
        layout.addLayout(button_row)
        self.resize(620, 420)

    @property
    def validation_result(self) -> AssetValidationResult | None:
        return self._result

    @property
    def remember_location(self) -> bool:
        return self._remember.isChecked()

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Locate Tibia Client", self._folder_edit.text())
        if folder:
            self._folder_edit.setText(folder)

    def _language_changed(self, index: int) -> None:
        code = self._language_combo.itemData(index)
        if code:
            set_language(str(code))

    def _validate(self) -> None:
        self._result = self._validator.validate(self._folder_edit.text())
        self._diagnostics.setPlainText("\n".join(self._result.diagnostics.lines()))
        if self._result.state == StartupState.VALID:
            self.accept()
        else:
            self._diagnostics.setFocus(Qt.OtherFocusReason)


def run_asset_setup_dialog(
    initial_folder: str | Path | None = None,
    validator: AssetValidator | None = None,
    parent=None,
) -> AssetValidationResult | None:
    dialog = AssetSetupDialog(initial_folder, validator, parent)
    if dialog.exec() != QDialog.Accepted:
        return None
    result = dialog.validation_result
    if result is not None:
        result = AssetValidationResult(
            result.state,
            replace(
                result.config,
                remember_location=dialog.remember_location,
                user_confirmed_assets=True,
            ),
            result.diagnostics,
        )
    return result
