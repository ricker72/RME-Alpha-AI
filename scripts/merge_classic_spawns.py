#!/usr/bin/env python3
"""Fusiona spawns clásicos (<spawns>/<spawn>) al split Canary (<monsters>/<monster>).

Contexto Naxedmap11: el mapa trae Naxedmap11-spawn.xml clásico (2712
nodos, 202 nombres) ADEMÁS del split -monster.xml (2153 nodos). El Core
certificado solo carga el split (parse_spawn_sidecars): 160 nombres que
viven solo en el clásico nunca aparecen en el viewport.

Qué hace (sin sobrescribir nada):
1. Lee los centros (centerx,centery,centerz) ya presentes en monster.xml.
2. De spawn.xml toma cada <spawn> CON hijos <monster name=...>; los
   vacíos se reportan y se omiten (el loader los descartaría igual).
3. Omite centros que ya existen en monster.xml (el loader conserva el
   primero por coordenada: duplicarlos no tendría efecto y solo
   inflaría el archivo). Se reportan como colisiones.
4. Escribe un archivo NUEVO (default: <monster>.merged.xml) con los
   nodos originales + los convertidos (tag spawn->monster, hijos y
   atributos intactos: el formato de hijos es idéntico).

Uso:
    python scripts/merge_classic_spawns.py \\
        "C:\\...\\world\\Naxedmap11-monster.xml" \\
        "C:\\...\\world\\Naxedmap11-spawn.xml" \\
        [--output RUTA] [--force]

Después: renombrá el .merged.xml a -monster.xml (con backup) y recargá
el mapa. Verificá en Diagnostics que ya no falten esos nombres.
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _centers(root: ET.Element) -> set[tuple[str, str, str]]:
    found = set()
    for node in list(root):
        try:
            found.add((
                str(node.get("centerx", "")).strip(),
                str(node.get("centery", "")).strip(),
                str(node.get("centerz", "")).strip(),
            ))
        except Exception:
            continue
    return found


def _named_children(node: ET.Element) -> list[ET.Element]:
    return [
        child for child in list(node)
        if (child.get("name") or "").strip()
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("monster_xml", help="Split actual (-monster.xml, no se modifica)")
    parser.add_argument("spawn_xml", help="Clásico (-spawn.xml, no se modifica)")
    parser.add_argument("--output", default=None, help="Destino (default: <monster>.merged.xml junto al monster)")
    parser.add_argument("--force", action="store_true", help="Sobrescribir el destino si ya existe")
    args = parser.parse_args()

    monster_path = Path(args.monster_xml).expanduser()
    spawn_path = Path(args.spawn_xml).expanduser()
    for path in (monster_path, spawn_path):
        if not path.is_file():
            print(f"ERROR: no existe {path}")
            return 1
    output = Path(args.output).expanduser() if args.output else monster_path.with_suffix(".merged.xml")
    if output.exists() and not args.force:
        print(f"ERROR: {output} ya existe (usá --force para regenerarlo)")
        return 1

    monster_tree = ET.parse(str(monster_path))
    monster_root = monster_tree.getroot()
    if monster_root.tag.casefold() != "monsters":
        print(f"ERROR: {monster_path} no es split (root <{monster_root.tag}>, espero <monsters>)")
        return 1
    spawn_tree = ET.parse(str(spawn_path))
    spawn_root = spawn_tree.getroot()
    if spawn_root.tag.casefold() != "spawns":
        print(f"ERROR: {spawn_path} no es clásico (root <{spawn_root.tag}>, espero <spawns>)")
        return 1

    existing = _centers(monster_root)
    added = 0
    skipped_collision = 0
    skipped_empty = 0
    for node in list(spawn_root):
        if node.tag.casefold() != "spawn":
            continue
        center = (
            str(node.get("centerx", "")).strip(),
            str(node.get("centery", "")).strip(),
            str(node.get("centerz", "")).strip(),
        )
        if not _named_children(node):
            skipped_empty += 1
            continue
        if center in existing:
            skipped_collision += 1
            continue
        converted = ET.Element("monster", dict(node.attrib))
        for child in list(node):
            converted.append(ET.Element(child.tag, dict(child.attrib)))
        monster_root.append(converted)
        existing.add(center)
        added += 1

    if hasattr(ET, "indent"):
        ET.indent(monster_tree, space="  ")
    monster_tree.write(str(output), encoding="utf-8", xml_declaration=True)
    print(f"OK: {output}")
    print(f"  centros originales : {len(_centers(monster_root)) - added}")
    print(f"  agregados del clásico: {added}")
    print(f"  omitidos (centro ya existía): {skipped_collision}")
    print(f"  omitidos (spawn vacío): {skipped_empty}")
    print("Renombrá el .merged.xml a -monster.xml (guardá backup) y recargá el mapa.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
