"""Fase 2: sincronización de tilesets/ (dialecto RME clásico, in-place).

Formato: ``<tileset name>`` → secciones (``items``/``doodad``/``terrain``/
``raw``/...) → ``<item id>`` / ``<item fromid toid>`` / ``<brush name>``.
Todo lo existente se preserva byte a byte; Confirmar aplica:

- Corrección ``toid1`` → ``toid`` (el loader solo lee ``toid``; con ``toid1``
  la entrada no aporta ningún ID — hoy solo ``food.xml``).
- Altas ``<item id>`` validadas (existen en el pack, sección válida del
  ``SECTION_TO_PAGE`` del loader, ID sin cobertura) en posición ordenada.

Los IDs muertos solo se REPORTAN (nunca se borran solos) y los
``<brush name>`` quedan intactos (viven en brushs/, otra fase).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .compare import parse_xml
from .source import MaterialSyncError

_ITEM_RE = re.compile(r"<item\s+[^>]*?/>")
_BRUSH_RE = re.compile(r'<brush\s+[^>]*?name="([^"]+)"')
_VALID_SECTIONS = {
    "terrain", "ground", "grounds", "wall", "walls", "terrain_and_raw",
    "doodad", "doodads", "doodad_and_raw", "item", "items", "items_and_raw",
    "house", "houses", "creature", "creatures", "monster", "monsters",
    "npc", "npcs", "waypoint", "waypoints", "zone", "zones", "raw",
}
_RANGE_CAP = 256  # mismo tope que el loader certificado


@dataclass
class TilesetEntry:
    kind: str  # "single" | "range" | "brush" | "toid1" | "unknown"
    ids: tuple[int, ...]
    line_index: int
    raw_line: str
    brush_name: str = ""


@dataclass
class TilesetSection:
    tag: str
    line_index: int
    close_line: int
    entries: list[TilesetEntry] = field(default_factory=list)


@dataclass
class TilesetDoc:
    path: Path
    lines: list[str]
    name: str
    sections: list[TilesetSection]
    diagnostics: list[str] = field(default_factory=list)


@dataclass
class TilesetDiff:
    dead: list[tuple[str, int]] = field(default_factory=list)  # (fichero, id)
    toid1_fixes: list[tuple[str, int]] = field(default_factory=list)  # (fichero, línea 1-based)
    new_ids: list[int] = field(default_factory=list)
    unknown_brushes: list[tuple[str, str]] = field(default_factory=list)  # (fichero, brush)
    excluded: list[tuple[str, int]] = field(default_factory=list)  # fluidos OTB

    def summary(self) -> str:
        text = (
            f"{len(self.dead)} muertos, {len(self.toid1_fixes)} toid1, "
            f"{len(self.new_ids)} nuevos sin cobertura, "
            f"{len(self.unknown_brushes)} brushes desconocidos."
        )
        if self.excluded:
            text += f" {len(self.excluded)} fluidos excluidos."
        return text


@dataclass
class Placement:
    """Propuesta (típicamente de la IA) para colocar IDs nuevos."""

    file: str  # nombre de fichero dentro de tilesets/
    section: str  # tag de sección
    ids: list[int]


def _int_or_none(value: object) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _ids_from_item_element(element: ET.Element) -> tuple[tuple[int, ...], str]:
    single = _int_or_none(element.attrib.get("id"))
    if single is not None:
        return (single,), "single"
    start = _int_or_none(element.attrib.get("fromid"))
    end = _int_or_none(element.attrib.get("toid"))
    if start is not None and end is not None and start <= end:
        return tuple(range(start, min(end, start + _RANGE_CAP - 1) + 1)), "range"
    if start is not None and _int_or_none(element.attrib.get("toid1")) is not None:
        return (), "toid1"
    return (), "unknown"


def parse_tileset_file(path: Path) -> TilesetDoc:
    """Parsea un fichero tileset registrando líneas para edición quirúrgica."""
    diagnostics: list[str] = []
    root = parse_xml(path, diagnostics)
    try:
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    except OSError as exc:
        raise MaterialSyncError(f"No se pudo leer {path}: {exc}") from exc
    doc = TilesetDoc(path=Path(path), lines=lines, name="", sections=[], diagnostics=diagnostics)
    if root is None:
        return doc
    tilesets = root.findall(".//tileset")
    if not tilesets:
        doc.diagnostics.append(f"{path}: sin <tileset>")
        return doc
    doc.name = (tilesets[0].attrib.get("name") or Path(path).stem).strip()
    for tileset in tilesets:
        for section in list(tileset):
            tag = re.sub(r"[^a-z0-9]+", "-", section.tag.strip().lower()).strip("-")
            entries: list[TilesetEntry] = []
            for entry in list(section):
                entry_tag = re.sub(r"[^a-z0-9]+", "-", entry.tag.strip().lower()).strip("-")
                line_index = _locate_entry_line(lines, entry)
                if entry_tag == "brush":
                    name = (entry.attrib.get("name") or "").strip()
                    entries.append(TilesetEntry("brush", (), line_index, "", name))
                elif entry_tag == "item":
                    ids, kind = _ids_from_item_element(entry)
                    raw = lines[line_index] if 0 <= line_index < len(lines) else ""
                    entries.append(TilesetEntry(kind, ids, line_index, raw))
                    if kind == "toid1":
                        doc.diagnostics.append(
                            f"{path}:{line_index + 1}: toid1 sin efecto (el loader solo lee toid)"
                        )
                    elif kind == "unknown":
                        doc.diagnostics.append(f"{path}:{line_index + 1}: <item> sin id/rango válido")
            doc.sections.append(TilesetSection(tag, -1, -1, entries))
    _locate_section_bounds(doc)
    return doc


def _locate_entry_line(lines: list[str], entry: ET.Element) -> int:
    """Línea del <item .../> o <brush .../> (los tilesets son un elemento por línea)."""
    needle_id = entry.attrib.get("id")
    needle_name = entry.attrib.get("name")
    for index, line in enumerate(lines):
        stripped = line.strip()
        if not stripped.startswith(f"<{entry.tag}"):
            continue
        if needle_id is not None and f'id="{needle_id}"' in stripped:
            return index
        if needle_id is None and needle_name is not None and f'name="{needle_name}"' in stripped:
            return index
        if needle_id is None and needle_name is None and "fromid" in stripped:
            fromid = entry.attrib.get("fromid", "")
            if f'fromid="{fromid}"' in stripped:
                return index
    return -1


def _locate_section_bounds(doc: TilesetDoc) -> None:
    """Líneas de apertura/cierre de cada sección (una sección por línea)."""
    for section in doc.sections:
        opened = False
        for index, line in enumerate(doc.lines):
            stripped = line.strip()
            if not opened and (stripped == f"<{section.tag}>" or stripped.startswith(f"<{section.tag}>") or stripped.startswith(f"<{section.tag} ")):
                section.line_index = index
                opened = True
            elif opened and stripped.startswith(f"</{section.tag}"):
                section.close_line = index
                break


def brush_names_in_brushs(material_root: Path) -> set[str]:
    """Nombres de brush definidos en brushs/ (para validar referencias)."""
    names: set[str] = set()
    brushs = Path(material_root) / "brushs"
    if not brushs.is_dir():
        return names
    for path in sorted(brushs.glob("*.xml")):
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for match in _BRUSH_RE.finditer(text):
            names.add(match.group(1).strip().lower())
    return names


def diff_tilesets(
    docs: list[TilesetDoc],
    has_id: Any,
    provider_ids: set[int] | None = None,
    known_brushes: set[str] | None = None,
) -> TilesetDiff:
    """Compara los tilesets contra el pack. Solo lectura."""
    from .compare import is_known_non_appearance

    diff = TilesetDiff()
    covered: set[int] = set()
    for doc in docs:
        for section in doc.sections:
            for entry in section.entries:
                if entry.kind in ("single", "range"):
                    covered |= set(entry.ids)
                    for item_id in entry.ids:
                        if not has_id(item_id):
                            target = (diff.excluded if is_known_non_appearance(item_id)
                                      else diff.dead)
                            target.append((str(doc.path), item_id))
                elif entry.kind == "toid1":
                    diff.toid1_fixes.append((str(doc.path), entry.line_index + 1))
                elif entry.kind == "brush" and known_brushes is not None:
                    if entry.brush_name.lower() not in known_brushes:
                        diff.unknown_brushes.append((str(doc.path), entry.brush_name))
    if provider_ids is not None:
        diff.new_ids = sorted(provider_ids - covered)
    return diff


def validate_placements(
    placements: list[Placement],
    material_root: Path,
    has_id: Any,
    covered: set[int],
) -> tuple[list[Placement], list[str]]:
    """Valida propuestas de colocación (fail-closed para la IA).

    Acepta solo: fichero existente en tilesets/, sección válida del loader,
    IDs existentes en el pack y sin cobertura. Devuelve (válidas, rechazos).
    """
    valid: list[Placement] = []
    rejected: list[str] = []
    for placement in placements:
        target = (Path(material_root) / "tilesets" / placement.file)
        if not target.is_file():
            rejected.append(f"{placement.file}: fichero inexistente en tilesets/")
            continue
        if placement.section not in _VALID_SECTIONS:
            rejected.append(f"{placement.file}: sección inválida {placement.section}")
            continue
        clean = sorted({i for i in placement.ids if isinstance(i, int)})
        bad = [i for i in clean if not has_id(i)]
        if bad:
            rejected.append(f"{placement.file}: IDs fuera del pack {bad[:10]}")
            continue
        taken = [i for i in clean if i in covered]
        if taken:
            rejected.append(f"{placement.file}: IDs ya cubiertos {taken[:10]}")
            continue
        if not clean:
            rejected.append(f"{placement.file}: sin IDs")
            continue
        valid.append(Placement(placement.file, placement.section, clean))
    return valid, rejected


def apply_placements(
    docs: dict[str, TilesetDoc], placements: list[Placement]
) -> dict[str, str]:
    """Genera los textos con altas ordenadas por id dentro de cada sección.

    Devuelve {nombre_fichero: nuevo_texto}. No escribe (eso lo hace writer).
    """
    grouped: dict[str, list[Placement]] = {}
    for placement in placements:
        grouped.setdefault(placement.file, []).append(placement)
    results: dict[str, str] = {}
    for filename, items in grouped.items():
        doc = docs[filename]
        insertions: list[tuple[int, int, str]] = []
        for placement in items:
            section = next((s for s in doc.sections if s.tag == placement.section), None)
            if section is None or section.close_line < 0:
                raise MaterialSyncError(f"{filename}: sección {placement.section} no localizada")
            usable = [e for e in section.entries
                      if e.kind in ("single", "range") and e.ids and e.line_index >= 0]
            for item_id in sorted(placement.ids):
                insert_at = section.close_line
                for entry in sorted(usable, key=lambda e: e.ids[0]):
                    if entry.ids[0] > item_id:
                        insert_at = entry.line_index
                        break
                insertions.append((insert_at, item_id, f'\t\t\t<item id="{item_id}"/>\n'))
        lines = list(doc.lines)
        # Descendente por (línea, id): al insertar en el mismo punto, el id
        # mayor entra primero y el orden final queda ascendente.
        for insert_at, _, text in sorted(insertions, key=lambda t: (t[0], t[1]), reverse=True):
            lines.insert(min(insert_at, len(lines)), text)
        results[filename] = "".join(lines)
    return results


def fix_toid1_lines(doc: TilesetDoc) -> str:
    """Reescribe toid1 → toid en las líneas afectadas (resto intacto)."""
    lines = list(doc.lines)
    for section in doc.sections:
        for entry in section.entries:
            if entry.kind == "toid1" and 0 <= entry.line_index < len(lines):
                lines[entry.line_index] = lines[entry.line_index].replace("toid1=", "toid=")
    return "".join(lines)


def build_placement_prompt(
    new_ids: list[tuple[int, str]],
    inventory: list[tuple[str, str, int]],
    max_ids: int = 200,
) -> tuple[str, str]:
    """Prompt para que la IA proponga (fichero, sección, ids).

    ``new_ids``: [(id, nombre)] sin cobertura. ``inventory``: [(fichero,
    sección, nº entradas)] del árbol destino. Respuesta exigida: JSON lista
    de {"file", "section", "ids"} en bloque ```json.
    """
    shown = [(i, n) for i, n in new_ids[:max_ids] if n]
    inv = "\n".join(f"- {f} / {s} ({n} entradas)" for f, s, n in inventory)
    system = (
        "Eres el curador de tilesets de RME Alpha AI. Respondes SOLO con un "
        "bloque ```json con una lista de {file, section, ids}. file debe ser "
        "un fichero de la lista; section una sección de ese fichero; ids "
        "solo de la lista de IDs. Si dudas de un ID, omítelo."
    )
    prompt = (
        f"Ficheros y secciones disponibles:\n{inv}\n\n"
        f"IDs nuevos con nombre (id: nombre):\n"
        + "\n".join(f"- {i}: {n}" for i, n in shown)
        + "\n\nPropón la colocación de los que reconozcas por nombre/familia."
    )
    return system, prompt


def parse_placements_response(text: str) -> list[Placement]:
    """Extrae [{"file","section","ids"}] del bloque ```json (fail-closed)."""
    import json as _json

    if not isinstance(text, str) or not text.strip():
        raise MaterialSyncError(
            "Respuesta vacía o inválida de la IA. Cópiala a tu asistente para el parche."
        )
    match = re.search(r"```json\s*(.*?)```", text, re.S)
    candidate = match.group(1) if match else text
    try:
        data = _json.loads(candidate.strip())
    except ValueError as exc:
        raise MaterialSyncError(
            "La IA no devolvió un JSON válido. Cópialo a tu asistente para el parche."
        ) from exc
    if not isinstance(data, list):
        raise MaterialSyncError("La IA no devolvió una lista de colocaciones.")
    placements: list[Placement] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        try:
            placements.append(Placement(
                file=str(row["file"]), section=str(row["section"]),
                ids=[int(i) for i in row["ids"]],
            ))
        except (KeyError, TypeError, ValueError):
            continue
    if not placements:
        raise MaterialSyncError("La IA no propuso colocaciones aprovechables.")
    return placements


def describe_construction(docs: dict[str, TilesetDoc]) -> str:
    """Resume cómo están construidos los tilesets (lo que aprende el escaneo)."""
    sections: dict[str, int] = {}
    singles = ranges = brushes = 0
    for doc in docs.values():
        for section in doc.sections:
            sections[section.tag] = sections.get(section.tag, 0) + 1
            for entry in section.entries:
                if entry.kind == "single":
                    singles += 1
                elif entry.kind == "range":
                    ranges += 1
                elif entry.kind == "brush":
                    brushes += 1
    top = ",".join(f"{tag}×{n}" for tag, n in sorted(sections.items())[:8])
    return (
        f"{len(docs)} ficheros <tileset name> con secciones [{top}]; "
        f"{singles} item simples, {ranges} rangos, {brushes} refs <brush>; "
        "orden de fichero preservado."
    )


def load_tileset_docs(material_root: Path) -> dict[str, TilesetDoc]:
    """Todos los ficheros de tilesets/ del árbol destino."""
    tilesets = Path(material_root) / "tilesets"
    if not tilesets.is_dir():
        raise MaterialSyncError(f"Sin carpeta tilesets/ en {material_root}")
    docs: dict[str, TilesetDoc] = {}
    for path in sorted(tilesets.glob("*.xml")):
        docs[path.name] = parse_tileset_file(path)
    if not docs:
        raise MaterialSyncError(f"tilesets/ vacío en {material_root}")
    return docs
