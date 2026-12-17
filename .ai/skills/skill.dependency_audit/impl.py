"""Implementación CLI de skill.dependency_audit.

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


def _run_cmd(cmd: list[str], cwd: str | None = None) -> tuple[int, str, str]:
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=cwd,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except FileNotFoundError:
        return 127, "", f"command not found: {cmd[0]}"
    except OSError as exc:  # noqa: BLE001
        return 1, "", str(exc)


def _detect_manifests(root: Path) -> dict[str, list[str]]:
    """Detecta archivos de manifiesto de dependencias por gestor."""
    found: dict[str, list[str]] = {"pip": [], "npm": [], "cargo": []}
    for path in root.rglob("*"):
        try:
            rel = path.relative_to(root)
        except ValueError:
            continue
        if rel.parts and rel.parts[0] == ".ai":
            continue
        if not path.is_file():
            continue
        name = path.name.lower()
        if name in ("requirements.txt", "requirements-dev.txt", "pyproject.toml", "setup.py", "poetry.lock", "pipfile"):
            found["pip"].append(str(rel))
        if name in ("package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml"):
            found["npm"].append(str(rel))
        if name in ("cargo.toml", "cargo.lock"):
            found["cargo"].append(str(rel))
    return found


def _pip_audit(root: Path, manifests: list[str]) -> list[dict]:
    advisories: list[dict] = []
    if not _which("pip-audit"):
        advisories.append({
            "tool": "pip-audit",
            "severity": "INFO",
            "package": "n/a",
            "version": "n/a",
            "advisory": "pip-audit no está instalado; saltando auditoría Python",
        })
        return advisories
    for manifest in manifests:
        rc, out, err = _run_cmd(["pip-audit", "--format", "json", str(root / manifest)])
        if rc != 0 and not out.strip():
            advisories.append({
                "tool": "pip-audit",
                "manifest": manifest,
                "severity": "INFO",
                "package": "n/a",
                "version": "n/a",
                "advisory": f"pip-audit no devolvió resultados para {manifest}: {err.strip() or err}",
            })
            continue
        try:
            data = json.loads(out) if out.strip() else {}
        except json.JSONDecodeError:
            advisories.append({
                "tool": "pip-audit",
                "manifest": manifest,
                "severity": "INFO",
                "package": "n/a",
                "version": "n/a",
                "advisory": f"No se pudo parsear salida de pip-audit para {manifest}",
            })
            continue
        for vuln in data.get("vulnerabilities", []):
            advisories.append({
                "tool": "pip-audit",
                "manifest": manifest,
                "severity": "ALTO",
                "package": vuln.get("package", "n/a"),
                "version": vuln.get("version", "n/a"),
                "advisory": vuln.get("advisory", "vulnerabilidad detectada"),
            })
    return advisories


def _npm_audit(root: Path, manifests: list[str]) -> list[dict]:
    advisories: list[dict] = []
    if not _which("npm"):
        advisories.append({
            "tool": "npm-audit",
            "severity": "INFO",
            "package": "n/a",
            "version": "n/a",
            "advisory": "npm no está instalado; saltando auditoría Node.js",
        })
        return advisories
    # Buscar package.json en la raíz o subcarpetas
    for manifest in manifests:
        if Path(manifest).name.lower() != "package.json":
            continue
        pkg_dir = root / Path(manifest).parent
        rc, out, err = _run_cmd(["npm", "audit", "--json"], cwd=str(pkg_dir) if pkg_dir.is_dir() else str(root))
        if rc not in (0, 1) and not out.strip():
            advisories.append({
                "tool": "npm-audit",
                "manifest": manifest,
                "severity": "INFO",
                "package": "n/a",
                "version": "n/a",
                "advisory": f"npm audit falló para {manifest}: {err.strip() or err}",
            })
            continue
        try:
            data = json.loads(out) if out.strip() else {}
        except json.JSONDecodeError:
            advisories.append({
                "tool": "npm-audit",
                "manifest": manifest,
                "severity": "INFO",
                "package": "n/a",
                "version": "n/a",
                "advisory": f"No se pudo parsear salida de npm audit para {manifest}",
            })
            continue
        advisories_data = data.get("advisories", {}) or {}
        for key, adv in advisories_data.items():
            advisories.append({
                "tool": "npm-audit",
                "manifest": manifest,
                "severity": adv.get("severity", "INFO").upper(),
                "package": adv.get("module_name", adv.get("finding", "n/a")),
                "version": adv.get("findings", [{}])[0].get("version", "n/a") if adv.get("findings") else "n/a",
                "advisory": adv.get("title", adv.get("advisory", "vulnerabilidad detectada")),
            })
    return advisories


def _cargo_audit(root: Path, manifests: list[str]) -> list[dict]:
    advisories: list[dict] = []
    if not _which("cargo-audit") and not _which("cargo"):
        advisories.append({
            "tool": "cargo-audit",
            "severity": "INFO",
            "package": "n/a",
            "version": "n/a",
            "advisory": "cargo/cargo-audit no están instalados; saltando auditoría Rust",
        })
        return advisories
    for manifest in manifests:
        if Path(manifest).name.lower() != "cargo.toml":
            continue
        toml_dir = root / Path(manifest).parent
        rc, out, err = _run_cmd(["cargo", "audit"], cwd=str(toml_dir) if toml_dir.is_dir() else str(root))
        if rc != 0 and not out.strip():
            advisories.append({
                "tool": "cargo-audit",
                "manifest": manifest,
                "severity": "INFO",
                "package": "n/a",
                "version": "n/a",
                "advisory": f"cargo audit falló para {manifest}: {err.strip() or err}",
            })
            continue
        advisories.append({
            "tool": "cargo-audit",
            "manifest": manifest,
            "severity": "INFO",
            "package": "n/a",
            "version": "n/a",
            "advisory": out.strip() or err.strip() or "cargo audit ejecutado sin avisos parseables",
        })
    return advisories


def _generate_sbom(root: Path, manifests: dict[str, list[str]]) -> tuple[bool, str]:
    """Genera un SBOM CycloneDX ligero basado en los manifiestos detectados."""
    components = []
    for mtype, files in manifests.items():
        for f in files:
            components.append({
                "type": "application",
                "bom-ref": f"pkg:{mtype}/{f}",
                "name": f,
                "version": "0.0.0",
            })
    sbom = {
        "bom-format": "CycloneDX",
        "spec-version": "1.4",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tools": [{"name": "skill.dependency_audit", "version": "0.1.0"}],
        },
        "components": components,
    }
    return True, json.dumps(sbom, indent=2, ensure_ascii=False)


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.dependency_audit", add_help=False)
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

    manifests = _detect_manifests(root)
    tools_used: list[str] = []
    advisories: list[dict] = []

    # pip-audit
    if manifests["pip"]:
        tools_used.append("pip-audit")
        advisories.extend(_pip_audit(root, manifests["pip"]))

    # npm audit
    if manifests["npm"]:
        tools_used.append("npm-audit")
        advisories.extend(_npm_audit(root, manifests["npm"]))

    # cargo audit
    if manifests["cargo"]:
        tools_used.append("cargo-audit")
        advisories.extend(_cargo_audit(root, manifests["cargo"]))

    if not any(manifests.values()):
        tools_used.append("ninguno")
        advisories.append({
            "tool": "skill.dependency_audit",
            "severity": "INFO",
            "package": "n/a",
            "version": "n/a",
            "advisory": "No se detectaron manifiestos de dependencias (pip/npm/cargo)",
        })

    # Conteo por severidad
    counts = {"CRÍTICO": 0, "ALTO": 0, "MEDIO": 0, "BAJO": 0, "INFO": 0}
    for adv in advisories:
        sev = adv.get("severity", "INFO").upper()
        if sev in counts:
            counts[sev] += 1

    # SBOM
    sbom_generated, sbom_json = _generate_sbom(root, manifests)
    sbom_path = report_dir / "sbom.cyclonedx.json"
    sbom_path.write_text(sbom_json, encoding="utf-8")

    summary = {
        "manifests_detected": manifests,
        "files_scanned": sum(len(v) for v in manifests.values()),
        "tools_used": tools_used,
        "advisories": len(advisories),
        "critical": counts["CRÍTICO"],
        "high": counts["ALTO"],
        "medium": counts["MEDIO"],
        "low": counts["BAJO"],
        "info": counts["INFO"],
        "sbom_generated": sbom_generated,
    }

    report = {
        "skill": "skill.dependency_audit",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
        "advisories": advisories,
    }

    json_path = report_dir / "dependency_audit.json"
    md_path = report_dir / "dependency_audit.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.dependency_audit",
        f"",
        f"- **Skill:** skill.dependency_audit v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Raíz auditada:** {root}",
        f"",
        f"## Resumen",
        f"",
        f"- Manifiestos detectados: {summary['files_scanned']}",
        f"- Herramientas usadas: {', '.join(summary['tools_used'])}",
        f"- Avisos totales: {summary['advisories']}",
        f"- Críticos: {summary['critical']}",
        f"- Altos: {summary['high']}",
        f"- Medios: {summary['medium']}",
        f"- Bajos: {summary['low']}",
        f"- Info: {summary['info']}",
        f"- SBOM generado: {'sí' if summary['sbom_generated'] else 'no'}",
        f"",
        f"## Manifiestos por gestor",
        f"",
    ]
    for mtype, files in manifests.items():
        lines.append(f"### {mtype}")
        if files:
            for f in files:
                lines.append(f"- {f}")
        else:
            lines.append("(ninguno)")
        lines.append("")
    lines.append("## Avisos de seguridad")
    lines.append("")
    if advisories:
        lines.append("| Herramienta | Manifiesto | Paquete | Versión | Severidad | Aviso |")
        lines.append("|-------------|------------|---------|---------|-----------|-------|")
        for adv in advisories:
            lines.append(
                f"| {adv.get('tool','')} | {adv.get('manifest','')} | {adv.get('package','')} | {adv.get('version','')} | {adv.get('severity','')} | {adv.get('advisory','')} |"
            )
    else:
        lines.append("(ningún aviso)")
    lines.append("")
    lines.append(f"## SBOM")
    lines.append(f"")
    lines.append(f"Generado en: `sbom.cyclonedx.json` (CycloneDX 1.4)")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.dependency_audit] Reporte generado en: {report_dir}")
    print(f"  Manifiestos: {summary['files_scanned']} | Avisos: {summary['advisories']}")
    print(f"  Críticos: {summary['critical']} | Altos: {summary['high']} | Medios: {summary['medium']}")
    print(f"  SBOM: {sbom_path}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
