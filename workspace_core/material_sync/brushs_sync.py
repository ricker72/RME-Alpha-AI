"""Fase 3: sincronización de brushs/ (dialecto RME clásico, in-place).

Bloques ``<brush name type ...>...</brush>`` (o autocontenidos). Semántica del
loader certificado (``_brush_from_element``):

- ``ground``: solo ``./item`` directos; otros tipos: ``.//item`` anidados.
- ``wall``: además ``.//wall//item`` + ``.//wall//door`` (puertas y ventanas).
- ``.//border`` vive en otro namespace: se reporta, nunca se valida ni toca.
- ``lookid``/``server_lookid``: icono; si falta se hereda del primer ID.

Confirmar aplica altas ``<item id chance>`` validadas (existen en el pack,
brush existente de tipo compatible, slot ``wall`` existente si aplica,
``chance`` 0..10000, ID sin cobertura en brushs/). Los muertos solo se
reportan; los brushes vacíos son placeholders intencionales (se informan,
no se tocan).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .compare import parse_xml
from .source import MaterialSyncError

_BRUSH_OPEN = re.compile(r"<brush\s+([^>]*?)(/>|>)")
_CLOSE_BRUSH = "</brush>"
_WALL_OPEN = re.compile(r'<wall\s+[^>]*?type="([^"]+)"[^>]*?>')
_CLOSE_WALL = "</wall>"
_GROUND_TYPES = {"ground", "wall", "doodad", "carpet", "table"}


@dataclass
class BrushBlock:
    name: str
    brush_type: str
    start_line: int
    end_line: int  # línea del /> o </brush> (inclusiva)
    attrs: dict[str, str]
    item_ids: tuple[int, ...] = ()  # según semántica del loader
    wall_ids: tuple[int, ...] = ()
    wall_slots: tuple[str, ...] = ()
    border_count: int = 0
    icon_id: int | None = None


@dataclass
class BrushDoc:
    path: Path
    lines: list[str]
    brushes: list[BrushBlock]
    diagnostics: list[str] = field(default_factory=list)


@dataclass
class BrushDiff:
    dead: list[tuple[str, str, int]] = field(default_factory=list)  # (fichero, brush, id)
    empty: list[tuple[str, str]] = field(default_factory=list)  # placeholders
    new_ids: list[int] = field(default_factory=list)
    border_refs: int = 0
    excluded: list[tuple[str, str, int]] = field(default_factory=list)  # fluidos OTB

    def summary(self) -> str:
        text = (
            f"{len(self.dead)} muertos, {len(self.empty)} vacíos, "
            f"{len(self.new_ids)} nuevos sin cobertura, {self.border_refs} border refs."
        )
        if self.excluded:
            text += f" {len(self.excluded)} fluidos excluidos."
        return text


@dataclass
class BrushPlacement:
    """Propuesta (típicamente de la IA) para añadir items a un brush."""

    file: str  # fichero dentro de brushs/
    brush: str  # nombre exacto del brush
    ids: list[int]
    chance: int = 25
    wall: str = ""  # slot wall requerido si el brush es type=wall


def _int_or_none(value: object) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _line_index(offsets: list[int], pos: int) -> int:
    import bisect

    return bisect.bisect_right(offsets, pos) - 1


def parse_brush_file(path: Path) -> BrushDoc:
    """Parsea un fichero brush registrando spans para edición quirúrgica."""
    diagnostics: list[str] = []
    root = parse_xml(path, diagnostics)
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise MaterialSyncError(f"No se pudo leer {path}: {exc}") from exc
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    doc = BrushDoc(path=Path(path), lines=lines, brushes=[], diagnostics=diagnostics)
    if root is None:
        return doc
    def _sanitize(fragment: str) -> str:
        fragment = re.sub(r"\s--.*?--", "", fragment)
        return re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#[0-9]+;|#x[0-9a-fA-F]+;)", "&amp;", fragment)

    for match in _BRUSH_OPEN.finditer(text):
        raw_attrs = match.group(1)
        attrs = dict(re.findall(r'(\w[\w-]*)="([^"]*)"', _sanitize(raw_attrs)))
        name = (attrs.get("name") or "").strip()
        brush_type = (attrs.get("type") or "").strip()
        if not name:
            continue
        start = _line_index(offsets, match.start())
        if match.group(2) == "/>":
            end = _line_index(offsets, match.end() - 1)
            element = ET.fromstring(f"<brush {_sanitize(raw_attrs)}/>")
        else:
            close = text.find(_CLOSE_BRUSH, match.end())
            if close < 0:
                doc.diagnostics.append(f"{path}:{start + 1}: <brush {name}> sin cierre")
                continue
            end = _line_index(offsets, close + len(_CLOSE_BRUSH) - 1)
            # Mismo saneado del loader: "-- ... --" suelto y & crudo.
            inner = _sanitize(text[match.end():close])
            try:
                element = ET.fromstring(f"<brush {_sanitize(raw_attrs)}>{inner}</brush>")
            except ET.ParseError as exc:
                doc.diagnostics.append(f"{path}:{start + 1}: brush {name} no parsea: {exc}")
                continue
        direct = tuple(_ids_from_elements(element.findall("./item")))
        nested = tuple(_ids_from_elements(element.findall(".//item")))
        item_ids = direct if brush_type == "ground" else nested
        wall_ids = tuple(dict.fromkeys(
            _ids_from_elements(element.findall(".//wall//item"))
            + _ids_from_elements(element.findall(".//wall//door"))
        ))
        wall_slots = tuple(dict.fromkeys(
            (w.attrib.get("type") or "").strip()
            for w in element.findall(".//wall") if (w.attrib.get("type") or "").strip()
        ))
        border_count = len(element.findall(".//border"))
        icon = _int_or_none(element.attrib.get("server_lookid")) or _int_or_none(element.attrib.get("lookid"))
        if icon is None:
            icon = next(iter(item_ids or wall_ids), None)
        doc.brushes.append(BrushBlock(
            name=name, brush_type=brush_type, start_line=start, end_line=end,
            attrs=attrs, item_ids=item_ids, wall_ids=wall_ids,
            wall_slots=wall_slots, border_count=border_count, icon_id=icon,
        ))
    return doc


def _ids_from_elements(elements: list[ET.Element]) -> list[int]:
    ids: list[int] = []
    for element in elements:
        single = _int_or_none(element.attrib.get("id"))
        if single is not None:
            ids.append(single)
            continue
        start = _int_or_none(element.attrib.get("fromid"))
        end = _int_or_none(element.attrib.get("toid"))
        if start is not None and end is not None and start <= end:
            ids.extend(range(start, min(end, start + 255) + 1))
    return ids


def diff_brushs(
    docs: list[BrushDoc],
    has_id: Any,
    provider_ids: set[int] | None = None,
) -> BrushDiff:
    """Compara los brushs contra el pack. Solo lectura."""
    from .compare import is_known_non_appearance

    diff = BrushDiff()
    covered: set[int] = set()
    for doc in docs:
        for brush in doc.brushes:
            for item_id in brush.item_ids + brush.wall_ids:
                covered.add(item_id)
                if not has_id(item_id):
                    target = (diff.excluded if is_known_non_appearance(item_id)
                              else diff.dead)
                    target.append((str(doc.path), brush.name, item_id))
            if (brush.brush_type in _GROUND_TYPES and not brush.item_ids
                    and not brush.wall_ids and brush.icon_id is None):
                diff.empty.append((str(doc.path), brush.name))
            diff.border_refs += brush.border_count
    if provider_ids is not None:
        diff.new_ids = sorted(provider_ids - covered)
    return diff


def validate_brush_placements(
    placements: list[BrushPlacement],
    docs: dict[str, BrushDoc],
    has_id: Any,
    covered: set[int],
) -> tuple[list[BrushPlacement], list[str]]:
    """Valida propuestas de alta en brushes (fail-closed para la IA)."""
    valid: list[BrushPlacement] = []
    rejected: list[str] = []
    index = {name: (fname, brush) for fname, doc in docs.items()
             for brush in doc.brushes for name in (brush.name.lower(),)}
    for placement in placements:
        key = (placement.brush or "").strip().lower()
        found = index.get(key)
        if found is None:
            rejected.append(f"brush desconocido: {placement.brush}")
            continue
        filename, brush = found
        if brush.brush_type == "wall" and not placement.wall:
            rejected.append(f"{placement.brush}: wall exige slot (horizontal/vertical/...)")
            continue
        if brush.brush_type == "wall" and placement.wall not in brush.wall_slots:
            rejected.append(f"{placement.brush}: slot inexistente {placement.wall}")
            continue
        if not (0 <= placement.chance <= 10000):
            rejected.append(f"{placement.brush}: chance fuera de 0..10000")
            continue
        clean = sorted({i for i in placement.ids if isinstance(i, int)})
        bad = [i for i in clean if not has_id(i)]
        if bad:
            rejected.append(f"{placement.brush}: IDs fuera del pack {bad[:10]}")
            continue
        taken = [i for i in clean if i in covered]
        if taken:
            rejected.append(f"{placement.brush}: IDs ya cubiertos {taken[:10]}")
            continue
        if not clean:
            rejected.append(f"{placement.brush}: sin IDs")
            continue
        valid.append(BrushPlacement(
            file=filename, brush=brush.name, ids=clean,
            chance=placement.chance, wall=placement.wall,
        ))
    return valid, rejected


def apply_brush_placements(
    docs: dict[str, BrushDoc], placements: list[BrushPlacement]
) -> dict[str, str]:
    """Genera los textos con altas <item id chance>. No escribe."""
    grouped: dict[str, list[BrushPlacement]] = {}
    for placement in placements:
        grouped.setdefault(placement.file, []).append(placement)
    results: dict[str, str] = {}
    for filename, items in grouped.items():
        doc = docs[filename]
        insertions: list[tuple[int, int, str]] = []  # (línea, id, texto)
        for placement in items:
            brush = next((b for b in doc.brushes if b.name.lower() == placement.brush.lower()), None)
            if brush is None:
                raise MaterialSyncError(f"{filename}: brush {placement.brush} no localizado")
            if brush.brush_type == "wall":
                anchor = _wall_slot_close(doc.lines, brush, placement.wall)
                indent = "\t\t\t"
            else:
                anchor = brush.end_line  # línea del </brush>
                indent = "\t\t"
            for item_id in sorted(placement.ids):
                insertions.append(
                    (anchor, item_id, f'{indent}<item id="{item_id}" chance="{placement.chance}"/>\n')
                )
        lines = list(doc.lines)
        for insert_at, _, text in sorted(insertions, key=lambda t: (t[0], t[1]), reverse=True):
            lines.insert(min(insert_at, len(lines)), text)
        results[filename] = "".join(lines)
    return results


def _wall_slot_close(lines: list[str], brush: BrushBlock, slot: str) -> int:
    """Línea del </wall> del slot dentro del bloque brush (fail-closed)."""
    for index in range(brush.start_line, brush.end_line + 1):
        stripped = lines[index].strip()
        if stripped.startswith("<wall") and f'type="{slot}"' in stripped:
            for close in range(index + 1, brush.end_line + 1):
                if lines[close].strip().startswith(_CLOSE_WALL):
                    return close
            break
    raise MaterialSyncError(f"brush {brush.name}: slot wall {slot} no localizado")


def build_brush_prompt(
    new_ids: list[tuple[int, str]],
    inventory: list[tuple[str, str, str, int]],
    max_ids: int = 200,
) -> tuple[str, str]:
    """Prompt para que la IA proponga altas en brushes existentes."""
    shown = [(i, n) for i, n in new_ids[:max_ids] if n]
    inv = "\n".join(f"- {f} / {b} (type={t}, {n} items)" for f, b, t, n in inventory)
    system = (
        "Eres el curador de brushes de RME Alpha AI. Respondes SOLO con un "
        "bloque ```json con una lista de {file, brush, ids, chance, wall}. "
        "file/brush deben existir en la lista (respeta mayúsculas del brush); "
        "wall es obligatorio si type=wall y debe ser un slot existente; "
        "chance entero 0..10000 (25 por defecto); ids solo de la lista. "
        "Si dudas de un ID, omítelo."
    )
    prompt = (
        f"Brushes disponibles (fichero / brush / tipo / items):\n{inv}\n\n"
        f"IDs nuevos con nombre (id: nombre):\n"
        + "\n".join(f"- {i}: {n}" for i, n in shown)
        + "\n\nPropón altas para los que reconozcas por nombre/familia."
    )
    return system, prompt


def parse_brush_response(text: str) -> list[BrushPlacement]:
    """Extrae colocaciones del bloque ```json (fail-closed)."""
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
    placements: list[BrushPlacement] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        try:
            placements.append(BrushPlacement(
                file=str(row["file"]), brush=str(row["brush"]),
                ids=[int(i) for i in row["ids"]],
                chance=int(row.get("chance", 25)), wall=str(row.get("wall", "")),
            ))
        except (KeyError, TypeError, ValueError):
            continue
    if not placements:
        raise MaterialSyncError("La IA no propuso colocaciones aprovechables.")
    return placements


def describe_construction(docs: dict[str, BrushDoc]) -> str:
    """Resume cómo están construidos los brushs (lo que aprende el escaneo)."""
    types: dict[str, int] = {}
    walls = borders = 0
    for doc in docs.values():
        for brush in doc.brushes:
            types[brush.brush_type or "?"] = types.get(brush.brush_type or "?", 0) + 1
            walls += len(brush.wall_slots)
            borders += brush.border_count
    top = ",".join(f"{t}×{n}" for t, n in sorted(types.items())[:10])
    total = sum(types.values())
    return (
        f"{len(docs)} ficheros con {total} bloques <brush> [{top}]; "
        f"{walls} slots <wall>, {borders} refs <border> (otro namespace); "
        "chance/door/optional preservados."
    )


def load_brush_docs(material_root: Path) -> dict[str, BrushDoc]:
    """Todos los ficheros de brushs/ del árbol destino."""
    brushs = Path(material_root) / "brushs"
    if not brushs.is_dir():
        raise MaterialSyncError(f"Sin carpeta brushs/ en {material_root}")
    docs: dict[str, BrushDoc] = {}
    for path in sorted(brushs.glob("*.xml")):
        docs[path.name] = parse_brush_doc(path)
    if not docs:
        raise MaterialSyncError(f"brushs/ vacío en {material_root}")
    return docs


def parse_brush_doc(path: Path) -> BrushDoc:
    """Alias público de parse_brush_file (simetría con tilesets)."""
    return parse_brush_file(path)
