"""Standalone RME Alpha AI updater used by the packaged desktop build."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path


def _download(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "RME-Alpha-AI-Updater"})
    with urllib.request.urlopen(request, timeout=30) as response, target.open("wb") as stream:
        shutil.copyfileobj(response, stream)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest().lower()


def _wait_for_parent(pid: int) -> None:
    if pid <= 0:
        return
    try:
        import psutil
        process = psutil.Process(pid)
        process.wait(timeout=30)
    except ImportError:
        time.sleep(2)
    except (psutil.Error, TimeoutError):
        time.sleep(2)


def install_update(zip_url: str, expected_sha256: str, install_dir: Path, parent_pid: int = 0) -> int:
    install_dir = install_dir.resolve()
    if not install_dir.is_dir() or not (install_dir / "RME_Alpha_AI.exe").is_file():
        return 2
    _wait_for_parent(parent_pid)
    with tempfile.TemporaryDirectory(prefix="rme_update_") as temporary:
        root = Path(temporary)
        archive = root / "update.zip"
        stage = root / "stage"
        backup = install_dir.with_name(install_dir.name + ".previous")
        _download(zip_url, archive)
        if expected_sha256 and _sha256(archive) != expected_sha256.lower():
            return 3
        stage.mkdir()
        with zipfile.ZipFile(archive) as zipped:
            zipped.extractall(stage)
        candidates = [stage, *[path for path in stage.iterdir() if path.is_dir()]]
        payload = next((path for path in candidates if (path / "RME_Alpha_AI.exe").is_file()), None)
        if payload is None:
            return 4
        if backup.exists():
            shutil.rmtree(backup)
        install_dir.rename(backup)
        try:
            shutil.copytree(payload, install_dir)
            if not (install_dir / "RME_Alpha_AI.exe").is_file():
                raise RuntimeError("updated executable missing")
        except Exception:
            if install_dir.exists():
                shutil.rmtree(install_dir, ignore_errors=True)
            backup.rename(install_dir)
            return 5
        shutil.rmtree(backup, ignore_errors=True)
    subprocess.Popen([str(install_dir / "RME_Alpha_AI.exe")], close_fds=True)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--sha256-url", required=True)
    parser.add_argument("--install-dir", type=Path, required=True)
    parser.add_argument("--parent-pid", type=int, default=0)
    args = parser.parse_args()
    try:
        checksum_file = Path(tempfile.gettempdir()) / "rme_update.sha256"
        _download(args.sha256_url, checksum_file)
        expected = checksum_file.read_text(encoding="utf-8", errors="ignore").strip().split()[0]
        return install_update(args.url, expected, args.install_dir, args.parent_pid)
    except Exception:
        return 10


if __name__ == "__main__":
    raise SystemExit(main())
