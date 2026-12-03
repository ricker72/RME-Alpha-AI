"""Implementación CLI de skill.secrets_scan.

Invocada por tools/skills/cli.py mediante importación dinámica.
Firma esperada por el CLI:
    run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

# Extensiones de texto a escanear (se saltan binarios por extensión).
TEXT_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".json", ".toml", ".yaml", ".yml",
    ".ini", ".cfg", ".conf", ".env", ".md", ".txt", ".xml", ".html", ".css",
    ".sh", ".ps1", ".bat", ".cmd", ".rs", ".go", ".java", ".kt", ".cpp",
    ".c", ".h", ".hpp", ".cs", ".rb", ".php", ".swift", ".dart", ".sql",
    ".dockerfile", ".gitignore", ".gitattributes", ".editorconfig",
}

# Nombres de archivo sensibles sin extensión.
SENSITIVE_FILENAMES = {
    ".env", ".env.local", ".env.development", ".env.production", ".env.test",
    ".secrets", "secrets.json", "credentials.json", "config.json", "settings.json",
    "id_rsa", "id_ed25519", "id_dsa", "id_ecdsa",
}

# Patrones de secretos (nombre, regex, severidad).
SECRET_PATTERNS = [
    ("api_key", r'(?i)(api[_-]?key|apikey)\s*[:=]\s*["\']?([A-Za-z0-9_\-]{8,})["\']?', "ALTO"),
    ("secret", r'(?i)(secret[_-]?key|secret)\s*[:=]\s*["\']?([A-Za-z0-9_\-]{8,})["\']?', "ALTO"),
    ("password", r'(?i)(password|passwd|pass)\s*[:=]\s*["\']?([^\s"\']{4,})["\']?', "ALTO"),
    ("token", r'(?i)(token|access[_-]?token|bearer)\s*[:=]\s*["\']?([A-Za-z0-9_\-\.]{10,})["\']?', "ALTO"),
    ("aws_key", r'(?i)(AKIA[0-9A-Z]{16})', "CRÍTICO"),
    ("aws_secret", r'(?i)([0-9a-zA-Z/+]{40})', "CRÍTICO"),
    ("private_key", r'-----BEGIN [A-Z ]*PRIVATE KEY-----', "CRÍTICO"),
    ("pem_cert", r'-----BEGIN CERTIFICATE-----', "MEDIO"),
    ("dsn_postgres", r'(?i)(postgres|postgresql)://[^\s"\']+', "ALTO"),
    ("dsn_mysql", r'(?i)mysql://[^\s"\']+', "ALTO"),
    ("dsn_redis", r'(?i)redis://[^\s"\']+', "ALTO"),
    ("dsn_mongodb", r'(?i)mongodb://[^\s"\']+', "ALTO"),
    ("ip_address", r'\b(?:\d{1,3}\.){3}\d{1,3}\b', "INFO"),
    ("endpoint_url", r'https?://[^\s"\']+', "INFO"),
    ("jwt", r'(?i)(eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)', "CRÍTICO"),
    ("github_token", r'(?i)(ghp_[A-Za-z0-9]{36}|gho_[A-Za-z0-9]{36}|ghu_[A-Za-z0-9]{36})', "CRÍTICO"),
    ("slack_token", r'(?i)(xoxb-[A-Za-z0-9\-]+)', "ALTO"),
]


def _is_text(path: Path) -> bool:
    if path.suffix.lower() in TEXT_EXTENSIONS:
        return True
    if path.name.lower() in SENSITIVE_FILENAMES:
        return True
    if not path.suffix and path.name.lower() in SENSITIVE_FILENAMES:
        return True
    return False


def _scan_file(path: Path) -> list[dict]:
    findings: list[dict] = []
    try:
        data = path.read_text(encoding="utf-8", errors="replace")
    except (OSError, UnicodeDecodeError):
        return findings

    lines = data.splitlines()
    for idx, line in enumerate(lines, start=1):
        for name, pattern, severity in SECRET_PATTERNS:
            for m in re.finditer(pattern, line):
                findings.append({
                    "file": str(path),
                    "line": idx,
                    "pattern": name,
                    "severity": severity,
                    "match": m.group(0)[:120],  # truncar para no filtrar secretos reales en reporte
                })
    return findings


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.secrets_scan", add_help=False)
    parser.add_argument("--root", default=None, help="Ruta raíz a escanear (default: workspace root)")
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

    findings: list[dict] = []
    files_scanned = 0

    for path in sorted(root.rglob("*")):
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue

        # Saltar .ai/reports para no escanear reportes previos.
        if rel.parts and rel.parts[0] == ".ai":
            continue

        if not path.is_file():
            continue

        if not _is_text(path):
            continue

        files_scanned += 1
        file_findings = _scan_file(path)
        for f in file_findings:
            f["file"] = str(path.relative_to(root))
        findings.extend(file_findings)

    # Conteo por severidad.
    counts = {"CRÍTICO": 0, "ALTO": 0, "MEDIO": 0, "BAJO": 0, "INFO": 0}
    for f in findings:
        sev = f["severity"]
        if sev in counts:
            counts[sev] += 1

    summary = {
        "files_scanned": files_scanned,
        "findings": len(findings),
        "critical": counts["CRÍTICO"],
        "high": counts["ALTO"],
        "medium": counts["MEDIO"],
        "low": counts["BAJO"],
        "info": counts["INFO"],
    }

    report = {
        "skill": "skill.secrets_scan",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
        "findings": findings,
    }

    json_path = report_dir / "secrets_scan.json"
    md_path = report_dir / "secrets_scan.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.secrets_scan",
        f"",
        f"- **Skill:** skill.secrets_scan v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz escaneada:** {root}",
        f"",
        f"## Resumen",
        f"",
        f"- Archivos escaneados: {summary['files_scanned']}",
        f"- Hallazgos totales: {summary['findings']}",
        f"- Críticos: {summary['critical']}",
        f"- Altos: {summary['high']}",
        f"- Medios: {summary['medium']}",
        f"- Bajos: {summary['low']}",
        f"- Info: {summary['info']}",
        f"",
        f"## Hallazgos",
        f"",
    ]
    if findings:
        lines.append("| Archivo:Línea | Patrón | Severidad | Coincidencia (truncada) |")
        lines.append("|---------------|--------|-----------|-------------------------|")
        for f in findings:
            lines.append(
                f"| {f['file']}:{f['line']} | {f['pattern']} | {f['severity']} | `{f['match']}` |"
            )
    else:
        lines.append("(ningún secreto detectado)")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.secrets_scan] Reporte generado en: {report_dir}")
    print(f"  Archivos escaneados: {summary['files_scanned']} | Hallazgos: {summary['findings']}")
    print(f"  Críticos: {summary['critical']} | Altos: {summary['high']} | Medios: {summary['medium']}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
