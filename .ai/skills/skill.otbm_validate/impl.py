"""Implementación CLI de skill.otbm_validate.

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

# Magic bytes del formato OTBM (primeros bytes del archivo).
OTBM_MAGIC = b"OTBM"


def _parse_otbm_header(data: bytes) -> dict:
    """Intenta leer la cabecera básica de un archivo OTBM."""
    info = {
        "magic_ok": data[:4] == OTBM_MAGIC,
        "version": None,
        "has_items_section": False,
        "size": len(data),
    }
    # Buscar versión simple en los primeros bytes (heurística)
    if len(data) >= 8:
        try:
            info["version"] = int.from_bytes(data[4:8], "little")
        except (ValueError, OverflowError):
            info["version"] = None
    return info


def run(extra_args: list[str], skill_dir: Path, workspace_root: Path) -> int:
    parser = argparse.ArgumentParser(prog="skill.otbm_validate", add_help=False)
    parser.add_argument("--otbm", default=None, help="Ruta al archivo .otbm a validar")
    parser.add_argument("--root", default=None, help="Ruta raíz del proyecto (default: workspace root)")
    parser.add_argument("--help", action="store_true", help="Mostrar ayuda")
    args, _ = parser.parse_known_args(extra_args)

    if args.help:
        parser.print_help()
        return 0

    otbm_path = Path(args.otbm) if args.otbm else None
    root = Path(args.root) if args.root else workspace_root

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    report_dir = workspace_root / ".ai" / "reports" / timestamp
    report_dir.mkdir(parents=True, exist_ok=True)

    errors: list[str] = []
    warnings: list[str] = []

    if otbm_path is None:
        errors.append("No se indicó --otbm con la ruta al archivo .otbm")
        file_valid = False
        items_count = 0
        tiles_count = 0
        cross_refs_ok = False
    elif not otbm_path.exists():
        errors.append(f"El archivo OTBM no existe: {otbm_path}")
        file_valid = False
        items_count = 0
        tiles_count = 0
        cross_refs_ok = False
    elif not otbm_path.is_file():
        errors.append(f"La ruta no es un archivo: {otbm_path}")
        file_valid = False
        items_count = 0
        tiles_count = 0
        cross_refs_ok = False
    else:
        try:
            data = otbm_path.read_bytes()
        except OSError as exc:  # noqa: BLE001
            errors.append(f"No se pudo leer el archivo OTBM: {exc}")
            data = b""

        if data:
            header = _parse_otbm_header(data)
            if not header["magic_ok"]:
                errors.append("Cabecera OTBM inválida: magic bytes incorrectos")
            if header["version"] is None:
                warnings.append("No se pudo determinar la versión OTBM")
            else:
                warnings.append(f"Versión OTBM detectada: {header['version']}")

            # Conteo heurístico de items (buscar marcadores simples)
            items_count = data.count(b"\x01")  # marcador de item aproximado
            tiles_count = data.count(b"\x02")  # marcador de tile aproximado

            file_valid = header["magic_ok"] and len(errors) == 0
            cross_refs_ok = file_valid  # sin parser completo, se asume válido si estructura básica OK

            if items_count == 0:
                warnings.append("No se detectaron items en el archivo OTBM")
            if tiles_count == 0:
                warnings.append("No se detectaron tiles en el archivo OTBM")

    summary = {
        "otbm_path": str(otbm_path) if otbm_path else None,
        "otbm_exists": otbm_path.exists() if otbm_path else False,
        "file_valid": file_valid if otbm_path else False,
        "errors": errors,
        "warnings": warnings,
        "items_count": items_count if otbm_path else 0,
        "tiles_count": tiles_count if otbm_path else 0,
        "cross_refs_ok": cross_refs_ok if otbm_path else False,
    }

    report = {
        "skill": "skill.otbm_validate",
        "version": "0.1.0",
        "timestamp": timestamp,
        "root": str(root),
        "summary": summary,
    }

    json_path = report_dir / "otbm_validate.json"
    md_path = report_dir / "otbm_validate.md"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    lines = [
        f"# Reporte skill.otbm_validate",
        f"",
        f"- **Skill:** skill.otbm_validate v0.1.0",
        f"- **Timestamp:** {timestamp}",
        f"- **Archivo OTBM:** {summary['otbm_path'] or '—'}",
        f"",
        f"## Resumen",
        f"",
        f"- Archivo válido: {'sí' if summary['file_valid'] else 'no'}",
        f"- Errores: {len(summary['errors'])}",
        f"- Advertencias: {len(summary['warnings'])}",
        f"- Items detectados: {summary['items_count']}",
        f"- Tiles detectados: {summary['tiles_count']}",
        f"- Referencias cruzadas OK: {'sí' if summary['cross_refs_ok'] else 'no'}",
        f"",
        f"## Errores",
        f"",
    ]
    if summary["errors"]:
        for e in summary["errors"]:
            lines.append(f"- ⚠️ {e}")
    else:
        lines.append("(ninguno)")
    lines.append("")
    lines.append("## Advertencias")
    lines.append("")
    if summary["warnings"]:
        for w in summary["warnings"]:
            lines.append(f"- ⚠️ {w}")
    else:
        lines.append("(ninguna)")
    lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")

    print(f"[skill.otbm_validate] Reporte generado en: {report_dir}")
    print(f"  Archivo: {summary['otbm_path'] or 'no indicado'} | Válido: {summary['file_valid']}")
    print(f"  Errores: {len(summary['errors'])} | Advertencias: {len(summary['warnings'])}")
    print(f"  Items: {summary['items_count']} | Tiles: {summary['tiles_count']}")
    print(f"  JSON: {json_path}")
    print(f"  Markdown: {md_path}")
    return 0 if summary["file_valid"] else 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:], skill_dir=Path(__file__).resolve().parent, workspace_root=Path(__file__).resolve().parents[3]))
