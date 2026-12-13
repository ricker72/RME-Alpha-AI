"""NPC Maker HUD — floating designer for Canary NPCs.

Ports https://github.com/ricker72/Npc-Maker (MIT): Basic, Outfit,
Messages, Shop, Keywords and Lua Preview tabs with Lua/JSON
export, JSON import and clipboard copy. Outfit preview renders with
the REAL TileRenderer creature path (category 2 appearances), and
outfit/mount lists are filtered to lookTypes present in the loaded
appearances-*.dat. Shop ids warn when they have no appearance.

Opened from the Creator menu (mainwindow). Qt.Tool floating dialog.
"""
from __future__ import annotations

import logging
import random

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from workspace_core.npc_maker import (
    NpcData,
    NpcKeyword,
    NpcShopItem,
    generate_npc_lua,
    load_mounts,
    load_outfit_colors,
    load_outfits,
    load_shop_items,
    npc_from_json,
    npc_lua_filename,
    npc_to_json,
)

logger = logging.getLogger("rme_workspace.npc_maker_hud")

_CENTERED_BUTTON_QSS = (
    "QPushButton { text-align: center; padding: 8px 12px; "
    "min-height: 30px; min-width: 110px; border-radius: 6px; }"
)

# Puerto de .sub-panel-tab / .sub-panel-tab.active (App.css del proyecto
# original): tabs internas de la sección Outfit, distintas de las QTabBar
# de arriba, para separar Looktype y Colores / Outfits y Monturas / Addons.
_SUBPANEL_TAB_QSS = (
    "QPushButton { background:rgba(15,15,15,0.5); border:1px solid #47402f; "
    "color:#c9c2b2; padding:8px 14px; border-radius:6px; text-align:center; }"
    "QPushButton:checked { background:rgba(212,175,55,0.12); border-color:#d2ad58; color:#edcc7a; }"
    "QPushButton:hover { background:#23211c; }"
)


class NpcMakerHud(QDialog):
    """Floating NPC designer (Creator > NPC Maker)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.Tool)
        self.setWindowTitle("NPC Maker")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setMinimumSize(980, 700)
        self.setStyleSheet(
            "QDialog { background:#11110f; border:1px solid #d2ad58; border-radius:12px; }"
            "QLabel#maker_title { color:#edcc7a; font-size:18px; font-weight:700; }"
            "QLabel#notice_error { color:#ff9d6b; }"
            "QLabel#notice_ok { color:#9fe6a0; }"
            "QTabWidget::pane { border:1px solid #47402f; border-radius:8px; background:#1a1916; }"
            "QTabBar::tab { background:#23211c; color:#eee9df; padding:8px 16px; border-top-left-radius:6px; border-top-right-radius:6px; }"
            "QTabBar::tab:selected { background:#302a1d; color:#edcc7a; }"
            "QListWidget { background:#141310; border:1px solid #47402f; border-radius:6px; }"
            "QListWidget::item:selected { background:#5a451d; color:#fff7dc; }"
            "QTextEdit { background:#141310; border:1px solid #47402f; border-radius:8px; "
            "padding:10px; font-family: Consolas, monospace; font-size:12px; }"
            "QPushButton { background:#302a1d; border:1px solid #d2ad58; "
            "padding:8px 14px; border-radius:6px; text-align: center; }"
            "QPushButton:hover { background:#3d3524; }"
            "QPushButton:disabled { color:#68645d; border-color:#47402f; }"
        )
        self._npc = NpcData()
        self._renderer = None
        self._colors = load_outfit_colors()
        self._outfits = load_outfits()
        self._mounts = load_mounts()
        self._shop_catalog = load_shop_items()
        self._gender = "male"
        self._color_target = "lookHead"
        self._shop_selected: dict | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 14, 18, 12)
        root.setSpacing(8)
        root.addLayout(self._build_header())

        self.tabs = QTabWidget(self)
        self.tabs.addTab(self._build_basic_tab(), "📋 Basic")
        self.tabs.addTab(self._build_outfit_tab(), "👕 Outfit")
        self.tabs.addTab(self._build_messages_tab(), "💬 Messages")
        self.tabs.addTab(self._build_shop_tab(), "💰 Shop")
        self.tabs.addTab(self._build_keywords_tab(), "🗨️ Keywords")
        self.tabs.addTab(self._build_preview_tab(), "👁️ Preview")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root.addWidget(self.tabs, 1)

        self._refresh_outfit_list()
        self._refresh_mount_list()
        self._refresh_preview()

    # ------------------------------------------------------------------ header
    def _build_header(self) -> QHBoxLayout:
        row = QHBoxLayout()
        title = QLabel("⚔️  NPC Maker", self)
        title.setObjectName("maker_title")
        row.addWidget(title)
        row.addStretch(1)
        self.notice_label = QLabel("", self)
        self.notice_label.setAlignment(Qt.AlignCenter)
        row.addWidget(self.notice_label, 1)
        for text, slot, tip in (
            ("Export Lua", self.export_lua, "Guardar el script .lua de Canary"),
            ("Export JSON", self.export_json, "Guardar el diseño como .json"),
            ("Import JSON", self.import_json, "Cargar un diseño .json"),
            ("Close", self.close, "Cerrar NPC Maker"),
        ):
            button = QPushButton(text, self)
            button.setStyleSheet(_CENTERED_BUTTON_QSS)
            button.setMinimumWidth(110)
            button.setToolTip(tip)
            button.clicked.connect(slot)
            row.addWidget(button)
        return row

    def _notice(self, text: str, ok: bool = True) -> None:
        self.notice_label.setText(text)
        self.notice_label.setObjectName("notice_ok" if ok else "notice_error")
        self.notice_label.style().unpolish(self.notice_label)
        self.notice_label.style().polish(self.notice_label)

    # ------------------------------------------------------------------- basic
    def _build_basic_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QFormLayout()
        form.setSpacing(10)
        self.name_edit = QLineEdit(self._npc.name, page)
        self.name_edit.setPlaceholderText("NPC name")
        form.addRow("Name:", self.name_edit)
        self.health_spin = self._number_spin(self._npc.health, 0, 1000000)
        form.addRow("Health:", self.health_spin)
        self.max_health_spin = self._number_spin(self._npc.maxHealth, 0, 1000000)
        form.addRow("Max health:", self.max_health_spin)
        self.walk_interval_spin = self._number_spin(self._npc.walkInterval, 0, 1000000)
        form.addRow("Walk interval:", self.walk_interval_spin)
        self.walk_radius_spin = self._number_spin(self._npc.walkRadius, 0, 100)
        form.addRow("Walk radius:", self.walk_radius_spin)
        self.speed_spin = self._number_spin(self._npc.speed, 0, 10000)
        form.addRow("Speed:", self.speed_spin)
        self.floor_change_check = QCheckBox("Floor change", page)
        self.floor_change_check.setChecked(self._npc.floorChange)
        form.addRow("", self.floor_change_check)
        layout.addLayout(form)
        layout.addStretch(1)
        return page

    @staticmethod
    def _number_spin(value: int, minimum: int, maximum: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(max(minimum, min(maximum, int(value or 0))))
        spin.setAccelerated(True)
        spin.setAlignment(Qt.AlignCenter)
        return spin

    # ------------------------------------------------------------------ outfit
    def _build_outfit_tab(self) -> QWidget:
        """Puerto de OutfitSelector.jsx: preview siempre visible a la
        izquierda + 3 sub-paneles a la derecha (Looktype y Colores /
        Outfits y Monturas / Addons), igual que el proyecto original.
        """
        page = QWidget(self)
        columns = QHBoxLayout(page)

        left = QVBoxLayout()
        self.preview_label = QLabel("👤", page)
        self.preview_label.setAlignment(Qt.AlignCenter)
        self.preview_label.setMinimumSize(280, 280)
        self.preview_label.setStyleSheet(
            "QLabel { background:#141310; border:1px solid #47402f; border-radius:8px; font-size:64px; }"
        )
        left.addWidget(self.preview_label)
        self.preview_meta = QLabel("", page)
        self.preview_meta.setAlignment(Qt.AlignCenter)
        self.preview_meta.setWordWrap(True)
        left.addWidget(self.preview_meta)
        self.preview_hint = QLabel("", page)
        self.preview_hint.setAlignment(Qt.AlignCenter)
        self.preview_hint.setWordWrap(True)
        left.addWidget(self.preview_hint)
        random_row = QHBoxLayout()
        random_row.addStretch(1)
        self.random_colors_button = QPushButton("🎲 Colors", page)
        self.random_colors_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.random_colors_button.clicked.connect(self._randomize_colors)
        random_row.addWidget(self.random_colors_button)
        self.random_outfit_button = QPushButton("✨ Outfit", page)
        self.random_outfit_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.random_outfit_button.clicked.connect(self._randomize_full)
        random_row.addWidget(self.random_outfit_button)
        random_row.addStretch(1)
        left.addLayout(random_row)
        left.addStretch(1)
        columns.addLayout(left, 0)

        right = QVBoxLayout()
        sub_tabs_row = QHBoxLayout()
        self.sub_panel_buttons: dict[str, QPushButton] = {}
        self.sub_panel_stack = QStackedWidget(page)
        for index, (key, label) in enumerate((
            ("looktype", "🎨 Looktype y Colores"),
            ("outfitsmounts", "👕 Outfits y Monturas"),
            ("addons", "➕ Addons"),
        )):
            button = QPushButton(label, page)
            button.setCheckable(True)
            button.setStyleSheet(_SUBPANEL_TAB_QSS)
            button.clicked.connect(lambda _checked=False, k=key: self._set_sub_panel(k))
            self.sub_panel_buttons[key] = button
            sub_tabs_row.addWidget(button)
            self.sub_panel_stack.insertWidget(index, self._build_sub_panel(key, page))
        right.addLayout(sub_tabs_row)
        right.addWidget(self.sub_panel_stack, 1)
        columns.addLayout(right, 1)

        self._set_sub_panel("looktype")
        return page

    def _set_sub_panel(self, key: str) -> None:
        order = ["looktype", "outfitsmounts", "addons"]
        for index, name in enumerate(order):
            self.sub_panel_buttons[name].setChecked(name == key)
            if name == key:
                self.sub_panel_stack.setCurrentIndex(index)

    def _build_sub_panel(self, key: str, page: QWidget) -> QWidget:
        if key == "looktype":
            return self._build_looktype_panel(page)
        if key == "outfitsmounts":
            return self._build_outfits_mounts_panel(page)
        return self._build_addons_panel(page)

    def _build_looktype_panel(self, page: QWidget) -> QWidget:
        """Sub-panel 1: LookType + paleta de colores (Head/Body/Legs/Feet)."""
        panel = QWidget(page)
        right = QVBoxLayout(panel)
        right.setContentsMargins(0, 0, 0, 0)

        look_row = QHBoxLayout()
        look_row.addWidget(QLabel("LookType:", panel))
        self.look_spin = self._number_spin(128, 0, 2000)
        self.look_spin.valueChanged.connect(lambda _value: self._refresh_preview())
        look_row.addWidget(self.look_spin, 1)
        right.addLayout(look_row)

        right.addWidget(QLabel("Color target:", panel))
        target_row = QHBoxLayout()
        self.color_target_buttons: dict[str, QPushButton] = {}
        for key, label in (("lookHead", "Head"), ("lookBody", "Body"), ("lookLegs", "Legs"), ("lookFeet", "Feet")):
            button = QPushButton(label, panel)
            button.setCheckable(True)
            button.setChecked(key == self._color_target)
            button.setStyleSheet(_CENTERED_BUTTON_QSS)
            button.setMinimumWidth(70)
            button.clicked.connect(lambda _checked=False, target=key: self._set_color_target(target))
            self.color_target_buttons[key] = button
            target_row.addWidget(button)
        right.addLayout(target_row)
        self.color_readout = QLabel("", panel)
        self.color_readout.setAlignment(Qt.AlignCenter)
        right.addWidget(self.color_readout)
        self.swatch_grid = QGridLayout()
        self.swatch_grid.setSpacing(3)
        swatch_box = QWidget(panel)
        swatch_box.setLayout(self.swatch_grid)
        right.addWidget(swatch_box)
        self._build_swatches(swatch_box)
        right.addStretch(1)
        return panel

    def _build_outfits_mounts_panel(self, page: QWidget) -> QWidget:
        """Sub-panel 2: selector de outfit (con género) + selector de montura."""
        panel = QWidget(page)
        right = QVBoxLayout(panel)
        right.setContentsMargins(0, 0, 0, 0)

        gender_row = QHBoxLayout()
        gender_row.addStretch(1)
        self.gender_male_button = QPushButton("Male", panel)
        self.gender_male_button.setCheckable(True)
        self.gender_male_button.setChecked(True)
        self.gender_male_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.gender_male_button.clicked.connect(lambda: self._set_gender("male"))
        gender_row.addWidget(self.gender_male_button)
        self.gender_female_button = QPushButton("Female", panel)
        self.gender_female_button.setCheckable(True)
        self.gender_female_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.gender_female_button.clicked.connect(lambda: self._set_gender("female"))
        gender_row.addWidget(self.gender_female_button)
        gender_row.addStretch(1)
        right.addLayout(gender_row)

        right.addWidget(QLabel("Outfit search:", panel))
        self.outfit_search = QLineEdit(panel)
        self.outfit_search.setPlaceholderText("🔍 Search outfit")
        self.outfit_search.textChanged.connect(lambda _text: self._refresh_outfit_list())
        right.addWidget(self.outfit_search)
        self.outfit_list = QListWidget(panel)
        self.outfit_list.itemClicked.connect(self._on_outfit_picked)
        right.addWidget(self.outfit_list, 1)

        mount_row = QHBoxLayout()
        self.mount_check = QCheckBox("Mount", panel)
        self.mount_check.stateChanged.connect(self._on_mount_toggled)
        mount_row.addWidget(self.mount_check)
        self.mount_search = QLineEdit(panel)
        self.mount_search.setPlaceholderText("🔍 Search mount")
        self.mount_search.textChanged.connect(lambda _text: self._refresh_mount_list())
        mount_row.addWidget(self.mount_search, 1)
        right.addLayout(mount_row)
        self.mount_list = QListWidget(panel)
        self.mount_list.setMaximumHeight(160)
        self.mount_list.itemClicked.connect(self._on_mount_picked)
        right.addWidget(self.mount_list)
        # Puerto de "{mountEnabled && (...)}" en OutfitSelector.jsx: el
        # buscador y la lista de monturas solo se muestran con el check activo.
        self.mount_search.setVisible(False)
        self.mount_list.setVisible(False)
        return panel

    def _build_addons_panel(self, page: QWidget) -> QWidget:
        """Sub-panel 3: Addon 1 / Addon 2."""
        panel = QWidget(page)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(QLabel("Addons:", panel))
        addon_row = QHBoxLayout()
        self.addon1_check = QCheckBox("Addon 1", panel)
        self.addon1_check.stateChanged.connect(lambda _state: self._refresh_preview())
        addon_row.addWidget(self.addon1_check)
        self.addon2_check = QCheckBox("Addon 2", panel)
        self.addon2_check.stateChanged.connect(lambda _state: self._refresh_preview())
        addon_row.addWidget(self.addon2_check)
        addon_row.addStretch(1)
        layout.addLayout(addon_row)
        layout.addStretch(1)
        return panel

    def _build_swatches(self, parent: QWidget) -> None:
        """Cuadrícula de colores: 18 columnas fijas (paridad con el diseño
        del proyecto original, ricker72/Npc-Maker: App.css declara
        ``.color-palette-grid { grid-template-columns: repeat(18, 1fr) }``
        con gap de 3px). colors.json ordena los 132 tonos cíclicamente cada
        19 matices por fila de intensidad; una cantidad de columnas que no
        respete ese orden (el valor anterior, 12) corta cada fila de matiz
        a la mitad y la reanuda mezclada con la siguiente, produciendo el
        amontonamiento sin orden visual que se veía en el HUD.
        """
        self._swatch_cells: list[tuple[QPushButton, int]] = []
        columns = 18
        cell_size = 26
        for position, color in enumerate(self._colors):
            cell = QPushButton(parent)
            cell.setFixedSize(cell_size, cell_size)
            cell.setToolTip(f"Color {color['id']} · {color['hex']}")
            cell.clicked.connect(lambda _checked=False, color_id=color["id"]: self._pick_color(color_id))
            self._swatch_cells.append((cell, int(color["id"])))
            self.swatch_grid.addWidget(cell, position // columns, position % columns)
        self._update_color_ui()

    # ---------------------------------------------------------------- messages
    def _build_messages_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        self.message_edits: dict[str, QTextEdit] = {}
        for key, label in (
            ("greet", "Greet:"),
            ("farewell", "Farewell:"),
            ("walkaway", "Walk away:"),
            ("sell", "Sell:"),
        ):
            layout.addWidget(QLabel(label, page))
            edit = QTextEdit(page)
            edit.setMaximumHeight(70)
            edit.setPlainText(getattr(self._npc.messages, key))
            self.message_edits[key] = edit
            layout.addWidget(edit)
        layout.addStretch(1)
        return page

    # -------------------------------------------------------------------- shop
    def _build_shop_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.addWidget(QLabel("Add item by name or id:", page))
        self.shop_search = QLineEdit(page)
        self.shop_search.setPlaceholderText("🔍 Search shop item (min 2 chars)")
        self.shop_search.textChanged.connect(self._refresh_shop_suggestions)
        layout.addWidget(self.shop_search)
        self.shop_suggestions = QListWidget(page)
        self.shop_suggestions.setMaximumHeight(130)
        self.shop_suggestions.itemClicked.connect(self._on_shop_suggestion)
        layout.addWidget(self.shop_suggestions)
        price_row = QHBoxLayout()
        price_row.addWidget(QLabel("Buy:", page))
        self.shop_buy = QLineEdit(page)
        self.shop_buy.setPlaceholderText("e.g. 100")
        price_row.addWidget(self.shop_buy)
        price_row.addWidget(QLabel("Sell:", page))
        self.shop_sell = QLineEdit(page)
        self.shop_sell.setPlaceholderText("e.g. 50")
        price_row.addWidget(self.shop_sell)
        price_row.addWidget(QLabel("Count:", page))
        self.shop_count = self._number_spin(1, 1, 100)
        price_row.addWidget(self.shop_count)
        self.shop_add_button = QPushButton("➕ Add", page)
        self.shop_add_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.shop_add_button.clicked.connect(self._add_shop_item)
        price_row.addWidget(self.shop_add_button)
        layout.addLayout(price_row)
        self.shop_notice = QLabel("", page)
        self.shop_notice.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.shop_notice)
        layout.addWidget(QLabel("Shop items:", page))
        self.shop_list = QListWidget(page)
        layout.addWidget(self.shop_list, 1)
        remove_row = QHBoxLayout()
        remove_row.addStretch(1)
        self.shop_remove_button = QPushButton("🗑️ Remove selected", page)
        self.shop_remove_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.shop_remove_button.clicked.connect(self._remove_shop_item)
        remove_row.addWidget(self.shop_remove_button)
        remove_row.addStretch(1)
        layout.addLayout(remove_row)
        return page

    # ---------------------------------------------------------------- keywords
    def _build_keywords_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        form = QHBoxLayout()
        form.addWidget(QLabel("Keyword:", page))
        self.keyword_edit = QLineEdit(page)
        self.keyword_edit.setPlaceholderText("e.g. job")
        form.addWidget(self.keyword_edit)
        form.addWidget(QLabel("Response:", page))
        self.keyword_response = QLineEdit(page)
        self.keyword_response.setPlaceholderText("e.g. I sell potions.")
        form.addWidget(self.keyword_response, 1)
        self.keyword_add_button = QPushButton("➕ Add", page)
        self.keyword_add_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.keyword_add_button.clicked.connect(self._add_keyword)
        form.addWidget(self.keyword_add_button)
        layout.addLayout(form)
        self.keyword_notice = QLabel("", page)
        self.keyword_notice.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.keyword_notice)
        layout.addWidget(QLabel("Keywords:", page))
        self.keyword_list = QListWidget(page)
        layout.addWidget(self.keyword_list, 1)
        remove_row = QHBoxLayout()
        remove_row.addStretch(1)
        self.keyword_remove_button = QPushButton("🗑️ Remove selected", page)
        self.keyword_remove_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.keyword_remove_button.clicked.connect(self._remove_keyword)
        remove_row.addWidget(self.keyword_remove_button)
        remove_row.addStretch(1)
        layout.addLayout(remove_row)
        return page

    # ----------------------------------------------------------------- preview
    def _build_preview_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        copy_row = QHBoxLayout()
        copy_row.addWidget(QLabel("Canary Lua preview:", page))
        copy_row.addStretch(1)
        self.copy_button = QPushButton("📋 Copy", page)
        self.copy_button.setStyleSheet(_CENTERED_BUTTON_QSS)
        self.copy_button.clicked.connect(self._copy_lua)
        copy_row.addWidget(self.copy_button)
        layout.addLayout(copy_row)
        self.lua_view = QTextEdit(page)
        self.lua_view.setReadOnly(True)
        self.lua_view.setTextInteractionFlags(
            Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard
        )
        layout.addWidget(self.lua_view, 1)
        return page

    # ------------------------------------------------------------------ outfit
    def _outfit_state(self) -> dict:
        return {
            "lookType": self.look_spin.value(),
            "lookHead": self._color_of("lookHead"),
            "lookBody": self._color_of("lookBody"),
            "lookLegs": self._color_of("lookLegs"),
            "lookFeet": self._color_of("lookFeet"),
            "lookAddons": (1 if self.addon1_check.isChecked() else 0)
            | (2 if self.addon2_check.isChecked() else 0),
            "lookMount": self._mount_id(),
        }

    def _color_of(self, target: str) -> int:
        return int(getattr(self, f"_color_{target}", 0) or 0)

    def _mount_id(self) -> int:
        if not self.mount_check.isChecked():
            return 0
        current = self.mount_list.currentItem()
        if current is None:
            return 0
        try:
            return int(current.data(Qt.UserRole) or 0)
        except (TypeError, ValueError):
            return 0

    def _set_gender(self, gender: str) -> None:
        self._gender = gender
        self.gender_male_button.setChecked(gender == "male")
        self.gender_female_button.setChecked(gender == "female")
        current = next(
            (entry for entry in self._outfits if entry["lookType"] == self.look_spin.value()),
            None,
        )
        if current is not None:
            equivalent = next(
                (
                    entry
                    for entry in self._outfits
                    if entry["gender"] == gender and entry["name"] == current["name"]
                ),
                None,
            )
            if equivalent is not None and equivalent["lookType"] != self.look_spin.value():
                self.look_spin.setValue(equivalent["lookType"])
        self._refresh_outfit_list()

    def _set_color_target(self, target: str) -> None:
        self._color_target = target
        self._update_color_ui()

    def _color_hex(self, color_id: int) -> str:
        for color in self._colors:
            if int(color["id"]) == int(color_id):
                return str(color["hex"])
        return "#ffffff"

    @staticmethod
    def _color_swatch_icon(hex_color: str) -> QIcon:
        """Puerto de <span className="color-target-swatch">: cuadrito de
        color de 14x14 antes del texto de cada pestaña Head/Body/Legs/Feet."""
        pixmap = QPixmap(14, 14)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        try:
            painter.setBrush(QColor(hex_color))
            painter.setPen(QColor(255, 255, 255, 60))
            painter.drawRoundedRect(0, 0, 13, 13, 3, 3)
        finally:
            painter.end()
        return QIcon(pixmap)

    def _update_color_ui(self) -> None:
        """Target buttons with live ids, selected swatch highlighted + readout."""
        labels = {"lookHead": "Head", "lookBody": "Body", "lookLegs": "Legs", "lookFeet": "Feet"}
        for key, button in self.color_target_buttons.items():
            color_id = self._color_of(key)
            button.setChecked(key == self._color_target)
            button.setText(f"{labels[key]} #{color_id}")
            button.setToolTip(f"{labels[key]} · {self._color_hex(color_id)}")
            button.setIcon(self._color_swatch_icon(self._color_hex(color_id)))
        active_id = self._color_of(self._color_target)
        for cell, color_id in self._swatch_cells:
            selected = color_id == active_id
            border = "3px solid #edcc7a" if selected else "1px solid #47402f"
            cell.setStyleSheet(
                f"QPushButton {{ background:{self._color_hex(color_id)}; border:{border}; "
                "border-radius:4px; min-width:28px; min-height:28px; padding:0; }"
                "QPushButton:hover { border:2px solid #edcc7a; }"
            )
        active_label = labels.get(self._color_target, self._color_target)
        self.color_readout.setText(f"{active_label} · #{active_id} · {self._color_hex(active_id)}")

    def _sync_outfit_selection(self) -> None:
        for row in range(self.outfit_list.count()):
            item = self.outfit_list.item(row)
            if item is None:
                continue
            try:
                matches = int(item.data(Qt.UserRole) or -1) == self.look_spin.value()
            except (TypeError, ValueError):
                matches = False
            if matches:
                self.outfit_list.setCurrentRow(row)
                return
        self.outfit_list.clearSelection()

    def _pick_color(self, color_id: int) -> None:
        setattr(self, f"_color_{self._color_target}", int(color_id))
        self._update_color_ui()
        self._refresh_preview()

    def _randomize_colors(self) -> None:
        for target in ("lookHead", "lookBody", "lookLegs", "lookFeet"):
            setattr(self, f"_color_{target}", random.randint(0, max(0, len(self._colors) - 1)))
        self._update_color_ui()
        self._refresh_preview()

    def _randomize_full(self) -> None:
        pool = [entry for entry in self._outfits if entry["gender"] == self._gender] or self._outfits
        if pool:
            self.look_spin.setValue(random.choice(pool)["lookType"])
        self._randomize_colors()
        self.addon1_check.setChecked(random.choice([True, False]))
        self.addon2_check.setChecked(random.choice([True, False]))

    def _refresh_outfit_list(self) -> None:
        term = self.outfit_search.text().casefold()
        self.outfit_list.clear()
        for entry in self._outfits:
            if entry["gender"] != self._gender:
                continue
            if term and term not in entry["name"].casefold() and term not in str(entry["lookType"]):
                continue
            row = QListWidgetItem(f"{entry['name']}  #{entry['lookType']}", self.outfit_list)
            row.setData(Qt.UserRole, entry["lookType"])
            if entry["lookType"] == self.look_spin.value():
                self.outfit_list.setCurrentItem(row)

    def _on_outfit_picked(self, item: QListWidgetItem) -> None:
        try:
            self.look_spin.setValue(int(item.data(Qt.UserRole) or 0))
        except (TypeError, ValueError):
            pass

    def _on_mount_toggled(self) -> None:
        checked = self.mount_check.isChecked()
        self.mount_search.setVisible(checked)
        self.mount_list.setVisible(checked)
        self._refresh_mount_list(keep_id=self._mount_id())
        self._refresh_preview()

    def _refresh_mount_list(self, keep_id: int = 0) -> None:
        term = self.mount_search.text().casefold()
        self.mount_list.clear()
        if not self.mount_check.isChecked():
            return
        for entry in self._mounts:
            if term and term not in entry["name"].casefold() and term not in str(entry["clientId"]):
                continue
            row = QListWidgetItem(f"{entry['name']}  #{entry['clientId']}", self.mount_list)
            row.setData(Qt.UserRole, entry["clientId"])
            if keep_id and entry["clientId"] == keep_id:
                self.mount_list.setCurrentItem(row)

    def _on_mount_picked(self, _item: QListWidgetItem) -> None:
        self._refresh_preview()

    def _renderer_or_none(self):
        if self._renderer is not None:
            return self._renderer
        try:
            from workspace_core.rendering.tile_renderer import create_tile_renderer

            self._renderer = create_tile_renderer(None)
            return self._renderer
        except Exception as exc:  # noqa: BLE001 - preview degrades to placeholder
            logger.warning("NPC_MAKER_PREVIEW_UNAVAILABLE %s", exc)
            self.preview_hint.setText("Preview unavailable: configure the client assets first.")
            return None

    def _refresh_preview(self) -> None:
        state = self._outfit_state()
        self.preview_meta.setText(
            f"look {state['lookType']} · addons {state['lookAddons']}"
            + (f" · mount {state['lookMount']}" if state["lookMount"] else "")
        )
        self._sync_outfit_selection()
        renderer = self._renderer_or_none()
        if renderer is None:
            return
        try:
            if state["lookMount"]:
                pixmap, hint = self._render_mounted_preview(renderer, state)
            else:
                pixmap, hint = self._render_rider_preview(renderer, state)
            if pixmap is None or pixmap.isNull():
                self.preview_label.setText("👤")
                self.preview_hint.setText(hint)
                return
            scaled = pixmap.scaled(
                pixmap.width() * 3, pixmap.height() * 3,
                Qt.KeepAspectRatio, Qt.FastTransformation,
            )
            self.preview_label.setPixmap(scaled)
            self.preview_hint.setText(hint)
        except Exception as exc:  # noqa: BLE001 - preview must never break the HUD
            logger.warning("NPC_MAKER_PREVIEW_FAILED %s", exc)
            self.preview_label.setText("👤")

    def _render_rider_preview(self, renderer, state: dict) -> tuple[QPixmap | None, str]:
        from workspace_core.interfaces import TileCoord, TileStack
        from workspace_core.rendering.render_context import RenderContext

        creature = {
            "looktype": state["lookType"],
            "addon": state["lookAddons"],
            "head": state["lookHead"],
            "body": state["lookBody"],
            "legs": state["lookLegs"],
            "feet": state["lookFeet"],
            "direction": 2,
        }
        result = renderer.render(TileStack(coord=TileCoord(0, 0, 7), creature=creature), RenderContext())
        if result.pixmap is None or result.pixmap.isNull():
            return None, f"No client art for lookType {state['lookType']}."
        return result.pixmap, ""

    def _render_mounted_preview(self, renderer, state: dict) -> tuple[QPixmap | None, str]:
        """Rider on mount, same screen anchor (RME BlitCreature parity).

        Mount cell (south, animated) plus rider cells in the mounted pose
        (pattern_z=1 when the outfit has depth, i.e. the sitting variant —
        LegacyX 1.12.5 Z-rule), composited bottom-center aligned.
        """
        from workspace_core.rendering.creature_look import CreatureLook

        mount_app = renderer.appearance_resolver.resolve_category(state["lookMount"], 2)
        rider_app = renderer.appearance_resolver.resolve_category(state["lookType"], 2)
        if mount_app is None or rider_app is None:
            return None, "No client art for this look/mount pair."
        seed = 0
        direction = 2
        mount_frame = renderer.animation_resolver.frame_at(mount_app, 0, seed)
        mount_pixmap = None
        for sprite_id in renderer.sprite_resolver.all_layer_sprite_ids(
            mount_app, mount_frame, direction, 0, 0
        ):
            candidate = renderer.sprite_resolver.resolve_pixmap(sprite_id)
            if candidate is not None and not candidate.isNull():
                mount_pixmap = candidate
                break
        if mount_pixmap is None:
            return None, f"No client art for mount {state['lookMount']}."
        look = CreatureLook(
            look_type=state["lookType"],
            addon=state["lookAddons"],
            head=state["lookHead"],
            body=state["lookBody"],
            legs=state["lookLegs"],
            feet=state["lookFeet"],
        )
        rider_depth = max(1, int(rider_app.pattern_z or 1))
        rider_z = 1 if rider_depth > 1 else 0
        rider_frame = renderer.animation_resolver.frame_at(
            rider_app, 0, seed + rider_app.appearance_id * 17
        )
        rows = [0]
        pattern_y = max(1, int(rider_app.pattern_y or 1))
        for row in range(1, pattern_y):
            if look.addon & (1 << (row - 1)):
                rows.append(row)
        layers = max(1, int(rider_app.layers or 1))
        sprite_ids: list[int] = []
        positions: list[int] = []
        for row in rows:
            for layer in range(layers):
                sprite_ids.extend(
                    renderer.sprite_resolver.sprite_ids_for_appearance(
                        rider_app, rider_frame, direction, row, rider_z, layer
                    )
                )
                positions.append(
                    renderer.sprite_resolver.sprite_position(
                        rider_app, rider_frame, direction, row, rider_z, layer
                    )
                )
        # Same combine as the map path (masks never drawn standalone).
        final_ids = renderer._outfit_command_sprites(rider_app, sprite_ids, positions, look)
        rider_cells: list[QPixmap] = []
        for sprite_id in final_ids:
            pixmap = renderer._outfit_overrides.get(sprite_id)
            if pixmap is None:
                pixmap = renderer.sprite_resolver.resolve_pixmap(sprite_id)
            if pixmap is not None and not pixmap.isNull():
                rider_cells.append(pixmap)
        if not rider_cells:
            return None, f"No client art for lookType {state['lookType']}."
        rider_canvas = self._stack_same_anchor(rider_cells)
        canvas = self._stack_same_anchor([mount_pixmap, rider_canvas])
        return canvas, "Mounted preview (mount + sitting pose)."

    @staticmethod
    def _stack_same_anchor(pixmaps: list[QPixmap]) -> QPixmap:
        """Composite pixmaps sharing one screen anchor (bottom-center)."""
        width = max(pixmap.width() for pixmap in pixmaps)
        height = max(pixmap.height() for pixmap in pixmaps)
        canvas = QPixmap(max(1, width), max(1, height))
        canvas.fill(Qt.transparent)
        painter = QPainter(canvas)
        try:
            for pixmap in pixmaps:
                painter.drawPixmap(
                    (width - pixmap.width()) // 2, height - pixmap.height(), pixmap
                )
        finally:
            painter.end()
        return canvas

    # --------------------------------------------------------------------- npc
    def _collect(self) -> NpcData:
        outfit = self._outfit_state()
        shop = []
        for row in range(self.shop_list.count()):
            data = self.shop_list.item(row).data(Qt.UserRole) or {}
            shop.append(
                NpcShopItem(
                    id=int(data.get("id", 0) or 0),
                    name=str(data.get("name", "") or ""),
                    buy=data.get("buy"),
                    sell=data.get("sell"),
                    count=max(1, int(data.get("count", 1) or 1)),
                )
            )
        keywords = []
        for row in range(self.keyword_list.count()):
            data = self.keyword_list.item(row).data(Qt.UserRole) or {}
            keywords.append(
                NpcKeyword(
                    keyword=str(data.get("keyword", "") or ""),
                    response=str(data.get("response", "") or ""),
                )
            )
        return NpcData(
            name=self.name_edit.text().strip(),
            health=self.health_spin.value(),
            maxHealth=self.max_health_spin.value(),
            walkInterval=self.walk_interval_spin.value(),
            walkRadius=self.walk_radius_spin.value(),
            speed=self.speed_spin.value(),
            floorChange=self.floor_change_check.isChecked(),
            outfit=type(self._npc.outfit)(**outfit),
            messages=type(self._npc.messages)(
                greet=self.message_edits["greet"].toPlainText(),
                farewell=self.message_edits["farewell"].toPlainText(),
                walkaway=self.message_edits["walkaway"].toPlainText(),
                sell=self.message_edits["sell"].toPlainText(),
            ),
            shop=shop,
            keywords=keywords,
        )

    def _apply_npc(self, npc: NpcData) -> None:
        self._npc = npc
        self.name_edit.setText(npc.name)
        self.health_spin.setValue(npc.health)
        self.max_health_spin.setValue(npc.maxHealth)
        self.walk_interval_spin.setValue(npc.walkInterval)
        self.walk_radius_spin.setValue(npc.walkRadius)
        self.speed_spin.setValue(npc.speed)
        self.floor_change_check.setChecked(npc.floorChange)
        self.look_spin.setValue(npc.outfit.lookType)
        for target in ("lookHead", "lookBody", "lookLegs", "lookFeet"):
            setattr(self, f"_color_{target}", int(getattr(npc.outfit, target)))
        self.addon1_check.setChecked(bool(npc.outfit.lookAddons & 1))
        self.addon2_check.setChecked(bool(npc.outfit.lookAddons & 2))
        self.mount_check.setChecked(npc.outfit.lookMount > 0)
        for key, edit in self.message_edits.items():
            edit.setPlainText(getattr(npc.messages, key))
        self.shop_list.clear()
        for item in npc.shop:
            self._append_shop_row(item.id, item.name, item.buy, item.sell, item.count)
        self.keyword_list.clear()
        for keyword in npc.keywords:
            self._append_keyword_row(keyword.keyword, keyword.response)
        self._refresh_mount_list(keep_id=npc.outfit.lookMount)
        self._refresh_outfit_list()
        self._update_color_ui()
        self._refresh_preview()
        self._refresh_lua_view()

    # -------------------------------------------------------------------- shop
    def _refresh_shop_suggestions(self) -> None:
        term = self.shop_search.text().strip().casefold()
        self.shop_suggestions.clear()
        self._shop_selected = None
        if len(term) < 2:
            return
        shown = 0
        for entry in self._shop_catalog:
            if term in entry["name"].casefold() or term in str(entry["id"]):
                row = QListWidgetItem(f"{entry['name']}  #{entry['id']}", self.shop_suggestions)
                row.setData(Qt.UserRole, entry)
                shown += 1
                if shown >= 12:
                    break

    def _on_shop_suggestion(self, item: QListWidgetItem) -> None:
        entry = item.data(Qt.UserRole) or {}
        self._shop_selected = {"id": entry.get("id"), "name": entry.get("name")}
        self.shop_search.setText(f"{entry.get('name')} (#{entry.get('id')})")

    def _parse_price(self, text: str) -> int | None:
        text = text.strip()
        if not text:
            return None
        try:
            value = int(text)
        except ValueError:
            return None
        return max(0, value)

    def _appearance_missing(self, item_id: int) -> bool:
        try:
            from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
            from workspace_core.rendering.appearance_provider import AppearanceProvider

            path = resolve_appearances_file(resolve_asset_root())
            if path is None:
                return False
            return not AppearanceProvider(path).has(item_id, 1)
        except Exception:
            return False

    def _add_shop_item(self) -> None:
        if not self._shop_selected:
            self.shop_notice.setText("⚠️ Select a valid item first.")
            return
        buy = self._parse_price(self.shop_buy.text())
        sell = self._parse_price(self.shop_sell.text())
        if buy is None and sell is None:
            self.shop_notice.setText("⚠️ Enter a buy and/or sell price.")
            return
        item_id = int(self._shop_selected["id"])
        self._append_shop_row(
            item_id, self._shop_selected["name"], buy, sell, self.shop_count.value()
        )
        self._shop_selected = None
        self.shop_search.clear()
        self.shop_buy.clear()
        self.shop_sell.clear()
        self.shop_count.setValue(1)
        if self._appearance_missing(item_id):
            self.shop_notice.setText(f"⚠️ Item #{item_id} has no appearance in the loaded client.")
        else:
            self.shop_notice.setText("✅ Item added to the shop.")

    def _append_shop_row(
        self, item_id: int, name: str, buy: int | None, sell: int | None, count: int
    ) -> None:
        text = f"{name} #{item_id}"
        if buy is not None:
            text += f"  buy:{buy}"
        if sell is not None:
            text += f"  sell:{sell}"
        if count and int(count) > 1:
            text += f"  x{count}"
        row = QListWidgetItem(text, self.shop_list)
        row.setData(Qt.UserRole, {"id": item_id, "name": name, "buy": buy, "sell": sell, "count": count})

    def _remove_shop_item(self) -> None:
        row = self.shop_list.currentRow()
        if row >= 0:
            self.shop_list.takeItem(row)

    # ---------------------------------------------------------------- keywords
    def _add_keyword(self) -> None:
        keyword = self.keyword_edit.text().strip().lower()
        response = self.keyword_response.text().strip()
        if not keyword:
            self.keyword_notice.setText("⚠️ Enter a keyword.")
            return
        if not response:
            self.keyword_notice.setText("⚠️ Enter a response.")
            return
        for row in range(self.keyword_list.count()):
            data = self.keyword_list.item(row).data(Qt.UserRole) or {}
            if str(data.get("keyword", "")) == keyword:
                self.keyword_notice.setText("⚠️ That keyword already exists.")
                return
        self._append_keyword_row(keyword, response)
        self.keyword_edit.clear()
        self.keyword_response.clear()
        self.keyword_notice.setText("✅ Keyword added.")

    def _append_keyword_row(self, keyword: str, response: str) -> None:
        row = QListWidgetItem(f"{keyword}  →  {response}", self.keyword_list)
        row.setData(Qt.UserRole, {"keyword": keyword, "response": response})

    def _remove_keyword(self) -> None:
        row = self.keyword_list.currentRow()
        if row >= 0:
            self.keyword_list.takeItem(row)

    # ----------------------------------------------------------------- export
    def _on_tab_changed(self, index: int) -> None:
        if self.tabs.tabText(index).endswith("Preview"):
            self._refresh_lua_view()
        elif self.tabs.tabText(index).endswith("Outfit"):
            self._refresh_preview()

    def _refresh_lua_view(self) -> None:
        self.lua_view.setPlainText(generate_npc_lua(self._collect()))

    def _copy_lua(self) -> None:
        clipboard = QApplication.clipboard()
        if clipboard is None:
            return
        self._refresh_lua_view()
        clipboard.setText(self.lua_view.toPlainText())
        self._notice("✓ Lua copied to the clipboard.")

    def export_lua(self) -> None:
        npc = self._collect()
        filename, _selected = QFileDialog.getSaveFileName(
            self, "Export NPC Lua", npc_lua_filename(npc.name), "Lua scripts (*.lua)"
        )
        if not filename:
            return
        try:
            with open(filename, "w", encoding="utf-8") as handle:
                handle.write(generate_npc_lua(npc))
        except OSError as exc:
            self._notice(f"⚠️ Could not write file: {exc}", ok=False)
            return
        self._notice(f"✓ Exported {filename}.")

    def export_json(self) -> None:
        npc = self._collect()
        filename, _selected = QFileDialog.getSaveFileName(
            self, "Export NPC JSON", f"{npc.name or 'npc'}.json", "JSON files (*.json)"
        )
        if not filename:
            return
        try:
            with open(filename, "w", encoding="utf-8") as handle:
                handle.write(npc_to_json(npc))
        except OSError as exc:
            self._notice(f"⚠️ Could not write file: {exc}", ok=False)
            return
        self._notice(f"✓ Exported {filename}.")

    def import_json(self) -> None:
        filename, _selected = QFileDialog.getOpenFileName(
            self, "Import NPC JSON", "", "JSON files (*.json)"
        )
        if not filename:
            return
        try:
            with open(filename, encoding="utf-8") as handle:
                npc = npc_from_json(handle.read())
        except (OSError, ValueError) as exc:
            self._notice(f"⚠️ Import failed: {exc}", ok=False)
            return
        self._apply_npc(npc)
        self._notice(f"✓ Imported {filename}.")
