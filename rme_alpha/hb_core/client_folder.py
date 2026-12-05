"""Deteccion y persistencia de la carpeta de assets del cliente Tibia.

En la primera ejecucion se solicita al usuario que detecte la carpeta del
cliente (la que contiene ``catalog-content.json``). En las siguientes se lee
la ultima carpeta guardada y no se pregunta. Se puede importar sin entorno
grafico: las partes que abren ventanas Qt se declaran dentro de la funcion
que las necesita.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from rme_alpha.hb_core.config import is_assets_dir, default_assets_dir, detect_assets_candidates

CLIENT_FOLDER_KEY = "client_assets_dir"
_CLIENT_FILE_NAME = "settings.json"
_APP_ORG = "HouseBuilder"
_APP_NAME = "House Builder"


def _user_settings_path() -> Path:
    """Ruta del fichero de configuracion del usuario."""

    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / _APP_ORG / _CLIENT_FILE_NAME

    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / _APP_NAME.lower().replace(" ", "-") / _CLIENT_FILE_NAME
    return Path.home() / ".config" / _APP_NAME.lower().replace(" ", "-") / _CLIENT_FILE_NAME


def read_saved_client_folder() -> Path | None:
    """Devuelve la ultima carpeta guardada, o None si no hay ninguna."""

    path = _user_settings_path()
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    stored = data.get(CLIENT_FOLDER_KEY)
    if not isinstance(stored, str) or not stored:
        return None
    return Path(stored)


def save_client_folder(path: Path) -> None:
    """Guarda la carpeta de cliente elegida por el usuario."""

    config = _user_settings_path()
    data = {}
    if config.exists():
        try:
            data = json.loads(config.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    data[CLIENT_FOLDER_KEY] = str(Path(path).expanduser())
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def is_valid_assets_dir(path: str | os.PathLike[str]) -> bool:
    """True si ``path`` contiene catalog-content.json (carpeta de assets valida)."""

    return is_assets_dir(path)


def client_folder_assets_dir() -> Path:
    """Devuelve la carpeta de assets del cliente a usar.

    1. Si hay una carpeta guardada anteriormente y sigue siendo valida, se
       devuelve sin preguntar.
    2. Si no, se autodetecta la instalacion de Tibia (sin dialogo).
    3. Solo si no hay nada detectable se abre el dialogo de deteccion y se
       guarda la eleccion del usuario.
    4. Si el usuario cancela, se vuelve a ``default_assets_dir``.

    Requiere un ``QApplication`` creado solo si se llega al dialogo (paso 3).
    """

    saved = read_saved_client_folder()
    if saved is not None and is_valid_assets_dir(saved):
        return saved

    for candidate in detect_assets_candidates():
        if is_valid_assets_dir(candidate):
            save_client_folder(candidate)
            return candidate

    chosen = _prompt_client_folder()
    if chosen is not None:
        save_client_folder(chosen)
        return chosen
    return default_assets_dir()


# --------------------------------------------------------------------------- #
# Primer lanzamiento: dialogo de deteccion
# --------------------------------------------------------------------------- #


def _qt():
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import (
        QApplication,
        QDialog,
        QDialogButtonBox,
        QErrorMessage,
        QFileDialog,
        QFormLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QHBoxLayout,
        QWidget,
    )
    return (
        QApplication,
        QDialog,
        QDialogButtonBox,
        QErrorMessage,
        QFileDialog,
        QFormLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QHBoxLayout,
        QWidget,
        Qt,
    )


def _prompt_client_folder() -> Path | None:
    """Abre el dialogo de deteccion en primera ejecucion.

    Devuelve la carpeta validada por el usuario, o None si lo cancela.
    """

    (
        QApplication,
        QDialog,
        QDialogButtonBox,
        QErrorMessage,
        QFileDialog,
        QFormLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QHBoxLayout,
        QWidget,
        Qt,
    ) = _qt()

    candidates = detect_assets_candidates()
    valid = [c for c in candidates if is_assets_dir(c)]
    initial = valid[0] if valid else (candidates[0] if candidates else Path())

    dialog = QDialog(QApplication.instance())
    dialog.setWindowTitle("Detectar carpeta de cliente")
    dialog.setModal(True)
    dialog.resize(540, 240)

    layout = QVBoxLayout(dialog)
    layout.setSpacing(8)

    instruction = QLabel(
        "En la primera ejecucion se te pedira seleccionar la carpeta del "
        "cliente Tibia. Esa carpeta es la que contiene catalog-content.json "
        "y es donde la aplicacion localiza apariencias, sprites e imagenes "
        "de mapa."
    )
    instruction.setWordWrap(True)
    layout.addWidget(instruction)

    line = QLineEdit(str(initial))
    line.setPlaceholderText(
        "P. ej.: C:/Users/TuNombre/AppData/Local/Tibia/packages/Tibia/assets"
    )
    layout.addRow("Carpeta de cliente:", line)

    def set_path(path: Path) -> None:
        line.setText(str(path))
        line.selectAll()

    def on_detect() -> None:
        for cand in detect_assets_candidates():
            if is_assets_dir(cand):
                set_path(cand)
                return
        set_path(candidates[0] if candidates else Path())

    def on_browse() -> None:
        chosen = QFileDialog.getExistingDirectory(
            dialog,
            "Seleccionar carpeta de cliente",
            str(line.text()),
            QFileDialog.ShowDirsOnly,
        )
        if chosen:
            set_path(Path(chosen))

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok
        | QDialogButtonBox.StandardButton.Cancel
    )
    ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
    cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
    ok.setText("Aceptar")
    cancel.setText("Cancelar")

    tools = QHBoxLayout()
    tools.addWidget(QPushButton("Detectar", clicked=on_detect))
    tools.addWidget(QPushButton("Examinar...", clicked=on_browse))
    layout.addRow(tools)
    layout.addRow(buttons)

    def on_accept() -> None:
        text = line.text().strip()
        if not text or not is_assets_dir(text):
            msg = QErrorMessage(dialog)
            msg.setWindowTitle("Carpeta no valida")
            msg.showMessage(
                "La carpeta seleccionada no es una carpeta de assets valida: "
                "no contiene catalog-content.json. Selecciona la carpeta raiz "
                "del cliente Tibia (la que tiene catalog-content.json dentro)."
            )
            return
        dialog.accept()

    ok.clicked.connect(on_accept)
    cancel.clicked.connect(dialog.reject)
    line.returnPressed.connect(on_accept)

    chosen = None
    if dialog.exec() == QDialog.DialogCode.Accepted:
        chosen = Path(line.text()).expanduser()
    dialog.deleteLater()
    return chosen