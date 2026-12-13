"""Unified skills CLI: python -m tools.skills list|run|report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Forzar UTF-8 en stdout para evitar errores de codificación en consolas Windows (cp1252).
if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Raíz del workspace: tools/skills/cli.py -> tools/skills/ -> tools/ -> raíz
WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
SKILLS_ROOT = WORKSPACE_ROOT / ".ai" / "skills"
REPORTS_ROOT = WORKSPACE_ROOT / ".ai" / "reports"


def _skill_dir(name: str) -> Path:
    return SKILLS_ROOT / name


def _load_manifest(skill_dir: Path) -> dict | None:
    manifest = skill_dir / "manifest.json"
    if not manifest.exists():
        return None
    try:
        return json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def cmd_list() -> int:
    if not SKILLS_ROOT.exists():
        print(f"No skills directory found at {SKILLS_ROOT}")
        return 1
    found = 0
    for skill_dir in sorted(SKILLS_ROOT.iterdir()):
        if not skill_dir.is_dir():
            continue
        manifest = _load_manifest(skill_dir)
        if manifest is None:
            print(f"{skill_dir.name} — (sin manifest.json)")
            continue
        print(
            f"{manifest.get('name', skill_dir.name)} "
            f"v{manifest.get('version', '?')} — {manifest.get('description', '')}"
        )
        found += 1
    if found == 0:
        print("No skills with manifest.json found.")
    return 0


def _run_skill_impl(skill_name: str, extra_args: list[str]) -> int:
    skill_dir = _skill_dir(skill_name)
    if not skill_dir.is_dir():
        print(f"Skill no encontrado: {skill_name}")
        print(f"Esperado en: {skill_dir}")
        return 1

    manifest = _load_manifest(skill_dir)
    if manifest is None:
        print(f"El skill {skill_name} no tiene manifest.json válido.")
        return 1

    impl = skill_dir / "impl.py"
    if not impl.exists():
        print(f"El skill {skill_name} no tiene impl.py (implementación CLI).")
        return 1

    # Importar dinámicamente el módulo de implementación del skill.
    import importlib.util

    spec = importlib.util.spec_from_file_location(f"skills.{skill_name}.impl", impl)
    if spec is None or spec.loader is None:
        print(f"No se pudo cargar la implementación de {skill_name}.")
        return 1
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001
        print(f"Error cargando {skill_name}: {exc}")
        return 1

    if not hasattr(module, "run"):
        print(f"El skill {skill_name} no expone una función run().")
        return 1

    # Pasar los argumentos extra (después del nombre del skill) al módulo.
    try:
        return module.run(extra_args, skill_dir=skill_dir, workspace_root=WORKSPACE_ROOT)
    except Exception as exc:  # noqa: BLE001
        print(f"Error ejecutando {skill_name}: {exc}")
        return 1


def cmd_run(skill_name: str, extra_args: list[str]) -> int:
    return _run_skill_impl(skill_name, extra_args)


def cmd_report(timestamp: str, extra_args: list[str]) -> int:
    report_dir = REPORTS_ROOT / timestamp
    if not report_dir.is_dir():
        print(f"No se encontró el reporte: {report_dir}")
        return 1
    md = report_dir / "repo_audit.md"
    if md.exists():
        print(md.read_text(encoding="utf-8"))
    else:
        # Listar archivos del reporte
        for f in sorted(report_dir.iterdir()):
            print(f.name)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tools.skills", description="RME Alpha AI skills CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("list", help="Lista skills disponibles con su manifest")

    p_run = sub.add_parser("run", help="Ejecuta un skill por nombre")
    p_run.add_argument("skill", help="Nombre del skill (ej. skill.repo_audit)")
    # Los argumentos restantes se capturan como posicionales y se reenvían al skill.

    p_report = sub.add_parser("report", help="Muestra el contenido de un reporte por timestamp")
    p_report.add_argument("timestamp", help="Carpeta de timestamp bajo .ai/reports/")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    # parse_known_args permite que opciones desconocidas (--threshold, --root, etc.)
    # fluyan al skill destino en lugar de fallar en el parser padre.
    args, unknown = parser.parse_known_args(argv)

    if args.command == "list":
        return cmd_list()
    if args.command == "run":
        # args.skill es el nombre; el resto (incluidos unknown y args del subparser)
        # se reenvían como extra_args al skill.
        extra = list(unknown)
        return cmd_run(args.skill, extra)
    if args.command == "report":
        return cmd_report(args.timestamp, unknown)

    parser.print_help()
    return 1
