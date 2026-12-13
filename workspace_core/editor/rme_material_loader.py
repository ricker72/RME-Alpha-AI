from __future__ import annotations

from functools import lru_cache
from dataclasses import replace
from pathlib import Path
import re
from typing import Any, Callable
import xml.etree.ElementTree as ET

from workspace_core.asset_versions import active_material_root
from workspace_core.editor.material_models import (
    BrushBehaviorRef,
    BrushDefinition,
    BrushIconRef,
    MaterialCatalog,
    PaletteCategoryDefinition,
    PalettePageDefinition,
    TilesetDefinition,
)


PAGE_ORDER: tuple[tuple[str, str], ...] = (
    ("terrain", "Terrain Palette"),
    ("doodad", "Doodad Palette"),
    ("items", "Item Palette"),
    ("houses", "House Palette"),
    ("creatures", "Monster Palette"),
    ("npc", "Npc Palette"),
    ("waypoints", "Waypoint Palette"),
    ("zones", "Zone Palette"),
    ("raw", "RAW Palette"),
)

SECTION_TO_PAGE = {
    "terrain": "terrain",
    "ground": "terrain",
    "grounds": "terrain",
    "wall": "terrain",
    "walls": "terrain",
    "terrain_and_raw": "terrain",
    "doodad": "doodad",
    "doodads": "doodad",
    "doodad_and_raw": "doodad",
    "item": "items",
    "items": "items",
    "items_and_raw": "items",
    "house": "houses",
    "houses": "houses",
    "creature": "creatures",
    "creatures": "creatures",
    "monster": "creatures",
    "monsters": "creatures",
    "npc": "npc",
    "npcs": "npc",
    "waypoint": "waypoints",
    "waypoints": "waypoints",
    "zone": "zones",
    "zones": "zones",
    "raw": "raw",
}


class RmeMaterialLoader:
    """Loads the original RME/Canary material XML into editor DTOs."""

    def __init__(self, material_root: Path | str | None = None) -> None:
        self.material_root = Path(material_root) if material_root is not None else active_material_root()

    def load(self) -> MaterialCatalog:
        return _load_material_catalog(str(self.material_root))


@lru_cache(maxsize=4)
def _load_material_catalog(material_root_text: str) -> MaterialCatalog:
    material_root = Path(material_root_text)
    diagnostics: list[str] = []
    if not material_root.exists():
        return _empty_catalog(material_root, (f"material root missing: {material_root}",))

    files = _collect_xml_files(material_root, diagnostics)
    # Un solo provider appearances por carga: antes cada brush construía el
    # suyo (~9000 resolve+stat por arranque). Se inyecta como has_id.
    has_id = _shared_appearance_check()
    brush_index = _parse_brush_definitions(files, material_root, diagnostics, has_id=has_id)
    tilesets, brushes, raw_count = _parse_tilesets(files, brush_index, diagnostics)
    pages = _build_pages(tilesets, diagnostics)
    return MaterialCatalog(
        source_root=str(material_root),
        pages=tuple(pages),
        tilesets=tuple(tilesets),
        brushes=tuple(brushes),
        diagnostics=tuple(diagnostics),
        material_files_loaded=len(files),
        raw_fallback_count=raw_count,
    )


def _empty_catalog(material_root: Path, diagnostics: tuple[str, ...]) -> MaterialCatalog:
    pages = tuple(
        PalettePageDefinition(page_id, page_name, order, diagnostics=diagnostics)
        for order, (page_id, page_name) in enumerate(PAGE_ORDER)
    )
    return MaterialCatalog(str(material_root), pages, (), (), diagnostics, 0, 0)


def _collect_xml_files(material_root: Path, diagnostics: list[str]) -> tuple[Path, ...]:
    found: dict[Path, None] = {}

    def visit(path: Path) -> None:
        resolved = path.resolve()
        if resolved in found:
            return
        if not path.exists():
            diagnostics.append(f"missing material include: {path}")
            return
        found[resolved] = None
        root = _parse_xml(path, diagnostics)
        if root is None:
            return
        for include in root.findall(".//include"):
            include_file = include.attrib.get("file")
            if include_file:
                visit((path.parent / include_file).resolve())

    visit(material_root / "materials.xml")
    for path in material_root.rglob("*.xml"):
        visit(path)
    return tuple(found)


def _parse_xml(path: Path, diagnostics: list[str]) -> ET.Element | None:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        diagnostics.append(f"material read failed: {path}: {exc}")
        return None
    text = re.sub(r"\s--.*?--", "", text)
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#[0-9]+;|#x[0-9a-fA-F]+;)", "&amp;", text)
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        diagnostics.append(f"material parse failed: {path}: {exc}")
        return None


def _shared_appearance_check() -> Any:
    """Un provider appearances compartido para toda la carga (o None)."""
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
        from workspace_core.rendering.appearance_provider import AppearanceProvider

        appearances_path = resolve_appearances_file(resolve_asset_root())
        if appearances_path is None:
            return None
        provider = AppearanceProvider(appearances_path)
        return lambda item_id: provider.has(int(item_id), 1)
    except Exception:
        return None


def _parse_brush_definitions(
    files: tuple[Path, ...],
    material_root: Path,
    diagnostics: list[str],
    has_id: Any = None,
) -> dict[str, BrushDefinition]:
    brushes: dict[str, BrushDefinition] = {}
    tilesets_root = material_root / "tilesets"
    for path in files:
        if tilesets_root in path.parents:
            continue
        root = _parse_xml(path, diagnostics)
        if root is None:
            continue
        for element in root.findall(".//brush"):
            brush_type = element.attrib.get("type")
            name = element.attrib.get("name", "").strip()
            if not name or not brush_type:
                continue
            brushes[name.lower()] = _brush_from_element(
                element, path, name, brush_type, "unassigned", "unassigned", has_id=has_id)
    # RME's Snow tileset uses the historical ``icy mountain`` label while
    # the canonical ground definition is named ``ice mountain``. Keep both
    # palette labels wired to the same official material and border grammar.
    icy = brushes.get("icy mountain")
    ice = brushes.get("ice mountain")
    if icy is not None and ice is not None and not (icy.item_ids or icy.ground_ids):
        brushes["icy mountain"] = replace(
            ice,
            name="icy mountain",
            source_file=f"{ice.source_file}; compatibility-alias=icy mountain",
        )
    return brushes


def _parse_tilesets(
    files: tuple[Path, ...],
    brush_index: dict[str, BrushDefinition],
    diagnostics: list[str],
) -> tuple[list[TilesetDefinition], list[BrushDefinition], int]:
    tilesets: list[TilesetDefinition] = []
    brushes: list[BrushDefinition] = []
    raw_count = 0
    order = 0
    for path in files:
        if "tilesets" not in path.parts:
            continue
        root = _parse_xml(path, diagnostics)
        if root is None:
            continue
        for tileset_element in root.findall(".//tileset"):
            tileset_name = tileset_element.attrib.get("name", path.stem.replace("_", " ").title()).strip()
            for section in list(tileset_element):
                section_id = _clean_id(section.tag).replace("-", "_")
                page_id = SECTION_TO_PAGE.get(section_id, "raw")
                category_id = _category_id(page_id, tileset_name)
                tileset_id = f"{page_id}:{_clean_id(tileset_name)}"
                if not any(existing.id == tileset_id for existing in tilesets):
                    tilesets.append(TilesetDefinition(tileset_id, tileset_name, page_id, order, str(path)))
                    order += 1
                # RME preserves the source order of <brush> and <item>
                # entries. Every direct item becomes a RAWBrush in its page.
                if section_id in {"terrain_and_raw", "doodad_and_raw", "items_and_raw"}:
                    raw_tileset_id = f"raw:{_clean_id(tileset_name)}"
                    raw_category_id = _category_id("raw", tileset_name)
                    if not any(existing.id == raw_tileset_id for existing in tilesets):
                        tilesets.append(TilesetDefinition(raw_tileset_id, tileset_name, "raw", order, str(path)))
                        order += 1
                else:
                    raw_tileset_id = None
                    raw_category_id = None
                for entry in list(section):
                    entry_tag = _clean_id(entry.tag).replace("-", "_")
                    if entry_tag == "item":
                        section_entries = _raw_entries_for_element(entry, path, tileset_id, category_id)
                        raw_count += len(section_entries)
                        brushes.extend(section_entries)
                        if raw_tileset_id is not None and raw_category_id is not None:
                            raw_entries = _raw_entries_for_element(entry, path, raw_tileset_id, raw_category_id)
                            raw_count += len(raw_entries)
                            brushes.extend(raw_entries)
                    elif entry_tag == "brush":
                        name = entry.attrib.get("name", "").strip()
                        if not name:
                            continue
                        source = brush_index.get(name.lower())
                        brushes.append(
                            _retarget_brush(source, name, path, tileset_id, page_id, category_id)
                            if source is not None
                            else _missing_brush(name, path, tileset_id, page_id, category_id)
                        )
    return tilesets, _dedupe_brushes(brushes), raw_count


def _unknown_appearance_ids(
    ids: tuple[int, ...],
    has_id: Callable[[int], bool] | None = None,
) -> tuple[int, ...]:
    """Item ids with no appearance in the loaded client (LegacyX parity).

    LegacyX certifies "solo IDs oficiales": brushes must never reference ids
    outside the client catalog, or those objects paint invisible. Border ids
    live in a different namespace (borders.xml) and are never passed here.
    Best-effort: without client assets every id is accepted and no
    diagnostic is produced, so catalog load never breaks headless use.

    ``has_id`` (inyectado por carga) evita construir un provider por brush.
    """
    unique = tuple(dict.fromkeys(int(item_id) for item_id in ids))
    if not unique:
        return ()
    if has_id is not None:
        try:
            return tuple(item_id for item_id in unique if not has_id(item_id))
        except Exception:
            return ()
    try:
        from workspace_core.client_assets import resolve_appearances_file, resolve_asset_root
        from workspace_core.rendering.appearance_provider import AppearanceProvider

        appearances_path = resolve_appearances_file(resolve_asset_root())
        if appearances_path is None:
            return ()
        provider = AppearanceProvider(appearances_path)
        return tuple(item_id for item_id in unique if not provider.has(item_id, 1))
    except Exception:
        return ()


def _brush_from_element(
    element: ET.Element,
    path: Path,
    name: str,
    brush_type: str,
    tileset_id: str,
    category_id: str,
    has_id: Callable[[int], bool] | None = None,
) -> BrushDefinition:
    grammar = _parse_brush_grammar(element, brush_type)
    direct_item_ids = tuple(_ids_from_elements(element.findall("./item")))
    nested_item_ids = tuple(_ids_from_elements(element.findall(".//item")))
    item_ids = direct_item_ids if brush_type == "ground" else nested_item_ids
    border_ids = tuple(_ids_from_elements(element.findall(".//border")))
    wall_ids = tuple(
        dict.fromkeys(
            _ids_from_elements(element.findall(".//wall//item"))
            + _ids_from_elements(element.findall(".//wall//door"))
        )
    )
    doodad_ids = tuple(dict.fromkeys(nested_item_ids)) if brush_type == "doodad" else ()
    icon_item = _int_or_none(element.attrib.get("server_lookid")) or _int_or_none(element.attrib.get("lookid"))
    if icon_item is None:
        icon_item = next(iter(item_ids or wall_ids or doodad_ids), None)
    parameters = {key: value for key, value in element.attrib.items() if key not in {"name", "type", "lookid", "server_lookid"}}
    parameters["rme_grammar_version"] = 1
    parameters["rme_grammar"] = grammar
    if item_ids:
        parameters["item_ids"] = item_ids
    if border_ids:
        parameters["border_ids"] = border_ids
    if wall_ids:
        parameters["wall_ids"] = wall_ids
    if doodad_ids:
        parameters["doodad_ids"] = doodad_ids
    diagnostics: list[str] = [] if icon_item is not None else ["icon item unresolved from material XML"]
    unknown = _unknown_appearance_ids(
        item_ids + wall_ids + doodad_ids + ((icon_item,) if icon_item is not None else ()),
        has_id=has_id,
    )
    for unknown_id in unknown:
        diagnostics.append(
            f"unknown appearance id {unknown_id} in brush '{name}' ({path.name}): "
            "paints invisible without client art"
        )
    if (
        brush_type in ("ground", "wall", "doodad", "carpet", "table")
        and not item_ids
        and not wall_ids
        and not doodad_ids
        and not border_ids
        and icon_item is None
    ):
        diagnostics.append(f"brush '{name}' declares no items: paints nothing")
    behavior_key = f"rme.{brush_type}"
    brush_diagnostics = tuple(diagnostics)
    icon = BrushIconRef(icon_item, icon_item, {"appearance_id": icon_item} if icon_item else None, brush_diagnostics)
    behavior = BrushBehaviorRef(behavior_key, dict(parameters), ("brush",), ("metadata-only",))
    thickness_num, thickness_den = _thickness_pair(parameters.get("thickness"))
    doodad_flags = brush_type == "doodad"
    return BrushDefinition(
        id=f"{tileset_id}:{_clean_id(name)}",
        name=name,
        category=category_id,
        tileset=tileset_id,
        brush_type=brush_type,
        material_type=brush_type,
        item_ids=item_ids,
        ground_ids=item_ids if brush_type == "ground" else (),
        border_ids=border_ids,
        wall_ids=wall_ids,
        doodad_ids=doodad_ids,
        icon_item_id=icon_item,
        appearance_id=icon_item,
        sprite_ref=icon.sprite_ref,
        source_file=str(path),
        behavior_key=behavior_key,
        parameters=parameters,
        enabled=True,
        draggable=_xml_bool(parameters.get("draggable", True)) if doodad_flags else True,
        on_blocking=_xml_bool(parameters.get("on_blocking", False)) if doodad_flags else False,
        on_duplicate=_xml_bool(parameters.get("on_duplicate", False)) if doodad_flags else False,
        redo_borders=_xml_bool(
            parameters.get("redo_borders", parameters.get("reborder", False))
        ) if doodad_flags else False,
        one_size=_xml_bool(parameters.get("one_size", False)) if doodad_flags else False,
        thickness_num=thickness_num,
        thickness_den=thickness_den,
        diagnostics=brush_diagnostics,
        icon=icon,
        behavior=behavior,
    )


def _parse_brush_grammar(element: ET.Element, brush_type: str) -> dict[str, object]:
    """Preserve the RME brush XML semantics without flattening its tree.

    The editor engines consume the compact summaries while the canonical node
    tree keeps every source-order-sensitive condition/action available for the
    next processing stage and for Planner knowledge export.
    """
    children = tuple(_element_record(child) for child in list(element))
    grammar: dict[str, object] = {
        "type": brush_type,
        "attributes": _typed_attributes(element.attrib),
        "nodes": children,
        "weighted_items": tuple(
            _weighted_item_record(child)
            for child in list(element)
            if _clean_id(child.tag) == "item"
        ),
    }

    if brush_type == "ground":
        grammar.update(
            {
                "borders": tuple(
                    _element_record(child) for child in list(element) if _clean_id(child.tag) == "border"
                ),
                "optional_border_ids": tuple(
                    value
                    for child in list(element)
                    if _clean_id(child.tag) == "optional"
                    for value in _ids_from_element(child)
                ),
                "friends": tuple(
                    child.attrib.get("name", "")
                    for child in list(element)
                    if _clean_id(child.tag) == "friend" and child.attrib.get("name")
                ),
                "enemies": tuple(
                    child.attrib.get("name", "")
                    for child in list(element)
                    if _clean_id(child.tag) == "enemy" and child.attrib.get("name")
                ),
            }
        )
    elif brush_type in {"wall", "wall decoration"}:
        grammar["wall_parts"] = tuple(
            _element_record(child)
            for child in list(element)
            if _clean_id(child.tag) in {"wall", "alternate"}
        )
        grammar["friends"] = tuple(
            _element_record(child) for child in list(element) if _clean_id(child.tag) == "friend"
        )
    elif brush_type == "doodad":
        default_nodes = tuple(
            _element_record(child)
            for child in list(element)
            if _clean_id(child.tag) in {"item", "composite"}
        )
        alternatives = tuple(
            _element_record(child) for child in list(element) if _clean_id(child.tag) == "alternate"
        )
        grammar["alternatives"] = ({"tag": "default", "attributes": {}, "children": default_nodes},) + alternatives
    elif brush_type in {"carpet", "table"}:
        grammar["alignments"] = tuple(
            _element_record(child)
            for child in list(element)
            if _clean_id(child.tag) in {"carpet", "table"}
        )
    return grammar


def _element_record(element: ET.Element) -> dict[str, object]:
    return {
        "tag": _clean_id(element.tag).replace("-", "_"),
        "attributes": _typed_attributes(element.attrib),
        "children": tuple(_element_record(child) for child in list(element)),
    }


def _weighted_item_record(element: ET.Element) -> dict[str, int]:
    ids = _ids_from_element(element)
    return {
        "id": ids[0] if ids else 0,
        "chance": _int_or_none(element.attrib.get("chance")) or 0,
    }


def _typed_attributes(attributes: dict[str, str]) -> dict[str, object]:
    return {key: _typed_value(value) for key, value in attributes.items()}


def _typed_value(value: str) -> object:
    lowered = value.strip().lower()
    if lowered in {"true", "yes"}:
        return True
    if lowered in {"false", "no"}:
        return False
    parsed = _int_or_none(value)
    return parsed if parsed is not None else value


def _retarget_brush(
    source: BrushDefinition,
    name: str,
    path: Path,
    tileset_id: str,
    page_id: str,
    category_id: str,
) -> BrushDefinition:
    return BrushDefinition(
        id=f"{tileset_id}:{_clean_id(name)}",
        name=source.name,
        category=category_id,
        tileset=tileset_id,
        brush_type=source.brush_type,
        material_type=source.material_type,
        item_ids=source.item_ids,
        ground_ids=source.ground_ids,
        border_ids=source.border_ids,
        wall_ids=source.wall_ids,
        doodad_ids=source.doodad_ids,
        icon_item_id=source.icon_item_id,
        appearance_id=source.appearance_id,
        sprite_ref=source.sprite_ref,
        source_file=f"{path}; brush={source.source_file}",
        behavior_key=source.behavior_key,
        parameters=dict(source.parameters),
        enabled=source.enabled,
        draggable=source.draggable,
        on_blocking=source.on_blocking,
        on_duplicate=source.on_duplicate,
        redo_borders=source.redo_borders,
        one_size=source.one_size,
        thickness_num=source.thickness_num,
        thickness_den=source.thickness_den,
        diagnostics=source.diagnostics,
        icon=source.icon,
        behavior=source.behavior,
    )


def _missing_brush(name: str, path: Path, tileset_id: str, page_id: str, category_id: str) -> BrushDefinition:
    diagnostic = f"brush reference has no definition: {name}"
    return BrushDefinition(
        id=f"{tileset_id}:{_clean_id(name)}",
        name=name,
        category=category_id,
        tileset=tileset_id,
        brush_type=page_id,
        material_type=page_id,
        source_file=str(path),
        behavior_key=f"rme.{page_id}",
        enabled=False,
        diagnostics=(diagnostic,),
        icon=BrushIconRef(diagnostics=(diagnostic,)),
        behavior=BrushBehaviorRef(f"rme.{page_id}", {}, ("brush",), ("missing-definition",)),
    )


def _raw_entries(section: ET.Element, path: Path, tileset_id: str, category_id: str) -> list[BrushDefinition]:
    entries: list[BrushDefinition] = []
    for element in section.findall("./item"):
        entries.extend(_raw_entries_for_element(element, path, tileset_id, category_id))
    return entries


def _raw_entries_for_element(
    element: ET.Element,
    path: Path,
    tileset_id: str,
    category_id: str,
) -> list[BrushDefinition]:
    entries: list[BrushDefinition] = []
    for item_id in _ids_from_element(element):
        name = f"Raw item {item_id}"
        icon = BrushIconRef(item_id, item_id, {"appearance_id": item_id})
        entries.append(
            BrushDefinition(
                id=f"{tileset_id}:raw-{item_id}",
                name=name,
                category=category_id,
                tileset=tileset_id,
                brush_type="raw",
                material_type="raw",
                item_ids=(item_id,),
                icon_item_id=item_id,
                appearance_id=item_id,
                sprite_ref=icon.sprite_ref,
                source_file=str(path),
                behavior_key="rme.raw",
                parameters={"item_ids": (item_id,)},
                diagnostics=("raw material fallback entry",),
                icon=icon,
                behavior=BrushBehaviorRef("rme.raw", {"item_ids": (item_id,)}, ("raw",), ("fallback",)),
            )
        )
    return entries


def _build_pages(tilesets: list[TilesetDefinition], diagnostics: list[str]) -> list[PalettePageDefinition]:
    pages: list[PalettePageDefinition] = []
    for order, (page_id, page_name) in enumerate(PAGE_ORDER):
        page_tilesets = tuple(tileset for tileset in tilesets if tileset.category == page_id)
        categories = tuple(
            PaletteCategoryDefinition(tileset.id, tileset.name, page_id, index, (tileset,))
            for index, tileset in enumerate(page_tilesets)
        )
        page_diagnostics = () if categories or page_id == "raw" else ("no RME material entries found for page",)
        if page_diagnostics:
            diagnostics.extend(f"{page_id}: {message}" for message in page_diagnostics)
        pages.append(PalettePageDefinition(page_id, page_name, order, categories, page_diagnostics))
    return pages


def _ids_from_elements(elements: list[ET.Element]) -> list[int]:
    ids: list[int] = []
    for element in elements:
        ids.extend(_ids_from_element(element))
    return ids


def _ids_from_element(element: ET.Element) -> list[int]:
    value = _int_or_none(element.attrib.get("id"))
    if value is not None:
        return [value]
    start = _int_or_none(element.attrib.get("fromid"))
    end = _int_or_none(element.attrib.get("toid"))
    if start is not None and end is not None and start <= end:
        return list(range(start, min(end, start + 256) + 1))
    return []


def _dedupe_brushes(brushes: list[BrushDefinition]) -> list[BrushDefinition]:
    seen: set[str] = set()
    result: list[BrushDefinition] = []
    for brush in brushes:
        if brush.id in seen:
            continue
        seen.add(brush.id)
        result.append(brush)
    return result


def _category_id(page_id: str, tileset_name: str) -> str:
    return f"{page_id}:{_clean_id(tileset_name)}"


def _clean_id(text: str) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return value or "unnamed"


def _int_or_none(value: object) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def _xml_bool(value: object) -> bool:
    """RME ``pugi::xml_attribute::as_bool()`` for brush flags."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes"}


def _thickness_pair(value: object) -> tuple[int, int]:
    """Split RME ``thickness="numerator/ceiling"`` (doodad_brush.cpp:208-226)."""
    match = re.match(r"(\d+)\s*/\s*(\d+)", str(value or "").strip())
    if match:
        return int(match.group(1)), int(match.group(2))
    return 0, 100


def dump_tilesets_xml(catalog: MaterialCatalog) -> str:
    """Serialize raw tileset contents back to tilesets/*.xml schema.

    RME Export Tilesets parity (common_windows.cpp ExportTilesetsWindow):
    one <tileset name> per tileset with its raw <item id/fromid/toid>
    entries, consecutive ids collapsed into ranges like the shipped
    files. Only raw item lists round-trip here — material brush grammar
    lives in brushs/*.xml, untouched by this export. Empty tilesets are
    skipped, like upstream.
    """
    by_tileset: dict[str, set[int]] = {}
    names: dict[str, str] = {}
    for tileset in catalog.tilesets:
        names[tileset.id] = tileset.name
    for brush in catalog.brushes:
        if str(getattr(brush, "brush_type", "")) != "raw":
            continue
        bucket = by_tileset.setdefault(str(brush.tileset), set())
        for item_id in tuple(getattr(brush, "item_ids", ()) or ()):
            try:
                value = int(item_id)
            except (TypeError, ValueError):
                continue
            if value > 0:
                bucket.add(value)
    lines = ["<materials>"]
    for tileset_id in sorted(by_tileset):
        ids = sorted(by_tileset[tileset_id])
        if not ids:
            continue
        lines.append(f'\t<tileset name="{names.get(tileset_id, tileset_id)}">')
        lines.append("\t\t<raw>")
        start = previous = ids[0]
        ranges: list[tuple[int, int]] = []
        for value in ids[1:]:
            if value == previous + 1:
                previous = value
                continue
            ranges.append((start, previous))
            start = previous = value
        ranges.append((start, previous))
        for first, last in ranges:
            if first == last:
                lines.append(f'\t\t\t<item id="{first}"/>')
            else:
                lines.append(f'\t\t\t<item fromid="{first}" toid="{last}"/>')
        lines.append("\t\t</raw>")
        lines.append("\t</tileset>")
    lines.append("</materials>")
    return "\n".join(lines) + "\n"
