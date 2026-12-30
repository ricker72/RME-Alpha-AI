"""Comparador appearances ↔ XML (solo lectura, sin Qt).

Expande el grafo de ``<include file="..."/>`` igual que el loader certificado
(``rme_material_loader._collect_xml_files``), extrae los ``item="N"``
referenciados por fichero y los valida contra el pack activo:

- ``dead_refs``: IDs que el XML cita pero que no existen en appearances
  (piezas renumeradas/eliminadas entre versiones).
- ``new_ids``: IDs del pack nuevo que ningún XML referencia (sin cobertura).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .source import MaterialSyncError

# Subárboles por objetivo dentro de data-<tag>/ (Fase 0: escaneo genérico;
# la mejora específica de cada XML llega en sus fases 1-4).
TARGET_SUBTREES = {
    "items_xml": ("items",),
    "tilesets": ("tilesets",),
    "brushs": ("brushs",),
    "borders": ("borders",),
}

_ITEM_ATTR = re.compile(r"^-?\d+$")

# IDs que nunca fueron appearances del cliente: fluid-types OTB 1-20
# (canary items.xml: "13.40 last fluid is 20, 21+ is a loop"). Compararlos
# contra category=1 solo genera falsos "muertos" (water, wine, beer...).
NON_APPEARANCE_IDS = frozenset(range(1, 21))


def is_known_non_appearance(item_id: int) -> bool:
    """True si el id nunca es appearance id (excluir de 'muertos')."""
    try:
        return int(item_id) in NON_APPEARANCE_IDS
    except (TypeError, ValueError):
        return False


def parse_xml(path: Path, diagnostics: list[str]) -> ET.Element | None:
    """Parsea un XML de materiales con el mismo saneado del loader."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        diagnostics.append(f"lectura fallida: {path}: {exc}")
        return None
    text = re.sub(r"\s--.*?--", "", text)
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#[0-9]+;|#x[0-9a-fA-F]+;)", "&amp;", text)
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        diagnostics.append(f"parseo fallido: {path}: {exc}")
        return None


def expand_includes(entry: Path, diagnostics: list[str]) -> tuple[Path, ...]:
    """Ficheros del grafo <include> desde ``entry`` (con protección de ciclos)."""
    found: dict[Path, None] = {}

    def visit(path: Path) -> None:
        try:
            resolved = path.resolve()
        except OSError:
            diagnostics.append(f"include irresoluble: {path}")
            return
        if resolved in found or not path.is_file():
            if not path.is_file():
                diagnostics.append(f"include ausente: {path}")
            return
        found[resolved] = None
        root = parse_xml(path, diagnostics)
        if root is None:
            return
        for include in root.findall(".//include"):
            include_file = (include.attrib.get("file") or "").strip()
            if include_file:
                visit(path.parent / include_file)

    visit(entry)
    return tuple(found)


def referenced_item_ids(root: ET.Element) -> set[int]:
    """Todos los IDs de ítem del árbol.

    Soporta dos dialectos:
    - RME clásico: atributo item="N" (ej. <borderitem item="1100"/>)
    - Canary: <item id="N"/> o <item fromid="A" toid="B"/>
    """
    ids: set[int] = set()
    for element in root.iter():
        # Dialecto RME clásico: atributo item="N"
        raw = element.attrib.get("item", "")
        if isinstance(raw, str) and _ITEM_ATTR.match(raw.strip()):
            ids.add(int(raw.strip()))
        # Dialecto Canary: <item id="N"/>
        raw_id = element.attrib.get("id", "")
        if isinstance(raw_id, str) and _ITEM_ATTR.match(raw_id.strip()):
            ids.add(int(raw_id.strip()))
        # Dialecto Canary: <item fromid="A" toid="B"/>
        raw_from = element.attrib.get("fromid", "")
        raw_to = element.attrib.get("toid", "")
        if isinstance(raw_from, str) and isinstance(raw_to, str):
            if _ITEM_ATTR.match(raw_from.strip()) and _ITEM_ATTR.match(raw_to.strip()):
                a, b = int(raw_from.strip()), int(raw_to.strip())
                if a <= b:
                    ids.update(range(a, b + 1))
    return ids


@dataclass
class FileScan:
    path: Path
    ids: set[int] = field(default_factory=set)
    dead: list[int] = field(default_factory=list)


@dataclass
class ScanPlan:
    """Resultado del escaneo de un objetivo: base del diff de la HUD."""

    target: str
    version_tag: str
    files: list[FileScan] = field(default_factory=list)
    new_ids: list[int] = field(default_factory=list)
    diagnostics: list[str] = field(default_factory=list)

    @property
    def dead_refs(self) -> list[tuple[str, int]]:
        out: list[tuple[str, int]] = []
        for scan in self.files:
            out.extend((str(scan.path), item_id) for item_id in scan.dead)
        return out

    @property
    def referenced(self) -> set[int]:
        known: set[int] = set()
        for scan in self.files:
            known |= scan.ids
        return known

    def summary(self) -> str:
        return (
            f"[{self.target}@{self.version_tag}] {len(self.files)} ficheros, "
            f"{len(self.referenced)} IDs citados, "
            f"{len(self.dead_refs)} muertos, {len(self.new_ids)} nuevos sin cobertura."
        )


def scan_target(
    material_root: Path,
    target: str,
    has_id: Callable[[int], bool],
    provider_ids: set[int] | None = None,
    version_tag: str | None = None,
) -> ScanPlan:
    """Escanea un objetivo y valida sus IDs. No escribe nada.

    ``has_id``: ``provider.has`` (categoría 1). ``provider_ids``: IDs del pack
    para calcular ``new_ids`` (si se omite, no se calculan). ``version_tag``:
    "15.30" (se deriva de data-<tag> si se omite; debe ser el tag, no el
    nombre del dir, para que el fallback resuelva a data-<tag>/items/).
    """
    from . import TARGETS

    if target not in TARGETS:
        raise MaterialSyncError(f"Objetivo desconocido: {target}")
    root = Path(material_root)
    tag = (version_tag or root.name).removeprefix("data-")
    diagnostics: list[str] = []
    plan = ScanPlan(target=target, version_tag=root.name, diagnostics=diagnostics)

    if target == "items_xml":
        # Orden del resolvedor: data-<tag>/items.xml gana; si no existe, el
        # vendor Canary data-<tag>/items/items.xml; por último items/*.xml.
        # (Ya no hay dirs materials-<tag>.)
        candidates = [root / "items.xml"] if (root / "items.xml").is_file() else []
        if not candidates:
            from workspace_core.asset_versions import _workspace_resources

            vendor = _workspace_resources() / f"data-{tag}" / "items" / "items.xml"
            candidates = [vendor] if vendor.is_file() else []
        if not candidates:
            candidates = sorted((root / "items").glob("*.xml"))
        for path in candidates:
            # items.xml Canary usa id=/fromid+toid (no el item= de RME).
            try:
                from .items_sync import parse_canary_items

                doc = parse_canary_items(path)
                diagnostics.extend(doc.diagnostics)
                plan.files.append(FileScan(path=path, ids=set(doc.entries)))
            except MaterialSyncError as exc:
                diagnostics.append(str(exc))
    else:
        for subtree in TARGET_SUBTREES[target]:
            entry = root / f"{subtree}.xml"
            if not entry.is_file():
                diagnostics.append(f"entrada ausente: {entry}")
                continue
            for path in expand_includes(entry, diagnostics):
                if path.suffix.lower() != ".xml":
                    continue
                element = parse_xml(path, diagnostics)
                ids = referenced_item_ids(element) if element is not None else set()
                plan.files.append(FileScan(path=path, ids=ids))

    for scan in plan.files:
        # Los fluid-types OTB 1..20 nunca son appearances (ver
        # NON_APPEARANCE_IDS): no son "muertos" aunque el pack no los liste.
        scan.dead = sorted(
            item_id for item_id in scan.ids
            if not has_id(item_id) and not is_known_non_appearance(item_id)
        )
    if provider_ids is not None:
        plan.new_ids = sorted(provider_ids - plan.referenced)
    return plan


def provider_object_ids(provider: Any) -> set[int]:
    """IDs de categoría 1 (objetos) del pack activo."""
    try:
        entries = provider.all(1)
    except Exception as exc:
        raise MaterialSyncError(f"No se pudo leer appearances: {exc}") from exc
    return {int(getattr(item, "appearance_id")) for item in entries or ()}
