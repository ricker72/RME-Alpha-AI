"""Implementación CLI de skill.repo_audit.

Invocada por tools/skills/cli.py mediante importación dinámica.
Firma esperada por el CLI:
    run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Extensiones tratadas como binarios (heurística por extensión).
BINARY_EXTENSIONS = {
    ".exe", ".dll", ".so", ".dylib", ".bin", ".o", ".obj", ".a", ".lib",
    ".pyd", ".pyc", ".pdb", ".ico", ".icns", ".png", ".jpg", ".jpeg",
    ".gif", ".bmp", ".webp", ".svg", ".woff", ".woff2", ".ttf", ".otf",
    ".eot", ".mp3", ".wav", ".ogg", ".flac", ".mp4", ".avi", ".mkv",
    ".mov", ".wmv", ".zip", ".tar", ".gz", ".bz2", ".7z", ".rar",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx",
    ".whl", ".egg", ".dmg", ".iso", ".img", ".apk", ".aab",
    ".nupkg", ".vsix",
}

# Nombres comunes de archivos de licencia.
LICENSE_NAMES = {"license", "license.md", "license.txt", "licence", "licence.md", "licence.txt"}


def _is_binary(path: Path) -> bool:
    return path.suffix.lower() in BINARY_EXTENSIONS


def _human_size(size: int) -> str:
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024:
            return f"{size:.2f} {unit}" if unit != "B" else f"{size} {unit}"
        size /= 1024
    return f"{size:.2f} PiB"


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.repo_audit", add_help=False)
    parser.add_argument("--root", default=None, help="Ruta raíz a auditar (default: workspace root)")
    parser.add_argument("--help", action="store_true", help="Mostrar ayuda")
    args, _ = parser.parse_known_args(extra_args)

    if args.help:
        parser.print_help()
        return 0

    root = Path(args.root) if args.root else workspace_root
    if not root.is_dir():
        print(f"La ruta raíz no es un directorio: {root}")
        return 1

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_dir = workspace_root / ".ai" / "reports" / timestamp
    report_dir.mkdir(parents=True, exist_ok=True)

    files: list[dict] = []
    dirs: list[str] = []
    binaries: list[dict] = []
    total_size = 0
    licenses: list[str] = []
    gitignore_exists = False
    gitignore_path = None

    for path in sorted(root.rglob("*")):
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue

        # Saltar la carpeta .ai/reports para no recursar sobre reportes previos.
        if rel.parts and rel.parts[0] == ".ai":
            continue

        if path.is_dir():
            dirs.append(str(rel))
            continue

        # Es archivo
        try:
            size = path.stat().st_size
        except OSError:
            size = 0
        total_size += size

        entry = {
            "path": str(rel),
            "size": size,
            "size_human": _human_size(size),
            "is_binary": _is_binary(path),
        }
        files.append(entry)

        if _is_binary(path):
            binaries.append(entry)

        # Detectar licencia por nombre de archivo (case-insensitive).
        if path.name.lower() in LICENSE_NAMES:
            licenses.append(str(rel))

        # Detectar .gitignore
        if path.name == ".gitignore":
            gitignore_exists = True
            gitignore_path = str(rel)

    # Archivos huérfanos simples: referencias a .gitignore que no existen se tratan
    # como ausente; no se intenta análisis estático de referencias cruzadas aquí.
    summary = {
        "files": len(files),
        "dirs": len(dirs),
        "binaries": len(binaries),
        "total_size_bytes": total_size,
        "total_size_human": _human_size(total_size),
        "orphaned": [],  # se puede extender con análisis estático posterior
        "gitignore_exists": gitignore_exists,
        "gitignore_path": gitignore_path,
        "licenses": licenses,
    }

    report = {
        "skill": "skill.repo_audit",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
        "binaries": binaries,
        "files": files,
        "dirs": dirs,
    }

    json_path = report_dir / "repo_audit.json"
    md_path = report_dir / "repo_audit.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.repo_audit",
        f"",
        f"- **Skill:** skill.repo_audit v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz auditada:** {root}",
        f"",
        f"## Resumen",
        f"",
        f"- Archivos: {summary['files']}",
        f"- Directorios: {summary['dirs']}",
        f"- Binarios detectados: {summary['binaries']}",
        f"- Tamaño total: {summary['total_size_human']} ({summary['total_size_bytes']} bytes)",
        f"- `.gitignore` existe: {'sí' if summary['gitignore_exists'] else 'no'}",
        f"- Ruta `.gitignore`: {summary['gitignore_path'] or '—'}",
        f"- Licencias detectadas: {', '.join(summary['licenses']) if summary['licenses'] else 'ninguna'}",
        f"",
        f"## Binarios detectados ({len(binaries)})",
        f"",
    ]
    if binaries:
        lines.append("| Ruta | Tamaño |")
        lines.append("|------|--------|")
        for b in binaries:
            lines.append(f"| {b['path']} | {b['size_human']} |")
    else:
        lines.append("(ninguno)")
    lines.append("")
    lines.append("## Archivos huérfanos")
    lines.append("")
    lines.append("(ninguno detectado en este pase — requiere análisis estático de referencias)")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.repo_audit] Reporte generado en: {report_dir}")
    print(f"  Archivos: {summary['files']} | Binarios: {summary['binaries']} | Tamaño: {summary['total_size_human']}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
