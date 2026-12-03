"""Implementación CLI de skill.static_analysis.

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

TEXT_SOURCE_EXTENSIONS = {
    ".py": "python",
    ".js": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".jsx": "javascript",
    ".rs": "rust",
    ".go": "go",
    ".java": "java",
    ".kt": "kotlin",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".c": "c",
    ".h": "c",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".dart": "dart",
}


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


def _detect_languages(root: Path) -> dict[str, int]:
    """Cuenta archivos por lenguaje detectado (solo texto, excluye .ai/reports)."""
    counts: dict[str, int] = {}
    for path in root.rglob("*"):
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue
        if rel.parts and rel.parts[0] == ".ai":
            continue
        if not path.is_file():
            continue
        lang = TEXT_SOURCE_EXTENSIONS.get(path.suffix.lower())
        if lang:
            counts[lang] = counts.get(lang, 0) + 1
    return counts


def _ruff(root: Path) -> list[dict]:
    issues: list[dict] = []
    if not _which("ruff"):
        issues.append({
            "tool": "ruff",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "ruff no está instalado; saltando análisis Python",
        })
        return issues
    rc, out, err = _run_cmd(["ruff", "check", "--output-format", "json", str(root)])
    if rc not in (0, 1) and not out.strip():
        issues.append({
            "tool": "ruff",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": f"ruff falló: {err.strip() or err}",
        })
        return issues
    try:
        data = json.loads(out) if out.strip() else []
    except json.JSONDecodeError:
        issues.append({
            "tool": "ruff",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "No se pudo parsear salida de ruff",
        })
        return issues
    for item in data:
        issues.append({
            "tool": "ruff",
            "severity": "MEDIO",
            "file": item.get("filename", "n/a"),
            "line": item.get("location", {}).get("row", 0) if item.get("location") else 0,
            "message": f"{item.get('code', '')} {item.get('message', '')}".strip(),
        })
    return issues


def _mypy(root: Path) -> list[dict]:
    issues: list[dict] = []
    if not _which("mypy"):
        issues.append({
            "tool": "mypy",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "mypy no está instalado; saltando análisis de tipos Python",
        })
        return issues
    rc, out, err = _run_cmd(["mypy", "--json-report", str(root / ".ai" / "reports" / "_mypy_tmp"), str(root)])
    # mypy puede devolver código != 0 si hay errores de tipo; eso no es fallo del skill.
    combined = out + err
    for line in combined.splitlines():
        line = line.strip()
        if not line:
            continue
        issues.append({
            "tool": "mypy",
            "severity": "MEDIO",
            "file": line.split(":")[0] if ":" in line else "n/a",
            "line": 0,
            "message": line[:200],
        })
    return issues


def _bandit(root: Path) -> list[dict]:
    issues: list[dict] = []
    if not _which("bandit"):
        issues.append({
            "tool": "bandit",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "bandit no está instalado; saltando análisis de seguridad Python",
        })
        return issues
    rc, out, err = _run_cmd(["bandit", "-r", "-f", "json", str(root)])
    try:
        data = json.loads(out) if out.strip() else {}
    except json.JSONDecodeError:
        issues.append({
            "tool": "bandit",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "No se pudo parsear salida de bandit",
        })
        return issues
    for res in data.get("results", []):
        issues.append({
            "tool": "bandit",
            "severity": res.get("issue_severity", "MEDIO").upper(),
            "file": res.get("filename", "n/a"),
            "line": res.get("line_number", 0),
            "message": f"{res.get('test_id', '')} {res.get('issue_text', '')}".strip(),
        })
    return issues


def _semgrep(root: Path) -> list[dict]:
    issues: list[dict] = []
    if not _which("semgrep"):
        issues.append({
            "tool": "semgrep",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "semgrep no está instalado; saltando análisis estático",
        })
        return issues
    rc, out, err = _run_cmd(["semgrep", "--config", "auto", "--json", str(root)])
    try:
        data = json.loads(out) if out.strip() else {}
    except json.JSONDecodeError:
        issues.append({
            "tool": "semgrep",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "No se pudo parsear salida de semgrep",
        })
        return issues
    for res in data.get("results", []):
        path = res.get("path", "n/a")
        start = res.get("start", {}) or {}
        issues.append({
            "tool": "semgrep",
            "severity": res.get("extra", {}).get("severity", "MEDIO").upper(),
            "file": path,
            "line": start.get("line", 0),
            "message": res.get("extra", {}).get("message", "detección semgrep"),
        })
    return issues


def _clang_tidy(root: Path) -> list[dict]:
    issues: list[dict] = []
    if not _which("clang-tidy"):
        issues.append({
            "tool": "clang-tidy",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "clang-tidy no está instalado; saltando análisis C/C++",
        })
        return issues
    cpp_files = [str(p) for p in root.rglob("*.cpp")] + [str(p) for p in root.rglob("*.c")]
    if not cpp_files:
        issues.append({
            "tool": "clang-tidy",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "No se detectaron archivos C/C++ para analizar",
        })
        return issues
    for cf in cpp_files[:10]:  # limitar para no saturar
        rc, out, err = _run_cmd(["clang-tidy", cf])
        for line in (out + err).splitlines():
            if line.strip():
                issues.append({
                    "tool": "clang-tidy",
                    "severity": "MEDIO",
                    "file": cf,
                    "line": 0,
                    "message": line[:200],
                })
    return issues


def _cppcheck(root: Path) -> list[dict]:
    issues: list[dict] = []
    if not _which("cppcheck"):
        issues.append({
            "tool": "cppcheck",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "cppcheck no está instalado; saltando análisis C/C++",
        })
        return issues
    rc, out, err = _run_cmd(["cppcheck", "--enable=all", str(root)])
    for line in (out + err).splitlines():
        if line.strip():
            issues.append({
                "tool": "cppcheck",
                "severity": "MEDIO",
                "file": "n/a",
                "line": 0,
                "message": line[:200],
            })
    return issues


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.static_analysis", add_help=False)
    parser.add_argument("--root", default=None, help="Ruta raíz a analizar (default: workspace root)")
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

    languages = _detect_languages(root)
    tools_used: list[str] = []
    issues: list[dict] = []

    has_python = languages.get("python", 0) > 0
    has_cpp = languages.get("cpp", 0) > 0 or languages.get("c", 0) > 0

    if has_python:
        tools_used.extend(["ruff", "mypy", "bandit", "semgrep"])
        issues.extend(_ruff(root))
        issues.extend(_mypy(root))
        issues.extend(_bandit(root))
        issues.extend(_semgrep(root))

    if has_cpp:
        tools_used.extend(["clang-tidy", "cppcheck"])
        issues.extend(_clang_tidy(root))
        issues.extend(_cppcheck(root))

    if not languages:
        tools_used.append("ninguno")
        issues.append({
            "tool": "skill.static_analysis",
            "severity": "INFO",
            "file": "n/a",
            "line": 0,
            "message": "No se detectaron archivos de código fuente para analizar",
        })

    # Conteo por severidad
    counts = {"CRÍTICO": 0, "ALTO": 0, "MEDIO": 0, "BAJO": 0, "INFO": 0}
    for issue in issues:
        sev = issue.get("severity", "INFO").upper()
        if sev in counts:
            counts[sev] += 1

    summary = {
        "languages_detected": languages,
        "files_analyzed": sum(languages.values()),
        "tools_used": tools_used,
        "issues": len(issues),
        "critical": counts["CRÍTICO"],
        "high": counts["ALTO"],
        "medium": counts["MEDIO"],
        "low": counts["BAJO"],
        "info": counts["INFO"],
    }

    report = {
        "skill": "skill.static_analysis",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
        "issues": issues,
    }

    json_path = report_dir / "static_analysis.json"
    md_path = report_dir / "static_analysis.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.static_analysis",
        f"",
        f"- **Skill:** skill.static_analysis v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz analizada:** {root}",
        f"",
        f"## Resumen",
        f"",
        f"- Lenguajes detectados: {', '.join(f'{k} ({v})' for k, v in languages.items()) or 'ninguno'}",
        f"- Archivos analizados: {summary['files_analyzed']}",
        f"- Herramientas usadas: {', '.join(summary['tools_used'])}",
        f"- Hallazgos totales: {summary['issues']}",
        f"- Críticos: {summary['critical']}",
        f"- Altos: {summary['high']}",
        f"- Medios: {summary['medium']}",
        f"- Bajos: {summary['low']}",
        f"- Info: {summary['info']}",
        f"",
        f"## Hallazgos",
        f"",
    ]
    if issues:
        lines.append("| Herramienta | Archivo:Línea | Severidad | Mensaje |")
        lines.append("|-------------|---------------|-----------|---------|")
        for issue in issues:
            lines.append(
                f"| {issue.get('tool','')} | {issue.get('file','')}:{issue.get('line',0)} | {issue.get('severity','')} | {issue.get('message','')} |"
            )
    else:
        lines.append("(ningún hallazgo)")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.static_analysis] Reporte generado en: {report_dir}")
    print(f"  Lenguajes: {dict(languages)} | Archivos: {summary['files_analyzed']} | Hallazgos: {summary['issues']}")
    print(f"  Críticos: {summary['critical']} | Altos: {summary['high']} | Medios: {summary['medium']}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
