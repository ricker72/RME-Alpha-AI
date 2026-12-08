"""Safe startup update check for the official RME Alpha AI GitHub Releases."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from PySide6.QtWidgets import QApplication, QMessageBox

from i18n import language


RELEASES_URL = "https://api.github.com/repos/ricker72/RME-Alpha-AI/releases/latest"
CURRENT_RELEASE = "v1.0.6-alpha"
_SEMVER = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)(?:-(alpha|beta)(?:\.(\d+))?)?$")


@dataclass(frozen=True)
class UpdateInfo:
    current: str
    latest: str
    url: str
    notes_url: str
    download_url: str | None = None
    sha256: str | None = None


def _version_key(value: str) -> tuple[int, int, int, int, int]:
    match = _SEMVER.fullmatch(str(value).strip())
    if not match:
        return (0, 0, 0, 0, 0)
    channel = match.group(4)
    # Stable outranks beta, beta outranks alpha.
    channel_rank = {"alpha": 0, "beta": 1, None: 2}[channel]
    return (int(match.group(1)), int(match.group(2)), int(match.group(3)), channel_rank, int(match.group(5) or 0))


def check_latest(timeout: float = 2.5, current: str = CURRENT_RELEASE) -> UpdateInfo | None:
    """Return release metadata only when GitHub has a newer valid tag."""
    request = urllib.request.Request(
        RELEASES_URL,
        headers={"Accept": "application/vnd.github+json", "User-Agent": "RME-Alpha-AI-Updater"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError, urllib.error.URLError) as exc:
        logging.info("UPDATE_CHECK_OFFLINE error=%s", exc)
        return None
    if not isinstance(payload, dict) or payload.get("draft") or payload.get("prerelease"):
        return None
    latest = str(payload.get("tag_name") or "").strip()
    if not _SEMVER.fullmatch(latest) or _version_key(latest) <= _version_key(current):
        return None
    assets = payload.get("assets") if isinstance(payload.get("assets"), list) else []
    download = next(
        (str(item.get("browser_download_url")) for item in assets
         if isinstance(item, dict) and str(item.get("name", "")).lower().endswith(".zip")),
        None,
    )
    checksum = next(
        (str(item.get("browser_download_url")) for item in assets
         if isinstance(item, dict) and str(item.get("name", "")).lower().endswith((".sha256", ".sha256.txt"))),
        None,
    )
    return UpdateInfo(current, latest, str(payload.get("html_url") or ""), str(payload.get("html_url") or ""), download, checksum)


_TEXT = {
    "es": ("Actualización disponible", "Hay una nueva versión de RME Alpha AI: {latest}.\n\nVersión instalada: {current}\n\n¿Deseas abrir la página de descarga?", "Descargar actualización", "Más tarde"),
    "en": ("Update available", "A new RME Alpha AI version is available: {latest}.\n\nInstalled version: {current}\n\nWould you like to open the download page?", "Download update", "Later"),
    "pt": ("Atualização disponível", "Uma nova versão do RME Alpha AI está disponível: {latest}.\n\nVersão instalada: {current}\n\nDeseja abrir a página de download?", "Baixar atualização", "Mais tarde"),
}


def prompt_update(app: QApplication, info: UpdateInfo) -> bool:
    title, body, accept, reject = _TEXT.get(language(), _TEXT["en"])
    box = QMessageBox(QMessageBox.Information, title, body.format(current=info.current, latest=info.latest), parent=None)
    yes = box.addButton(accept, QMessageBox.AcceptRole)
    box.addButton(reject, QMessageBox.RejectRole)
    box.exec()
    if box.clickedButton() is not yes:
        return False
    if not info.download_url or not info.sha256:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl(info.url))
        return False
    install_dir = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.dirname(__file__))
    helper = os.path.join(install_dir, "RMEUpdater.exe")
    if not os.path.isfile(helper):
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl(info.url))
        return False
    subprocess.Popen([helper, "--url", info.download_url, "--sha256-url", info.sha256,
                      "--install-dir", install_dir, "--parent-pid", str(os.getpid())], close_fds=True)
    app.quit()
    return True


__all__ = ["CURRENT_RELEASE", "UpdateInfo", "check_latest", "prompt_update"]
