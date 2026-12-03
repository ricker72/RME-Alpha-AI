"""Implementación CLI de skill.edit_guard.

Invocada por tools/skills/cli.py mediante importación dinámica.
Firma esperada por el CLI:
    run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

# Skills de seguridad que deben pasar antes de cualquier escritura.
DEFAULT_SECURITY_SKILLS = [
    "skill.repo_audit",
    "skill.secrets_scan",
    "skill.dependency_audit",
    "skill.static_analysis",
]


def _run_skill(skill_name: str, workspace_root: Path, skills_root: Path) -> dict:
    """Ejecuta un skill y devuelve su resultado estructurado."""
    skill_dir = skills_root / skill_name
    impl = skill_dir / "impl.py"
    result = {
        "skill": skill_name,
        "executed": False,
        "exit_code": None,
        "error": None,
        "summary": {},
    }

    if not skill_dir.is_dir():
        result["error"] = f"Skill no encontrado: {skill_dir}"
        return result

    manifest_path = skill_dir / "manifest.json"
    if not manifest_path.exists():
        result["error"] = f"El skill {skill_name} no tiene manifest.json"
        return result

    if not impl.exists():
        result["error"] = f"El skill {skill_name} no tiene impl.py"
        return result

    try:
        spec = importlib.util.spec_from_file_location(f"skills_guard.{skill_name}", impl)
        if spec is None or spec.loader is None:
            result["error"] = f"No se pudo cargar la especificación de {skill_name}"
            return result
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"Error cargando {skill_name}: {exc}"
        return result

    if not hasattr(module, "run"):
        result["error"] = f"El skill {skill_name} no expone run()"
        return result

    try:
        exit_code = module.run(
            ["--root", str(workspace_root)],
            skill_dir=skill_dir,
            workspace_root=workspace_root,
        )
        result["executed"] = True
        result["exit_code"] = exit_code
    except SystemExit as exc:
        result["executed"] = True
        result["exit_code"] = int(exc.code) if exc.code is not None else 0
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"Error ejecutando {skill_name}: {exc}"
        result["exit_code"] = 1

    return result


def _read_latest_report(workspace_root: Path, skill_name: str) -> dict | None:
    """Intenta leer el reporte JSON más reciente de un skill."""
    reports_root = workspace_root / ".ai" / "reports"
    if not reports_root.exists():
        return None
    # Buscar carpetas de reporte que contengan el nombre del skill en el JSON
    candidates = []
    for report_dir in sorted(reports_root.iterdir(), reverse=True):
        json_path = report_dir / f"{skill_name.split('.')[-1]}.json"
        # Mapeo de nombre de skill a archivo de reporte
        report_file_map = {
            "skill.repo_audit": "repo_audit.json",
            "skill.secrets_scan": "secrets_scan.json",
            "skill.dependency_audit": "dependency_audit.json",
            "skill.static_analysis": "static_analysis.json",
        }
        json_name = report_file_map.get(skill_name)
        if not json_name:
            continue
        json_path = report_dir / json_name
        if json_path.exists():
            candidates.append(json_path)
    if not candidates:
        return None
    try:
        return json.loads(candidates[0].read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _evaluate_security(skill_name: str, report: dict | None) -> tuple[bool, str]:
    """Evalúa si un skill de seguridad pasó o falló."""
    if report is None:
        return False, "sin reporte disponible"
    summary = report.get("summary", {})
    # Reglas por skill
    if skill_name == "skill.secrets_scan":
        critical = summary.get("critical", 0)
        high = summary.get("high", 0)
        if critical > 0 or high > 0:
            return False, f"críticos={critical}, altos={high}"
        return True, "sin críticos ni altos"
    if skill_name == "skill.dependency_audit":
        critical = summary.get("critical", 0)
        high = summary.get("high", 0)
        if critical > 0 or high > 0:
            return False, f"críticos={critical}, altos={high}"
        return True, "sin críticos ni altos"
    if skill_name == "skill.static_analysis":
        critical = summary.get("critical", 0)
        high = summary.get("high", 0)
        if critical > 0 or high > 0:
            return False, f"críticos={critical}, altos={high}"
        return True, "sin críticos ni altos"
    if skill_name == "skill.repo_audit":
        # repo_audit es de inventario; no falla por hallazgos, solo por ejecución
        return True, "inventario OK"
    return True, "sin reglas de falla definidas"


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.edit_guard", add_help=False)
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

    skills_root = root / ".ai" / "skills"
    skills_to_check = DEFAULT_SECURITY_SKILLS.copy()

    results: list[dict] = []
    failures: list[str] = []
    all_passed = True

    for skill_name in skills_to_check:
        result = _run_skill(skill_name, root, skills_root)
        results.append(result)

        # Leer el reporte más reciente para evaluar severidad
        report = _read_latest_report(root, skill_name)
        passed, reason = _evaluate_security(skill_name, report)
        result["passed"] = passed
        result["reason"] = reason

        if not passed:
            all_passed = False
            failures.append(f"{skill_name}: {reason}")

    summary = {
        "guard_passed": all_passed,
        "skills_checked": len(skills_to_check),
        "skills_passed": sum(1 for r in results if r.get("passed")),
        "failures": failures,
        "exit_code": 0 if all_passed else 1,
    }

    report_obj = {
        "skill": "skill.edit_guard",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
        "results": results,
    }

    json_path = report_dir / "edit_guard.json"
    md_path = report_dir / "edit_guard.md"

    json_path.write_text(json.dumps(report_obj, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.edit_guard",
        f"",
        f"- **Skill:** skill.edit_guard v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz:** {root}",
        f"",
        f"## Veredicto",
        f"",
        f"- **Guard passed:** {'SÍ' if summary['guard_passed'] else 'NO'}",
        f"- **Skills verificados:** {summary['skills_checked']}",
        f"- **Skills aprobados:** {summary['skills_passed']}",
        f"- **Código de salida:** {summary['exit_code']}",
        f"",
        f"## Resultados por skill",
        f"",
    ]
    for r in results:
        estado = "✅" if r.get("passed") else "❌"
        lines.append(f"- {estado} {r['skill']}: {r.get('reason', 'sin razón')}")
        if r.get("error"):
            lines.append(f"  - Error: {r['error']}")
    lines.append("")
    if failures:
        lines.append("## Fallas")
        lines.append("")
        for f in failures:
            lines.append(f"- ⚠️ {f}")
        lines.append("")
        lines.append("> El edit_guard bloquea cualquier edición hasta que se resuelvan las fallas de seguridad.")
    else:
        lines.append("## Estado")
        lines.append("")
        lines.append("✅ Todos los skills de seguridad pasaron. Se puede proceder con la edición.")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.edit_guard] Reporte generado en: {report_dir}")
    print(f"  Guard passed: {all_passed} | Skills: {summary['skills_passed']}/{summary['skills_checked']}")
    if failures:
        print(f"  Fallas: {', '.join(failures)}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return summary["exit_code"]


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
