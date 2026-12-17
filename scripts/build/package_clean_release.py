"""Create a public release folder from the validated one-folder build."""

from __future__ import annotations

import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "dist_current" / "RME_Alpha_AI"
OUTPUT = ROOT / "release" / "RME_Alpha_AI"
MANUAL = ROOT / "MANUAL_USUARIO.md"
RELEASE_NOTES = ROOT / "ReleaseNotes.md"

EXCLUDED_NAMES = {
    "roadmap.md",
    "parity.md",
    "paridad.md",
    "readme.md",
}
EXCLUDED_MARKERS = ("roadmap", "parity", "paridad", "audit", "report", "screenshot")
SECRET_MARKERS = ("api_key=", "token=", "private_key", "BEGIN RSA PRIVATE KEY")
TEXT_SUFFIXES = {".json", ".yaml", ".yml", ".toml", ".ini", ".cfg", ".txt", ".md"}


def keep(path: Path) -> bool:
    lowered = path.name.casefold()
    if path.suffix.casefold() in {".pyc", ".log"}:
        return False
    if lowered in EXCLUDED_NAMES or any(marker in lowered for marker in EXCLUDED_MARKERS):
        return False
    if "__pycache__" in {part.casefold() for part in path.parts}:
        return False
    return True


def main() -> int:
    if not SOURCE.is_dir():
        raise SystemExit(f"Validated build missing: {SOURCE}")
    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.mkdir(parents=True)
    for source_file in SOURCE.rglob("*"):
        if not source_file.is_file() or not keep(source_file):
            continue
        relative = source_file.relative_to(SOURCE)
        target = OUTPUT / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source_file, target)
    shutil.copy2(MANUAL, OUTPUT / MANUAL.name)
    shutil.copy2(RELEASE_NOTES, OUTPUT / RELEASE_NOTES.name)
    for file in OUTPUT.rglob("*"):
        if not file.is_file() or file.name == MANUAL.name or file.suffix.casefold() not in TEXT_SUFFIXES:
            continue
        try:
            text = file.read_text(encoding="utf-8", errors="ignore")
        except (OSError, UnicodeError):
            continue
        if any(marker.casefold() in text.casefold() for marker in SECRET_MARKERS):
            raise SystemExit(f"Possible secret marker in public package: {file}")
    exe = OUTPUT / "RME_Alpha_AI.exe"
    if not exe.is_file():
        raise SystemExit(f"Executable missing from public package: {exe}")
    print(f"Public package: {OUTPUT}")
    print(f"Executable: {exe}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
