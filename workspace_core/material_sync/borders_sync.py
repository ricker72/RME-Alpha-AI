"""Fase 4: sincronización de borders/ (grupos editoriales, in-place).

Grupos ``<border id group?>`` → ``<borderitem edge item/>`` con vocabulario
de 12 edges (n/e/s/w/cnw/cne/cse/csw/dnw/dne/dsw/dse). Límite honesto: los
grupos NO se derivan de appearances; la herramienta valida y asiste:

- IDs de ``borderitem`` contra el pack (los muertos solo se reportan).
- Cobertura de edges por grupo (parciales se informan, no se tocan).
- Refs ``<border id>`` de brushs/ contra grupos existentes (colgadas = roto).
- Suelos (brush type=ground) sin ref de borde: candidatos a grupo nuevo.
- La IA propone grupos nuevos CLONANDO el patrón de un grupo existente;
  el validador exige id libre, clon existente, edges del vocabulario e IDs
  todos en el pack. Confirmar añade el bloque (con backup).

Cierre: ``write_version_stamp`` actualiza el VERSION.json del árbol destino
(con backup). NO se aplica al árbol real hasta que el sync esté verificado.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .compare import parse_xml
from .source import MaterialSyncError

_BORDER_OPEN = re.compile(r"<border\s+([^>]*?)>")
_CLOSE_BORDER = "</border>"
_BORDERITEM = re.compile(r'<borderitem\s+([^>]*?)/>')
_CLOSE_ROOT = "</materials>"

EDGE_VOCABULARY = ("n", "e", "s", "w", "cnw", "cne", "csw", "cse",
                   "dnw", "dne", "dsw", "dse")


@dataclass
class BorderItem:
    edge: str
    item_id: int
    line_index: int


@dataclass
class BorderGroup:
    id: str
    group_attr: str
    comment: str
    start_line: int
    end_line: int
    items: list[BorderItem] = field(default_factory=list)


@dataclass
class BorderDoc:
    path: Path
    lines: list[str]
    groups: list[BorderGroup]
    diagnostics: list[str] = field(default_factory=list)


@dataclass
class BorderDiff:
    dead: list[tuple[str, str, int]] = field(default_factory=list)  # (fichero, grupo, id)
    partial: list[tuple[str, str, list[str]]] = field(default_factory=list)  # (fichero, grupo, faltantes)
    dangling_refs: list[tuple[str, str, str]] = field(default_factory=list)  # (fichero, brush, grupo)
    uncovered_grounds: list[tuple[str, str]] = field(default_factory=list)  # (fichero, brush)
    excluded: list[tuple[str, str, int]] = field(default_factory=list)  # fluidos OTB

    def summary(self) -> str:
        text = (
            f"{len(self.dead)} muertos, {len(self.partial)} parciales, "
            f"{len(self.dangling_refs)} refs colgadas, "
            f"{len(self.uncovered_grounds)} suelos sin borde."
        )
        if self.excluded:
            text += f" {len(self.excluded)} fluidos excluidos."
        return text


@dataclass
class BorderProposal:
    """Grupo nuevo propuesto (típicamente por la IA clonando un patrón)."""

    id: str
    clone_from: str
    comment: str
    edges: dict[str, int]


def _line_index(offsets: list[int], pos: int) -> int:
    import bisect

    return bisect.bisect_right(offsets, pos) - 1


def parse_border_file(path: Path) -> BorderDoc:
    """Parsea un fichero de bordes registrando spans para edición quirúrgica."""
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
    doc = BorderDoc(path=Path(path), lines=lines, groups=[], diagnostics=diagnostics)
    if root is None:
        return doc
    for match in _BORDER_OPEN.finditer(text):
        start = _line_index(offsets, match.start())
        # Solo grupos <border id ...> (los <border align/to ...> de brushs
        # viven en otro fichero y otro namespace).
        attrs = dict(re.findall(r'(\w+)="([^"]*)"', match.group(1)))
        if "id" not in attrs:
            continue
        close = text.find(_CLOSE_BORDER, match.end())
        if close < 0:
            doc.diagnostics.append(f"{path}:{start + 1}: <border> sin cierre")
            continue
        end = _line_index(offsets, close + len(_CLOSE_BORDER) - 1)
        group = BorderGroup(
            id=attrs["id"], group_attr=attrs.get("group", ""),
            comment="", start_line=start, end_line=end,
        )
        comment = re.search(r"--\s*(.*?)\s*--", lines[start])
        if comment:
            group.comment = comment.group(1).strip()
        for item in _BORDERITEM.finditer(text, match.end(), close):
            iattrs = dict(re.findall(r'(\w+)="([^"]*)"', item.group(1)))
            edge = (iattrs.get("edge") or "").strip()
            raw_id = (iattrs.get("item") or "").strip()
            if not edge or not raw_id.isdigit():
                doc.diagnostics.append(
                    f"{path}:{_line_index(offsets, item.start()) + 1}: borderitem inválido"
                )
                continue
            group.items.append(BorderItem(edge, int(raw_id), _line_index(offsets, item.start())))
        doc.groups.append(group)
    return doc


def describe_construction(docs: dict[str, BorderDoc]) -> str:
    """Resume cómo están construidos los bordes (lo que aprende el escaneo)."""
    groups = sum(len(d.groups) for d in docs.values())
    pieces = sum(len(g.items) for d in docs.values() for g in d.groups)
    return (
        f"{len(docs)} ficheros con {groups} grupos <border id> y {pieces} "
        f"<borderitem>; vocabulario de 12 edges "
        f"({','.join(EDGE_VOCABULARY)}); grupos editoriales no derivables."
    )


def load_border_docs(material_root: Path) -> dict[str, BorderDoc]:
    """Todos los ficheros de borders/ del árbol destino."""
    borders = Path(material_root) / "borders"
    if not borders.is_dir():
        raise MaterialSyncError(f"Sin carpeta borders/ en {material_root}")
    docs: dict[str, BorderDoc] = {}
    for path in sorted(borders.glob("*.xml")):
        docs[path.name] = parse_border_file(path)
    if not docs:
        raise MaterialSyncError(f"borders/ vacío en {material_root}")
    return docs


def brush_border_refs(material_root: Path) -> list[tuple[str, str, str]]:
    """Refs (fichero, brush, grupo) de <border id> en brushs/."""
    refs: list[tuple[str, str, str]] = []
    brushs = Path(material_root) / "brushs"
    if not brushs.is_dir():
        return refs
    diagnostics: list[str] = []
    for path in sorted(brushs.glob("*.xml")):
        root = parse_xml(path, diagnostics)
        if root is None:
            continue
        for brush in root.findall(".//brush"):
            name = (brush.attrib.get("name") or "").strip()
            for border in brush.findall("./border"):
                group_id = (border.attrib.get("id") or "").strip()
                if group_id:
                    refs.append((path.name, name, group_id))
    return refs


def ground_brushes_without_borders(material_root: Path) -> list[tuple[str, str]]:
    """Brushes type=ground sin ningún <border> (candidatos a grupo nuevo)."""
    bare: list[tuple[str, str]] = []
    brushs = Path(material_root) / "brushs"
    if not brushs.is_dir():
        return bare
    diagnostics: list[str] = []
    for path in sorted(brushs.glob("*.xml")):
        root = parse_xml(path, diagnostics)
        if root is None:
            continue
        for brush in root.findall(".//brush"):
            if (brush.attrib.get("type") or "").strip() != "ground":
                continue
            name = (brush.attrib.get("name") or "").strip()
            if name and not brush.findall("./border"):
                bare.append((path.name, name))
    return bare


def diff_borders(
    docs: list[BorderDoc],
    has_id: Any,
    refs: list[tuple[str, str, str]] | None = None,
    bare_grounds: list[tuple[str, str]] | None = None,
) -> BorderDiff:
    """Valida grupos, edges, refs y cobertura. Solo lectura."""
    from .compare import is_known_non_appearance

    diff = BorderDiff()
    known = {group.id for doc in docs for group in doc.groups}
    for doc in docs:
        for group in doc.groups:
            for item in group.items:
                if not has_id(item.item_id):
                    target = (diff.excluded if is_known_non_appearance(item.item_id)
                              else diff.dead)
                    target.append((str(doc.path), group.id, item.item_id))
            missing = [e for e in EDGE_VOCABULARY if e not in {i.edge for i in group.items}]
            if missing:
                diff.partial.append((str(doc.path), group.id, missing))
    for filename, brush, group_id in refs or ():
        if group_id not in known:
            diff.dangling_refs.append((filename, brush, group_id))
    diff.uncovered_grounds.extend(bare_grounds or ())
    return diff


def validate_border_proposals(
    proposals: list[BorderProposal],
    docs: dict[str, BorderDoc],
    has_id: Any,
) -> tuple[list[BorderProposal], list[str]]:
    """Valida grupos nuevos (fail-closed para la IA)."""
    known = {group.id for doc in docs.values() for group in doc.groups}
    valid: list[BorderProposal] = []
    rejected: list[str] = []
    seen: set[str] = set()
    for proposal in proposals:
        gid = (proposal.id or "").strip()
        if not gid:
            rejected.append("propuesta sin id de grupo")
            continue
        if gid in known or gid in seen:
            rejected.append(f"grupo {gid}: id ocupado")
            continue
        clone = next(
            (g for doc in docs.values() for g in doc.groups if g.id == proposal.clone_from),
            None,
        )
        if clone is None:
            rejected.append(f"grupo {gid}: clon inexistente {proposal.clone_from}")
            continue
        bad_edges = [e for e in proposal.edges if e not in EDGE_VOCABULARY]
        if bad_edges:
            rejected.append(f"grupo {gid}: edges inválidos {bad_edges}")
            continue
        if len(proposal.edges) < 4:
            rejected.append(f"grupo {gid}: muy pocos edges ({len(proposal.edges)})")
            continue
        outside = [i for i in proposal.edges.values()
                   if not isinstance(i, int) or not has_id(i)]
        if outside:
            rejected.append(f"grupo {gid}: IDs fuera del pack {outside[:10]}")
            continue
        seen.add(gid)
        valid.append(BorderProposal(
            id=gid, clone_from=proposal.clone_from,
            comment=(proposal.comment or "").strip(),
            edges=dict(proposal.edges),
        ))
    return valid, rejected


def apply_border_proposals(
    docs: dict[str, BorderDoc], proposals: list[BorderProposal]
) -> dict[str, str]:
    """Añade bloques <border> antes de </materials>. No escribe."""
    if not docs:
        raise MaterialSyncError("Sin documentos de bordes")
    filename = sorted(docs)[0]
    doc = docs[filename]
    lines = list(doc.lines)
    try:
        anchor = next(i for i, line in enumerate(lines) if _CLOSE_ROOT in line)
    except StopIteration as exc:
        raise MaterialSyncError(f"{filename}: sin cierre {_CLOSE_ROOT}") from exc
    blocks: list[str] = []
    for proposal in proposals:
        header = f'\t<border id="{proposal.id}">'
        if proposal.comment:
            header += f" -- {proposal.comment} --"
        parts = [header]
        for edge in EDGE_VOCABULARY:
            if edge in proposal.edges:
                parts.append(f'\t\t<borderitem edge="{edge}" item="{proposal.edges[edge]}"/>')
        parts.append("\t</border>\n")
        blocks.append("\n".join(parts))
    lines.insert(anchor, "\n".join(blocks) + "\n")
    return {filename: "".join(lines)}


def build_border_prompt(
    bare_grounds: list[tuple[str, str]],
    groups_sample: list[tuple[str, int]],
    max_grounds: int = 60,
    tag: str | None = None,
) -> tuple[str, str]:
    """Prompt para proponer grupos clonando patrones existentes."""
    shown = bare_grounds[:max_grounds]
    inv = "\n".join(f"- grupo {gid} ({n} piezas)" for gid, n in groups_sample)
    system = (
        "Eres el curador de bordes de RME Alpha AI. Respondes SOLO con un "
        "bloque ```json con una lista de {id, clone_from, comment, edges}. "
        "id debe ser un número de grupo NO usado; clone_from un grupo de la "
        "lista cuyo patrón de suelo se parezca; comment el suelo destino; "
        "edges un objeto edge->item_id con al menos 4 de "
        f"{list(EDGE_VOCABULARY)} usando SOLO IDs de la lista. "
        "Si dudas, omite el suelo."
    )
    version_label = tag or "15.30"
    prompt = (
        f"Grupos existentes (id, piezas):\n{inv}\n\n"
        f"Suelos sin borde (fichero / brush):\n"
        + "\n".join(f"- {f} / {b}" for f, b in shown)
        + f"\n\nPropón grupos nuevos. Los IDs de piezas deben salir de "
        f"appearances del pack {version_label} con nombres afines al suelo."
    )
    return system, prompt


def parse_border_response(text: str) -> list[BorderProposal]:
    """Extrae propuestas del bloque ```json (fail-closed)."""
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
        raise MaterialSyncError("La IA no devolvió una lista de grupos.")
    proposals: list[BorderProposal] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        try:
            edges = {str(k): int(v) for k, v in dict(row["edges"]).items()}
            proposals.append(BorderProposal(
                id=str(row["id"]), clone_from=str(row["clone_from"]),
                comment=str(row.get("comment", "")), edges=edges,
            ))
        except (KeyError, TypeError, ValueError):
            continue
    if not proposals:
        raise MaterialSyncError("La IA no propuso grupos aprovechables.")
    return proposals


def write_version_stamp(
    material_root: Path, version: str, label: str, *, dry_run: bool = False
) -> dict[str, str]:
    """Actualiza VERSION.json del árbol destino (con backup; fail-closed).

    Con ``dry_run=True`` solo devuelve lo que escribiría. NO llamar sobre el
    árbol real hasta que su contenido esté verificado para esa versión.
    """
    from .source import assert_inside_tree
    from .writer import backup

    root = Path(material_root)
    stamp = root / "VERSION.json"
    try:
        current = json.loads(stamp.read_text(encoding="utf-8")) if stamp.is_file() else {}
    except (OSError, ValueError) as exc:
        raise MaterialSyncError(f"VERSION.json ilegible: {exc}") from exc
    updated = dict(current)
    updated.update({"version": version, "label": label})
    payload = json.dumps(updated, ensure_ascii=False, indent=2) + "\n"
    if dry_run:
        return {"path": str(stamp), "payload": payload}
    saved = backup(stamp, root) if stamp.is_file() else None
    assert_inside_tree(stamp, root)
    try:
        stamp.write_text(payload, encoding="utf-8")
    except OSError as exc:
        raise MaterialSyncError(f"No se pudo sellar {stamp}: {exc}") from exc
    try:
        json.loads(stamp.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MaterialSyncError(f"Sello inválido en {stamp}: {exc}") from exc
    return {"path": str(stamp), "payload": payload, "backup": str(saved) if saved else ""}
