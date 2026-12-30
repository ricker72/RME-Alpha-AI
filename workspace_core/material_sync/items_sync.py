"""Fase 1: sincronización de items.xml (dialecto Canary, solo lectura+generación).

El overlay preferido por ``items_xml_for_version`` es
``data-<tag>/items.xml`` (17.109 bloques ``<item>``, hasta id 51978 en
15.30; si aún no existe, el Canary vendor ``data-<tag>/items/items.xml``)
y el destino de escritura es ``data-<tag>/items.xml`` (primera opción
del resolvedor; si no existe, se CREA sin tocar el vendor).

Formato real: bloques multilínea ``<item id="N" ...>...<attribute/>...</item>``
y autocontenidos ``<item .../>``, ambos con ``id="N"`` o rango
``fromid="A" toid="B"``. Todo lo existente se preserva byte a byte: solo se
insertan líneas ``<item id="N" name="..."/>`` en posición ordenada por id.
Sin nombres inventados: los IDs sin ``name`` en appearances se reportan
(para la IA) y no se añaden.
"""
from __future__ import annotations

import bisect
import re
import xml.sax.saxutils as saxutils
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .compare import is_known_non_appearance
from .source import MaterialSyncError

_ITEM_OPEN = re.compile(r"<item\s+([^>]*?)(/>|>)")
_ATTR = re.compile(r'(\w+)="([^"]*)"')
_CLOSE_TAG = "</item>"
_CLOSE_ROOT = "</items>"


@dataclass
class ItemEntry:
    ids: tuple[int, ...]
    start_line: int  # línea del <item ...> (0-based)
    end_line: int  # línea del /> o </item> (0-based, inclusiva)
    attrs: dict[str, str]

    @property
    def first_id(self) -> int:
        return self.ids[0]


@dataclass
class ItemsDoc:
    path: Path
    lines: list[str]
    entries: dict[int, ItemEntry]  # id -> bloque (rangos comparten objeto)
    blocks: list[ItemEntry]
    diagnostics: list[str] = field(default_factory=list)


@dataclass
class ItemsDiff:
    additions: dict[int, str] = field(default_factory=dict)  # id -> name
    unnamed: list[int] = field(default_factory=list)  # en pack, sin name
    dead: list[int] = field(default_factory=list)  # en xml, fuera del pack
    renames: list[tuple[int, str, str]] = field(default_factory=list)  # id, xml, pack
    excluded: list[int] = field(default_factory=list)  # fluidos OTB, nunca appearances

    def summary(self) -> str:
        text = (
            f"{len(self.additions)} altas, {len(self.unnamed)} sin nombre, "
            f"{len(self.dead)} muertos, {len(self.renames)} renombres propuestos."
        )
        if self.excluded:
            text += f" {len(self.excluded)} fluidos excluidos."
        return text


def _line_index(offsets: list[int], pos: int) -> int:
    return bisect.bisect_right(offsets, pos) - 1


def _entry_ids(attrs: dict[str, str]) -> tuple[int, ...] | None:
    if attrs.get("id", "").strip().isdigit():
        return (int(attrs["id"].strip()),)
    if attrs.get("fromid", "").strip().isdigit() and attrs.get("toid", "").strip().isdigit():
        start, end = int(attrs["fromid"].strip()), int(attrs["toid"].strip())
        if start <= end:
            return tuple(range(start, end + 1))
    return None


def parse_canary_items(path: Path) -> ItemsDoc:
    """Parsea el items.xml Canary registrando spans para edición quirúrgica."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise MaterialSyncError(f"No se pudo leer {path}: {exc}") from exc
    return parse_canary_items_text(text, Path(path))


def parse_canary_items_text(text: str, path: Path) -> ItemsDoc:
    """Igual que ``parse_canary_items`` pero desde texto ya en memoria.

    Usado para re-parsear tras ``apply_renames_to_text``: así el ``ItemsDoc``
    que alimenta ``build_updated_text`` queda con spans/attrs 100%
    consistentes con el texto renombrado, en vez de reusar el doc viejo con
    atributos ya obsoletos.
    """
    lines = text.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    doc = ItemsDoc(path=Path(path), lines=lines, entries={}, blocks=[])
    if _CLOSE_ROOT not in text:
        doc.diagnostics.append(f"{path}: sin etiqueta de cierre {_CLOSE_ROOT}")
    for match in _ITEM_OPEN.finditer(text):
        attrs = dict(_ATTR.findall(match.group(1)))
        ids = _entry_ids(attrs)
        start = _line_index(offsets, match.start())
        if match.group(2) == "/>":
            end = _line_index(offsets, match.end() - 1)
        else:
            close = text.find(_CLOSE_TAG, match.end())
            if close < 0:
                doc.diagnostics.append(
                    f"{path}:{start + 1}: <item> sin cierre "
                    f"(id={attrs.get('id') or attrs.get('fromid')})"
                )
                continue
            end = _line_index(offsets, close + len(_CLOSE_TAG) - 1)
        if ids is None:
            doc.diagnostics.append(f"{path}:{start + 1}: item sin id numérico")
            continue
        entry = ItemEntry(ids=ids, start_line=start, end_line=end, attrs=attrs)
        doc.blocks.append(entry)
        for item_id in ids:
            if item_id in doc.entries:
                doc.diagnostics.append(f"{path}:{start + 1}: id duplicado {item_id}")
                continue
            doc.entries[item_id] = entry
    return doc


def validate_canary_items_text(text: str) -> list[str]:
    """Valida un items.xml generado (fail-closed para upsert)."""
    problems: list[str] = []
    if _CLOSE_ROOT not in text:
        problems.append(f"sin etiqueta de cierre {_CLOSE_ROOT}")
    seen: set[int] = set()
    count = 0
    offsets = [0]
    for line in text.splitlines(keepends=True):
        offsets.append(offsets[-1] + len(line))
    for match in _ITEM_OPEN.finditer(text):
        attrs = dict(_ATTR.findall(match.group(1)))
        count += 1
        if match.group(2) != "/>":
            close = text.find(_CLOSE_TAG, match.end())
            if close < 0:
                problems.append(f"línea {_line_index(offsets, match.start()) + 1}: <item> sin cierre")
                continue
        ids = _entry_ids(attrs)
        if ids is None:
            problems.append(f"línea {_line_index(offsets, match.start()) + 1}: item sin id numérico")
            continue
        # Sin name es válido (Fase 8: cobertura total; el nombre llega después).
        for item_id in ids:
            if item_id in seen:
                problems.append(f"id duplicado {item_id}")
            seen.add(item_id)
    if count == 0:
        problems.append("sin entradas <item>")
    return problems


def appearance_name(appearance: Any) -> str:
    """Nombre del .dat (flags['name']); '' si ausente (no inventar)."""
    flags = getattr(appearance, "flags", None) or {}
    return str(flags.get("name") or "").strip()


def appearance_flag_names(appearance: Any) -> str:
    """Flags booleanas del .dat como 'clip,unmove' (para el comentario)."""
    flags = getattr(appearance, "flags", None) or {}
    return ",".join(sorted(k for k, v in flags.items() if v is True))


def diff_items(doc: ItemsDoc, provider: Any) -> ItemsDiff:
    """Compara el overlay contra appearances (categoría 1). Solo lectura."""
    try:
        entries = provider.all(1)
    except Exception as exc:
        raise MaterialSyncError(f"No se pudo leer appearances: {exc}") from exc
    pack = {int(getattr(item, "appearance_id")): item for item in entries or ()}
    diff = ItemsDiff()
    for item_id, appearance in pack.items():
        entry = doc.entries.get(item_id)
        name = appearance_name(appearance)
        if entry is None:
            if name:
                diff.additions[item_id] = name
            else:
                diff.unnamed.append(item_id)
        elif name and (entry.attrs.get("name") or "").strip() != name:
            diff.renames.append((item_id, (entry.attrs.get("name") or "").strip(), name))
    for item_id in doc.entries:
        if item_id not in pack:
            (diff.excluded if is_known_non_appearance(item_id) else diff.dead).append(item_id)
    diff.unnamed.sort()
    diff.dead.sort()
    diff.excluded.sort()
    diff.renames.sort()
    return diff


def build_updated_text(
    doc: ItemsDoc,
    additions: dict[int, str],
    flag_notes: dict[int, str] | None = None,
) -> str:
    """Inserta altas ordenadas por id; bloques existentes intactos.

    Nombre vacío → ``<item id="N"/>`` sin atributo name (cobertura total,
    Fase 8); si hay flags se anotan como comentario en la misma línea.
    """
    if not additions:
        return "".join(doc.lines)
    notes = flag_notes or {}
    lines = list(doc.lines)
    offset = 0
    for item_id, name in sorted(additions.items()):
        insert_at = next(
            (entry.start_line + offset for entry in doc.blocks if entry.first_id > item_id),
            len(lines),
        )
        if insert_at >= len(lines):
            insert_at = next(
                (i for i, line in enumerate(lines) if _CLOSE_ROOT in line),
                len(lines),
            )
        if name:
            safe = saxutils.escape(name, {'"': "&quot;"})
            element = f'\t<item id="{item_id}" name="{safe}"/>'
        else:
            element = f'\t<item id="{item_id}"/>'
        comment = (notes.get(item_id) or "").strip()
        if comment:
            element += f" <!-- {comment} -->"
        lines.insert(insert_at, element + "\n")
        offset += 1
    return "".join(lines)


_NAME_ATTR_RE = re.compile(r'name="[^"]*"')


def applicable_renames(
    doc: ItemsDoc, renames: list[tuple[int, str, str]]
) -> tuple[list[tuple[int, str, str]], list[tuple[int, str, str]]]:
    """Separa los renombres aplicables (bloque de un único id) de los que no.

    Un rename dentro de un bloque ``fromid/toid`` compartido por varios ids
    no es un simple fix de nombre: escribir un ``name=`` distinto ahí
    cambiaría el nombre de TODO el grupo. Partir el rango en entradas
    individuales es una decisión editorial, no algo que deba hacerse solo.
    """
    applicable: list[tuple[int, str, str]] = []
    blocked: list[tuple[int, str, str]] = []
    for item_id, old_name, new_name in renames:
        entry = doc.entries.get(item_id)
        if entry is not None and len(entry.ids) == 1:
            applicable.append((item_id, old_name, new_name))
        else:
            blocked.append((item_id, old_name, new_name))
    return applicable, blocked


def apply_renames_to_text(doc: ItemsDoc, accepted: dict[int, str]) -> tuple[str, list[int]]:
    """Reescribe ``name="..."`` solo en bloques de un único id.

    accepted: id -> nuevo nombre (del pack). Cada bloque se toca como mucho
    una vez; nada fuera del atributo ``name`` de ese ``<item>`` cambia
    (article, attributes hijos, comentarios, espaciado -- todo intacto).
    IDs en bloques ``fromid/toid`` compartidos se ignoran en silencio aquí;
    usa ``applicable_renames`` antes para separarlos y avisar al usuario.
    """
    if not accepted:
        return "".join(doc.lines), []
    lines = list(doc.lines)
    applied: list[int] = []
    touched_blocks: set[int] = set()
    for item_id, new_name in accepted.items():
        entry = doc.entries.get(item_id)
        if entry is None or len(entry.ids) != 1 or id(entry) in touched_blocks:
            continue
        block_lines = lines[entry.start_line:entry.end_line + 1]
        block_text = "".join(block_lines)
        open_tag_end = block_text.find(">") + 1  # name="..." vive en la etiqueta de apertura
        if open_tag_end <= 0:
            continue
        head, rest = block_text[:open_tag_end], block_text[open_tag_end:]
        safe_new = saxutils.escape(new_name, {'"': "&quot;"})
        new_head, count = _NAME_ATTR_RE.subn(f'name="{safe_new}"', head, count=1)
        if count == 0:
            continue
        new_block_text = new_head + rest
        lines[entry.start_line:entry.end_line + 1] = new_block_text.splitlines(keepends=True)
        touched_blocks.add(id(entry))
        applied.append(item_id)
    return "".join(lines), sorted(applied)


def describe_construction(doc: ItemsDoc) -> str:
    """Resume cómo está construido el fichero (lo que aprende el escaneo)."""
    singles = sum(1 for b in doc.blocks if len(b.ids) == 1)
    ranged = len(doc.blocks) - singles
    covered = len(doc.entries)
    return (
        f"{len(doc.blocks)} bloques <item> ({singles} simples, {ranged} rangos), "
        f"{covered} IDs cubiertos; multilínea con <attribute> o autocontenidos; "
        "ordenados por id; cabecera y comentarios intactos."
    )


def build_names_prompt(
    unnamed: list[int], flags_of: dict[int, dict], tag: str | None = None
) -> tuple[str, str]:
    """Prompt para que la IA proponga nombres a IDs sin nombre del pack."""
    shown = unnamed[:300]
    flag_names = ("unpass", "unmove", "unsight", "stackable", "container", "corpse",
                  "hangable", "rotate", "fluid_container", "take", "splash", "animate_always")
    rows = []
    for item_id in shown:
        flags = flags_of.get(item_id, {})
        active = ",".join(f for f in flag_names if flags.get(f))
        rows.append(f"- {item_id} [{active or 'sin flags'}]")
    system = (
        "Eres el curador de items de RME Alpha AI. Respondes SOLO con un "
        "bloque ```json con una lista de {id, name}. Propón el nombre inglés "
        "del objeto Tibia para los IDs que reconozcas por familia de flags; "
        "si dudas de un ID, omítelo. Nada de comentarios ni texto extra."
    )
    version_label = tag or "15.30"
    prompt = (
        f"IDs sin nombre del pack {version_label} (id [flags]):\n" + "\n".join(rows)
        + "\n\nNombra los que reconozcas."
    )
    return system, prompt


def parse_names_response(text: str) -> list[tuple[int, str]]:
    """Extrae [(id, name)] del bloque ```json (fail-closed)."""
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
        raise MaterialSyncError("La IA no devolvió una lista de nombres.")
    out: list[tuple[int, str]] = []
    for row in data:
        if not isinstance(row, dict):
            continue
        try:
            out.append((int(row["id"]), str(row["name"]).strip()))
        except (KeyError, TypeError, ValueError):
            continue
    if not out:
        raise MaterialSyncError("La IA no propuso nombres aprovechables.")
    return out


def validate_name_proposals(
    proposals: list[tuple[int, str]],
    diff: ItemsDiff,
    has_id: Any,
) -> tuple[list[tuple[int, str]], list[str]]:
    """Valida nombres de la IA: solo IDs sin-nombre del plan, con nombre útil,
    existentes en el pack y sin duplicar. Devuelve (válidos, rechazos)."""
    unnamed = set(diff.unnamed)
    valid: list[tuple[int, str]] = []
    rejected: list[str] = []
    seen: set[int] = set()
    for item_id, name in proposals:
        clean = str(name or "").strip()
        if item_id in seen:
            rejected.append(f"{item_id}: duplicado en la propuesta")
            continue
        if item_id not in unnamed:
            rejected.append(f"{item_id}: no estaba sin nombre en el plan")
            continue
        if len(clean) < 2 or len(clean) > 80:
            rejected.append(f"{item_id}: nombre inválido")
            continue
        try:
            in_pack = bool(has_id(int(item_id)))
        except (TypeError, ValueError):
            in_pack = False
        if not in_pack:
            rejected.append(f"{item_id}: fuera del pack")
            continue
        seen.add(item_id)
        valid.append((item_id, clean))
    return valid, rejected


def apply_renames(doc: ItemsDoc, renames: list[tuple[int, str, str]]
                  ) -> tuple[str, list[tuple[int, str]]]:
    """Sustituye el name en la línea de apertura de cada id. No escribe.

    Devuelve (nuevo_texto, omitidos). Fail-soft por línea: si varios ids
    comparten línea (rango) con nombres distintos, esa línea se omite con
    motivo y el resto se aplica. Solo falla si un id no está en el doc
    (plan desactualizado: no se escribe nada a medias).
    """
    wanted: dict[int, str] = {}
    for item_id, _old, new in renames:
        clean = str(new or "").strip()
        if len(clean) < 2 or len(clean) > 80:
            raise MaterialSyncError(f"renombre inválido para {item_id}")
        if item_id not in doc.entries:
            raise MaterialSyncError(f"renombre fuera del documento: {item_id}")
        wanted[item_id] = clean
    lines = list(doc.lines)
    skipped: list[tuple[int, str]] = []
    touched: set[int] = set()
    for entry in doc.blocks:
        ids = [i for i in entry.ids if i in wanted]
        if not ids:
            continue
        names = {wanted[i] for i in ids}
        if len(names) > 1:
            skipped.extend((i, "nombres distintos en la misma línea") for i in ids)
            continue
        line = lines[entry.start_line]
        safe = saxutils.escape(next(iter(names)), {'"': "&quot;"})
        updated, count = re.subn(r'name="[^"]*"', f'name="{safe}"', line, count=1)
        if not count:
            skipped.extend((i, "línea sin atributo name") for i in ids)
            continue
        lines[entry.start_line] = updated
        touched.update(ids)
    missing = sorted(set(wanted) - touched - {i for i, _ in skipped})
    if missing:
        raise MaterialSyncError(f"renombres sin línea: {missing}")
    return "".join(lines), skipped


def load_base_doc(version_tag: str) -> ItemsDoc:
    """Doc base: data-<tag>/items.xml si existe, si no el vendor Canary
    data-<tag>/items/items.xml (ya no hay dirs materials-<tag>)."""
    from workspace_core.asset_versions import _workspace_resources

    from .source import target_root

    try:
        root = target_root(version_tag)
    except MaterialSyncError:
        root = None
    if root is not None and (root / "items.xml").is_file():
        return parse_canary_items(root / "items.xml")
    vendor = _workspace_resources() / f"data-{version_tag}" / "items" / "items.xml"
    if vendor.is_file():
        return parse_canary_items(vendor)
    raise MaterialSyncError(
        f"Sin base items.xml para {version_tag}: ni data-{version_tag}/items.xml "
        f"ni data-{version_tag}/items/items.xml."
    )


def destination_path(version_tag: str) -> Path:
    """Ruta de escritura: data-<tag>/items.xml (primera opción del resolvedor)."""
    from .source import target_root

    return target_root(version_tag) / "items.xml"
