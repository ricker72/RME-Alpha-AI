#!/usr/bin/env python3
"""Diagnóstico de archivos companion (spawn/monster/npc/house) de un .otbm.

No depende de agente_rme ni de RME Alpha AI — lee el .otbm como binario
crudo y hace dos cosas, cada una independiente de la otra:

1. Busca cadenas de texto imprimibles dentro de los primeros bytes del
   archivo (donde OTBM guarda los atributos del nodo de mapa, incluido
   el nombre del/los archivo(s) de spawn/house que el propio editor que
   guardó el mapa escribió ahí adentro). Esto te dice qué nombre de
   archivo espera el .otbm, sin necesidad de parsear el formato de nodos
   completo — es resistente a las diferencias de IDs de atributo entre
   forks (RME clásico vs Canary vs otros).
2. Lista qué archivos .xml existen realmente al lado del .otbm que
   coincidan con el nombre del mapa.

Si (1) y (2) coinciden y el nombre no es ni "-monster.xml" ni "-npc.xml"
por separado (por ejemplo, es un solo "-spawn.xml" combinado), es la
confirmación de la hipótesis: agente_rme espera archivos separados y tu
mapa trae el formato clásico combinado, por eso no aparece nada.

Uso:
    python diagnose_creature_sidecars.py "C:\\ruta\\a\\tu_mapa.otbm"
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Ventana de bytes donde vive el nodo OTBM_MAP_DATA con sus atributos
# (versión, ancho/alto, y los nombres de archivo externos). Generosa a
# propósito: no nos jugamos a un offset exacto porque varía por fork.
_HEADER_WINDOW = 4096

_PRINTABLE_RUN = re.compile(rb"[\x20-\x7e]{4,}")
_INTERESTING_HINTS = ("spawn", "monster", "npc", "house", ".xml")


def _extract_printable_runs(data: bytes) -> list[str]:
    return [match.group().decode("ascii", errors="replace") for match in _PRINTABLE_RUN.finditer(data)]


def main() -> int:
    if len(sys.argv) != 2:
        print(f"Uso: python {Path(sys.argv[0]).name} ruta/al/mapa.otbm")
        return 1

    otbm_path = Path(sys.argv[1]).expanduser().resolve()
    if not otbm_path.is_file():
        print(f"ERROR: no existe el archivo: {otbm_path}")
        return 1

    print(f"Analizando: {otbm_path}\n")

    # --- 1. Strings embebidos cerca del header del OTBM -----------------
    with otbm_path.open("rb") as handle:
        header_bytes = handle.read(_HEADER_WINDOW)
    runs = _extract_printable_runs(header_bytes)
    hinted = [run for run in runs if any(hint in run.lower() for hint in _INTERESTING_HINTS)]

    print(f"-- Cadenas de texto en los primeros {_HEADER_WINDOW} bytes del .otbm --")
    if hinted:
        for run in hinted:
            print(f"  · {run!r}")
    else:
        print("  (ninguna cadena con 'spawn'/'monster'/'npc'/'house'/'.xml' en esa ventana)")
        print("  Todas las cadenas imprimibles encontradas, por si el nombre está ahí igual:")
        for run in runs[:30]:
            print(f"    {run!r}")
        if len(runs) > 30:
            print(f"    … y {len(runs) - 30} más")

    # --- 2. Archivos hermanos reales en disco ----------------------------
    print(f"\n-- Archivos .xml junto a {otbm_path.name} --")
    stem = otbm_path.stem
    siblings = sorted(otbm_path.parent.glob(f"{stem}*.xml"))
    if siblings:
        for sibling in siblings:
            print(f"  · {sibling.name}  ({sibling.stat().st_size} bytes)")
    else:
        print(f"  (no hay ningún .xml que empiece con '{stem}' en {otbm_path.parent})")
        print("  Otros .xml en esa carpeta, por si el nombre no matchea el stem:")
        for other in sorted(otbm_path.parent.glob("*.xml"))[:20]:
            print(f"    · {other.name}")

    print(
        "\nMandame la salida completa de este script (las dos secciones) — "
        "con eso confirmo si el nombre/formato del companion file es el "
        "problema, sin necesidad de que copies nada a mano."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
