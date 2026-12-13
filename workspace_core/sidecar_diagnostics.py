"""Sidecar diagnostics — shared logic for .otbm companion-file checks.

Used by both ``scripts/diagnose_creature_sidecars.py`` (standalone CLI)
and the in-app ``SidecarDiagnosticsHud`` panel. Reads the .otbm as raw
bytes (no OTBM node parsing, so it is resilient to attribute-ID
differences between forks: classic RME vs Canary vs others) and reports:

1. Printable strings inside the first bytes of the file (where OTBM
   stores the map-node attributes, including the external spawn/house
   file name(s) written by the editor that saved the map).
2. Which ``<stem>*.xml`` files actually exist next to the .otbm.
3. A verdict: whether the map expects the split
   ``-monster.xml``/``-npc.xml`` files the certified Core loads, the
   classic combined ``-spawn.xml``, or nothing recognizable.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

#: Byte window holding the OTBM_MAP_DATA node attributes. Generous on
#: purpose: the exact offset varies per fork.
HEADER_WINDOW = 4096

_PRINTABLE_RUN = re.compile(rb"[\x20-\x7e]{4,}")
INTERESTING_HINTS = ("spawn", "monster", "npc", "house", ".xml")


def extract_printable_runs(data: bytes) -> list[str]:
    """Decode printable ASCII runs from raw bytes."""
    return [match.group().decode("ascii", errors="replace") for match in _PRINTABLE_RUN.finditer(data)]


def header_hint_runs(data: bytes) -> list[str]:
    """Printable runs mentioning spawn/monster/npc/house/.xml."""
    return [
        run
        for run in extract_printable_runs(data)
        if any(hint in run.lower() for hint in INTERESTING_HINTS)
    ]


@dataclass
class SidecarDiagnosis:
    """Full result of :func:`analyze_otbm_sidecars`."""

    otbm_path: Path
    header_hints: list[str] = field(default_factory=list)
    all_header_runs: list[str] = field(default_factory=list)
    siblings: list[tuple[str, int]] = field(default_factory=list)
    other_xml: list[str] = field(default_factory=list)
    verdict: str = ""
    error: str = ""


def analyze_otbm_sidecars(otbm_path: str | Path) -> SidecarDiagnosis:
    """Analyze one .otbm file; never raises, errors land in ``error``."""
    path = Path(otbm_path).expanduser()
    diagnosis = SidecarDiagnosis(otbm_path=path)
    if not path.is_file():
        diagnosis.error = f"no existe el archivo: {path}"
        return diagnosis
    try:
        with path.open("rb") as handle:
            header_bytes = handle.read(HEADER_WINDOW)
    except OSError as exc:
        diagnosis.error = f"no se pudo leer {path}: {exc}"
        return diagnosis

    diagnosis.all_header_runs = extract_printable_runs(header_bytes)
    diagnosis.header_hints = header_hint_runs(header_bytes)

    stem = path.stem
    try:
        siblings = sorted(path.parent.glob(f"{stem}*.xml"))
    except OSError:
        siblings = []
    for sibling in siblings:
        try:
            size = sibling.stat().st_size
        except OSError:
            size = -1
        diagnosis.siblings.append((sibling.name, size))
    if not siblings:
        try:
            diagnosis.other_xml = sorted(
                candidate.name for candidate in path.parent.glob("*.xml")
            )[:20]
        except OSError:
            diagnosis.other_xml = []

    hinted = " ".join(diagnosis.header_hints).lower()
    sibling_names = " ".join(name.lower() for name, _ in diagnosis.siblings)
    combined = f"{hinted} {sibling_names}"
    has_monster = "-monster.xml" in combined
    has_npc = "-npc.xml" in combined
    has_combined = "-spawn.xml" in combined
    house_hint = "house" in combined or "-house.xml" in combined
    if has_monster and has_npc:
        diagnosis.verdict = (
            "OK: el mapa referencia archivos separados -monster.xml y -npc.xml, "
            "que es lo que el Core certificado carga (parse_spawn_sidecars)."
        )
    elif has_combined and not (has_monster or has_npc):
        diagnosis.verdict = (
            "DESAJUSTE CONFIRMADO: el mapa trae el formato clásico combinado "
            "(-spawn.xml). El Core certificado espera -monster.xml y -npc.xml "
            "por separado: por eso no aparece nada. Convertí el combinado en "
            "los dos archivos separados junto al .otbm."
        )
    elif not diagnosis.siblings and not diagnosis.header_hints:
        diagnosis.verdict = (
            "Sin pistas: ni el header del .otbm ni la carpeta mencionan "
            "companions. Revisá que el mapa tenga spawns y que los .xml estén "
            "junto al .otbm con el mismo stem."
        )
    else:
        parts = []
        if house_hint:
            parts.append("hay mención a houses")
        if has_monster or has_npc:
            parts.append("solo uno de -monster.xml/-npc.xml detectado (falta el otro)")
        diagnosis.verdict = (
            "Parcial: " + ("; ".join(parts) if parts else "hay pistas pero el par "
            "monster/npc no está completo. Revisá el detalle abajo.")
        )
    return diagnosis


def format_report(diagnosis: SidecarDiagnosis) -> str:
    """Plain-text report, ready to paste into a ticket."""
    lines = [f"Sidecars — {diagnosis.otbm_path}"]
    if diagnosis.error:
        return "\n".join(lines + [f"ERROR: {diagnosis.error}"])
    lines.append(f"-- Header ({HEADER_WINDOW} bytes) --")
    if diagnosis.header_hints:
        lines.extend(f"· {run!r}" for run in diagnosis.header_hints)
    else:
        lines.append("(sin cadenas spawn/monster/npc/house/.xml)")
        lines.extend(f"  {run!r}" for run in diagnosis.all_header_runs[:30])
    lines.append(f"-- XML junto al mapa ({diagnosis.otbm_path.stem}*.xml) --")
    if diagnosis.siblings:
        lines.extend(f"· {name} ({size} bytes)" for name, size in diagnosis.siblings)
    else:
        lines.append("(ninguno con ese stem)")
        lines.extend(f"  · {name}" for name in diagnosis.other_xml)
    lines.append(f"Veredicto: {diagnosis.verdict}")
    return "\n".join(lines)
