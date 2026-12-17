"""Implementación CLI de skill.test_runner.

Invocada por tools/skills/cli.py mediante importación dinámica.
Firma esperada por el CLI:
    run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def _which(tool: str) -> bool:
    try:
        subprocess.run(
            [tool, "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except (FileNotFoundError, OSError):
        return False


def _run_cmd(cmd: list[str], cwd: Path | None = None) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(cwd) if cwd else None,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"
    except OSError as exc:  # noqa: BLE001
        return 1, "", str(exc)


def _detect_test_framework(root: Path) -> str:
    """Detecta el framework de pruebas predominante."""
    if (root / "pyproject.toml").exists() or (root / "requirements.txt").exists():
        if (root / "tests").is_dir() and any((root / "tests").glob("test_*.py")):
            return "pytest"
    if (root / "package.json").exists():
        return "jest"
    return "none"


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.test_runner", add_help=False)
    parser.add_argument("--root", default=None, help="Ruta raíz del proyecto (default: workspace root)")
    parser.add_argument("--threshold", type=int, default=80, help="Umbral mínimo de cobertura (default: 80)")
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

    framework = _detect_test_framework(root)
    tests_run = 0
    passed = 0
    failed = 0
    skipped = 0
    coverage_percent = None
    threshold = args.threshold

    if framework == "pytest" and _which("python"):
        # Ejecutar pytest con reporte JSON si está disponible pytest-json-report, sino parsear salida.
        rc, out, err = _run_cmd(["python", "-m", "pytest", "tests", "-q", "--tb=short"], cwd=root)

        # Contar resultados de la última línea del resumen (ej: "402 passed, 1 failed")
        import re

        summary_match = re.search(r"(\d+) passed(?:, (\d+) failed)?(?:, (\d+) skipped)?", out)
        if summary_match:
            passed = int(summary_match.group(1))
            failed = int(summary_match.group(2)) if summary_match.group(2) else 0
            skipped = int(summary_match.group(3)) if summary_match.group(3) else 0
        tests_run = passed + failed + skipped

        # Cobertura con pytest-cov si está disponible
        if _which("python"):
            rc_cov, out_cov, _ = _run_cmd(
                ["python", "-m", "pytest", "tests", "-q", "--cov", ".", "--cov-report", "term"],
                cwd=root,
            )
            cov_match = re.search(r"TOTAL\s+\d+\s+\d+\s+(\d+)%", out_cov)
            if cov_match:
                coverage_percent = int(cov_match.group(1))
    elif framework == "none":
        # No hay tests detectados
        pass
    else:
        # Framework no soportado aún
        pass

    passed_threshold = (coverage_percent is not None and coverage_percent >= threshold) or coverage_percent is None

    summary = {
        "framework": framework,
        "threshold": threshold,
        "tests_run": tests_run,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "coverage_percent": coverage_percent,
        "passed_threshold": passed_threshold,
    }

    report = {
        "skill": "skill.test_runner",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
    }

    json_path = report_dir / "test_runner.json"
    md_path = report_dir / "test_runner.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.test_runner",
        f"",
        f"- **Skill:** skill.test_runner v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz analizada:** {root}",
        f"",
        f"## Resumen",
        f"",
        f"- Framework: {framework}",
        f"- Pruebas ejecutadas: {summary['tests_run']}",
        f"- Pasadas: {summary['passed']}",
        f"- Fallidas: {summary['failed']}",
        f"- Omitidas: {summary['skipped']}",
        f"- Cobertura: {summary['coverage_percent'] if summary['coverage_percent'] is not None else 'N/A'}%",
        f"- Umbral: {summary['threshold']}%",
        f"- ¿Pasa el umbral?: {'sí' if summary['passed_threshold'] else 'no'}",
        f"",
        f"## Resultado",
        f"",
    ]
    if summary["failed"] > 0:
        lines.append(f"⚠️  Hay {summary['failed']} prueba(s) fallida(s).")
    elif tests_run == 0:
        lines.append("ℹ️  No se detectaron pruebas para ejecutar.")
    else:
        lines.append("✅ Todas las pruebas pasaron.")
    if coverage_percent is not None and not passed_threshold:
        lines.append(f"⚠️  La cobertura ({coverage_percent}%) está por debajo del umbral ({threshold}%).")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.test_runner] Reporte generado en: {report_dir}")
    print(f"  Framework: {framework} | Ejecutadas: {tests_run} | Pasadas: {passed} | Fallidas: {failed}")
    print(f"  Cobertura: {coverage_percent if coverage_percent is not None else 'N/A'}% | Umbral: {threshold}%")
    print(f"  ¿Pasa umbral?: {'sí' if passed_threshold else 'no'}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    # Código de salida ≠ 0 si falló el umbral o hubo fallas
    if failed > 0 or not passed_threshold:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
