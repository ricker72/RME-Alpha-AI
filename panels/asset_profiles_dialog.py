"""Asset Profiles dialog — switch between client asset packs.

15.24 stays the primary profile; extra packs (new grounds/items) can be
registered and activated without losing the primary setup. Activation
persists and needs an app restart (tile stacks are version-bound, RME
parity); the previous active pack is kept as a secondary profile.

Floating dialog (Qt.Tool) opened from File > Asset Profiles.
"""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from workspace_core.client_assets import asset_profile_roots, describe_asset_profile
from workspace_core.startup import (
    AssetValidator,
    StartupConfigStore,
    register_asset_profile,
    remove_asset_profile,
)

logger = logging.getLogger("rme_workspace.asset_profiles")

_CENTERED_BUTTON_QSS = (
    "QPushButton { text-align: center; padding: 8px 12px; "
    "min-height: 30px; min-width: 110px; border-radius: 6px; }"
)


class AssetProfilesDialog(QDialog):
    """Floating asset-pack switcher."""

    profile_chosen = Signal(str)

    def __init__(
        self, parent: QWidget | None = None, store: StartupConfigStore | None = None
    ) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("Asset Profiles")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(620, 420)
        self.setStyleSheet(
            "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
            "QLabel#profiles_title { color:#edcc7a; font-size:16px; font-weight:700; }"
            "QListWidget { background:#141310; border:1px solid #47402f; border-radius:6px; }"
            "QListWidget::item:selected { background:#5a451d; color:#fff7dc; }"
            "QPushButton { background:#302a1d; border:1px solid #d2ad58; "
            "padding:8px 14px; border-radius:6px; text-align: center; }"
            "QPushButton:hover { background:#3d3524; }"
            "QPushButton:disabled { color:#68645d; border-color:#47402f; }"
        )
        self._store = store or StartupConfigStore()

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 14)
        root.setSpacing(10)

        title = QLabel("🗂️  Asset Profiles")
        title.setObjectName("profiles_title")
        title.setAlignment(Qt.AlignCenter)
        root.addWidget(title)

        hint = QLabel(
            "15.24 is the primary profile. Activate another pack to try new "
            "grounds/items — the app restarts the catalog on next launch. "
            "Hybrid mode: palettes/brushes show only ids present in the "
            "selected appearances-*.dat (dudantas 13.20-15.25 supported via "
            "complete client folder: client.exe + cache/ or assets/)."
        )
        hint.setWordWrap(True)
        hint.setAlignment(Qt.AlignCenter)
        root.addWidget(hint)

        self.profile_list = QListWidget(self)
        root.addWidget(self.profile_list, 1)

        self.notice_label = QLabel("", self)
        self.notice_label.setWordWrap(True)
        self.notice_label.setAlignment(Qt.AlignCenter)
        self.notice_label.setStyleSheet("QLabel { color:#ff9d6b; }")
        root.addWidget(self.notice_label)

        row = QHBoxLayout()
        row.addStretch(1)
        self.activate_button = QPushButton("✔ Activate", self)
        self.activate_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.activate_button.setToolTip("Validate and switch to the selected pack (restart applies it)")
        self.activate_button.clicked.connect(self._activate_selected)
        row.addWidget(self.activate_button)
        self.browse_button = QPushButton("📂 Browse…", self)
        self.browse_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.browse_button.setToolTip("Register another asset folder (validated first)")
        self.browse_button.clicked.connect(self._browse_folder)
        row.addWidget(self.browse_button)
        self.remove_button = QPushButton("🗑️ Remove", self)
        self.remove_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.remove_button.setToolTip("Forget the selected secondary pack")
        self.remove_button.clicked.connect(self._remove_selected)
        row.addWidget(self.remove_button)
        self.close_button = QPushButton("Close", self)
        self.close_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.close_button.clicked.connect(self.close)
        row.addWidget(self.close_button)
        row.addStretch(1)
        root.addLayout(row)

        self._refresh()

    # ------------------------------------------------------------------ state
    def _folders(self) -> list[str]:
        return [str(folder) for folder in asset_profile_roots()]

    def _refresh(self) -> None:
        self.profile_list.clear()
        folders = self._folders()
        for position, folder in enumerate(folders):
            info = describe_asset_profile(folder)
            if info.get("ok"):
                categories = info.get("categories") or {}
                objects = categories.get(1, info.get("appearances_total"))
                detail = (
                    f"{info.get('appearances')} "
                    f"({objects} objects · {info.get('sprite_sheets')} sheets)"
                )
            else:
                detail = f"unreadable ({info.get('error', 'unknown')})"
            badge = "● PRIMARY" if position == 0 else "○ secondary"
            row = QListWidgetItem(f"{badge} · {info.get('label')} — {detail}", self.profile_list)
            row.setData(Qt.UserRole, folder)
        if self.profile_list.count():
            self.profile_list.setCurrentRow(0)

    def _selected_folder(self) -> str | None:
        item = self.profile_list.currentItem()
        if item is None:
            return None
        try:
            return str(item.data(Qt.UserRole) or "")
        except (TypeError, ValueError):
            return None

    # ---------------------------------------------------------------- actions
    def _activate_selected(self) -> None:
        folder = self._selected_folder()
        if not folder:
            self.notice_label.setText("Select a profile first.")
            return
        folders = self._folders()
        if folders and folder == folders[0]:
            self.notice_label.setText("That profile is already active.")
            return
        result = AssetValidator().validate(folder)
        if not result.ok:
            self.notice_label.setText(
                "Invalid asset folder:\n" + "\n".join(result.diagnostics.lines())
            )
            return
        self.profile_chosen.emit(folder)
        self.accept()

    def _browse_folder(self) -> None:
        selected = QFileDialog.getExistingDirectory(self, "Register asset folder", "")
        if not selected:
            return
        result = AssetValidator().validate(selected)
        if not result.ok:
            self.notice_label.setText(
                "Invalid asset folder:\n" + "\n".join(result.diagnostics.lines())
            )
            return
        try:
            register_asset_profile(self._store, selected)
        except OSError as exc:
            self.notice_label.setText(f"Could not remember the folder: {exc}")
            return
        self.notice_label.setText("")
        self._refresh()

    def _remove_selected(self) -> None:
        folder = self._selected_folder()
        if not folder:
            return
        folders = self._folders()
        if folders and folder == folders[0]:
            self.notice_label.setText("The primary profile cannot be removed.")
            return
        try:
            remove_asset_profile(self._store, folder)
        except OSError as exc:
            self.notice_label.setText(f"Could not forget the folder: {exc}")
            return
        self.notice_label.setText("")
        self._refresh()
