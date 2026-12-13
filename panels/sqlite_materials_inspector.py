"""SQLite Materials Inspector (RME WIN_SQLITE_MATERIALS_INSPECTOR parity).

Read-only dialog over the versioned materials.db (same schema RME uses,
schema version 6): Summary / Brushes / Tilesets tabs plus Reload. The
database path resolves from the active client version (data-<tag>/
materials.db) with fallback to the first bundled copy. All queries are
SELECT-only against a read-only connection; an absent database disables
the dialog instead of inventing content.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)


def resolve_materials_db() -> Path | None:
    """Versioned materials.db for the active client, else first bundled."""
    try:
        from workspace_core.asset_versions import (
            _workspace_resources,
            active_asset_version,
            version_material_tag,
        )

        info = active_asset_version() or {}
        tag = version_material_tag(info.get("version"))
        if tag:
            candidate = _workspace_resources() / f"data-{tag}" / "materials.db"
            try:
                if candidate.is_file():
                    return candidate
            except OSError:
                pass
        try:
            roots = _workspace_resources()
            for entry in sorted(roots.iterdir()):
                if not entry.is_dir():
                    continue
                candidate = entry / "materials.db"
                try:
                    if candidate.is_file():
                        return candidate
                except OSError:
                    continue
        except OSError:
            pass
    except Exception:
        pass
    return None


def _connect(path: str | Path) -> sqlite3.Connection:
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    return connection


def summarize_database(path: str | Path) -> dict[str, Any]:
    """Counts + schema version + verifiable link audits (read-only)."""
    info: dict[str, Any] = {"path": str(path), "ok": False}
    try:
        connection = _connect(path)
    except Exception as exc:
        info["error"] = str(exc)
        return info
    try:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        info["schema_version"] = connection.execute(
            "SELECT version FROM schema_version"
        ).fetchone()[0]
        counts: dict[str, int] = {}
        for table in (
            "brushes", "border_sets", "tilesets", "tileset_sections",
            "tileset_brush_entries", "brush_links",
        ):
            if table in tables:
                counts[table] = int(
                    connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
                )
        info["counts"] = counts
        types: dict[str, int] = {}
        if "brushes" in tables:
            for row in connection.execute(
                'SELECT type, COUNT(*) AS n FROM brushes GROUP BY type ORDER BY n DESC'
            ):
                types[str(row["type"] or "?")] = int(row["n"])
        info["brush_types"] = types
        brush_ids = set()
        if "brushes" in tables:
            brush_ids = {
                row["id"] for row in connection.execute("SELECT id FROM brushes")
            }
        dangling_links = 0
        if "brush_links" in tables and brush_ids:
            dangling_links = int(connection.execute(
                "SELECT COUNT(*) FROM brush_links WHERE target_brush_id NOT IN "
                "(SELECT id FROM brushes)"
            ).fetchone()[0])
        info["dangling_brush_links"] = dangling_links
        info["ok"] = True
    except Exception as exc:
        info["error"] = str(exc)
    finally:
        connection.close()
    return info


def list_brushes(path: str | Path, brush_type: str) -> list[dict[str, Any]]:
    """id + name rows for one brush type (read-only)."""
    with _connect(path) as connection:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT id, name, type, look_id, source_file FROM brushes "
                "WHERE type = ? ORDER BY name",
                (brush_type,),
            )
        ]


def brush_details(path: str | Path, brush_id: int) -> dict[str, Any]:
    """Full brush row plus related child rows (read-only)."""
    details: dict[str, Any] = {"brush": {}, "related": {}}
    child_tables = (
        "brush_items", "brush_links", "wall_parts", "carpet_nodes",
        "table_nodes", "doodad_alternatives", "ground_brush_borders",
        "border_sets",
    )
    with _connect(path) as connection:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if "brushes" not in tables:
            return details
        row = connection.execute(
            "SELECT * FROM brushes WHERE id = ?", (int(brush_id),)
        ).fetchone()
        if row is None:
            return details
        details["brush"] = dict(row)
        for table in child_tables:
            if table not in tables:
                continue
            column = "owner_brush_id" if table == "border_sets" else "brush_id"
            try:
                details["related"][table] = [
                    dict(item)
                    for item in connection.execute(
                        f'SELECT * FROM "{table}" WHERE "{column}" = ?', (int(brush_id),)
                    )
                ]
            except Exception:
                continue
    return details


def list_tilesets(path: str | Path) -> list[dict[str, Any]]:
    """id + name rows for every tileset (read-only)."""
    with _connect(path) as connection:
        return [
            dict(row)
            for row in connection.execute(
                "SELECT id, name, source_file FROM tilesets ORDER BY name"
            )
        ]


def tileset_details(path: str | Path, tileset_id: int) -> dict[str, Any]:
    """Sections + entries for one tileset (read-only)."""
    details: dict[str, Any] = {"sections": []}
    with _connect(path) as connection:
        tables = {
            row["name"]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        if not {"tileset_sections", "tileset_brush_entries"} <= tables:
            return details
        for section in connection.execute(
            "SELECT * FROM tileset_sections WHERE tileset_id = ? ORDER BY sort_order",
            (int(tileset_id),),
        ):
            entries = [
                dict(item)
                for item in connection.execute(
                    "SELECT * FROM tileset_brush_entries WHERE tileset_section_id = ? "
                    "ORDER BY sort_order",
                    (section["id"],),
                )
            ]
            details["sections"].append({"section": dict(section), "entries": entries})
    return details


class SqliteMaterialsInspectorDialog(QDialog):
    """Read-only inspector dialog (RME SQLiteMaterialsInspectorDialog)."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("SQLite Materials Inspector")
        self.resize(1000, 700)
        self._db_path = resolve_materials_db()
        layout = QVBoxLayout(self)
        if self._db_path is None:
            layout.addWidget(QLabel("No materials.db found in the bundled trees.", self))
            buttons = QDialogButtonBox(QDialogButtonBox.Close, self)
            buttons.rejected.connect(self.reject)
            layout.addWidget(buttons)
            return
        tabs = QTabWidget(self)
        layout.addWidget(tabs, 1)
        self._summary = QTextBrowser(self)
        summary_page = QWidget(self)
        summary_layout = QVBoxLayout(summary_page)
        summary_layout.addWidget(self._summary, 1)
        reload_button = QPushButton("Reload", summary_page)
        reload_button.clicked.connect(self._reload_all)
        summary_layout.addWidget(reload_button)
        tabs.addTab(summary_page, "Summary")
        brush_page = QWidget(self)
        brush_layout = QHBoxLayout(brush_page)
        left = QVBoxLayout()
        self._brush_type_combo = QComboBox(brush_page)
        self._brush_list = QListWidget(brush_page)
        left.addWidget(self._brush_type_combo)
        left.addWidget(self._brush_list, 1)
        brush_layout.addLayout(left, 1)
        self._brush_details = QTextBrowser(brush_page)
        brush_layout.addWidget(self._brush_details, 2)
        tabs.addTab(brush_page, "Brushes")
        tileset_page = QWidget(self)
        tileset_layout = QHBoxLayout(tileset_page)
        self._tileset_list = QListWidget(tileset_page)
        tileset_layout.addWidget(self._tileset_list, 1)
        self._tileset_details = QTextBrowser(tileset_page)
        tileset_layout.addWidget(self._tileset_details, 2)
        tabs.addTab(tileset_page, "Tilesets")
        buttons = QDialogButtonBox(QDialogButtonBox.Close, self)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self._brush_type_combo.currentTextChanged.connect(self._refresh_brush_list)
        self._brush_list.currentRowChanged.connect(self._refresh_brush_details)
        self._tileset_list.currentRowChanged.connect(self._refresh_tileset_details)
        self._reload_all()

    def _reload_all(self) -> None:
        if self._db_path is None:
            return
        info = summarize_database(self._db_path)
        lines = [f"Database: {info.get('path')}"]
        if not info.get("ok"):
            lines.append(f"Error: {info.get('error')}")
            self._summary.setPlainText("\n".join(lines))
            return
        lines.append(f"Schema version: {info.get('schema_version')}")
        for table, count in (info.get("counts") or {}).items():
            lines.append(f"{table}: {count}")
        lines.append("Brushes by type:")
        for brush_type, count in (info.get("brush_types") or {}).items():
            lines.append(f"  {brush_type}: {count}")
        lines.append(f"Dangling brush links: {info.get('dangling_brush_links')}")
        self._summary.setPlainText("\n".join(lines))
        current = self._brush_type_combo.currentText()
        self._brush_type_combo.blockSignals(True)
        self._brush_type_combo.clear()
        self._brush_type_combo.addItems(sorted((info.get("brush_types") or {})))
        if current:
            index = self._brush_type_combo.findText(current)
            self._brush_type_combo.setCurrentIndex(max(0, index))
        self._brush_type_combo.blockSignals(False)
        self._refresh_brush_list()
        self._tileset_list.clear()
        for tileset in list_tilesets(self._db_path):
            item = QListWidgetItem(f"{tileset['name']}")
            item.setData(256, int(tileset["id"]))
            self._tileset_list.addItem(item)

    def _refresh_brush_list(self) -> None:
        if self._db_path is None:
            return
        self._brush_list.clear()
        for brush in list_brushes(self._db_path, self._brush_type_combo.currentText()):
            item = QListWidgetItem(f"{brush['id']} - {brush['name']}")
            item.setData(256, int(brush["id"]))
            self._brush_list.addItem(item)
        if self._brush_list.count():
            self._brush_list.setCurrentRow(0)

    def _refresh_brush_details(self) -> None:
        if self._db_path is None:
            return
        item = self._brush_list.currentItem()
        if item is None:
            return
        details = brush_details(self._db_path, int(item.data(256)))
        lines = []
        for key, value in (details.get("brush") or {}).items():
            lines.append(f"{key}: {value}")
        for table, rows in (details.get("related") or {}).items():
            lines.append(f"--- {table} ({len(rows)}) ---")
            for row in rows[:50]:
                lines.append(
                    ", ".join(f"{key}={row[key]}" for key in row if key != "id")
                )
            if len(rows) > 50:
                lines.append(f"… and {len(rows) - 50} more")
        self._brush_details.setPlainText("\n".join(lines))

    def _refresh_tileset_details(self) -> None:
        if self._db_path is None:
            return
        item = self._tileset_list.currentItem()
        if item is None:
            return
        details = tileset_details(self._db_path, int(item.data(256)))
        lines = []
        for section in details.get("sections", []):
            info = section["section"]
            lines.append(f"--- section {info.get('section_type')} ({len(section['entries'])} entries) ---")
            for entry in section["entries"][:100]:
                if entry.get("item_id"):
                    lines.append(f"item {entry['item_id']}")
                elif entry.get("from_item_id"):
                    lines.append(f"items {entry['from_item_id']}-{entry['to_item_id']}")
                else:
                    lines.append(f"brush {entry.get('brush_name') or entry.get('brush_id')}")
            if len(section["entries"]) > 100:
                lines.append(f"… and {len(section['entries']) - 100} more")
        self._tileset_details.setPlainText("\n".join(lines))
