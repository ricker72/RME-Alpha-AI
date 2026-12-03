"""Implementación CLI de skill.build_matrix.

Invocada por tools/skills/cli.py mediante importación dinámica.
Firma esperada por el CLI:
    run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int
"""

from __future__ import annotations

import argparse
import json
import platform
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path


def _which(tool: str) -> bool:
    return shutil.which(tool) is not None


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.build_matrix", add_help=False)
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

    current_system = platform.system().lower()

    # Herramientas de build detectadas
    build_tools = {
        "python": _which("python"),
        "python3": _which("python3"),
        "pip": _which("pip"),
        "pyinstaller": _which("pyinstaller"),
        "cargo": _which("cargo"),
        "gcc": _which("gcc"),
        "g++": _which("g++"),
        "clang": _which("clang"),
        "cmake": _which("cmake"),
        "make": _which("make"),
        "npm": _which("npm"),
        "node": _which("node"),
    }
    tools_available = [k for k, v in build_tools.items() if v]

    # Verificar manifiestos del proyecto
    pyproject = root / "pyproject.toml"
    requirements = root / "requirements.txt"
    spec_file = root / "rme_workspace.spec"

    manifests_consistent = True
    consistency_notes: list[str] = []

    if pyproject.exists() and requirements.exists():
        # Verificar que PySide6 esté en ambos (consistencia básica)
        pyproject_text = pyproject.read_text(encoding="utf-8", errors="replace")
        req_text = requirements.read_text(encoding="utf-8", errors="replace")
        if "PySide6" in pyproject_text and "PySide6" in req_text:
            consistency_notes.append("PySide6 presente en pyproject.toml y requirements.txt")
        else:
            manifests_consistent = False
            consistency_notes.append("PySide6 no está presente en ambos archivos")
    elif pyproject.exists():
        consistency_notes.append("Solo pyproject.toml presente")
    elif requirements.exists():
        consistency_notes.append("Solo requirements.txt presente")
    else:
        manifests_consistent = False
        consistency_notes.append("No se detectaron pyproject.toml ni requirements.txt")

    # Spec de PyInstaller
    spec_exists = spec_file.exists()
    spec_valid = False
    if spec_exists:
        try:
            spec_text = spec_file.read_text(encoding="utf-8", errors="replace")
            if "Analysis(" in spec_text or "EXE(" in spec_text:
                spec_valid = True
        except OSError:
            spec_valid = False

    # Plataformas objetivables desde el SO actual
    targetable_platforms: list[str] = []
    if current_system == "windows":
        targetable_platforms = ["windows"]
    elif current_system == "linux":
        targetable_platforms = ["linux"]
    elif current_system == "darwin":
        targetable_platforms = ["macos"]
    # Cross-compilation no se asume sin herramientas específicas

    artifacts_verified = {
        "pyproject_toml": pyproject.exists(),
        "requirements_txt": requirements.exists(),
        "pyinstaller_spec": spec_exists,
        "spec_valid": spec_valid,
        "manifests_consistent": manifests_consistent,
    }

    errors: list[str] = []
    if not manifests_consistent:
        errors.append("Manifiestos de dependencias inconsistentes o faltantes")
    if spec_exists and not spec_valid:
        errors.append("El spec de PyInstaller existe pero no parece válido (no contiene Analysis/EXE)")

    summary = {
        "current_platform": current_system,
        "platforms_targetable": targetable_platforms,
        "build_tools_available": tools_available,
        "tools_available_count": len(tools_available),
        "artifacts_verified": artifacts_verified,
        "consistency_notes": consistency_notes,
        "errors": errors,
    }

    report = {
        "skill": "skill.build_matrix",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
    }

    json_path = report_dir / "build_matrix.json"
    md_path = report_dir / "build_matrix.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.build_matrix",
        f"",
        f"- **Skill:** skill.build_matrix v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz analizada:** {root}",
        f"",
        f"## Resumen",
        f"",
        f"- Plataforma actual: {summary['current_platform']}",
        f"- Plataformas objetivables: {', '.join(summary['platforms_targetable']) or 'ninguna detectada'}",
        f"- Herramientas de build disponibles: {summary['tools_available_count']}",
        f"- Manifiestos consistentes: {'sí' if summary['artifacts_verified']['manifests_consistent'] else 'no'}",
        f"- Spec PyInstaller: {'existe y válido' if summary['artifacts_verified']['spec_valid'] else ('existe pero inválido' if summary['artifacts_verified']['pyinstaller_spec'] else 'no existe')}",
        f"- Errores: {len(summary['errors'])}",
        f"",
        f"## Herramientas de build detectadas",
        f"",
    ]
    for tool, available in sorted(build_tools.items()):
        estado = "✅" if available else "❌"
        lines.append(f"- {estado} {tool}")
    lines.append("")
    lines.append("## Notas de consistencia")
    lines.append("")
    for note in consistency_notes:
        lines.append(f"- {note}")
    lines.append("")
    lines.append("## Errores")
    lines.append("")
    if errors:
        for err in errors:
            lines.append(f"- ⚠️ {err}")
    else:
        lines.append("(ninguno)")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.build_matrix] Reporte generado en: {report_dir}")
    print(f"  Plataforma: {current_system} | Objetivables: {', '.join(targetable_platforms) or 'ninguna'}")
    print(f"  Herramientas: {', '.join(tools_available) or 'ninguna'}")
    print(f"  Manifiestos consistentes: {manifests_consistent} | Spec válido: {spec_valid}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
