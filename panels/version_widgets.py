"""Version widgets — lime detector badge + support table (no logic)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QWidget

LIME_BADGE_QSS = (
    "QLabel { background:#7CFC00; color:#11110f; font-weight:700; "
    "border-radius:8px; padding:8px 16px; }"
)
DIM_BADGE_QSS = (
    "QLabel { background:#23211c; color:#aaa397; "
    "border:1px solid #47402f; border-radius:8px; padding:8px 16px; }"
)


def badge_text(info: dict, tr) -> tuple[str, bool]:
    """(text, highlighted) for a detect_asset_version() result."""
    if not info.get("folder"):
        return tr("version_none"), False
    if not info.get("ok"):
        return tr("version_invalid"), False
    version = info.get("version")
    if version:
        return (
            f"{tr('client_version')}: {version} · {info.get('objects', 0)} objs",
            True,
        )
    hint = info.get("hybrid_hint")
    if hint:
        return (
            f"{tr('client_version')}: {hint} (hybrid) · {info.get('objects', 0)} objs",
            True,
        )
    if info.get("source") == "dudantas-hint":
        return (
            f"{tr('client_version')}: hybrid · {info.get('objects', 0)} objs",
            True,
        )
    digest = str(info.get("appearances_sha256") or "")
    return f"{tr('version_unknown')} · {digest[:12]}…", False


def build_support_table(entries: list[dict], tr, parent: QWidget | None = None) -> QTableWidget:
    """Soporte de Versiones table: version | contents | status."""
    table = QTableWidget(parent)
    table.setColumnCount(3)
    table.setRowCount(len(entries))
    table.setHorizontalHeaderLabels(
        [tr("version_col_version"), tr("version_col_content"), tr("version_col_state")]
    )
    table.verticalHeader().setVisible(False)
    table.setEditTriggers(QTableWidget.NoEditTriggers)
    table.setSelectionBehavior(QTableWidget.SelectRows)
    table.setSelectionMode(QTableWidget.SingleSelection)
    state_labels = {
        "active": tr("version_state_active"),
        "registered": tr("version_state_registered"),
        "missing": tr("version_state_missing"),
        "hybrid": tr("version_state_hybrid"),
    }
    for row, entry in enumerate(entries):
        version_item = QTableWidgetItem(str(entry.get("version") or "-"))
        label = str(entry.get("label") or "")
        version_item.setToolTip(label)
        if entry.get("state") == "active":
            version_item.setForeground(Qt.yellow)
        table.setItem(row, 0, version_item)
        objects = int(entry.get("objects") or 0)
        sheets = int(entry.get("sprite_sheets") or 0)
        if entry.get("state") == "hybrid":
            content = label or "dudantas OTClient — select client folder"
        elif entry.get("state") == "missing" or (not objects and not sheets):
            content = "—"
        else:
            content = f"{objects} objs · {sheets} sheets"
            if label and label != entry.get("version"):
                content += f" · {label}"
        table.setItem(row, 1, QTableWidgetItem(content))
        table.setItem(row, 2, QTableWidgetItem(state_labels.get(str(entry.get("state")), "-")))
    table.horizontalHeader().setStretchLastSection(True)
    table.resizeColumnsToContents()
    return table
