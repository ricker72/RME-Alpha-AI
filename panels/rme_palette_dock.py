from __future__ import annotations

from pathlib import Path
import sys
from typing import Any
import xml.etree.ElementTree as ET

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDockWidget,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from panels.metadata_records_panel import _RecordDialog
from widgets.brush_state import BrushState
from i18n import tr
from widgets.sprite_pixmap import pixmap_from_sprite_ref
from workspace_core.editor.palette_models import ALL_RAW_TILESET_ID, PaletteCategory
from workspace_core.xml_guard import XmlGuardError, read_xml_guarded


# Zones-import policy (shared files): guarded parse plus per-record ranges.
# Bounds mirror the OTBM contract (OtbmRootHeader 1..2048, floors 0..15).
MAX_ZONE_IMPORT_BYTES = 2 * 1024 * 1024
MAX_ZONE_IMPORT_RECORDS = 5000
MAX_ZONE_NAME_CHARS = 64
MAP_MAX_XY = 2048
MAP_MAX_Z = 15


def _sanitize_zone_import(node: ET.Element) -> dict[str, Any] | None:
    """Validate one imported <zone> record; None when it must be rejected.

    Fail-closed per record (a hostile zones file cannot smuggle absurd
    coordinates or megabyte names into shared map metadata); the import
    itself continues with the remaining records.
    """
    try:
        record_id = int(node.get("id", "0") or 0)
    except (TypeError, ValueError):
        return None
    if record_id < 0:
        return None
    name = str(node.get("name", "") or "").strip()[:MAX_ZONE_NAME_CHARS].strip()
    if not name:
        return None
    pos = node.find("position")
    try:
        x = int(pos.get("x", "0")) if pos is not None else 0
        y = int(pos.get("y", "0")) if pos is not None else 0
        z = int(pos.get("z", "7")) if pos is not None else 7
    except (TypeError, ValueError, AttributeError):
        return None
    if not (0 <= x <= MAP_MAX_XY and 0 <= y <= MAP_MAX_XY and 0 <= z <= MAP_MAX_Z):
        return None
    return {"id": record_id, "name": name, "x": x, "y": y, "z": z}


RME_PALETTE_NAMES: tuple[str, ...] = (
    "Terrain Palette",
    "Doodad Palette",
    "Item Palette",
    "House Palette",
    "Waypoint Palette",
    "Zone Palette",
    "Monster Palette",
    "Npc Palette",
    "RAW Palette",
)

PAGE_IDS = {
    "Terrain Palette": "terrain",
    "Doodad Palette": "doodad",
    "Item Palette": "items",
    "House Palette": "houses",
    "Waypoint Palette": "waypoints",
    "Zone Palette": "zones",
    "Monster Palette": "creatures",
    "Npc Palette": "npc",
    "RAW Palette": "raw",
}

# Tileset curado por versión con los items nuevos del pack (ver
# resources/data-<tag>/tilesets/new_items.xml). Siempre se muestra en
# forma de lista: preview + id + nombre (o solo preview + id).
NEW_ITEMS_TILESET_ID = "raw:new-items"


def is_new_items_tileset(tileset: object) -> bool:
    """True para los Tilesets curados New Items / New - <categoría>.

    Viven en las páginas raw/items con slug `new-...` (p. ej.
    `raw:new-items`, `items:new-weapons`) y siempre se muestran en lista.
    """
    ident = str(getattr(tileset, "id", "") or "")
    page, _, slug = ident.partition(":")
    return page in {"raw", "items"} and slug.startswith("new-")

CATALOG_PAGES = {"Terrain Palette", "Doodad Palette", "Item Palette", "RAW Palette"}
SIZE_PAGES = CATALOG_PAGES | {"House Palette"}
DOODAD_THICKNESS = (1, 2, 3, 5, 8, 13, 23, 35, 50, 80)
BRUSH_SIZE_ICON_INDEX = {1: 1, 2: 2, 3: 3, 5: 4, 7: 5, 9: 6, 12: 7}

# Paletas con vista lista Preview + ID-Nombre (paridad RME en lectura).
LIST_VIEW_PAGES = {"Item Palette", "RAW Palette"}

# Vista inicial por página de catálogo: RAW arranca en lista como el
# BrushListBox de Remere; el resto en iconos con toggle disponible.
DEFAULT_CATALOG_VIEWS = {"RAW Palette": "list"}

_overlay_names_cache: dict[str, tuple[float, int, dict[int, str]]] = {}
_appearance_provider_cache: dict[str, Any] = {}


def overlay_item_names() -> dict[int, str]:
    """Nombres id->name de los items.xml por versión (data-<tag>/ raíz).

    Cacheado por ruta+mtime: el sync invalida solo. Sin base → {}.
    Si data-<tag>/items.xml aún no existe se lee el vendor Canary
    data-<tag>/items/items.xml (ya no hay dirs materials-<tag>).
    """
    from workspace_core.asset_versions import _workspace_resources
    from workspace_core.material_sync.items_sync import parse_canary_items

    merged: dict[int, str] = {}
    try:
        bases = [p for p in _workspace_resources().iterdir() if p.is_dir()]
    except OSError:
        return merged
    candidates: list[Path] = []
    for base in sorted(bases, key=lambda p: p.name):
        if not base.name.startswith("data-"):
            continue
        candidate = base / "items.xml"
        if not candidate.is_file():
            candidate = base / "items" / "items.xml"
        if candidate.is_file():
            candidates.append(candidate)
    for candidate in candidates:
        key = str(candidate)
        try:
            stat = candidate.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
        except OSError:
            continue
        cached = _overlay_names_cache.get(key)
        if cached is not None and cached[0] == stamp[0] and cached[1] == stamp[1]:
            names = cached[2]
        else:
            try:
                doc = parse_canary_items(candidate)
            except Exception:
                continue
            names = {i: e.attrs.get("name", "").strip()
                     for i, e in doc.entries.items() if e.attrs.get("name", "").strip()}
            _overlay_names_cache[key] = (stamp[0], stamp[1], names)
        for item_id, name in names.items():
            merged.setdefault(item_id, name)
    return merged


def clear_overlay_name_cache() -> None:
    """Invalida el caché de nombres (tras Confirmar en el sincronizador)."""
    _overlay_names_cache.clear()
    _appearance_provider_cache.clear()


def appearance_display_name(item_id: int) -> str:
    """Nombre del .dat para un id ('' si ausente); provider cacheado."""
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
        from workspace_core.rendering.appearance_provider import AppearanceProvider

        path = resolve_appearances_file(resolve_asset_root())
        if path is None:
            return ""
        key = str(path)
        provider = _appearance_provider_cache.get(key)
        if provider is None:
            provider = AppearanceProvider(path)
            _appearance_provider_cache[key] = provider
        appearance = provider.get(int(item_id), 1)
        flags = getattr(appearance, "flags", None) or {}
        return str(flags.get("name") or "").strip()
    except Exception:
        return ""


def format_palette_label(item_id: int | None, name: str) -> str:
    """'ID - Nombre' de la vista lista (paridad RME en lectura)."""
    label = (name or "").strip()
    if item_id is None:
        return label or "—"
    return f"{item_id} - {label}" if label else f"{item_id}"


def item_display_name(item_id: int | None, fallback: str = "") -> str:
    """Nombre overlay → .dat → fallback (nunca inventa)."""
    if item_id is None:
        return (fallback or "").strip()
    name = overlay_item_names().get(int(item_id), "")
    if not name:
        name = appearance_display_name(int(item_id))
    return name or (fallback or "").strip()


def _modern_brush_icon(name: str, *, small: bool = False) -> QIcon:
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
    suffix = "_small" if small else ""
    path = root / "resources" / "modern_brushes" / "brushes" / f"{name}{suffix}.png"
    return QIcon(str(path)) if path.is_file() else QIcon()


class RmePaletteDock(QDockWidget):
    """Canary/RME palette window with page-specific behavior."""

    def __init__(self, services: Any, brush_state: BrushState, parent: QWidget | None = None) -> None:
        super().__init__("Terrain Palette", parent)
        self.setObjectName("dock_rme_palette")
        self.setAllowedAreas(Qt.LeftDockWidgetArea | Qt.RightDockWidgetArea)
        self.setMinimumWidth(250)
        self.setMaximumWidth(420)
        self._services = services
        self._brush_state = brush_state
        self.palette_tabs: dict[str, QWidget] = {}
        self._palette_page_placeholders: dict[str, QWidget] = {}
        self._catalog_controls: dict[str, dict[str, Any]] = {}
        self._icon_generation = 0
        self._pending_icons: list[tuple[int, str, int, Any]] = []
        self._page_brush_sizes = {name: 1 for name in SIZE_PAGES}
        self._selected_entry_ids: dict[str, str] = {}
        self._current_palette = "Terrain Palette"
        self._icon_timer = QTimer(self)
        self._icon_timer.setInterval(0)
        self._icon_timer.timeout.connect(self._render_next_icon)
        # Previews animados (paridad RME): item key -> frames QIcon. Un solo
        # timer por dock avanza los iconos visibles con >1 frame.
        self._anim_icons: dict[int, tuple] = {}
        self._anim_cycle = 0
        self._last_catalog_page: str | None = None
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(150)
        self._anim_timer.timeout.connect(self._advance_palette_animation)

        container = QWidget(self)
        container.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Expanding)
        layout = QVBoxLayout(container)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(3)
        self.palette_selector = QComboBox(container)
        self.palette_selector.setObjectName("rme_palette_selector")
        self.palette_selector.addItems(RME_PALETTE_NAMES)
        layout.addWidget(self.palette_selector)

        self.palette_stack = QStackedWidget(container)
        self.palette_stack.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        for index, name in enumerate(RME_PALETTE_NAMES):
            # Building every palette here eagerly parses catalogs and creates
            # hundreds of Qt controls before the main window can be shown.
            # Keep only the initial page hot; the other pages are materialized
            # when the user selects them.
            page = self._make_palette_page(name) if index == 0 else QWidget(self.palette_stack)
            self.palette_tabs[name] = page
            if index != 0:
                self._palette_page_placeholders[name] = page
            self.palette_stack.addWidget(page)
        self.palette_scroll = QScrollArea(container)
        self.palette_scroll.setFrameShape(QScrollArea.NoFrame)
        self.palette_scroll.setWidgetResizable(True)
        self.palette_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.palette_scroll.setWidget(self.palette_stack)
        self.palette_scroll.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        layout.addWidget(self.palette_scroll, 1)

        self.tools_group = self._make_tool_controls(container)
        self.thickness_group = self._make_thickness_controls(container)
        self.size_group = self._make_brush_size_controls(container)
        for fixed_group in (self.tools_group, self.thickness_group, self.size_group):
            fixed_group.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        layout.addWidget(self.tools_group)
        layout.addWidget(self.thickness_group)
        layout.addWidget(self.size_group)
        self.palette_selector.currentIndexChanged.connect(self._on_palette_changed)
        self.setWidget(container)
        self._on_palette_changed(0)

    def palette_names(self) -> tuple[str, ...]:
        return RME_PALETTE_NAMES

    def terrain_category_names(self) -> tuple[str, ...]:
        combo = self._catalog_controls["Terrain Palette"]["combo"]
        return tuple(combo.itemText(index) for index in range(combo.count()))

    def select_palette(self, name: str) -> None:
        if name in RME_PALETTE_NAMES:
            self._ensure_palette_page(name)
            self.palette_selector.setCurrentIndex(RME_PALETTE_NAMES.index(name))
            self.show()
            self.raise_()

    def select_raw_entry(self, entry: Any) -> bool:
        return self._show_catalog_entry("RAW Palette", entry)

    def select_ground_entry(self, entry: Any) -> bool:
        return self._show_catalog_entry("Terrain Palette", entry)

    def select_material_entry(self, entry: Any) -> bool:
        palette_by_category = {
            "terrain": "Terrain Palette",
            "doodad": "Doodad Palette",
            "items": "Item Palette",
            "raw": "RAW Palette",
        }
        palette_name = palette_by_category.get(str(getattr(entry, "category", "")).casefold())
        if palette_name is None:
            brush_type = str(getattr(entry, "brush_type", "")).casefold()
            if brush_type == "doodad":
                palette_name = "Doodad Palette"
            elif brush_type in {"item", "table", "carpet"}:
                palette_name = "Item Palette"
            else:
                palette_name = "Terrain Palette"
        return self._show_catalog_entry(palette_name, entry)

    def _show_catalog_entry(self, palette_name: str, entry: Any) -> bool:
        """Reveal and activate an entry selected from the field menu."""
        if entry is None or palette_name not in RME_PALETTE_NAMES:
            return False
        # RME calls SelectPage(TILESET_RAW) from OnSelectRAWBrush
        # (map_display.cpp:2350-2362, palette_window.cpp:371-374,412-415).
        # Catalog pages are lazy here (see __init__), so materialize the
        # target page before looking up its tileset combo.
        self._ensure_palette_page(palette_name)
        if palette_name not in self._catalog_controls:
            return False
        controls = self._catalog_controls[palette_name]
        target_index = next(
            (
                index
                for index in range(controls["combo"].count())
                if getattr(controls["combo"].itemData(index), "id", None) == entry.tileset
            ),
            -1,
        )
        if target_index < 0 and palette_name == "RAW Palette":
            # A raw definition may live in items:*/doodad:*/terrain:* tilesets
            # (brush_database.py entries_for_tileset). RME always reveals it in
            # TILESET_RAW, so fall back to the aggregate RAW tileset.
            target_index = next(
                (
                    index
                    for index in range(controls["combo"].count())
                    if getattr(controls["combo"].itemData(index), "id", None) == ALL_RAW_TILESET_ID
                ),
                -1,
            )
        if target_index < 0:
            return False
        self._selected_entry_ids[palette_name] = entry.id
        controls["combo"].blockSignals(True)
        controls["combo"].setCurrentIndex(target_index)
        controls["combo"].blockSignals(False)
        already_visible = self._current_palette == palette_name
        self.select_palette(palette_name)
        if already_visible:
            self._activate_catalog(palette_name)
        return True

    def activate_initial_page(self) -> None:
        self._activate_catalog("Terrain Palette")

    def refresh_document_state(self) -> None:
        if hasattr(self, "house_list"):
            self._refresh_house_page()
        if hasattr(self, "waypoint_list"):
            self._refresh_waypoint_page()
        if hasattr(self, "zone_list"):
            self._refresh_zone_page()
        for name in ("Monster Palette", "Npc Palette"):
            if name in self._catalog_controls:
                self._refresh_creature_page(name)

    def _ensure_palette_page(self, name: str) -> None:
        placeholder = self._palette_page_placeholders.pop(name, None)
        if placeholder is None:
            return
        index = RME_PALETTE_NAMES.index(name)
        page = self._make_palette_page(name)
        self.palette_stack.removeWidget(placeholder)
        placeholder.deleteLater()
        self.palette_stack.insertWidget(index, page)
        self.palette_tabs[name] = page

    def _make_palette_page(self, name: str) -> QWidget:
        if name in CATALOG_PAGES:
            return self._make_catalog_page(name)
        if name == "House Palette":
            return self._make_house_page()
        if name == "Waypoint Palette":
            return self._make_waypoint_page()
        if name == "Zone Palette":
            return self._make_zone_page()
        return self._make_creature_page(name)

    def _make_catalog_page(self, name: str) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(3)
        group = QGroupBox(tr("tileset"), page)
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(4, 4, 4, 4)
        combo = QComboBox(group)
        grid = QListWidget(group)
        grid.setObjectName(f"{PAGE_IDS[name]}_material_grid")
        grid.setViewMode(QListWidget.IconMode)
        grid.setMovement(QListWidget.Static)
        grid.setResizeMode(QListWidget.Adjust)
        grid.setIconSize(QSize(32, 32))
        grid.setGridSize(QSize(45, 45))
        grid.setMaximumWidth(255)
        grid.setMinimumHeight(225)
        grid.setSpacing(0)
        grid.setWordWrap(False)
        grid.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        group_layout.addWidget(combo)
        group_layout.addWidget(grid, 1)
        layout.addWidget(group, 1)
        nav = QHBoxLayout()
        previous = QPushButton("<-", page)
        current = QSpinBox(page)
        current.setMinimum(1)
        current.setButtonSymbols(QSpinBox.NoButtons)
        current.setFixedWidth(42)
        count = QLabel("/1", page)
        next_button = QPushButton("->", page)
        nav.addWidget(previous, 1)
        nav.addSpacing(8)
        nav.addWidget(current)
        nav.addWidget(count)
        nav.addSpacing(8)
        nav.addWidget(next_button, 1)
        if name in LIST_VIEW_PAGES:
            view_toggle = QPushButton("☰", page)
            view_toggle.setCheckable(True)
            view_toggle.setToolTip(tr("palette_view_list"))
            view_toggle.setFixedWidth(30)
            nav.addWidget(view_toggle)
        else:
            view_toggle = None
        layout.addLayout(nav)
        controls = {
            "combo": combo, "grid": grid, "previous": previous, "current": current,
            "count": count, "next": next_button, "page": 0, "entries": [], "tilesets": [],
            # RME parity: the RAW palette reads as a list ("id - name" rows
            # like Remere's BrushListBox); icons stay one toggle away.
            "view": DEFAULT_CATALOG_VIEWS.get(name, "icons"), "view_toggle": view_toggle,
        }
        if view_toggle is not None:
            view_toggle.toggled.connect(lambda checked, n=name: self._set_catalog_view(n, checked))
            if controls["view"] == "list":
                view_toggle.blockSignals(True)
                view_toggle.setChecked(True)
                view_toggle.setToolTip(tr("palette_view_icons"))
                view_toggle.blockSignals(False)
        self._catalog_controls[name] = controls
        combo.currentIndexChanged.connect(lambda _index, n=name: self._activate_catalog(n))
        grid.itemClicked.connect(lambda item, n=name: self._select_catalog_item(n, item))
        previous.clicked.connect(lambda _checked=False, n=name: self._change_catalog_page(n, -1))
        next_button.clicked.connect(lambda _checked=False, n=name: self._change_catalog_page(n, 1))
        current.valueChanged.connect(lambda value, n=name: self._set_catalog_page(n, value - 1))
        self._populate_catalog_tilesets(name)
        return page

    def _make_house_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 2, 4, 2)
        houses = QGroupBox(tr("houses"), page)
        body = QVBoxLayout(houses)
        self.house_town_combo = QComboBox(houses)
        self.house_list = QListWidget(houses)
        self.house_list.itemDoubleClicked.connect(lambda _item: self._edit_house())
        body.addWidget(self.house_town_combo)
        body.addWidget(self.house_list, 1)
        buttons = QHBoxLayout()
        for label, callback in (("Add", self._add_house), ("Edit", self._edit_house), ("Remove", self._remove_house)):
            button = QPushButton(label, houses)
            button.clicked.connect(callback)
            buttons.addWidget(button)
        body.addLayout(buttons)
        layout.addWidget(houses, 1)
        brushes = QGroupBox(tr("brushes"), page)
        brush_layout = QVBoxLayout(brushes)
        self.house_tiles_button = QPushButton(tr("house_tiles"), brushes)
        self.house_exit_button = QPushButton(tr("select_exit"), brushes)
        self.house_tiles_button.setCheckable(True)
        self.house_exit_button.setCheckable(True)
        group = QButtonGroup(brushes)
        group.setExclusive(True)
        group.addButton(self.house_tiles_button)
        group.addButton(self.house_exit_button)
        self.house_tiles_button.clicked.connect(lambda: self._set_semantic_brush("house"))
        self.house_exit_button.clicked.connect(lambda: self._set_semantic_brush("house-exit"))
        brush_layout.addWidget(self.house_tiles_button, alignment=Qt.AlignHCenter)
        brush_layout.addWidget(self.house_exit_button, alignment=Qt.AlignHCenter)
        layout.addWidget(brushes)
        self.house_town_combo.currentIndexChanged.connect(self._refresh_house_list)
        return page

    def _make_waypoint_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 2, 4, 2)
        group = QGroupBox(tr("waypoints"), page)
        body = QVBoxLayout(group)
        self.waypoint_list = QListWidget(group)
        self.waypoint_list.setEditTriggers(QListWidget.EditKeyPressed | QListWidget.SelectedClicked)
        self.waypoint_list.itemChanged.connect(self._rename_waypoint)
        self.waypoint_list.itemClicked.connect(self._select_waypoint)
        body.addWidget(self.waypoint_list, 1)
        buttons = QHBoxLayout()
        add = QPushButton(tr("add"), group)
        remove = QPushButton(tr("remove"), group)
        add.clicked.connect(self._add_waypoint)
        remove.clicked.connect(self._remove_waypoint)
        buttons.addWidget(add)
        buttons.addWidget(remove)
        body.addLayout(buttons)
        layout.addWidget(group, 1)
        return page

    def _make_zone_page(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 2, 4, 2)
        group = QGroupBox(tr("zones"), page)
        body = QVBoxLayout(group)
        self.zone_list = QListWidget(group)
        self.zone_list.setEditTriggers(QListWidget.EditKeyPressed | QListWidget.SelectedClicked)
        self.zone_list.itemChanged.connect(self._rename_zone)
        self.zone_list.itemClicked.connect(lambda _item: self._set_semantic_brush("zone"))
        body.addWidget(self.zone_list, 1)
        top = QHBoxLayout()
        add = QPushButton(tr("add"), group)
        remove = QPushButton(tr("remove"), group)
        add.clicked.connect(self._add_zone)
        remove.clicked.connect(self._remove_zone)
        top.addWidget(add)
        top.addWidget(remove)
        bottom = QHBoxLayout()
        imp = QPushButton(tr("import"), group)
        exp = QPushButton(tr("export"), group)
        imp.clicked.connect(self._import_zones)
        exp.clicked.connect(self._export_zones)
        bottom.addWidget(imp)
        bottom.addWidget(exp)
        body.addLayout(top)
        body.addLayout(bottom)
        layout.addWidget(group, 1)
        return page

    def _make_creature_page(self, name: str) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(4, 2, 4, 2)
        title = "Monsters" if name == "Monster Palette" else "NPCs"
        group = QGroupBox(title, page)
        body = QVBoxLayout(group)
        combo = QComboBox(group)
        search_row = QHBoxLayout()
        search = QLineEdit(group)
        search.setPlaceholderText("Search name")
        search_button = QPushButton(tr("search"), group)
        search_row.addWidget(search, 1)
        search_row.addWidget(search_button)
        listing = QListWidget(group)
        body.addWidget(combo)
        if name == "Monster Palette":
            body.addLayout(search_row)
        body.addWidget(listing, 1)
        options = QGroupBox(tr("brushes"), page)
        form = QFormLayout(options)
        entity_button = QPushButton(tr("place_monster") if name == "Monster Palette" else tr("place_npc"), options)
        spawn_button = QPushButton(tr("spawn_monster") if name == "Monster Palette" else tr("spawn_npc"), options)
        entity_button.setCheckable(True)
        spawn_button.setCheckable(True)
        button_group = QButtonGroup(options)
        button_group.setExclusive(True)
        button_group.addButton(entity_button)
        button_group.addButton(spawn_button)
        spawn_time = QSpinBox(options)
        spawn_time.setRange(0, 3600)
        spawn_time.setValue(60)
        spawn_size = QSpinBox(options)
        spawn_size.setRange(1, 50)
        spawn_size.setValue(1)
        form.addRow(entity_button, spawn_button)
        form.addRow("Spawn time", spawn_time)
        form.addRow("Spawn size", spawn_size)
        density = QSpinBox(options)
        # RME palette_monster.cpp declares this percentage control as 0..3600.
        density.setRange(0, 3600)
        density.setSuffix(" %")
        density.setValue(100)
        weight = QSpinBox(options)
        weight.setRange(0, 100)
        weight.setValue(10)
        if name == "Monster Palette":
            form.addRow("Spawn density", density)
            form.addRow("Default weight", weight)
        layout.addWidget(group, 1)
        layout.addWidget(options)
        self._catalog_controls[name] = {
            "combo": combo, "search": search, "list": listing, "entity": entity_button,
            "spawn": spawn_button, "time": spawn_time, "size": spawn_size,
            "density": density, "weight": weight,
        }
        search_button.clicked.connect(lambda _checked=False, n=name: self._refresh_creature_page(n))
        search.returnPressed.connect(lambda n=name: self._refresh_creature_page(n))
        listing.itemClicked.connect(lambda item, n=name: self._select_creature(n, item))
        entity_button.clicked.connect(lambda _checked=False, n=name: self._set_creature_mode(n, False))
        spawn_button.clicked.connect(lambda _checked=False, n=name: self._set_creature_mode(n, True))
        return page

    def _make_tool_controls(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox(tr("tools"), parent)
        layout = QVBoxLayout(group)
        layout.setContentsMargins(4, 4, 4, 4)
        rows = QVBoxLayout()
        definitions = (
            ("Border", "Optional Border Tool", "optional-border", "optional_border"),
            ("Erase", "Eraser", "eraser", "eraser"),
            ("PZ", "PZ Tool", "pz", "protection_zone"),
            ("No-PvP", "NO PVP Tool", "no-pvp", "no_pvp"),
            ("Logout", "No Logout Tool", "logout", "no_logout"),
            ("PvP", "PVP Zone Tool", "pvp", "pvp_zone"),
            ("Normal", "Normal Door Tool", "door-normal", "door_normal"),
            ("Locked", "Locked Door Tool", "door-locked", "door_locked"),
            ("Magic", "Magic Door Tool", "door-magic", "door_magic"),
            ("Quest", "Quest Door Tool", "door-quest", "door_quest"),
            ("Hatch", "Hatch Window Tool", "door-hatch", "window_hatch"),
            ("Window", "Window Tool", "window-normal", "window_normal"),
        )
        self.tool_buttons: dict[str, QToolButton] = {}
        exclusive = QButtonGroup(group)
        exclusive.setExclusive(True)
        for row_index in range(2):
            row = QHBoxLayout()
            row.setSpacing(6)
            for label, tooltip, tool, icon_name in definitions[row_index * 6:(row_index + 1) * 6]:
                button = QToolButton(group)
                button.setIcon(_modern_brush_icon(icon_name))
                button.setIconSize(QSize(32, 32))
                button.setToolTip(tooltip)
                button.setCheckable(True)
                button.setFixedSize(45, 45)
                button.clicked.connect(lambda _checked=False, value=tool: self._set_tool(value))
                row.addWidget(button)
                exclusive.addButton(button)
                self.tool_buttons[label] = button
            rows.addLayout(row)
        layout.addLayout(rows)
        return group

    def _make_thickness_controls(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox(tr("brush_thickness"), parent)
        layout = QVBoxLayout(group)
        self.thickness_enabled = QCheckBox("Use custom thickness", group)
        self.thickness_slider = QSlider(Qt.Horizontal, group)
        self.thickness_slider.setRange(1, 10)
        self.thickness_slider.setValue(5)
        self.thickness_enabled.toggled.connect(self._update_thickness)
        self.thickness_slider.valueChanged.connect(self._update_thickness)
        layout.addWidget(self.thickness_enabled)
        layout.addWidget(self.thickness_slider)
        return group

    def _make_brush_size_controls(self, parent: QWidget) -> QGroupBox:
        group = QGroupBox(tr("brush_size"), parent)
        layout = QVBoxLayout(group)
        top = QHBoxLayout()
        top.setSpacing(8)
        self.shape_buttons: dict[str, QToolButton] = {}
        shapes = QButtonGroup(group)
        shapes.setExclusive(True)
        for label, icon_name in (("Square", "rectangular_1"), ("Circle", "circular_1")):
            button = QToolButton(group)
            button.setIcon(_modern_brush_icon(icon_name))
            button.setIconSize(QSize(32, 32))
            button.setToolTip(f"{label} brush")
            button.setCheckable(True)
            button.setFixedSize(45, 45)
            button.clicked.connect(lambda _checked=False, value=label: self._set_shape(value))
            top.addWidget(button)
            shapes.addButton(button)
            self.shape_buttons[label] = button
        top.addStretch(1)
        self.brush_size_buttons: dict[int, QToolButton] = {}
        sizes = QButtonGroup(group)
        sizes.setExclusive(True)
        for size in (1, 2):
            button = self._size_button(group, size)
            top.addWidget(button)
            sizes.addButton(button)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        for size in (3, 5, 7, 9, 12):
            button = self._size_button(group, size)
            bottom.addWidget(button)
            sizes.addButton(button)
        bottom.addStretch(1)
        layout.addLayout(top)
        layout.addLayout(bottom)
        self.shape_buttons["Square"].setChecked(True)
        self.brush_size_buttons[1].setChecked(True)
        return group

    def _size_button(self, parent: QWidget, size: int) -> QToolButton:
        button = QToolButton(parent)
        icon_index = BRUSH_SIZE_ICON_INDEX[size]
        button.setIcon(_modern_brush_icon(f"rectangular_{icon_index}"))
        button.setIconSize(QSize(32, 32))
        button.setToolTip(f"Brush size {size}")
        button.setCheckable(True)
        button.setFixedSize(45, 45)
        button.clicked.connect(lambda _checked=False, value=size: self._set_brush_size(value))
        self.brush_size_buttons[size] = button
        return button

    def _populate_catalog_tilesets(self, name: str) -> None:
        controls = self._catalog_controls[name]
        controls["tilesets"] = self._services.editor.tileset_manager.tilesets_for_category(PAGE_IDS[name])
        combo = controls["combo"]
        combo.blockSignals(True)
        combo.clear()
        for tileset in controls["tilesets"]:
            combo.addItem(tileset.name, tileset)
        combo.blockSignals(False)

    def _activate_catalog(self, name: str) -> None:
        controls = self._catalog_controls[name]
        tileset = controls["combo"].currentData()
        if tileset is None:
            controls["grid"].clear()
            return
        if is_new_items_tileset(tileset) and name in LIST_VIEW_PAGES:
            # New Items siempre en lista (preview + id + nombre).
            controls["view"] = "list"
            toggle = controls.get("view_toggle")
            if toggle is not None:
                toggle.blockSignals(True)
                toggle.setChecked(True)
                toggle.setToolTip(tr("palette_view_icons"))
                toggle.blockSignals(False)
        category = PaletteCategory(PAGE_IDS[name], name.removesuffix(" Palette"), 0)
        # BrushState notifies the legacy palette adapters. Let those callbacks
        # run first, then make this RME palette selection authoritative.
        self._brush_state.set_category(category)
        self._brush_state.set_tileset(tileset)
        self._services.editor.palette_manager.select_category(category)
        self._services.editor.palette_manager.select_tileset(tileset)
        controls["entries"] = [entry for entry in self._services.editor.palette_manager.sprite_grid() if entry.enabled]
        controls["page"] = 0
        self._render_catalog_page(name)
        entries = controls["entries"]
        if entries:
            selected_id = self._selected_entry_ids.get(name)
            entry = next((candidate for candidate in entries if candidate.id == selected_id), entries[0])
            controls["page"] = entries.index(entry) // 30
            self._render_catalog_page(name)
            self._activate_catalog_entry(name, entry)

    def _set_catalog_view(self, name: str, list_mode: bool) -> None:
        """Alterna iconos/lista (lista solo en Item/RAW). Preview intacto."""
        controls = self._catalog_controls[name]
        controls["view"] = "list" if list_mode else "icons"
        toggle = controls.get("view_toggle")
        if toggle is not None:
            toggle.setToolTip(tr("palette_view_icons") if list_mode else tr("palette_view_list"))
        self._render_catalog_page(name)

    def _render_catalog_page(self, name: str) -> None:
        controls = self._catalog_controls[name]
        entries = controls["entries"]
        self._last_catalog_page = name
        total = max(1, (len(entries) + 29) // 30)
        controls["page"] = min(max(0, controls["page"]), total - 1)
        listing = controls["grid"]
        listing.clear()
        list_mode = controls.get("view") == "list" and name in LIST_VIEW_PAGES
        if list_mode:
            listing.setViewMode(QListWidget.ListMode)
            listing.setGridSize(QSize())
            listing.setSpacing(2)
        else:
            listing.setViewMode(QListWidget.IconMode)
            listing.setGridSize(QSize(45, 45))
            listing.setSpacing(0)
        self._icon_generation += 1
        generation = self._icon_generation
        start = controls["page"] * 30
        for entry in entries[start:start + 30]:
            if list_mode:
                key = self._entry_item_key(entry)
                text = format_palette_label(
                    key, item_display_name(key, getattr(entry, "name", "")))
                item = QListWidgetItem(text)
            else:
                item = QListWidgetItem("")
            item.setData(Qt.UserRole, entry)
            item.setToolTip(entry.tooltip or entry.name)
            item.setSizeHint(QSize(220, 36) if list_mode else QSize(45, 45))
            listing.addItem(item)
            if entry.id == self._selected_entry_ids.get(name):
                listing.setCurrentItem(item)
            self._pending_icons.append((generation, name, listing.row(item), entry))
        controls["current"].blockSignals(True)
        controls["current"].setRange(1, total)
        controls["current"].setValue(controls["page"] + 1)
        controls["current"].blockSignals(False)
        controls["count"].setText(f"/{total}")
        controls["previous"].setEnabled(controls["page"] > 0)
        controls["next"].setEnabled(controls["page"] + 1 < total)
        if self._pending_icons:
            self._icon_timer.start()
        if self.isVisible() and not self._anim_timer.isActive():
            self._anim_timer.start()
        if self._pending_icons:
            self._icon_timer.start()

    def _render_next_icon(self) -> None:
        if not self._pending_icons:
            self._icon_timer.stop()
            return
        generation, name, row, entry = self._pending_icons.pop(0)
        if generation != self._icon_generation or name not in self._catalog_controls:
            return
        item = self._catalog_controls[name]["grid"].item(row)
        if item is None or item.data(Qt.UserRole) is not entry:
            return
        pixmap = pixmap_from_sprite_ref(entry.icon_ref)
        if pixmap is not None and not pixmap.isNull():
            item.setIcon(QIcon(pixmap.scaled(32, 32, Qt.KeepAspectRatio, Qt.FastTransformation)))
        self._register_palette_animation(entry)

    def _palette_scene(self):
        """MapScene vía el parent (mainwindow), o None sin romper el icono."""
        try:
            return getattr(self.parent(), "_scene", None)
        except Exception:
            return None

    @staticmethod
    def _entry_item_key(entry: Any) -> int | None:
        for attr in ("appearance_id", "item_id"):
            try:
                value = getattr(entry, attr, None)
                if value is not None:
                    return int(value)
            except (TypeError, ValueError):
                continue
        return None

    def _register_palette_animation(self, entry: Any) -> None:
        """Cachea los frames del icono si la appearance anima (>1 frame)."""
        key = self._entry_item_key(entry)
        if key is None or key in self._anim_icons:
            return
        scene = self._palette_scene()
        if scene is None:
            return
        try:
            frames = tuple(scene.preview_icon_frames(key))
        except Exception:
            return
        if len(frames) > 1:
            icons = tuple(
                QIcon(frame.scaled(32, 32, Qt.KeepAspectRatio, Qt.FastTransformation))
                for frame in frames
                if frame is not None and not frame.isNull()
            )
            if len(icons) > 1:
                self._anim_icons[key] = icons

    def _advance_palette_animation(self) -> None:
        if not self.isVisible():
            return
        self._anim_cycle += 1
        advanced = False
        for controls in self._catalog_controls.values():
            grid = controls.get("grid")
            if grid is None:
                continue
            for row in range(grid.count()):
                list_item = grid.item(row)
                if list_item is None:
                    continue
                icons = self._anim_icons.get(
                    self._entry_item_key(list_item.data(Qt.UserRole))
                )
                if not icons:
                    continue
                list_item.setIcon(icons[self._anim_cycle % len(icons)])
                advanced = True
        if not advanced:
            self._anim_timer.stop()

    def _select_catalog_item(self, name: str, item: QListWidgetItem) -> None:
        entry = item.data(Qt.UserRole)
        if entry is None:
            return
        self._activate_catalog_entry(name, entry)

    def _activate_catalog_entry(self, name: str, entry: Any) -> None:
        """Keep the visible RME selection and the transactional brush in sync."""
        self._selected_entry_ids[name] = entry.id
        self._services.editor.palette_manager.select_brush(entry.id, entry)
        self._brush_state.set_palette_entry(entry)
        self._set_scene_tool("brush")
        self.setToolTip(f"Active brush: {entry.name}")

    def _change_catalog_page(self, name: str, delta: int) -> None:
        self._catalog_controls[name]["page"] += delta
        self._render_catalog_page(name)

    def _set_catalog_page(self, name: str, page: int) -> None:
        self._catalog_controls[name]["page"] = page
        self._render_catalog_page(name)

    def _on_palette_changed(self, index: int) -> None:
        name = RME_PALETTE_NAMES[index]
        self._ensure_palette_page(name)
        if self._current_palette in SIZE_PAGES:
            self._page_brush_sizes[self._current_palette] = self._brush_state.brush_size
        self._current_palette = name
        self.palette_stack.setCurrentIndex(index)
        self.setWindowTitle(name)
        self.tools_group.setVisible(name == "Terrain Palette")
        self.thickness_group.setVisible(name == "Doodad Palette")
        self.size_group.setVisible(name in SIZE_PAGES)
        if name in SIZE_PAGES:
            size = self._page_brush_sizes[name]
            self._brush_state.set_brush_size(size)
            if size in self.brush_size_buttons:
                self.brush_size_buttons[size].setChecked(True)
        if name in CATALOG_PAGES:
            self._activate_catalog(name)
        else:
            self.refresh_document_state()

    def _set_scene_tool(self, tool: str) -> None:
        scene = getattr(self.parent(), "_scene", None)
        if scene is not None:
            scene.set_active_tool(tool)

    def _set_tool(self, tool: str) -> None:
        if tool == "eraser":
            self._set_scene_tool("erase")
        else:
            self._set_scene_tool("brush")
        self._brush_state.set_brush_type(tool)

    def _set_semantic_brush(self, tool: str) -> None:
        context = None
        if tool.startswith("house"):
            item = self.house_list.currentItem()
            record = item.data(Qt.UserRole) if item is not None else {}
            context = f"house:{int((record or {}).get('house_id', (record or {}).get('id', 0)) or 0)}"
        elif tool == "zone":
            item = self.zone_list.currentItem()
            record = item.data(Qt.UserRole) if item is not None else {}
            context = f"zone:{str((record or {}).get('name', '')).strip()}"
        elif tool == "waypoint":
            item = self.waypoint_list.currentItem()
            record = item.data(Qt.UserRole) if item is not None else {}
            context = f"waypoint:{str((record or {}).get('name', '')).strip()}"
        self._brush_state.set_semantic_context(context)
        self._brush_state.set_brush_type(tool)
        self._set_scene_tool("brush")

    def _set_shape(self, shape: str) -> None:
        self._brush_state.set_placement_mode(shape.lower())
        self._refresh_brush_size_icons(shape)

    def _refresh_brush_size_icons(self, shape: str) -> None:
        prefix = "circular" if shape == "Circle" else "rectangular"
        for size, button in self.brush_size_buttons.items():
            button.setIcon(_modern_brush_icon(f"{prefix}_{BRUSH_SIZE_ICON_INDEX[size]}"))

    def _set_brush_size(self, size: int) -> None:
        self._brush_state.set_brush_size(size)

    def _update_thickness(self, *_args) -> None:
        value = DOODAD_THICKNESS[self.thickness_slider.value() - 1]
        self._brush_state.set_brush_thickness(self.thickness_enabled.isChecked(), value)

    def _refresh_house_page(self) -> None:
        towns = self._services.metadata.list_records("towns")
        current = self.house_town_combo.currentData() if hasattr(self, "house_town_combo") else None
        if not hasattr(self, "house_town_combo"):
            return
        self.house_town_combo.blockSignals(True)
        self.house_town_combo.clear()
        self.house_town_combo.addItem("No Town", 0)
        for town in towns:
            self.house_town_combo.addItem(str(town.get("name", "Unnamed")), int(town.get("town_id", town.get("id", 0))))
        index = self.house_town_combo.findData(current)
        self.house_town_combo.setCurrentIndex(max(0, index))
        self.house_town_combo.blockSignals(False)
        self._refresh_house_list()

    def _refresh_house_list(self) -> None:
        town_id = int(self.house_town_combo.currentData() or 0)
        self.house_list.clear()
        for house in self._services.metadata.list_records("houses"):
            if town_id and int(house.get("town_id", 0) or 0) != town_id:
                continue
            item = QListWidgetItem(str(house.get("name", "Unnamed")))
            item.setData(Qt.UserRole, house)
            self.house_list.addItem(item)

    def _add_house(self) -> None:
        self._edit_house_record(None)

    def _edit_house(self) -> None:
        item = self.house_list.currentItem()
        if item is not None:
            self._edit_house_record(dict(item.data(Qt.UserRole)))

    def _edit_house_record(self, value: dict[str, Any] | None) -> None:
        dialog = _RecordDialog("houses", value, self)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            result = self._services.metadata.upsert_record("houses", dialog.value())
        except ValueError as exc:
            QMessageBox.warning(self, "Houses", str(exc))
            return
        if not result.ok:
            QMessageBox.warning(self, "Houses", result.message)
        self._refresh_house_page()

    def _remove_house(self) -> None:
        item = self.house_list.currentItem()
        if item is None:
            return
        self._services.metadata.delete_record("houses", int(item.data(Qt.UserRole).get("id", 0)))
        self._refresh_house_page()

    def _refresh_waypoint_page(self) -> None:
        if not hasattr(self, "waypoint_list"):
            return
        self.waypoint_list.blockSignals(True)
        self.waypoint_list.clear()
        for waypoint in self._services.get_all_waypoints():
            item = QListWidgetItem(str(waypoint.get("name", "")))
            item.setData(Qt.UserRole, dict(waypoint))
            item.setFlags(item.flags() | Qt.ItemIsEditable)
            self.waypoint_list.addItem(item)
        self.waypoint_list.blockSignals(False)

    def _viewport_center(self) -> tuple[int, int, int]:
        min_x, min_y, max_x, max_y = self._services.editor.viewport_controller.state.visible_bounds
        return ((min_x + max_x) // 2, (min_y + max_y) // 2, self._brush_state.floor)

    def _add_waypoint(self) -> None:
        name, ok = QInputDialog.getText(self, "Waypoint", "Name")
        if not ok or not name.strip():
            return
        x, y, _z = self._viewport_center()
        self._services.add_waypoint(x, y, name.strip(), "waypoint")
        self._refresh_waypoint_page()

    def _remove_waypoint(self) -> None:
        item = self.waypoint_list.currentItem()
        if item is not None:
            self._services.remove_waypoint(int(item.data(Qt.UserRole).get("id", 0)))
            self._refresh_waypoint_page()

    def _rename_waypoint(self, item: QListWidgetItem) -> None:
        record = dict(item.data(Qt.UserRole) or {})
        if record and item.text().strip():
            self._services.update_waypoint(int(record["id"]), name=item.text().strip())

    def _select_waypoint(self, item: QListWidgetItem) -> None:
        record = item.data(Qt.UserRole) or {}
        self._set_semantic_brush("waypoint")
        parent = self.parent()
        view = getattr(parent, "_view", None)
        if view is not None:
            view.center_on_tile(
                int(record.get("x", 0)),
                int(record.get("y", 0)),
                int(record.get("z", self._brush_state.floor)),
            )

    def _refresh_zone_page(self) -> None:
        if not hasattr(self, "zone_list"):
            return
        self.zone_list.blockSignals(True)
        self.zone_list.clear()
        for zone in self._services.metadata.list_records("zones"):
            item = QListWidgetItem(str(zone.get("name", "")))
            item.setData(Qt.UserRole, zone)
            item.setFlags(item.flags() | Qt.ItemIsEditable)
            self.zone_list.addItem(item)
        self.zone_list.blockSignals(False)

    def _add_zone(self) -> None:
        name, ok = QInputDialog.getText(self, "Zone", "Name")
        if not ok or not name.strip():
            return
        x, y, z = self._viewport_center()
        self._services.metadata.upsert_record("zones", {"name": name.strip(), "x": x, "y": y, "z": z})
        self._refresh_zone_page()

    def _remove_zone(self) -> None:
        item = self.zone_list.currentItem()
        if item is not None:
            self._services.metadata.delete_record("zones", int(item.data(Qt.UserRole).get("id", 0)))
            self._refresh_zone_page()

    def _rename_zone(self, item: QListWidgetItem) -> None:
        record = dict(item.data(Qt.UserRole) or {})
        if record and item.text().strip():
            record["name"] = item.text().strip()
            self._services.metadata.upsert_record("zones", record)

    def _export_zones(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Zones", "", "XML files (*.xml)")
        if not path:
            return
        root = ET.Element("zones")
        for zone in self._services.metadata.list_records("zones"):
            node = ET.SubElement(root, "zone", name=str(zone.get("name", "")), id=str(zone.get("id", 0)))
            ET.SubElement(node, "position", x=str(zone.get("x", 0)), y=str(zone.get("y", 0)), z=str(zone.get("z", 7)))
        ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)

    def _import_zones(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import Zones", "", "XML files (*.xml)")
        if not path:
            return
        try:
            root = read_xml_guarded(path, max_bytes=MAX_ZONE_IMPORT_BYTES, what="zones import")
        except XmlGuardError as exc:
            QMessageBox.warning(self, "Import Zones", str(exc))
            return
        imported = 0
        rejected = 0
        try:
            for node in root.findall("zone"):
                if imported >= MAX_ZONE_IMPORT_RECORDS:
                    rejected += 1
                    continue
                record = _sanitize_zone_import(node)
                if record is None:
                    rejected += 1
                    continue
                result = self._services.metadata.upsert_record("zones", record)
                if result.ok:
                    imported += 1
                else:
                    rejected += 1
        except (OSError, ET.ParseError, ValueError) as exc:
            QMessageBox.warning(self, "Import Zones", str(exc))
        if rejected:
            QMessageBox.warning(
                self, "Import Zones",
                f"Imported {imported} zone(s); rejected {rejected} invalid record(s).",
            )
        self._refresh_zone_page()

    def _refresh_creature_page(self, name: str) -> None:
        if name not in self._catalog_controls:
            return
        controls = self._catalog_controls[name]
        kind = "monster" if name == "Monster Palette" else "npc"
        snapshot = self._services.get_creature_catalog(kind)
        entries = snapshot.entries(kind)
        needle = controls["search"].text().strip().lower() if name == "Monster Palette" else ""
        controls["list"].clear()
        for entry in entries:
            if needle and needle not in entry.name.lower():
                continue
            item = QListWidgetItem(entry.name if entry.resolved else f"{entry.name} (missing type)")
            item.setData(Qt.UserRole, entry)
            item.setToolTip(f"{entry.source_kind}: {entry.source_path}")
            if not entry.resolved:
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            if name == "Monster Palette":
                item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                item.setCheckState(Qt.Checked if entry.resolved else Qt.Unchecked)
            controls["list"].addItem(item)
        controls["combo"].clear()
        controls["combo"].addItem("Monsters" if name == "Monster Palette" else "NPCs")
        if not entries:
            controls["combo"].setToolTip("; ".join(snapshot.diagnostics))

    def _select_creature(self, name: str, item: QListWidgetItem) -> None:
        entry = item.data(Qt.UserRole)
        if entry is None or not entry.resolved:
            return
        self._brush_state.set_entity_brush("monster" if name == "Monster Palette" else "npc", entry.name, False)
        self._catalog_controls[name]["entity"].setChecked(True)
        self._set_scene_tool("brush")

    def _set_creature_mode(self, name: str, spawn: bool) -> None:
        controls = self._catalog_controls[name]
        item = controls["list"].currentItem()
        selected = item.data(Qt.UserRole) if item is not None else None
        entity = selected.name if selected is not None and selected.resolved else ""
        kind = "monster" if name == "Monster Palette" else "npc"
        candidates: tuple[str, ...] = ()
        if name == "Monster Palette":
            candidates = tuple(
                controls["list"].item(index).data(Qt.UserRole).name
                for index in range(controls["list"].count())
                if controls["list"].item(index).checkState() == Qt.Checked
                and controls["list"].item(index).data(Qt.UserRole).resolved
            )
        self._brush_state.set_entity_brush(
            kind,
            entity,
            spawn,
            controls["time"].value(),
            controls["size"].value(),
            controls["density"].value(),
            candidates,
        )
        self._set_scene_tool("brush")
