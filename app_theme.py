"""Application-wide visual theme for RME Alpha AI.

The palette keeps the map sprites neutral while giving editor chrome a
high-contrast black and gold treatment. Behaviour remains in the widgets;
this module only owns presentation.
"""

from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QGraphicsDropShadowEffect, QMenu


GOLD = "#d2ad58"
GOLD_BRIGHT = "#edcc7a"
BLACK = "#11110f"
PANEL = "#1a1916"
PANEL_RAISED = "#23211c"
TEXT = "#eee9df"
MUTED = "#aaa397"


STYLE_SHEET = f"""
QWidget {{
    color: {TEXT};
    background-color: {BLACK};
    selection-background-color: #6f5725;
    selection-color: #fff8e5;
}}
QLabel {{ color: {TEXT}; min-height: 18px; }}
QPushButton, QToolButton {{
    color: {TEXT};
    min-height: 30px;
    padding: 5px 10px;
}}
QGroupBox {{ color: {GOLD_BRIGHT}; }}
QMainWindow, QDialog {{ background-color: {BLACK}; }}
QMenuBar {{
    background-color: #151411;
    border-bottom: 1px solid #514526;
    padding: 2px;
}}
QMenuBar::item {{ padding: 7px 13px; background: transparent; }}
QMenuBar::item:selected {{ color: {GOLD_BRIGHT}; background-color: #29251c; }}
QMenu {{
    background-color: #181713;
    border: 1px solid #6a5728;
    padding: 5px;
}}
QMenu::item {{ padding: 7px 30px 7px 12px; border-radius: 3px; }}
QMenu::item:selected {{ color: #fff7dc; background-color: #5a451d; }}
QMenu::item:disabled {{ color: #68645d; }}
QMenu::separator {{ height: 1px; background: #443b27; margin: 5px 8px; }}
QToolBar {{
    background-color: #171612;
    border: 0;
    border-bottom: 1px solid #3d3524;
    spacing: 3px;
    padding: 3px;
}}
QToolButton, QPushButton {{
    background-color: {PANEL_RAISED};
    border: 1px solid #484237;
    border-radius: 4px;
}}
QToolButton:hover, QPushButton:hover {{ color: {GOLD_BRIGHT}; border-color: {GOLD}; background-color: #302a1d; }}
QToolButton:checked, QPushButton:checked {{ color: #fff8e7; border-color: {GOLD_BRIGHT}; background-color: #55401a; }}
QToolButton:pressed, QPushButton:pressed {{ background-color: #3e3019; }}
QToolButton:disabled, QPushButton:disabled {{ color: #69655e; border-color: #302e29; background-color: #191816; }}
QDockWidget {{ color: {GOLD_BRIGHT}; font-weight: 600; }}
QDockWidget::title {{
    background-color: #181713;
    border-bottom: 1px solid #514526;
    padding: 7px;
}}
QGroupBox {{
    border: 1px solid #47402f;
    border-radius: 5px;
    margin-top: 8px;
    padding-top: 8px;
}}
QGroupBox::title {{ color: {GOLD}; subcontrol-origin: margin; left: 8px; padding: 0 4px; }}
QComboBox, QLineEdit, QTextEdit, QPlainTextEdit, QSpinBox, QListView, QListWidget, QTreeView, QTreeWidget, QTableView {{
    background-color: {PANEL};
    border: 1px solid #403b31;
    border-radius: 4px;
    padding: 4px;
}}
QComboBox:hover, QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QSpinBox:focus {{ border-color: {GOLD}; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 22px; border: 0; }}
QSpinBox::up-button {{ subcontrol-origin: border; subcontrol-position: top right; }}
QSpinBox::down-button {{ subcontrol-origin: border; subcontrol-position: bottom right; }}
QComboBox::drop-down {{ border: 0; width: 22px; }}
QHeaderView::section {{ background-color: #242119; color: {GOLD_BRIGHT}; border: 0; border-right: 1px solid #403824; padding: 5px; }}
QTabBar::tab {{ background-color: #1b1a17; border: 1px solid #38342c; padding: 7px 12px; }}
QTabBar::tab:selected {{ color: {GOLD_BRIGHT}; border-bottom: 2px solid {GOLD}; background-color: #29251c; }}
QScrollBar:vertical {{ background: #151411; width: 12px; margin: 0; }}
QScrollBar:horizontal {{ background: #151411; height: 12px; margin: 0; }}
QScrollBar::handle {{ background: #66552e; min-height: 24px; min-width: 24px; border-radius: 4px; }}
QScrollBar::handle:hover {{ background: {GOLD}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QStatusBar {{ background-color: #14130f; border-top: 1px solid #514526; color: {MUTED}; }}
QToolTip {{ color: #fff8e5; background-color: #211e16; border: 1px solid {GOLD}; padding: 4px; }}
"""


def apply_application_theme(app: QApplication) -> None:
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(BLACK))
    palette.setColor(QPalette.WindowText, QColor(TEXT))
    palette.setColor(QPalette.Base, QColor(PANEL))
    palette.setColor(QPalette.AlternateBase, QColor(PANEL_RAISED))
    palette.setColor(QPalette.Text, QColor(TEXT))
    palette.setColor(QPalette.Button, QColor(PANEL_RAISED))
    palette.setColor(QPalette.ButtonText, QColor(TEXT))
    palette.setColor(QPalette.Highlight, QColor("#6f5725"))
    palette.setColor(QPalette.HighlightedText, QColor("#fff8e5"))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor("#68645d"))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor("#68645d"))
    app.setPalette(palette)
    app.setStyleSheet(STYLE_SHEET)


def apply_popup_shadow(menu: QMenu) -> None:
    shadow = QGraphicsDropShadowEffect(menu)
    shadow.setBlurRadius(24.0)
    shadow.setOffset(0.0, 7.0)
    shadow.setColor(QColor(0, 0, 0, 190))
    menu.setGraphicsEffect(shadow)
