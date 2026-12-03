"""Implementación CLI de skill.docs_sync.

Invocada por tools/skills/cli.py mediante importación dinámica.
Firma esperada por el CLI:
    run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Documentos esperados en docs/
EXPECTED_DOCS = [
    "ARCHITECTURE.md",
    "SECURITY.md",
    "SKILLS.md",
    "CI.md",
    "CROSS_PLATFORM.md",
]

# Secciones esperadas en README.md
README_EXPECTED_SECTIONS = [
    "install",
    "usage",
    "license",
    "requirements",
]


def _find_readme(root: Path) -> Path | None:
    for name in ("README.md", "README.md", "Readme.md", "readme.md"):
        p = root / name
        if p.exists():
            return p
    return None


def _find_changelog(root: Path) -> Path | None:
    for name in ("CHANGELOG.md", "CHANGELOG.txt", "changelog.md"):
        p = root / name
        if p.exists():
            return p
    return None


def _count_docs(root: Path) -> int:
    docs_dir = root / "docs"
    if not docs_dir.is_dir():
        return 0
    return len([p for p in docs_dir.iterdir() if p.is_file() and p.suffix.lower() == ".md"])


def _missing_docs(root: Path) -> list[str]:
    docs_dir = root / "docs"
    if not docs_dir.is_dir():
        return list(EXPECTED_DOCS)
    present = {p.name.upper() for p in docs_dir.iterdir() if p.is_file()}
    missing = [d for d in EXPECTED_DOCS if d.upper() not in present]
    return missing


def _readme_sections(readme: Path) -> dict[str, bool]:
    text = readme.read_text(encoding="utf-8", errors="replace").lower()
    found: dict[str, bool] = {}
    for section in README_EXPECTED_SECTIONS:
        found[section] = section in text
    return found


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.docs_sync", add_help=False)
    parser.add_argument("--root", default=None, help="Ruta raíz del proyecto (default: workspace root)")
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

    readme = _find_readme(root)
    changelog = _find_changelog(root)
    docs_count = _count_docs(root)
    missing = _missing_docs(root)

    readme_sections: dict[str, bool] = {}
    if readme:
        readme_sections = _readme_sections(readme)
    stale_sections = [s for s, present in readme_sections.items() if not present]

    summary = {
        "readme_exists": readme is not None,
        "readme_path": str(readme.relative_to(root)) if readme else None,
        "changelog_exists": changelog is not None,
        "changelog_path": str(changelog.relative_to(root)) if changelog else None,
        "docs_count": docs_count,
        "missing_docs": missing,
        "stale_sections": stale_sections,
    }

    report = {
        "skill": "skill.docs_sync",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
    }

    json_path = report_dir / "docs_sync.json"
    md_path = report_dir / "docs_sync.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.docs_sync",
        f"",
        f"- **Skill:** skill.docs_sync v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz:** {root}",
        f"",
        f"## Resumen",
        f"",
        f"- README.md existe: {'sí' if summary['readme_exists'] else 'no'}",
        f"- Ruta README: {summary['readme_path'] or '—'}",
        f"- CHANGELOG.md existe: {'sí' if summary['changelog_exists'] else 'no'}",
        f"- Ruta CHANGELOG: {summary['changelog_path'] or '—'}",
        f"- Documentos en docs/: {summary['docs_count']}",
        f"- Documentos faltantes: {', '.join(summary['missing_docs']) if summary['missing_docs'] else 'ninguno'}",
        f"- Secciones obsoletas en README: {', '.join(summary['stale_sections']) if summary['stale_sections'] else 'ninguna'}",
        f"",
        f"## Documentos esperados en docs/",
        f"",
    ]
    for doc in EXPECTED_DOCS:
        estado = "✅" if doc not in missing else "❌"
        lines.append(f"- {estado} {doc}")
    lines.append("")
    if stale_sections:
        lines.append("## Secciones faltantes u obsoletas en README.md")
        lines.append("")
        for s in stale_sections:
            lines.append(f"- ⚠️ {s}")
        lines.append("")
    else:
        lines.append("## README.md")
        lines.append("")
        lines.append("Todas las secciones esperadas están presentes.")
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.docs_sync] Reporte generado en: {report_dir}")
    print(f"  README: {'sí' if summary['readme_exists'] else 'no'} | CHANGELOG: {'sí' if summary['changelog_exists'] else 'no'}")
    print(f"  Docs: {docs_count} | Faltantes: {', '.join(missing) if missing else 'ninguno'}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
